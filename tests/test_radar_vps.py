"""Tests del script del VPS (servidor/work_finder_vps.py): fuentes, cola, ssh y Telegram.
Todo offline: las fuentes y Telegram se reemplazan por funciones falsas."""

import json
from pathlib import Path

import pytest

from servidor import work_finder_vps as v

FIX = json.loads((Path(__file__).parent / "fixtures" / "fuentes.json").read_text(encoding="utf-8"))
CFG = {**v.FILTRO_BASE}


@pytest.fixture
def cola(monkeypatch, tmp_path):
    monkeypatch.setattr(v, "COLA", str(tmp_path / "cola.db"))
    monkeypatch.setattr(v, "FILTRO_JSON", str(tmp_path / "filtro.json"))
    monkeypatch.setattr(v, "ENV", str(tmp_path / ".env"))
    monkeypatch.setattr(v, "LOG", str(tmp_path / "radar.log"))
    monkeypatch.setattr(v.time, "sleep", lambda _s: None)
    return tmp_path


# Cada fuente se normaliza a la misma forma: id con prefijo, url, título, empresa, ubicación, texto plano,
# fecha ISO, tipo de jornada de la fuente y seniority.

def test_normaliza_getonbrd():
    gob = v.normalizar_getonbrd(FIX["getonbrd"])
    assert gob[0]["id"] == "getonbrd:frontend-junior-acme-remote" and gob[0]["empresa"] == "Acme"
    assert gob[0]["tipo_fuente"] == "part_time" and "<" not in gob[0]["descripcion"]
    assert gob[1]["ubicacion"] == "Chile" and gob[1]["seniority_fuente"] == "senior"


def test_getonbrd_hibrido_llega_al_filtro_con_la_modalidad_en_la_ubicacion():
    """Un híbrido de Get on Board no se pierde como "no remoto": el filtro decide por días y lugar."""
    aviso = json.loads(json.dumps(FIX["getonbrd"]))
    attrs = aviso["data"][0]["attributes"]
    attrs.update(remote_modality="hybrid", remote=False, countries=["Argentina"])
    o = v.normalizar_getonbrd(aviso)[0]
    assert o["remoto"] is True and o["ubicacion"] == "Hybrid - Argentina"
    attrs["remote_modality"] = "no_remote"
    assert v.normalizar_getonbrd(aviso)[0]["remoto"] is False


def test_normaliza_remotive():
    rem = v.normalizar_remotive(FIX["remotive"])[0]
    assert rem["publicado"].startswith("2026-11-29T18:56:57") and rem["ubicacion"] == "Worldwide"


def test_normaliza_remoteok_sin_el_aviso_legal():
    rok = v.normalizar_remoteok(FIX["remoteok"])
    assert len(rok) == 1 and rok[0]["titulo"] == "Software Engineer in Test"   # sin el aviso legal


def test_normaliza_himalayas():
    him = v.normalizar_himalayas(FIX["himalayas"])[0]
    assert him["ubicacion"] == ["Argentina", "Brazil"] and him["tipo_fuente"] == "part_time"


def test_normaliza_jobicy():
    job = v.normalizar_jobicy(FIX["jobicy"])[0]
    assert job["seniority_fuente"] == "Senior"


def test_normaliza_wwr():
    wwr = v.normalizar_wwr(FIX["wwr"].encode())[0]
    assert wwr["empresa"] == "Northwind" and wwr["titulo"] == "Junior Web Developer"
    assert wwr["id"] == "wwr:northwind-junior-web-developer"


def test_getonbrd_pide_todas_las_categorias_y_tolera_una_inexistente(cola, monkeypatch):
    pedidas = []

    def bajar_json(url):
        pedidas.append(url.split("/categories/")[1].split("/")[0])
        if pedidas[-1] == "technical-support":
            raise v.ErrorHTTP(404)
        return FIX["getonbrd"]

    monkeypatch.setattr(v, "bajar_json", bajar_json)
    ofertas = v.consultar_getonbrd(CFG, None)
    assert pedidas == CFG["getonbrd_categorias"] and "sysadmin-devops-qa" in pedidas
    assert len(ofertas) == (len(pedidas) - 1) * len(FIX["getonbrd"]["data"])


