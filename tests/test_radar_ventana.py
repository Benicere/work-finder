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


def _soporte(**campos):
    """Como la oferta real que dejó a la vista la falta de datos (29/12/2026)."""
    paises = ["Anguilla", "Argentina", "Aruba", "Brazil", "Canada", "Chile", "Uruguay"]
    return {"id": "himalayas:soporte", "titulo": "Support Engineer", "empresa": "Hosting Demo", "fuente": "himalayas",
            "ubicacion": ", ".join(paises), "tipo_fuente": "temporary",
            "descripcion": "  12-month fixed-term contract.\nWorking hours: 2PM - 10PM UTC  ",
            "jornada": {"tipo": "desconocida", "etiqueta": "Jornada sin especificar"},
            "puntaje_rapido": 52, "puntaje_ia": 85, "puntaje": 73, "ia_estado": "hecha",
            "alertas": ["a", "b", "c", "d"],
            "ia": {"jornada": "completa", "justificacion": "Encaja en soporte; falta PHP."}, **campos}


def test_detalle_lleva_lo_que_no_entra_en_la_tarjeta():
    i = ventana.item(_soporte())
    d = i["detalle"]
    assert d["descripcion"] == "12-month fixed-term contract.\nWorking hours: 2PM - 10PM UTC"
    assert d["opinion"] == "Encaja en soporte; falta PHP."
    assert {x["nombre"]: x["valor"] for x in d["datos"]} == {
        "Jornada, según la IA": "completa", "Puntaje": "73 (IA 85, reglas 52)"}
    # Ninguna contra se pierde ni se repite entre la tarjeta y el detalle.
    assert i["alertas"] + d["contras"] == ["a", "b", "c", "d"]


def test_detalle_sin_evaluacion_de_ia_no_inventa_datos():
    d = ventana.item(_soporte(ia=None, puntaje_ia=None, ia_estado="sin_ia"))["detalle"]
    assert d["datos"] == [] and d["opinion"] == ""


@pytest.mark.parametrize(("ubicacion", "esperada"), [
    ("Anguilla, Argentina, Aruba, Brazil, Canada, Chile", "Argentina y muchos países más"),
    ("Australia, Brazil, Canada, Denmark, Germany, Ireland", "Australia, Brazil, Canada, Denmark, Germany…"),
    ("LATAM,  Canada,  USA", "LATAM, Canada, USA"),
    ("", ""),
], ids=["muchos con argentina", "muchos sin argentina", "pocos", "sin dato"])
def test_item_resume_la_ubicacion(ubicacion, esperada):
    assert ventana.item(_soporte(ubicacion=ubicacion))["ubicacion"] == esperada


@pytest.mark.parametrize(("tipo", "esperado"), [
    ("temporary", "Temporal"), ("['contract']", "Por contrato"), ("Full-Time", ""), ("['full-time']", ""),
    ("part_time", ""), ("freelance", "freelance"), ("", ""),
])
def test_item_traduce_el_contrato_sin_repetir_la_jornada(tipo, esperado):
    assert ventana.item(_soporte(tipo_fuente=tipo))["contrato"] == esperado


def test_escribir_no_repite_con_el_detalle_incluido(tmp_path):
    """El detalle sobrevive la ida y vuelta por JSON: si no, ventana.json se reescribiría cada minuto."""
    assert ventana.escribir(tmp_path, [_soporte()], JUEGOS) is True
    assert ventana.escribir(tmp_path, [_soporte()], JUEGOS) is False


def test_resumen_dice_lo_que_no_figura():
    filas = ventana.item(_soporte(resumen={"tareas": "Dar soporte por chat.", "horario": "2PM - 10PM UTC",
                                          "contrato": "", "sueldo": ""}))["resumen"]
    assert [(f["nombre"], f["valor"]) for f in filas] == [
        ("Qué harías", "Dar soporte por chat."), ("Horario", "2PM - 10PM UTC"),
        ("Contrato", "no figura"), ("Sueldo", "no figura")]


@pytest.mark.parametrize("resumen", [None, {"tareas": "", "horario": "", "contrato": "", "sueldo": ""}],
                         ids=["sin resumen", "vacio"])
def test_sin_resumen_no_afirma_que_falten_datos(resumen):
    """Decir "sueldo: no figura" sin haber leído el aviso sería mentir."""
    assert ventana.item(_soporte(resumen=resumen))["resumen"] == []
