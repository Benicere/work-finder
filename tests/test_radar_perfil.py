"""Tests de src/radar/perfil.py: carga de perfil_match.yaml (fixture) y fallback a profile.yaml."""

from pathlib import Path

import pytest

from src.radar import perfil


def test_lee_perfil_match_tolerante(p):
    """Niveles 1-5, roles con '/' e idiomas en dict se leen sin romper."""
    assert p.max_anios == 2 and p.ingles() == "b2"
    assert {h.nombre for h in p.habilidades} >= {"React", "Next.js (App Router)"}
    assert next(h for h in p.habilidades if h.nombre == "React").peso == pytest.approx(0.6)
    assert p.busquedas[0] == "desarrollador web junior remoto"


def test_sin_perfil_match_lo_arma_desde_profile_yaml(tmp_path):
    viejo = tmp_path / "profile.yaml"
    viejo.write_text((Path(__file__).parents[1] / "config" / "profile.example.yaml").read_text(encoding="utf-8"),
                     encoding="utf-8")
    q = perfil.cargar(viejo)
    assert q.roles_objetivo and q.habilidades and q.busquedas


def test_palabras_de_modalidad_del_perfil_no_tapan_la_regla_de_hibrido(p):
    """El perfil de prueba trae "presencial" como dealbreaker y "on-site" como exclusión: se quitan al
    cargar (la modalidad la decide filtro.compatible_argentina). El resto queda."""
    assert "presencial" not in p.dealbreakers and "pide pagar para empezar" in p.dealbreakers
    assert "on-site" not in p.excluir_descripcion and "security clearance" in p.excluir_descripcion


def test_texto_para_api_externa_sin_resumen_ni_evidencia(p):
    txt = perfil.texto_para_ia(p, privado=False)
    assert "proyecto de prueba" not in txt and "Resumen" not in txt