def test_getonbrd_con_429_no_insiste(cola, monkeypatch):
    pedidas = []

    def bajar_json(url):
        pedidas.append(url)
        raise v.ErrorHTTP(429, 120)

    monkeypatch.setattr(v, "bajar_json", bajar_json)
    with pytest.raises(v.ErrorHTTP):
        v.consultar_getonbrd(CFG, None)
    assert len(pedidas) == 1


def test_getonbrd_con_429_a_mitad_conserva_lo_ya_bajado(cola, monkeypatch):
    pedidas = []

    def bajar_json(url):
        pedidas.append(url)
        if len(pedidas) == 3:
            raise v.ErrorHTTP(429, 120)
        return FIX["getonbrd"]

    monkeypatch.setattr(v, "bajar_json", bajar_json)
    monkeypatch.setattr(v.time, "sleep", lambda _s: None)
    ofertas = v.consultar_getonbrd(CFG, None)
    assert len(pedidas) == 3                                   # no sigue pidiendo después del 429
    assert len(ofertas) == 2 * len(FIX["getonbrd"]["data"])


def test_revisar_encola_filtra_y_deduplica(cola):
    """revisar(): prefiltro + dedup por id y entre fuentes; pendientes -> entregado no repite;
    una fuente caída entra en backoff sin frenar a las demás."""
    oferta = v.normalizar_getonbrd(FIX["getonbrd"])[0]
    copia = {**oferta, "id": "remotive:999", "fuente": "remotive"}          # mismo aviso en otra fuente

    def rota(_cfg, _estado):
        raise v.ErrorHTTP(429, 120)

    r = v.revisar({"getonbrd": lambda c, e: v.normalizar_getonbrd(FIX["getonbrd"]),
                   "remotive": lambda c, e: [copia], "jobicy": rota}, cuando=1_000_000)
    assert "1 nuevas" in r["getonbrd"] and "0 nuevas" in r["remotive"] and "error" in r["jobicy"]
    p = v.pendientes(cuando=1_000_100)
    assert [o["id"] for o in p["ofertas"]] == ["getonbrd:frontend-junior-acme-remote"]
    assert p["ofertas"][0]["jornada"]["tipo"] == "media"
    assert p["fuentes"]["jobicy"]["fallos"] == 1
    assert v.entregado(p["lote"])["marcadas"] == 1
    assert v.pendientes()["ofertas"] == []
    # Segunda pasada inmediata: las fuentes no tocan todavía (intervalos) y jobicy sigue en espera.
    assert v.revisar({"getonbrd": lambda c, e: pytest.fail("no debía consultar"),
                      "jobicy": lambda c, e: pytest.fail("no debía consultar")}, cuando=1_000_200) == {"telegram": 0}


def test_ssh_solo_acepta_comandos_permitidos(cola):
    """La clave forzada de la PC solo puede pedir pendientes/estado y 'entregado N'."""
    assert v.despachar_ssh("pendientes")["ok"]
    assert v.despachar_ssh("estado")["ok"]
    assert v.despachar_ssh("entregado 0")["ok"]
    for malo in ("rm -rf ~", "entregado 1;ls", "revisar", "", "estado extra"):
        assert v.despachar_ssh(malo) == {"ok": False, "error": "comando_no_permitido"}


