"""Tests de `radar.py ciclo`: reparto del tiempo de IA entre las tres fases, con reloj falso."""

import dataclasses
import importlib

import dotenv
import pytest
from radar_comun import IAFalsa, oferta

INICIO = 1_800_000_000.0


class IALenta(IAFalsa):
    """Cada llamada adelanta el reloj `demora` segundos. Anota (fase, segundo en que empezó)."""

    def __init__(self, demora):
        super().__init__()
        self.demora, self.ahora, self.inicios = demora, INICIO, []

    def reloj(self):
        return self.ahora

    @property
    def total(self):
        return self.ahora - INICIO

    def _tardar(self, fase):
        self.inicios.append((fase, self.total))
        self.ahora += self.demora

    def evaluar(self, *a):
        self._tardar("evaluar")
        return super().evaluar(*a)

    def resumir(self, *a):
        self._tardar("resumen")
        return super().resumir(*a)

    def generar_mensaje(self, *a, **k):
        self._tardar("mensaje")
        return super().generar_mensaje(*a, **k)


@pytest.fixture
def correr_ciclo(motor, monkeypatch):
    """Corre cmd_ciclo con 200 ofertas pendientes (sobran para las tres fases) y devuelve la IA."""
    # radar.py carga el .env real al importarse: sin esto, las WF_* de la PC llegarían a los tests.
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *_a, **_k: False)
    radar = importlib.import_module("radar")

    def correr(demora, ventanas=100):
        ia = IALenta(demora)
        cfg = dataclasses.replace(motor.cfg, tope_ventanas_dia=ventanas, segundos_ia_por_ciclo=75)
        motor.cfg, motor.ia, motor.reloj = cfg, ia, ia.reloj
        motor.ingresar([oferta(str(i)) for i in range(200)])
        monkeypatch.setattr(radar.RadarConfig, "from_env", lambda: cfg)
        monkeypatch.setattr(radar, "armar", lambda **_k: (cfg, motor))
        radar.cmd_ciclo(None)
        return ia

    return correr


@pytest.mark.parametrize("demora", [0.5, 2.5, 5])
def test_las_tres_fases_no_pasan_el_presupuesto(correr_ciclo, demora):
    """S01: cada fase recibía la mitad, así que un ciclo cargado usaba 1,5 veces WF_SEGUNDOS_IA."""
    ia = correr_ciclo(demora)
    assert {fase for fase, _ in ia.inicios} == {"evaluar", "resumen", "mensaje"}
    assert ia.total == 75


@pytest.mark.parametrize("demora", [20, 50, 100])
def test_solo_la_llamada_en_curso_pasa_el_plazo(correr_ciclo, demora):
    """Una llamada empezada no se corta: puede terminar tarde, pero después no empieza otra."""
    ia = correr_ciclo(demora)
    assert all(inicio < 75 for _, inicio in ia.inicios)
    assert ia.total < 75 + demora


def test_sin_mensajes_la_ultima_evaluacion_usa_el_resto(correr_ciclo):
    ia = correr_ciclo(5, ventanas=0)
    assert {fase for fase, _ in ia.inicios} == {"evaluar"}
    assert ia.total == 75
