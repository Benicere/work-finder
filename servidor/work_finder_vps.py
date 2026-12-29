#!/usr/bin/env python3
"""Radar de ofertas remotas en el VPS. Solo libreria estandar; corre por cron y termina.

Vive en ~/work-finder del VPS junto a filtro.py (reglas compartidas con la PC).

Comandos:
  revisar             consulta las fuentes que toquen (cada una tiene su intervalo), aplica
                      el prefiltro, deduplica y encola lo nuevo en cola.db. Lo corre el cron.
  estado|pendientes   imprime JSON con lo que la PC todavia no recibio (y anota la hora de
                      la consulta: Telegram solo avisa si la PC no consulto hace 10 min).
  entregado LOTE      marca como entregado todo lo devuelto hasta ese lote.
  ssh                 entrada de la clave de la PC (authorized_keys con command="... ssh"):
                      lee $SSH_ORIGINAL_COMMAND y solo acepta "estado", "pendientes" y
                      "entregado N".
  probar-telegram     manda un mensaje de prueba (si Telegram esta configurado).

Fuentes (APIs/RSS publicas que no bloquean IPs de datacenter; verificadas desde este VPS):
  Get on Board, Remotive (max. 4 veces por dia, lo pide su API), Remote OK, Himalayas,
  Jobicy (max. una pasada por hora) y We Work Remotely (RSS, ttl 60 min).
"""
from __future__ import annotations

import html
import json
import os
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DIR)
import filtro  # noqa: E402  (vive al lado de este archivo)

COLA = os.path.join(DIR, "cola.db")
CANDADO = os.path.join(DIR, ".candado")
LOG = os.path.join(DIR, "radar.log")
FILTRO_JSON = os.path.join(DIR, "filtro.json")   # lo genera la PC: radar.py exportar-filtro
ENV = os.path.join(DIR, ".env")

UA = "Mozilla/5.0 (compatible; job-feed-reader/1.0)"   # generico, sin datos personales
TOPE_BYTES = 6_000_000
TOPE_DESCRIPCION = 6000
MAX_PENDIENTES = 60
DIAS_COLA = 7          # lo no entregado en 7 dias se descarta (la PC estuvo apagada mucho)
DIAS_VISTOS = filtro.DIAS_DEDUP   # ids y claves ya vistos: no se vuelven a evaluar (45 dias)
UTC = timezone.utc     # datetime.UTC recien existe en 3.11: el VPS puede tener un python3 mas viejo
AR = timezone(timedelta(hours=-3))

# nombre -> intervalo minimo entre consultas (segundos)
INTERVALOS = {
    "getonbrd": 15 * 60,
    "himalayas": 20 * 60,
    "remoteok": 60 * 60,
    "jobicy": 65 * 60,
    "wwr": 60 * 60,
    "remotive": 6 * 3600,
}

FILTRO_BASE = {
    "palabras": [
        "react", "next.js", "nextjs", "javascript", "typescript", "wordpress", "frontend", "front-end",
        "front end", "fullstack", "full stack", "full-stack", "web developer", "web development",
        "desarrollador web", "desarrolladora web", "desarrollo web", "html", "css", "junior", "trainee",
        "node.js", "shopify", "no-code", "low-code", "automation", "automatizacion", "soporte tecnico",
        "technical support", "prompt engineering", "ai developer", "desarrollador ia",
    ],
    "palabras_fuertes": [
        "react", "next.js", "nextjs", "wordpress", "frontend", "front-end", "front end",
        "desarrollador web", "desarrolladora web", "web developer", "javascript",
    ],
    "excluir_titulo": [],
    "excluir_descripcion": [],
    "empresas_excluidas": [],
    "max_anios": 3,
    "telegram_tope_dia": 3,
    "telegram_pc_inactiva_min": 10,
    # Las categorias donde caen las nueve areas de config/areas_radar.yaml.
    "getonbrd_categorias": [
        "programming", "data-science-analytics", "technical-support", "sysadmin-devops-qa",
        "machine-learning-ai", "operations-management", "innovation-agile", "customer-support",
    ],
}


# --- utilidades ---------------------------------------------------------------

def anotar(texto: str) -> None:
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 1_000_000:
            os.replace(LOG, LOG + ".1")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S}Z {texto}\n")
    except OSError:
        pass


def ahora() -> float:
    return time.time()


def iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="seconds") if ts else None


