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
from pathlib import Path

from src.logging_config import get_logger
from src.radar.util import escribir_json_atomico, lanzar_suelto, ruta_system32
from src.settings import ROOT_DIR

log = get_logger("radar")

PS1 = ROOT_DIR / "pc" / "ventana.ps1"
NOMBRES_FUENTE = {"getonbrd": "Get on Board", "remotive": "Remotive",
                  "remoteok": "Remote OK", "himalayas": "Himalayas", "jobicy": "Jobicy", "wwr": "We Work Remotely"}


def rutas(datos: Path) -> dict[str, Path]:
    return {"ventana": datos / "ventana.json", "acciones": datos / "acciones.jsonl",
            "latido": datos / "ventana.latido"}


def item(o: dict) -> dict:
    j = o.get("jornada") or {}
    return {
        "id": o["id"], "titulo": o.get("titulo", ""), "empresa": o.get("empresa", ""),
        "fuente": NOMBRES_FUENTE.get(o.get("fuente", ""), o.get("fuente", "")),
        "publicado": o.get("publicado") or "", "encontrado": o.get("encontrado") or 0,
        "jornada": j.get("etiqueta", ""), "puntaje": o.get("puntaje") or o.get("puntaje_rapido") or 0,
        "motivos": [m[:140] for m in (o.get("motivos") or [])[:3]], "alertas": [a[:140] for a in (o.get("alertas") or [])[:3]],
        "url": o.get("url", ""), "mensaje": o.get("mensaje") or "",
        "mensaje_estado": o.get("mensaje_estado") or "",
        "telegram": o.get("telegram") == "enviado", "sin_ia": o.get("ia_estado") != "hecha",
        "solicitudes": o.get("solicitudes") or "",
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


def consumir_acciones(datos: Path) -> list[dict]:
    """Lee y vacía acciones.jsonl (renombrándolo primero, para no perder lo que la ventana escriba)."""
    r = rutas(datos)
    if not r["acciones"].exists():
        return []
    tomado = r["acciones"].with_suffix(f".{os.getpid()}.tomado")
    try:
        os.replace(r["acciones"], tomado)
    except OSError:
        return []
    acciones = []
    for linea in tomado.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        try:
            a = json.loads(linea)
            if isinstance(a, dict) and a.get("id") and a.get("accion"):
                acciones.append(a)
        except ValueError:
            continue
    tomado.unlink(missing_ok=True)
    return acciones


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
