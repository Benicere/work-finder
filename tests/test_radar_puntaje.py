"""Tests de src/radar/puntaje.py: puntaje rápido, motivos y destino (ventana/lista/descartada)."""

from dataclasses import replace

import pytest
from radar_comun import oferta

from servidor import filtro
from src.radar import puntaje


def test_junior_de_media_jornada_puntua_alto_con_motivos(p):
    r = puntaje.puntuar(p, oferta())
    assert r["puntaje"] >= 70 and not r["descartar"]
    assert any("Next.js" in m or "React" in m for m in r["motivos"])


def test_hibrido_o_mudanza_aceptados_van_primero_en_las_alertas(p):
    hibrido = oferta(ubicacion="Buenos Aires, Argentina",
                     descripcion="React y Next.js. Hybrid role: 2 days a week in the office. Perfil junior.")
    assert puntaje.puntuar(p, hibrido)["alertas"][0] == "Híbrido en Argentina (2 días de oficina)"
    mudanza = oferta(ubicacion="London, UK", descripcion="React y Next.js. Relocation package offered.")
    assert puntaje.puntuar(p, mudanza)["alertas"][0] == "Mudanza a london"
    assert not any(a.startswith(("Híbrido", "Mudanza")) for a in puntaje.puntuar(p, oferta())["alertas"])


def test_rol_ajeno_o_senior_se_descarta(p):
    assert puntaje.puntuar(p, oferta(titulo="Data Scientist"))["descartar"]
    assert puntaje.puntuar(p, oferta(titulo="Senior iOS Developer"))["descartar"]


def test_destino_segun_jornada_y_umbral():
    """Media jornada -> ventana, completa -> lista, bajo umbral -> descartada."""
    media = filtro.detectar_jornada("4 horas diarias")
    completa = filtro.detectar_jornada("full-time")
    assert puntaje.destino_final(80, media, 72)[0] == puntaje.VENTANA
    assert puntaje.destino_final(80, completa, 72)[0] == puntaje.LISTA
    assert puntaje.destino_final(80, completa, 72, ventana_jornada_completa=True)[0] == puntaje.VENTANA
    assert puntaje.destino_final(60, media, 72)[0] == puntaje.DESCARTADA
    assert puntaje.destino_final(80, completa, 72, acepta_completa=False)[0] == puntaje.DESCARTADA


def test_combinar_pondera_ia_y_rapido():
    assert puntaje.combinar(80, None) == 80 and puntaje.combinar(80, 60) == 67


def test_variantes_separa_lo_que_va_entre_parentesis():
    assert puntaje.variantes("Testing (Vitest, pytest)") == ["Testing", "Vitest"]


def test_max_anios_cambia_las_alertas(p):
    """WF_MAX_ANIOS llega al puntaje rápido (el perfil de prueba respalda 2 años)."""
    largo = oferta(descripcion="React y Next.js. 3 years of experience. Media jornada, 4 horas diarias.")
    assert any("3 años" in a for a in puntaje.puntuar(p, largo)["alertas"])
    assert not any("3 años" in a for a in puntaje.puntuar(p, largo, max_anios=5)["alertas"])


def _solo_titulo(titulo):
    """Oferta sin descripción ni jornada: lo que puntúa sale solo del título."""
    return oferta(titulo=titulo, descripcion="", tipo_fuente=None)


GENERICO = "Título de desarrollo genérico"
JUNIOR = "Busca perfil junior / trainee"


def test_front_end_separado_encaja_con_el_rol_frontend(p):
    assert puntaje.rol_del_titulo(p, "Desarrollador Front End") == ("objetivo", "Junior Frontend Developer")


def test_front_end_con_guion_encaja_con_el_rol_frontend(p):
    assert puntaje.rol_del_titulo(p, "Front-End Developer")[0] == "objetivo"


def test_full_stack_con_guion_encaja_con_full_stack_del_perfil(p):
    perfil = replace(p, roles_posibles=["Full Stack Developer (sin seniority explícito)"])
    assert puntaje.rol_del_titulo(perfil, "Full-Stack Engineer")[0] == "posible"