def leer_filtro() -> dict:
    cfg = dict(FILTRO_BASE)
    try:
        with open(FILTRO_JSON, encoding="utf-8-sig") as f:
            cfg.update({k: v for k, v in json.load(f).items() if v not in (None, "")})
    except FileNotFoundError:
        pass
    except ValueError as e:
        anotar(f"filtro.json roto, uso el de base: {e}")
    return cfg


def leer_env() -> dict:
    datos = {}
    try:
        with open(ENV, encoding="utf-8") as f:
            for linea in f:
                linea = linea.strip()
                if linea and not linea.startswith("#") and "=" in linea:
                    k, v = linea.split("=", 1)
                    datos[k.strip()] = v.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    return datos


class ErrorHTTP(Exception):
    def __init__(self, status: int, espera: float | None = None):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.espera = espera


def bajar(url: str, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/json, application/rss+xml, text/xml;q=0.9, */*;q=0.5"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(TOPE_BYTES)
    except urllib.error.HTTPError as e:
        espera = None
        try:
            espera = float(e.headers.get("Retry-After") or 0) or None
        except (TypeError, ValueError):
            pass
        raise ErrorHTTP(e.code, espera) from None


def bajar_json(url: str):
    return json.loads(bajar(url).decode("utf-8", "replace"))


def fecha_iso(valor) -> str | None:
    """epoch / ISO / RFC822 -> ISO UTC."""
    if valor in (None, ""):
        return None
    try:
        if isinstance(valor, (int, float)) or str(valor).isdigit():
            return iso(float(valor))
        s = str(valor).strip()
        try:
            f = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            f = parsedate_to_datetime(s)
        if f.tzinfo is None:
            f = f.replace(tzinfo=UTC)
        return f.astimezone(UTC).isoformat(timespec="seconds")
    except (ValueError, TypeError, OverflowError):
        return None


def oferta(fuente, id_, url, titulo, empresa, ubicacion, descripcion_html, publicado,
           tipo_fuente=None, remoto=True, etiquetas="", seniority=None) -> dict:
    return {
        "id": f"{fuente}:{id_}"[:120],
        "fuente": fuente,
        "url": filtro.url_segura(url),   # http(s) sin espacios; si no, "" y el prefiltro la descarta
        "titulo": (titulo or "").strip()[:200],
        "empresa": (empresa or "").strip()[:120],
        "ubicacion": ubicacion if isinstance(ubicacion, list) else (ubicacion or ""),
        "remoto": remoto,
        "descripcion": filtro.texto_plano(descripcion_html, TOPE_DESCRIPCION),
        "publicado": fecha_iso(publicado),
        "tipo_fuente": tipo_fuente,
        "etiquetas": etiquetas if isinstance(etiquetas, str) else ", ".join(map(str, etiquetas or [])),
        "seniority_fuente": seniority,
    }


# --- normalizadores (una funcion pura por fuente; se testean offline) ---------

_GOB_MODALIDAD = {1: "full_time", 2: "part_time", 3: "freelance", 4: "internship"}
_GOB_SENIORITY = {1: "sin experiencia", 2: "junior", 3: "semi senior", 4: "senior", 5: "expert"}


def _id_rel(attrs, clave):
    try:
        return int(((attrs.get(clave) or {}).get("data") or {}).get("id"))
    except (TypeError, ValueError):
        return None


def normalizar_getonbrd(datos: dict) -> list[dict]:
    salida = []
    for j in datos.get("data") or []:
        a = j.get("attributes") or {}
        modalidad = a.get("remote_modality") or ("fully_remote" if a.get("remote") else "no_remote")
        # El hibrido pasa al filtro con la palabra en la ubicacion: filtro.compatible_argentina decide
        # (hasta 2 dias de oficina, en Argentina). "no_remote" sigue llegando como no remoto.
        remoto = modalidad in ("fully_remote", "remote_local", "hybrid")
        paises = [p for p in a.get("countries") or [] if p]
        if modalidad == "remote_local":
            ubic = ", ".join(paises) or "sin país"      # remoto dentro de un pais
        elif modalidad == "hybrid":
            ubic = "Hybrid - " + (", ".join(paises) or "sin país")
        else:
            ubic = a.get("remote_zone") or ", ".join(paises) or "Remote"
        emp = ((a.get("company") or {}).get("data") or {}).get("attributes") or {}
        cuerpo = " ".join(str(a.get(k) or "") for k in
                          ("description", "functions", "desirable", "benefits", "projects"))
        salida.append(oferta(
            "getonbrd", j.get("id"), (j.get("links") or {}).get("public_url"), a.get("title"),
            emp.get("name") or "", ubic, cuerpo, a.get("published_at"),
            _GOB_MODALIDAD.get(_id_rel(a, "modality")), remoto, a.get("category_name") or "",
            _GOB_SENIORITY.get(_id_rel(a, "seniority"))))
    return salida


def normalizar_remotive(datos: dict) -> list[dict]:
    return [oferta("remotive", j.get("id"), j.get("url"), j.get("title"), j.get("company_name"),
                   j.get("candidate_required_location") or "", j.get("description"),
                   j.get("publication_date"), j.get("job_type"), True, j.get("tags") or [])
            for j in datos.get("jobs") or []]


def normalizar_remoteok(datos: list) -> list[dict]:
    salida = []
    for j in datos or []:
        if not isinstance(j, dict) or not j.get("id") or not j.get("position"):
            continue   # el primer elemento es el aviso legal
        salida.append(oferta("remoteok", j.get("id"), j.get("url"), j.get("position"), j.get("company"),
                             j.get("location") or "", j.get("description"), j.get("epoch") or j.get("date"),
                             None, True, j.get("tags") or []))
    return salida


def normalizar_himalayas(datos: dict) -> list[dict]:
    salida = []
    for j in datos.get("jobs") or []:
        guid = j.get("guid") or j.get("applicationLink") or ""
        id_ = re.sub(r"^https?://[^/]+/companies/", "", guid).replace("/jobs/", "/")[:100]
        tipo = filtro.normalizar(j.get("employmentType")).replace(" ", "_")
        sen = j.get("seniority") or []
        salida.append(oferta("himalayas", id_, guid, j.get("title"), j.get("companyName"),
                             list(j.get("locationRestrictions") or []), j.get("description") or j.get("excerpt"),
                             j.get("pubDate"), tipo, True, j.get("categories") or [],
                             sen[0] if len(sen) == 1 else None))
    return salida


def normalizar_jobicy(datos: dict) -> list[dict]:
    salida = []
    for j in datos.get("jobs") or []:
        nivel = j.get("jobLevel")
        salida.append(oferta("jobicy", j.get("id"), j.get("url"), j.get("jobTitle"), j.get("companyName"),
                             j.get("jobGeo") or "", j.get("jobDescription") or j.get("jobExcerpt"),
                             j.get("pubDate"), j.get("jobTypeSlugs") or j.get("jobType"), True,
                             j.get("jobIndustry") or [], nivel if nivel not in ("Any", "") else None))
    return salida


def normalizar_wwr(xml_bytes: bytes) -> list[dict]:
    salida = []
    raiz = ET.fromstring(xml_bytes)
    for it in raiz.iter("item"):
        titulo = it.findtext("title") or ""
        empresa, _, puesto = titulo.partition(":")
        if not puesto:
            empresa, puesto = "", titulo
        link = it.findtext("link") or it.findtext("guid") or ""
        id_ = link.rstrip("/").rsplit("/", 1)[-1][:100]
        salida.append(oferta("wwr", id_, link, puesto, empresa, it.findtext("region") or "",
                             it.findtext("description"), it.findtext("pubDate"),
                             it.findtext("type"), True, it.findtext("category") or ""))
    return salida


# --- consultas por fuente (devuelven ofertas normalizadas) --------------------

def consultar_getonbrd(cfg, estado):
    """Un pedido por categoria. Si una no existe mas (404) se anota y siguen las otras. Cualquier
    otro error (429, red) corta: lo ya bajado se devuelve igual, y si no habia nada la fuente entera
    entra en backoff."""
    salida = []
    q = urllib.parse.urlencode({"per_page": 50, "page": 1, "expand": '["company"]'})
    for i, cat in enumerate(cfg.get("getonbrd_categorias") or ["programming"]):
        if i:
            time.sleep(1)
        try:
            salida += normalizar_getonbrd(bajar_json(
                f"https://www.getonbrd.com/api/v0/categories/{urllib.parse.quote(cat)}/jobs?{q}"))
        except ErrorHTTP as e:
            if e.status == 404:
                anotar(f"getonbrd: la categoria {cat} no existe")
                continue
            if not salida:
                raise
            anotar(f"getonbrd: corta en {cat} ({e}); se usan las {len(salida)} ofertas ya bajadas")
            break
    return salida


def consultar_remotive(cfg, estado):
    return normalizar_remotive(bajar_json("https://remotive.com/api/remote-jobs"))


def consultar_remoteok(cfg, estado):
    return normalizar_remoteok(bajar_json("https://remoteok.com/api"))


def consultar_himalayas(cfg, estado, vistos=None):
    """Feed general, lo mas nuevo primero. Pagina por cursor hasta 4 paginas o hasta
    encontrar algo ya visto."""
    salida, cursor = [], None
    for _ in range(4):
        url = "https://himalayas.app/jobs/api?limit=20" + (f"&cursor={urllib.parse.quote(cursor)}" if cursor else "")
        datos = bajar_json(url)
        pagina = normalizar_himalayas(datos)
        salida += pagina
        cursor = datos.get("nextCursor")
        if not cursor or not pagina or (vistos and any(vistos(o["id"]) for o in pagina)):
            break
        time.sleep(2)
    return salida


def consultar_jobicy(cfg, estado):
    return normalizar_jobicy(bajar_json("https://jobicy.com/api/jobs?count=50"))


def consultar_wwr(cfg, estado):
    return normalizar_wwr(bajar("https://weworkremotely.com/remote-jobs.rss"))


CONSULTAS = {
    "getonbrd": consultar_getonbrd,
    "himalayas": consultar_himalayas,
    "remoteok": consultar_remoteok,
    "jobicy": consultar_jobicy,
    "wwr": consultar_wwr,
    "remotive": consultar_remotive,
}


# --- base ---------------------------------------------------------------------

def abrir(ruta: str | None = None) -> sqlite3.Connection:
    ruta = ruta or COLA
    nueva = not os.path.exists(ruta)
    db = sqlite3.connect(ruta, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS ofertas (
            n INTEGER PRIMARY KEY AUTOINCREMENT,
            id TEXT UNIQUE NOT NULL,
            clave TEXT,
            fuente TEXT, datos TEXT,
            encontrado REAL, entregado REAL,
            telegram REAL, telegram_msg INTEGER, telegram_estado TEXT DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_ofertas_entregado ON ofertas(entregado);
        CREATE TABLE IF NOT EXISTS vistos (id TEXT PRIMARY KEY, cuando REAL);
        CREATE TABLE IF NOT EXISTS claves (clave TEXT PRIMARY KEY, cuando REAL);
        CREATE TABLE IF NOT EXISTS fuentes (
            nombre TEXT PRIMARY KEY, proxima REAL DEFAULT 0, fallos INTEGER DEFAULT 0,
            ultimo_ok REAL, ultimo_error TEXT, nuevas INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
    """)
    if nueva:
        try:
            os.chmod(ruta, 0o600)
        except OSError:
            pass
    return db


def meta(db, k, defecto=None):
    fila = db.execute("SELECT v FROM meta WHERE k = ?", (k,)).fetchone()
    return fila["v"] if fila else defecto


def poner_meta(db, k, v):
    db.execute("INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (k, str(v)))


def encolar(db, ofertas: list[dict], cfg: dict, cuando: float | None = None) -> tuple[int, int]:
    """Prefiltro + dedup (por id y por empresa+titulo). Devuelve (nuevas, descartadas)."""
    cuando = cuando or ahora()
    nuevas = descartadas = 0
    for o in ofertas:
        if not o.get("id") or not o.get("titulo"):
            continue
        if db.execute("SELECT 1 FROM vistos WHERE id = ?", (o["id"],)).fetchone():
            continue
        db.execute("INSERT OR IGNORE INTO vistos(id, cuando) VALUES(?, ?)", (o["id"], cuando))
        if filtro.prefiltro(o, cfg):
            descartadas += 1
            continue
        clave = filtro.clave_dedup(o["titulo"], o["empresa"])   # "" sin empresa: solo dedup por id
        if clave:
            if db.execute("SELECT 1 FROM claves WHERE clave = ?", (clave,)).fetchone():
                continue   # mismo aviso visto en otra fuente
            db.execute("INSERT INTO claves(clave, cuando) VALUES(?, ?)", (clave, cuando))
        o["jornada"] = filtro.detectar_jornada(f"{o['titulo']}\n{o['descripcion']}", o.get("tipo_fuente"))
        db.execute("INSERT OR IGNORE INTO ofertas(id, clave, fuente, datos, encontrado) VALUES(?, ?, ?, ?, ?)",
                   (o["id"], clave or None, o["fuente"], json.dumps(o, ensure_ascii=False), cuando))
        nuevas += 1
    return nuevas, descartadas


def limpiar(db, cuando: float | None = None):
    cuando = cuando or ahora()
    db.execute("DELETE FROM ofertas WHERE encontrado < ?", (cuando - DIAS_COLA * 86400,))
    db.execute("DELETE FROM vistos WHERE cuando < ?", (cuando - DIAS_VISTOS * 86400,))
    db.execute("DELETE FROM claves WHERE cuando < ?", (cuando - DIAS_VISTOS * 86400,))


# --- telegram (opcional) -------------------------------------------------------

def _tg(token: str, metodo: str, datos: dict) -> dict:
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{metodo}", data=json.dumps(datos).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        # El token nunca va al registro.
        raise RuntimeError(str(e).replace(token, "***")) from None


def _esc(t: str) -> str:
    return html.escape(t or "", quote=False)


def texto_telegram(o: dict) -> str:
    j = o.get("jornada") or {}
    return (f"<b>Oferta para entrar primero</b>\n\n<b>{_esc(o['titulo'])}</b>\n"
            f"{_esc(o.get('empresa') or 'Empresa sin nombre')} · {_esc(o['fuente'])}\n"
            f"{_esc(j.get('etiqueta', ''))} · remoto")


def telegram_pendiente(db, cfg, env, cuando=None, enviar=None) -> int:
    """Avisa al celular las coincidencias estrictas si la PC no consulto hace rato.
    Tope diario (hora argentina). Devuelve cuantos mando."""
    token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return 0
    cuando = cuando or ahora()
    ultima_pc = float(meta(db, "ultima_consulta_pc", 0) or 0)
    if cuando - ultima_pc < int(cfg.get("telegram_pc_inactiva_min", 10)) * 60:
        return 0
    dia = datetime.fromtimestamp(cuando, AR).strftime("%Y-%m-%d")
    hechos = int(meta(db, f"telegram_{dia}", 0) or 0)
    tope = int(cfg.get("telegram_tope_dia", 3))
    enviar = enviar or (lambda metodo, datos: _tg(token, metodo, datos))
    mandados = 0
    filas = db.execute("SELECT n, datos FROM ofertas WHERE entregado IS NULL AND telegram IS NULL "
                       "ORDER BY n").fetchall()
    for fila in filas:
        if hechos >= tope:
            break
        o = json.loads(fila["datos"])
        if not filtro.coincidencia_estricta(o, cfg.get("palabras_fuertes") or []):
            continue
        botones = {"inline_keyboard": [
            [{"text": "Abrir oferta", "url": o["url"]}],
            [{"text": "Ya la vi", "callback_data": f"v:{fila['n']}"},
             {"text": "No me interesa", "callback_data": f"d:{fila['n']}"}],
        ]}
        try:
            r = enviar("sendMessage", {"chat_id": chat, "text": texto_telegram(o), "parse_mode": "HTML",
                                       "disable_web_page_preview": True, "reply_markup": botones})
        except RuntimeError as e:
            anotar(f"telegram: {e}")
            break
        msg = ((r or {}).get("result") or {}).get("message_id")
        db.execute("UPDATE ofertas SET telegram = ?, telegram_msg = ?, telegram_estado = 'enviado' WHERE n = ?",
                   (cuando, msg, fila["n"]))
        hechos += 1
        mandados += 1
    poner_meta(db, f"telegram_{dia}", hechos)
    return mandados


def telegram_respuestas(db, env, enviar=None) -> int:
    """Lee los botones tocados ("Ya la vi" / "No me interesa") con getUpdates.
    Usar un bot propio para esto: getUpdates consume las novedades del bot."""
    token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
    if not token or not chat or env.get("TELEGRAM_BOTONES", "1") == "0":
        return 0
    enviar = enviar or (lambda metodo, datos: _tg(token, metodo, datos))
    offset = int(meta(db, "telegram_offset", 0) or 0)
    try:
        r = enviar("getUpdates", {"offset": offset, "timeout": 0, "allowed_updates": ["callback_query"]})
    except RuntimeError as e:
        anotar(f"telegram getUpdates: {e}")
        return 0
    hechos = 0
    for u in (r or {}).get("result") or []:
        offset = max(offset, int(u.get("update_id", 0)) + 1)
        cb = u.get("callback_query") or {}
        if str(((cb.get("message") or {}).get("chat") or {}).get("id")) != str(chat):
            continue
        m = re.fullmatch(r"([vd]):(\d+)", cb.get("data") or "")
        if not m:
            continue
        estado = "vista" if m.group(1) == "v" else "descartada"
        db.execute("UPDATE ofertas SET telegram_estado = ? WHERE n = ?", (estado, int(m.group(2))))
        hechos += 1
        try:
            enviar("answerCallbackQuery", {"callback_query_id": cb.get("id"),
                                           "text": "Listo" if estado == "vista" else "Descartada"})
            msg = cb.get("message") or {}
            enviar("editMessageReplyMarkup", {"chat_id": chat, "message_id": msg.get("message_id"),
                                              "reply_markup": {"inline_keyboard": []}})
        except RuntimeError:
            pass   # el boton pudo vencer; el estado ya quedo guardado
    poner_meta(db, "telegram_offset", offset)
    return hechos


# --- comandos -----------------------------------------------------------------

def revisar(consultas=None, cuando=None) -> dict:
    """Una pasada: solo las fuentes cuyo intervalo vencio. Backoff exponencial ante errores."""
    consultas = consultas or CONSULTAS
    # Cada fuente tiene su propio reloj. Una consulta lenta no adelanta las siguientes.
    instante_fijo = cuando
    cuando = ahora() if instante_fijo is None else instante_fijo
    cfg = leer_filtro()
    db = abrir()
    resumen = {}
    try:
        for nombre, consulta in consultas.items():
            fila = db.execute("SELECT * FROM fuentes WHERE nombre = ?", (nombre,)).fetchone()
            intervalo = INTERVALOS.get(nombre, 3600)
            inicio = ahora() if instante_fijo is None else instante_fijo
            if fila and ((fila["proxima"] or 0) > inicio or
                         (fila["ultimo_ok"] is not None and fila["ultimo_ok"] + intervalo > inicio)):
                continue
            try:
                if nombre == "himalayas":
                    vistos = lambda i: bool(db.execute("SELECT 1 FROM vistos WHERE id = ?", (i,)).fetchone())  # noqa: E731
                    ofertas = consulta(cfg, fila, vistos)
                else:
                    ofertas = consulta(cfg, fila)
                fin = ahora() if instante_fijo is None else instante_fijo
                with db:
                    nuevas, descartadas = encolar(db, ofertas, cfg, fin)
                    db.execute("""INSERT INTO fuentes(nombre, proxima, fallos, ultimo_ok, ultimo_error, nuevas)
                                  VALUES(?, ?, 0, ?, NULL, ?) ON CONFLICT(nombre) DO UPDATE SET
                                  proxima = excluded.proxima, fallos = 0, ultimo_ok = excluded.ultimo_ok,
                                  ultimo_error = NULL, nuevas = excluded.nuevas""",
                               (nombre, fin + intervalo * random.uniform(1.0, 1.15), fin, nuevas))
                resumen[nombre] = f"{len(ofertas)} leidas, {nuevas} nuevas, {descartadas} descartadas"
            except Exception as e:  # una fuente caida no frena a las demas
                fallos = (fila["fallos"] if fila else 0) + 1
                fin = ahora() if instante_fijo is None else instante_fijo
                espera = min(intervalo * (2 ** min(fallos, 5)), 24 * 3600)
                if isinstance(e, ErrorHTTP) and e.espera:
                    espera = max(espera, e.espera)
                with db:
                    db.execute("""INSERT INTO fuentes(nombre, proxima, fallos, ultimo_error) VALUES(?, ?, ?, ?)
                                  ON CONFLICT(nombre) DO UPDATE SET proxima = excluded.proxima,
                                  fallos = excluded.fallos, ultimo_error = excluded.ultimo_error""",
                               (nombre, fin + espera, fallos, repr(e)[:300]))
                resumen[nombre] = f"error {e!r}"[:200]
            time.sleep(1)
        env = leer_env()
        with db:
            telegram_respuestas(db, env)
            resumen["telegram"] = telegram_pendiente(db, cfg, env, cuando)
            limpiar(db, cuando)
    finally:
        db.close()
    anotar("revisar " + " | ".join(f"{k}: {v}" for k, v in resumen.items()))
    return resumen


def pendientes(cuando=None) -> dict:
    cuando = cuando or ahora()
    db = abrir()
    try:
        with db:
            poner_meta(db, "ultima_consulta_pc", cuando)
        filas = db.execute("SELECT * FROM ofertas WHERE entregado IS NULL ORDER BY n LIMIT ?",
                           (MAX_PENDIENTES,)).fetchall()
        ofertas = []
        for f in filas:
            o = json.loads(f["datos"])
            o["encontrado"] = iso(f["encontrado"])
            o["telegram"] = {"enviado": iso(f["telegram"]), "estado": f["telegram_estado"] or ""}
            ofertas.append(o)
        # Botones de Telegram tocados despues de entregar (ultimos 3 dias)
        tg = {f["id"]: f["telegram_estado"] for f in db.execute(
            "SELECT id, telegram_estado FROM ofertas WHERE telegram IS NOT NULL AND entregado IS NOT NULL "
            "AND telegram_estado IN ('vista', 'descartada') AND telegram > ?", (cuando - 3 * 86400,))}
        fuentes = {f["nombre"]: {"ultimo_ok": iso(f["ultimo_ok"]), "fallos": f["fallos"],
                                 "error": f["ultimo_error"], "nuevas": f["nuevas"]}
                   for f in db.execute("SELECT * FROM fuentes")}
        quedan = db.execute("SELECT COUNT(*) FROM ofertas WHERE entregado IS NULL").fetchone()[0]
        return {"ok": True, "revisado": iso(cuando), "lote": filas[-1]["n"] if filas else 0,
                "quedan": max(0, quedan - len(filas)), "ofertas": ofertas, "telegram": tg, "fuentes": fuentes}
    finally:
        db.close()


def entregado(lote: int, cuando=None) -> dict:
    db = abrir()
    try:
        with db:
            n = db.execute("UPDATE ofertas SET entregado = ? WHERE entregado IS NULL AND n <= ?",
                           (cuando or ahora(), int(lote))).rowcount
        return {"ok": True, "marcadas": n}
    finally:
        db.close()


def despachar_ssh(original: str) -> dict:
    """Lo unico que puede pedir la clave de la PC."""
    partes = (original or "").split()
    if partes in (["estado"], ["pendientes"]):
        return pendientes()
    if len(partes) == 2 and partes[0] == "entregado" and partes[1].isdigit():
        return entregado(int(partes[1]))
    return {"ok": False, "error": "comando_no_permitido"}


def limitar_memoria():
    """Protege al bot de trading: este proceso no puede pasar de ~300 MB de memoria virtual."""
    try:
        import resource
        tope = 300 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (tope, tope))
    except (ImportError, ValueError, OSError):
        pass


def main():
    comando = sys.argv[1] if len(sys.argv) > 1 else "estado"
    try:
        if comando == "revisar":
            limitar_memoria()
            import fcntl
            with open(CANDADO, "w") as candado:
                try:
                    fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    return   # otra pasada sigue corriendo
                print(json.dumps(revisar(), ensure_ascii=True))
        elif comando in ("estado", "pendientes"):
            print(json.dumps(pendientes(), ensure_ascii=True))
        elif comando == "entregado" and len(sys.argv) > 2:
            print(json.dumps(entregado(int(sys.argv[2])), ensure_ascii=True))
        elif comando == "ssh":
            print(json.dumps(despachar_ssh(os.environ.get("SSH_ORIGINAL_COMMAND", "estado")), ensure_ascii=True))
        elif comando == "probar-telegram":
            env = leer_env()
            if not env.get("TELEGRAM_BOT_TOKEN") or not env.get("TELEGRAM_CHAT_ID"):
                sys.exit("Telegram no esta configurado (~/work-finder/.env).")
            _tg(env["TELEGRAM_BOT_TOKEN"], "sendMessage",
                {"chat_id": env["TELEGRAM_CHAT_ID"], "text": "Radar de ofertas: Telegram funciona."})
            print("Mensaje de prueba enviado.")
        else:
            sys.exit(__doc__)
    except Exception as e:  # la PC siempre recibe JSON valido
        anotar(f"fallo {comando}: {e!r}")
        print(json.dumps({"ok": False, "error": "fallo", "detalle": repr(e)[:300]}))


if __name__ == "__main__":
    main()
