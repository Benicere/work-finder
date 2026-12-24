"""Tests de src/radar/ventana.py y de src/radar/util.py (escritura atómica de ventana.json y
lanzamiento de procesos que sobreviven al ciclo). Nada se lanza de verdad."""

import json
import subprocess

import pytest

from src.radar import util, ventana


class _Corrida:
    def __init__(self, codigo):
        self.returncode = codigo


def _sin_popen(cmd, **kw):
    pytest.fail("no debía lanzarse directo: el hijo quedaría en el job de la tarea")


def test_lanzar_suelto_crea_el_proceso_por_wmi_fuera_del_job(monkeypatch, tmp_path):
    """Un hijo directo muere cuando termina el ciclo de la tarea programada: se crea por WMI."""
    corridas = []
    monkeypatch.setattr(util.sys, "platform", "win32")
    monkeypatch.setattr(util.subprocess, "Popen", _sin_popen)
    monkeypatch.setattr(util.subprocess, "run", lambda cmd, **kw: corridas.append((cmd, kw)) or _Corrida(0))
    cmd = ["C:/Program Files/x/pythonw.exe", "radar.py", "ciclo"]
    assert util.lanzar_suelto(cmd, cwd=tmp_path) == "wmi"
    script, kw = corridas[0]
    # El comando viaja por el entorno, citado como lo citaría CreateProcess; nunca dentro del script.
    assert kw["env"]["WF_LANZAR"] == subprocess.list2cmdline(cmd)
    assert kw["env"]["WF_LANZAR_CWD"] == str(tmp_path)
    assert "radar.py" not in " ".join(script)


@pytest.mark.parametrize("falla", [_Corrida(2), OSError("sin powershell"), subprocess.TimeoutExpired("ps", 60)])
def test_lanzar_suelto_sin_wmi_usa_el_lanzamiento_comun(monkeypatch, falla):
    def run(cmd, **kw):
        if isinstance(falla, Exception):
            raise falla
        return falla

    flags = []
    monkeypatch.setattr(util.sys, "platform", "win32")
    monkeypatch.setattr(util.subprocess, "run", run)
    monkeypatch.setattr(util.subprocess, "Popen", lambda cmd, **kw: flags.append(kw["creationflags"]))
    assert util.lanzar_suelto(["ventana.exe"]) == "suelto"
    assert flags == [util.DETACHED_PROCESS | util.CREATE_NO_WINDOW]

JUEGOS = ["League of Legends.exe"]


def _siempre_ocupado(a, b):
    raise PermissionError("en uso")


def test_escritura_atomica_reintenta_si_el_archivo_esta_en_uso(tmp_path, monkeypatch):
    """Windows no deja reemplazar ventana.json mientras la ventana lo lee: se reintenta."""
    real, fallas = util.os.replace, []

    def ocupado(a, b):
        if len(fallas) < 2:
            fallas.append(1)
            raise PermissionError("en uso")
        real(a, b)

    monkeypatch.setattr(util.time, "sleep", lambda _s: None)
    monkeypatch.setattr(util.os, "replace", ocupado)
    util.escribir_json_atomico(tmp_path / "x.json", {"a": 1})
    assert json.loads((tmp_path / "x.json").read_text(encoding="utf-8")) == {"a": 1} and len(fallas) == 2


def test_escribir_no_levanta_si_sigue_en_uso(tmp_path, monkeypatch):
    """Si igual falla, se anota y el ciclo sigue, sin dejar temporales."""
    monkeypatch.setattr(util.time, "sleep", lambda _s: None)
    monkeypatch.setattr(util.os, "replace", _siempre_ocupado)
    assert ventana.escribir(tmp_path, [], JUEGOS) is False
    assert not list(tmp_path.glob("*.tmp"))


def test_escribir_solo_si_cambio_y_lleva_los_juegos(tmp_path):
    """No se reescribe si el contenido es igual (sin contar 'generado')."""
    assert ventana.escribir(tmp_path, [], JUEGOS) is True
    assert ventana.escribir(tmp_path, [], JUEGOS) is False      # igual: no reescribe
    assert json.loads((tmp_path / "ventana.json").read_text(encoding="utf-8"))["juegos"] == JUEGOS
