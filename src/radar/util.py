"""Utilidades compartidas del radar."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from itertools import zip_longest
from pathlib import Path

# Fuera de Windows estas constantes no existen: 0 no cambia nada.
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0)


def intercalar(grupos):
    """Toma un elemento de cada grupo por turno, saltando los que ya se agotaron."""
    for ronda in zip_longest(*grupos):
        for elemento in ronda:
            if elemento is not None:
                yield elemento


def ruta_system32(*partes: str) -> str:
    """%WINDIR%\\System32\\... (ssh.exe, powershell.exe): no depender del PATH de la tarea programada."""
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", *partes)


# Win32_Process.Create crea el proceso desde el servicio WMI: queda fuera de cualquier job.
# El comando llega por variables de entorno, nunca armado dentro del script.
_CREAR_POR_WMI = (
    "$si = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0}; "
    "$a = @{CommandLine = $env:WF_LANZAR; ProcessStartupInformation = $si}; "
    "if ($env:WF_LANZAR_CWD) { $a.CurrentDirectory = $env:WF_LANZAR_CWD }; "
    "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments $a; "
    "exit [int]$r.ReturnValue"
)


def lanzar_suelto(cmd: list[str], cwd: str | Path | None = None) -> str:
    """Proceso desacoplado y sin consola que sigue vivo aunque este termine. Devuelve cómo se lanzó.

    La tarea programada corre el ciclo dentro de un job de Windows y, al terminar, Windows mata
    todo lo que quedó en ese job: un hijo común (la ventana) moría a los
    0,3 s. CREATE_BREAKAWAY_FROM_JOB no alcanza (medido el 24/12/2026: el hijo muere igual con
    los jobs anidados), así que se crea por WMI. Si WMI falla, queda el lanzamiento común."""
    if sys.platform == "win32":
        env = {**os.environ, "WF_LANZAR": subprocess.list2cmdline(cmd), "WF_LANZAR_CWD": str(cwd or "")}
        try:
            r = subprocess.run([ruta_system32("WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile",
                                "-NonInteractive", "-Command", _CREAR_POR_WMI],
                               env=env, capture_output=True, timeout=60, creationflags=CREATE_NO_WINDOW)
            if r.returncode == 0:
                return "wmi"
        except (OSError, subprocess.SubprocessError):
            pass   # sin WMI: el lanzamiento común sirve fuera de la tarea programada
    subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, close_fds=True,
                     creationflags=DETACHED_PROCESS | CREATE_NO_WINDOW)
    return "suelto"


def escribir_json_atomico(ruta: Path, datos, intentos: int = 6, pausa: float = 0.25) -> None:
    """tmp + os.replace. En Windows el reemplazo falla con PermissionError si otro proceso
    (ventana.ps1) tiene el archivo abierto en ese instante: se reintenta con una pausa corta.
    Si no se pudo, levanta el último OSError (y no deja el .tmp tirado)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(f"{ruta.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    for i in range(intentos):
        try:
            os.replace(tmp, ruta)
            return
        except PermissionError:
            if i == intentos - 1:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(pausa)
