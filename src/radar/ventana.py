"""Puente con la ventana (pc/ventana.ps1).

  Python  --ventana.json-->  ventana.ps1   (lo que hay que mostrar + los juegos; se relee cuando cambia)
  Python  <--acciones.jsonl--  ventana.ps1 (Abrir / No me interesa + motivo / Recordarme en 1 h)
  ventana.ps1 escribe ventana.latido cada 2 s mientras está abierta.
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path

from servidor import filtro
from src.logging_config import get_logger
from src.radar.util import escribir_json_atomico, lanzar_suelto, ruta_system32
from src.settings import ROOT_DIR

log = get_logger("radar")

PS1 = ROOT_DIR / "pc" / "ventana.ps1"
NOMBRES_FUENTE = {"getonbrd": "Get on Board", "remotive": "Remotive",
                  "remoteok": "Remote OK", "himalayas": "Himalayas", "jobicy": "Jobicy", "wwr": "We Work Remotely"}
# full_time y part_time quedan vacíos: son la jornada, que ya sale en su propia etiqueta.
NOMBRES_CONTRATO = {"full_time": "", "part_time": "", "contractor": "Contratado independiente",
                    "contract": "Por contrato", "contrato por obra": "Contrato por obra", "temporary": "Temporal",
                    "intern": "Pasantía", "internship": "Pasantía"}
MAX_ALERTAS = 3    # las que entran en la tarjeta; el resto va en "Más info"
MAX_LUGARES = 5


def rutas(datos: Path) -> dict[str, Path]:
    return {"ventana": datos / "ventana.json", "acciones": datos / "acciones.jsonl",
            "latido": datos / "ventana.latido"}


def _ubicacion(texto: str) -> str:
    """Himalayas manda la lista de países uno por uno (más de 50): alcanza con saber si está Argentina."""
    lugares = [p.strip() for p in (texto or "").split(",") if p.strip()]
    if len(lugares) <= MAX_LUGARES:
        return ", ".join(lugares)
    if "Argentina" in lugares:
        return "Argentina y muchos países más"
    return ", ".join(lugares[:MAX_LUGARES]) + "…"


def _contrato(tipo_fuente: str) -> str:
    """Cada fuente lo escribe distinto: "full_time", "Full-Time", "['full-time']"."""
    crudo = (tipo_fuente or "").strip("[]' ")
    return NOMBRES_CONTRATO.get(crudo.lower().replace("-", "_"), crudo)


def detalle(o: dict) -> dict:
    """Lo que abre "Más info": lo que el radar ya sabe de la oferta y no entra en la tarjeta."""
    ia = o.get("ia") or {}
    final, rapido = o.get("puntaje"), o.get("puntaje_rapido")
    datos = []
    if (o.get("jornada") or {}).get("tipo") == filtro.DESCONOCIDA and ia.get("jornada") in ("media", "completa"):
        datos.append({"nombre": "Jornada, según la IA", "valor": ia["jornada"]})
    if final is not None and o.get("puntaje_ia") is not None:
        datos.append({"nombre": "Puntaje", "valor": f"{final} (IA {o['puntaje_ia']}, reglas {rapido or 0})"})
    return {"datos": datos, "opinion": ia.get("justificacion") or "",
            "contras": (o.get("alertas") or [])[MAX_ALERTAS:], "descripcion": (o.get("descripcion") or "").strip()}


def resumen(o: dict) -> list[dict]:
    """Filas del resumen en español. Lo que la IA no encontró se dice: que no figure el sueldo también es un dato."""
    r = o.get("resumen") or {}
    if not any(r.values()):
        return []
    filas = [{"nombre": n, "valor": r.get(k) or "no figura"}
             for n, k in (("Horario", "horario"), ("Contrato", "contrato"), ("Sueldo", "sueldo"))]
    return ([{"nombre": "Qué harías", "valor": r["tareas"]}] if r.get("tareas") else []) + filas


def item(o: dict) -> dict:
    j = o.get("jornada") or {}
    return {
        "id": o["id"], "titulo": o.get("titulo", ""), "empresa": o.get("empresa", ""),
        "fuente": NOMBRES_FUENTE.get(o.get("fuente", ""), o.get("fuente", "")),
        "publicado": o.get("publicado") or "", "encontrado": o.get("encontrado") or 0,
        "jornada": j.get("etiqueta", ""), "puntaje": o.get("puntaje") or o.get("puntaje_rapido") or 0,
        "motivos": [m[:140] for m in (o.get("motivos") or [])[:3]], "alertas": [a[:140] for a in (o.get("alertas") or [])[:MAX_ALERTAS]],
        "url": o.get("url", ""), "mensaje": o.get("mensaje") or "",
        "mensaje_estado": o.get("mensaje_estado") or "",
        "telegram": o.get("telegram") == "enviado", "sin_ia": o.get("ia_estado") != "hecha",
        "solicitudes": o.get("solicitudes") or "",
        "ubicacion": _ubicacion(o.get("ubicacion") or ""), "contrato": _contrato(o.get("tipo_fuente") or ""),
        "detalle": detalle(o), "resumen": resumen(o), "resumen_estado": o.get("resumen_estado") or "",
    }


def _sin_marca(cuerpo: dict) -> dict:
    return {k: v for k, v in cuerpo.items() if k != "generado"}


def _actual(ruta: Path) -> dict | None:
    try:
        return _sin_marca(json.loads(ruta.read_text(encoding="utf-8")))
    except (OSError, ValueError, AttributeError):
        return None


def escribir(datos: Path, ofertas: list[dict], juegos: list[str] | tuple[str, ...] = ()) -> bool:
    """Reescribe ventana.json solo si cambió el contenido (sin contar `generado`): la ventana
    relee el archivo cuando cambia su fecha. Si Windows no deja reemplazarlo (la ventana lo está
    leyendo justo), se reintenta; si igual falla, se anota y el ciclo sigue. True si escribió."""
    ruta = rutas(datos)["ventana"]
    cuerpo = {"ofertas": [item(o) for o in ofertas], "juegos": list(juegos)}
    if _actual(ruta) == cuerpo:
        return False
    try:
        escribir_json_atomico(ruta, {"generado": time.time(), **cuerpo})
        return True
    except OSError as e:
        log.warning("No se pudo actualizar %s: %s", ruta.name, e)
        return False


def _leer_acciones(lote: Path) -> list[dict]:
    """Las líneas inválidas se saltean: reintentarlas trabaría el lote para siempre."""
    acciones = []
    for linea in lote.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        try:
            a = json.loads(linea)
            if isinstance(a, dict) and isinstance(a.get("id"), str) and a["id"] and a.get("accion"):
                a["id"].encode("utf-8")   # un \ud800 suelto pasa por JSON pero SQLite no lo acepta
                acciones.append(a)
        except ValueError:
            continue
    return acciones


def lotes_de_acciones(datos: Path) -> Iterator[tuple[Path, list[dict]]]:
    """Lotes por aplicar, del más viejo al más nuevo. acciones.jsonl se renombra primero, para no
    perder lo que la ventana escriba mientras tanto. Quien llama borra cada lote (`borrar_lote`)
    recién cuando sus cambios quedaron guardados.

    Llamar solo con ciclo.lock tomado: el candado se suelta al morir el proceso, así que cualquier
    .tomado que aparezca acá es de uno que se cortó, nunca de otro vivo."""
    # El nombre no se repite (un PID sí): un lote no pisa a otro ni hereda su marca de aplicado.
    ruta = rutas(datos)["acciones"]
    if ruta.exists():
        try:
            os.replace(ruta, ruta.with_suffix(f".{time.time_ns()}.{os.getpid()}.tomado"))
        except OSError as e:   # la ventana está escribiendo justo
            log.warning("No se pudo tomar %s, va en la próxima pasada: %s", ruta.name, e)
    # La fecha es la del último clic del lote: renombrar no la cambia.
    for lote in sorted(datos.glob("acciones.*.tomado"), key=lambda p: (p.stat().st_mtime_ns, p.name)):
        try:
            acciones = _leer_acciones(lote)
        except OSError as e:
            log.warning("No se pudo leer %s, se reintenta en la próxima pasada: %s", lote.name, e)
            return   # sin seguir con los más nuevos: se aplicarían en otro orden
        yield lote, acciones


def borrar_lote(lote: Path) -> bool:
    try:
        lote.unlink(missing_ok=True)
        return True
    except OSError as e:
        log.warning("No se pudo borrar %s (ya aplicado): %s", lote.name, e)
        return False


def abierta(datos: Path, ahora: float | None = None) -> bool:
    try:
        return (ahora or time.time()) - rutas(datos)["latido"].stat().st_mtime < 12
    except OSError:
        return False


def lanzar(datos: Path) -> None:
    """Abre la ventana sin consola. Si ya hay una, el mutex de ventana.ps1 hace que esta salga."""
    if sys.platform != "win32" or abierta(datos):
        return
    lanzar_suelto([ruta_system32("WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile",
                   "-ExecutionPolicy", "Bypass", "-STA", "-WindowStyle", "Hidden",
                   "-File", str(PS1), "-Datos", str(datos)])