def test_telegram_solo_con_pc_inactiva_y_con_tope(cola):
    """Telegram: nada si no hay config o si la PC consultó hace poco; solo coincidencias estrictas
    y como máximo el tope diario; los botones marcan la oferta (y la PC lo recibe)."""
    db = v.abrir()
    ofertas = [{**v.normalizar_getonbrd(FIX["getonbrd"])[0], "id": f"getonbrd:x{i}", "titulo": f"React Developer {i}"}
               for i in range(5)]
    v.encolar(db, ofertas, CFG, cuando=1_000_000)
    v.encolar(db, [{**ofertas[0], "id": "getonbrd:full", "titulo": "React Developer full",
                    "descripcion": "Full-time", "tipo_fuente": "full_time"}], CFG, cuando=1_000_000)
    enviados = []

    def enviar(metodo, datos):
        enviados.append((metodo, datos))
        return {"ok": True, "result": {"message_id": len(enviados)}}

    env = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "42"}
    assert v.telegram_pendiente(db, CFG, {}, cuando=2_000_000, enviar=enviar) == 0          # sin config
    v.poner_meta(db, "ultima_consulta_pc", 2_000_000 - 60)
    assert v.telegram_pendiente(db, CFG, env, cuando=2_000_000, enviar=enviar) == 0         # PC activa
    v.poner_meta(db, "ultima_consulta_pc", 2_000_000 - 3600)
    assert v.telegram_pendiente(db, CFG, env, cuando=2_000_000, enviar=enviar) == 3         # tope diario
    assert v.telegram_pendiente(db, CFG, env, cuando=2_000_100, enviar=enviar) == 0
    assert all("Abrir oferta" in json.dumps(d["reply_markup"]) for _, d in enviados)
    n = db.execute("SELECT n FROM ofertas WHERE telegram IS NOT NULL ORDER BY n").fetchone()["n"]

    def respuestas(metodo, datos):
        if metodo == "getUpdates":
            return {"result": [{"update_id": 7, "callback_query": {
                "id": "c", "data": f"v:{n}", "message": {"message_id": 1, "chat": {"id": 42}}}}]}
        return {"ok": True}

    assert v.telegram_respuestas(db, env, enviar=respuestas) == 1
    db.commit()
    db.execute("UPDATE ofertas SET entregado = 1")
    db.commit()
    db.close()
    tg = v.pendientes(cuando=2_000_200)["telegram"]
    assert list(tg.values()) == ["vista"]


def test_sin_empresa_no_deduplica(cola):
    """Dos avisos sin empresa con el mismo título no se pisan: la dedup queda solo por id."""
    db = v.abrir()
    base = v.normalizar_getonbrd(FIX["getonbrd"])[0]
    a = {**base, "id": "wwr:a", "empresa": ""}
    b = {**base, "id": "remoteok:b", "empresa": ""}
    assert v.encolar(db, [a, b], CFG, cuando=1_000_000) == (2, 0)
    claves = [f["clave"] for f in db.execute("SELECT clave FROM ofertas")]
    assert claves == [None, None] and db.execute("SELECT COUNT(*) FROM claves").fetchone()[0] == 0
    db.close()


def test_url_con_espacios_se_descarta(cola):
    """El applicationLink de Himalayas lo carga la empresa: con espacios no se encola."""
    db = v.abrir()
    him = {"jobs": [{**FIX["himalayas"]["jobs"][0], "guid": "",
                     "applicationLink": "https://evil.example/x --app=https://phish.example"}]}
    o = v.normalizar_himalayas(him)[0]
    assert o["url"] == "" and v.encolar(db, [o], CFG, cuando=1_000_000) == (0, 1)
    db.close()


def test_telegram_escapa_html():
    assert v._esc("<b>A & B</b> \"x\"") == "&lt;b&gt;A &amp; B&lt;/b&gt; \"x\""


def test_intervalo_minimo_desde_el_fin_de_la_consulta(cola, monkeypatch):
    ahora = 100_000
    monkeypatch.setattr(v, "ahora", lambda: ahora)
    monkeypatch.setattr(v.random, "uniform", lambda minimo, maximo: minimo)

    def consultar(cfg, estado):
        nonlocal ahora
        ahora += 20
        return []

    fuentes = {"remotive": consultar}
    assert "remotive" in v.revisar(fuentes)
    ahora += v.INTERVALOS["remotive"] - 1
    assert "remotive" not in v.revisar(fuentes)
    ahora += 1
    assert "remotive" in v.revisar(fuentes)


def test_respeta_retry_after_mayor_a_un_dia(cola):
    def limitada(cfg, estado):
        raise v.ErrorHTTP(429, 90_000)

    fuentes = {"jobicy": limitada}
    assert "error" in v.revisar(fuentes, cuando=100_000)["jobicy"]
    assert "jobicy" not in v.revisar(fuentes, cuando=189_999)
    assert "jobicy" in v.revisar(fuentes, cuando=190_000)
