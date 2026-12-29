"""Cliente del VPS: ssh con una clave propia, forzada en el VPS a un solo script.

En authorized_keys la clave queda con restrict,command="... work_finder_vps.py ssh": el VPS
solo acepta "estado"/"pendientes" y "entregado N" (lo lee de SSH_ORIGINAL_COMMAND).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

from src.radar.config import RadarConfig
from src.radar.util import CREATE_NO_WINDOW, ruta_system32


def _ssh() -> str:
    if sys.platform == "win32":
        ruta = ruta_system32("OpenSSH", "ssh.exe")
        if os.path.exists(ruta):
            return ruta
    return "ssh"


def pedir(cfg: RadarConfig, comando: str, timeout: int = 40) -> dict:
    r = subprocess.run(
        [_ssh(), "-i", cfg.ssh_clave, "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
         "-o", "ConnectTimeout=20", "-T", cfg.vps, comando],
        capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
    salida = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 or not salida:
        raise RuntimeError(f"ssh falló (código {r.returncode}): {r.stderr.decode('utf-8', 'replace')[:200]}")
    return json.loads(salida.splitlines()[-1])


def pendientes(cfg: RadarConfig) -> dict:
    return pedir(cfg, "pendientes")


def entregado(cfg: RadarConfig, lote: int) -> dict:
    return pedir(cfg, f"entregado {int(lote)}")
