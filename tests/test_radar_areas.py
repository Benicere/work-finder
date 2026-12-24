"""Cobertura del radar local con ofertas ficticias y sin red."""

import pytest
from radar_comun import PERFIL, oferta

from src.radar import perfil, puntaje


@pytest.fixture
def radar(motor, monkeypatch):
    monkeypatch.delenv("WF_PERFIL", raising=False)
    monkeypatch.setattr(perfil, "PERFIL_MATCH", PERFIL)
    motor.perfil = perfil.cargar()
    return motor


@pytest.mark.parametrize(("consulta", "titulo"), [
    ("AI automation developer junior", "AI Automation Developer"),
    ("junior software developer remote LATAM", "Junior Software Engineer"),
    ("junior backend developer remote LATAM", "Backend Developer"),
    ("desarrollador web junior remoto", "Desarrollador de software junior"),
    ("integration specialist remote LATAM", "API Integration Specialist"),
    ("junior data analyst remote LATAM", "Junior Data Analyst"),
    ("QA tester junior remoto", "QA Tester"),
    ("implementation specialist remote LATAM", "Implementation Specialist"),
    ("soporte técnico remoto media jornada", "Analista de Soporte de Aplicaciones L1"),
    ("digital operations assistant remote LATAM", "Digital Operations Assistant"),
    ("part-time web developer contractor", "Freelance Web Developer"),
])
def test_area_tiene_consulta_y_llega_a_ia(radar, consulta, titulo):
    assert consulta in radar.perfil.busquedas
    aviso = oferta(titulo=titulo, descripcion="Trabajo remoto desde Argentina.", tipo_fuente="full_time")
    assert radar.ingresar([aviso])["a_evaluar"] == 1


def test_ia_recibe_todas_las_areas_aunque_el_perfil_ya_tenga_quince_roles(p):
    p.roles_objetivo = [f"Rol anterior {i}" for i in range(15)]
    texto = perfil.texto_para_ia(perfil._con_areas(p), privado=False)
    for rol in ("AI Automation", "Software Developer", "Integration", "Data Analyst", "QA Tester",
                "Implementation", "Application Support", "Digital Operations", "Freelance"):
        assert rol in texto
    assert "proyecto de prueba" not in texto


@pytest.mark.parametrize("titulo", [
    "Sales Representative", "Vendedor de software", "Telemarketing", "Call Center Agent",
    "Customer Service Representative", "Sales Support Assistant", "Sales Associate",
    "Ejecutivo de Ventas", "Representante de ventas SaaS",
    "Senior Data Analyst", "QA Tester Semi Senior",
])
def test_excluye_ventas_atencion_general_y_seniority(radar, titulo):
    assert radar.ingresar([oferta(titulo=titulo)])["a_evaluar"] == 0


def test_un_area_tecnica_del_rubro_ventas_no_se_excluye(radar):
    assert "ventas" not in radar.perfil.excluir_titulo
    aviso = oferta(titulo="Analista de Datos - Ventas", descripcion="Trabajo remoto desde Argentina.",
                   tipo_fuente="full_time")
    assert radar.ingresar([aviso])["a_evaluar"] == 1


@pytest.mark.parametrize("titulo", ["Customer Support Agent", "Operador de carga de datos"])
def test_una_palabra_ambigua_no_equivale_a_un_rol_tecnico(radar, titulo):
    assert puntaje.rol_del_titulo(radar.perfil, titulo)[0] != "objetivo"


def test_perfil_explicito_conserva_sus_busquedas(monkeypatch):
    monkeypatch.setenv("WF_PERFIL", str(PERFIL))
    assert perfil.cargar().busquedas == ["desarrollador web junior remoto", "react developer part-time remote"]