def test_fullstack_junto_encaja_con_full_stack_separado_del_perfil(p):
    perfil = replace(p, roles_posibles=["Full Stack Developer (sin seniority explícito)"])
    assert puntaje.rol_del_titulo(perfil, "Fullstack Developer")[0] == "posible"


def test_backend_developer_de_mercor_suma_como_desarrollo_generico(p):
    r = puntaje.puntuar(p, _solo_titulo("Backend Developer - Fully Remote | Upto $85/hr"))
    assert f"{GENERICO} («Backend Developer - Fully Remote | Upto $85/hr»)" in r["motivos"]


@pytest.mark.parametrize("titulo", ["Software Engineer", "Software Developer (Backend SaaS)",
                                     "Remote Backend Django Engineer", "Associate Backend Engineer",
                                     "Programador Python", "Code Reviewer"])
def test_titulo_de_desarrollo_es_generico(titulo):
    assert puntaje.es_desarrollo_generico(titulo)


@pytest.mark.parametrize("titulo", ["Business Developer", "Sales Representative", "Data Entry Clerk",
                                     "Network Engineer"])
def test_titulo_ajeno_al_desarrollo_no_es_generico(titulo):
    assert not puntaje.es_desarrollo_generico(titulo)


def test_desarrollo_generico_suma_lo_mismo_que_un_rol_posible(p):
    con_rol = puntaje.puntuar(p, _solo_titulo("WordPress Developer"))["puntaje"]
    generico = puntaje.puntuar(p, _solo_titulo("Software Engineer"))["puntaje"]
    assert generico == con_rol == 18


def test_titulo_que_encaja_con_un_rol_no_se_marca_como_generico(p):
    r = puntaje.puntuar(p, _solo_titulo("Junior Frontend Developer"))
    assert not any(GENERICO in m for m in r["motivos"])


def test_senior_backend_developer_sigue_descartado(p):
    assert puntaje.puntuar(p, _solo_titulo("Senior Backend Developer"))["descartar"]


def test_associate_en_el_titulo_cuenta_como_junior(p):
    assert JUNIOR in puntaje.puntuar(p, _solo_titulo("Associate Backend Engineer"))["motivos"]


def test_entry_en_el_titulo_cuenta_como_junior(p):
    assert JUNIOR in puntaje.puntuar(p, _solo_titulo("Software Developer - Entry"))["motivos"]


def test_data_entry_en_el_titulo_no_cuenta_como_junior(p):
    assert JUNIOR not in puntaje.puntuar(p, _solo_titulo("Data Entry Specialist"))["motivos"]


def test_associate_en_la_descripcion_no_cuenta_como_junior(p):
    o = oferta(titulo="Software Engineer", descripcion="You will report to an associate director.", tipo_fuente=None)
    assert JUNIOR not in puntaje.puntuar(p, o)["motivos"]


# Semi-senior en el título: se descarta (decisión del 12/12/2026).

@pytest.mark.parametrize("titulo", [
    "Desenvolvedor Front End (Vtex) PL",
    "Fullstack Software Engineer Pleno",
    "Intermediate Backend Engineer",
    "Mid-Level Python Developer",
    "Middle Frontend Developer",
    "Desarrollador SemiSenior",
    "Desarrollador Ssr Full Stack",
])
def test_semi_senior_en_el_titulo_se_descarta(p, titulo):
    r = puntaje.puntuar(p, _solo_titulo(titulo))
    assert r["descartar"] and r["alertas"][0].startswith("Semi-senior")


@pytest.mark.parametrize("titulo", [
    "PL/SQL Developer",
    "Software Engineer - Middle East",
    "Junior Frontend Developer",
    "Plataforma Web Developer",
])
def test_titulo_sin_marca_de_semi_senior_no_se_descarta_por_eso(p, titulo):
    r = puntaje.puntuar(p, _solo_titulo(titulo))
    assert not any(a.startswith("Semi-senior") for a in r["alertas"])


def test_semi_senior_con_la_palabra_senior_ya_lo_descarta_la_regla_de_senior(p):
    assert puntaje.puntuar(p, _solo_titulo("Semi-Senior React Developer"))["descartar"]
