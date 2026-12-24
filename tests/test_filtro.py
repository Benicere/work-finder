"""Tests de las reglas deterministas compartidas VPS/PC (servidor/filtro.py)."""

import pytest

from servidor import filtro

MEDIA = [
    "Jornada de 4 horas, lunes a viernes",
    "Son 4 hs diarias",
    "Buscamos alguien a medio tiempo",
    "Puesto de media jornada",
    "This is a part-time role",
    "Part time contract",
    "Dedicación: 20 horas semanales",
    "Commitment: 20 hours/week",
    "around 20hrs per week",
    "4 hours a day, flexible",
]
COMPLETA = [
    "Full-time position, 100% remote",
    "Jornada completa de lunes a viernes",
    "40 horas semanales",
    "8 hours per day",
]


@pytest.mark.parametrize("texto", MEDIA)
def test_detecta_media_jornada(texto):
    """detectar_jornada reconoce media jornada / pocas horas en español e inglés."""
    j = filtro.detectar_jornada(texto)
    assert j["tipo"] == filtro.MEDIA, (texto, j)
    assert filtro.es_ventana_por_jornada(j)


@pytest.mark.parametrize("texto", COMPLETA)
def test_detecta_jornada_completa(texto):
    """Jornada completa (frases y horas altas) no abre ventana."""
    j = filtro.detectar_jornada(texto)
    assert j["tipo"] == filtro.COMPLETA, (texto, j)
    assert not filtro.es_ventana_por_jornada(j)


def test_husos_y_plazos_no_son_jornada():
    """'4 horas de diferencia', 'respondemos dentro de las 4 h' o 'GMT-3 ± 3 horas' no son jornada."""
    for texto in ("Equipo con 4 horas de diferencia horaria", "We need 3 hours of overlap with EST",
                  "Respondemos dentro de las 4 h", "Zona GMT-3 ± 3 horas"):
        assert filtro.detectar_jornada(texto)["tipo"] == filtro.DESCONOCIDA, texto


def test_usa_el_tipo_de_la_fuente_si_el_texto_no_dice():
    assert filtro.detectar_jornada("React dev", "part_time")["tipo"] == filtro.MEDIA
    assert filtro.detectar_jornada("React dev", ["Full-Time"])["tipo"] == filtro.COMPLETA


@pytest.mark.parametrize("texto", [
    "Full-time. Coding assessment (~1.5 hours).",
    "At least 4 hours per day and minimum 40 hours per week with overlap of 4 hours with PST.",
    "Practical test: build a project from written instructions, in 1 hour. Full time.",
    "Entrevista técnica de 2 horas. Jornada completa.",
    "Full-time. At least 4 hours a day overlapping US Eastern time.",
    "Full-time role. Overlap with our team for 3 hours per day.",
    "Full-time. 2 hours per day of overlap with PST.",
    "Full-time. 1h de intervalo para almorzar.",
    "Jornada completa con una pausa de 1 hora.",
    "Full-time. Able to sit up to 4 hours, traveling to client sites.",
    "Full-time. Licença parental, jornada de 6 horas até o bebê completar 1 ano.",
])
def test_duracion_ajena_a_la_jornada_no_activa_ventana(texto):
    j = filtro.detectar_jornada(texto)
    assert j["tipo"] == filtro.COMPLETA
    assert j["horas_dia"] is None
    assert not filtro.es_ventana_por_jornada(j)


@pytest.mark.parametrize("texto, fuente, esperado", [
    ("Full-time only", "part_time", filtro.COMPLETA),
    ("No part-time positions. This role is full-time.", "part_time", filtro.COMPLETA),
    ("Not a part-time role", "part_time", filtro.DESCONOCIDA),
    ("No se ofrece media jornada", None, filtro.DESCONOCIDA),
    ("Horario de trabajo de 4 horas de lunes a viernes", "full_time", filtro.MEDIA),
    ("Full-time or part-time", "full_time", filtro.MEDIA),
    ("Part-time role. Coding assessment (1 hour).", "full_time", filtro.MEDIA),
    ("2 hours a day of overlap. Schedule: 8 hours per day.", None, filtro.COMPLETA),
    ("Entrevista de 1 hora. Jornada de 4 horas.", "full_time", filtro.MEDIA),
    ("Entrevista de 1 hora.", None, filtro.DESCONOCIDA),
    ("Entrevista de 1 hora, jornada de 4 horas diarias.", "full_time", filtro.MEDIA),
    ("Full-time with a 1-hour interview and 4 hours/day of overlap.", None, filtro.COMPLETA),
    # Revisión del 24/12/2026: negación de full-time, coma tras "overlap" y palabras sin límite.
    ("This is not a full-time position.", "part_time", filtro.MEDIA),
    ("Must have overlap with US hours, working 20 hours per week.", None, filtro.MEDIA),
    ("4 horas diarias antes del mediodía.", None, filtro.MEDIA),
    ("30 horas semanales estables.", None, filtro.MEDIA),
    ("Respondemos 4 horas antes de la entrevista.", None, filtro.DESCONOCIDA),
    ("Full-time, 4 hours overlapping with EST.", None, filtro.COMPLETA),
])
def test_prioridad_del_horario_y_negaciones(texto, fuente, esperado):
    assert filtro.detectar_jornada(texto, fuente)["tipo"] == esperado


def test_acepta_mundial_latam_y_argentina():
    for ok in ("Worldwide", "Anywhere in the World", "LATAM", "Latin America", "Argentina", "", "Remote",
               "LATAM, Europe, USA"):
        assert filtro.compatible_argentina(ok)[0], ok


def test_rechaza_otros_paises_y_regiones():
    for no in ("US Only", "USA", "Europe", "EMEA Only", "Canada Only", "Toronto", "Chile"):
        assert not filtro.compatible_argentina(no)[0], no


def test_ubicacion_como_lista_de_paises():
    assert filtro.compatible_argentina(["Argentina", "Brazil"])[0]
    assert filtro.compatible_argentina([])[0]
    assert not filtro.compatible_argentina(["United States"])[0]


def test_rechaza_por_descripcion_o_sin_remoto():
    """'Authorized in the US' o un híbrido de 3 días en la descripción pesan más que 'Worldwide'."""
    assert not filtro.compatible_argentina("Worldwide", "Must be authorized to work in the United States")[0]
    assert not filtro.compatible_argentina("Worldwide", "Modalidad híbrida, 3 días en la oficina de CABA")[0]
    assert not filtro.compatible_argentina("Worldwide", remoto=False)[0]


@pytest.mark.parametrize(("ubicacion", "descripcion", "esperado"), [
    ("Buenos Aires, Argentina", "Hybrid role: 2 days a week in the office.", True),
    ("CABA", "Esquema híbrido: 1 día por semana en la oficina.", True),
    ("Argentina", "Modalidad híbrida.", True),                 # días sin aclarar: decide la IA
    ("Hybrid - Buenos Aires, Argentina", "", True),
    ("Worldwide", "Modalidad híbrida en CABA", True),
    ("Buenos Aires", "Hybrid: 3 days per week in the office.", False),
    ("Córdoba, Argentina", "You must work on-site 3 days a week.", False),
    ("Córdoba", "Modalidad presencial en Córdoba.", False),
    ("Worldwide", "This is a hybrid role in Madrid.", False),  # la oficina no está en Argentina
    ("Argentina", "Remote role. We meet 2 days per quarter at the office.", True),   # visita, no híbrido
    ("Remote", "Office hours: 5 days a week, 9 to 18.", True),                     # no es la oficina
])
def test_hibrido_hasta_dos_dias_con_oficina_en_argentina(ubicacion, descripcion, esperado):
    assert filtro.compatible_argentina(ubicacion, descripcion)[0] is esperado


@pytest.mark.parametrize(("ubicacion", "descripcion", "esperado"), [
    ("London, UK", "On-site role. Relocation package offered.", True),
    ("Amsterdam", "We help you relocate to the Netherlands. 5 days in the office.", True),
    (["United States"], "Visa sponsorship available.", True),
    ("Toronto", "Relocation assistance provided.", True),
    ("Dubai", "Relocation required.", False),
    ("Madrid, Spain", "Full relocation support to Spain.", False),
    ("Worldwide", "Relocation required.", False),                            # sin destino
    ("London, UK", "On-site. Relocation is not offered.", False),
    ("USA", "Relocation provided. Must be authorized to work in the US.", False),
    ("Remote - US only", "", False),                                         # sin mudanza sigue restringido
])
def test_mudanza_solo_a_paises_de_la_lista(ubicacion, descripcion, esperado):
    assert filtro.compatible_argentina(ubicacion, descripcion)[0] is esperado


def test_excluye_titulo_senior_o_lead():
    assert filtro.excluido("Senior React Developer")
    assert filtro.excluido("Tech Lead Frontend")
    assert filtro.excluido("Semi Senior Developer")


def test_excluye_por_anios_de_experiencia():
    assert filtro.excluido("Web Developer", "Requirements: 5+ years of professional experience", max_anios=2)
    assert filtro.excluido("Web Developer", "Necesitás 3 años de experiencia en React", max_anios=2)


def test_excluye_senales_de_estafa():
    assert filtro.excluido("Data entry", "You must pay a fee for the training kit. Pay for training.")


def test_excluye_empresa_bloqueada():
    assert filtro.excluido("Dev", "", empresa="Acme Inc", empresas_excluidas=["acme inc"])


def test_no_excluye_junior():
    assert filtro.excluido("Junior Web Developer", "1 year of experience with React", max_anios=2) is None
    assert filtro.excluido("Desarrollador Web Jr") is None


def test_prefiltro_pide_remoto_argentina_y_palabras_clave():
    cfg = {"palabras": ["react", "next.js"], "max_anios": 2}
    ok = {"titulo": "React Developer", "descripcion": "Remote, part-time", "ubicacion": "LATAM", "empresa": "Acme",
          "url": "https://acme.example/jobs/1"}
    assert filtro.prefiltro(ok, cfg) is None
    assert filtro.prefiltro({**ok, "titulo": "Accountant", "descripcion": "Excel"}, cfg)
    assert filtro.prefiltro({**ok, "ubicacion": "US Only"}, cfg)
    assert filtro.prefiltro({**ok, "seniority_fuente": "Senior"}, cfg)


def test_clave_dedup_iguala_el_mismo_aviso_entre_fuentes():
    """El mismo aviso publicado en dos fuentes, con ruido distinto en título y empresa, da la misma clave."""
    a = filtro.clave_dedup("Frontend Engineer (Svelte) - Remote Work | REF#311137", "BairesDev")
    b = filtro.clave_dedup("Frontend Engineer (Svelte)", "BairesDev LLC")
    assert a == b
    assert filtro.clave_dedup("Frontend Engineer", "Acme") != filtro.clave_dedup("Backend Engineer", "Acme")


def test_estricta_pide_media_jornada_y_palabra_fuerte():
    """Telegram solo avisa media jornada + palabra fuerte en el título (o dos en la descripción)."""
    fuertes = ["react", "next.js"]
    base = {"titulo": "React Developer", "descripcion": "Part-time, 20 hours/week"}
    assert filtro.coincidencia_estricta(base, fuertes)
    assert not filtro.coincidencia_estricta({**base, "descripcion": "Full-time"}, fuertes)
    assert not filtro.coincidencia_estricta({"titulo": "Developer", "descripcion": "part-time, react"}, fuertes)
    assert filtro.coincidencia_estricta({"titulo": "Developer", "descripcion": "part-time, react y next.js"}, fuertes)


def test_remote_no_anula_un_pais():
    """"Remote" solo no alcanza si la ubicación nombra otro país ("USA (Remote)", "Remote - US only")."""
    for no in ("USA (Remote)", "Remote - US only", "Remote (Europe)", "Remote, Toronto", "Hybrid - Madrid, Spain"):
        assert not filtro.compatible_argentina(no)[0], no
    for ok in ("Remote", "100% Remote", "Remote, LATAM", "Fully remote", "Remote (no hybrid)", "Remote - Buenos Aires"):
        assert filtro.compatible_argentina(ok)[0], ok


def test_presencialidad_pide_contexto_de_modalidad():
    """Las exclusiones de presencialidad piden contexto de modalidad ("hybrid mobile apps" y "apps híbridas"
    no excluyen) y respetan negaciones simples ("no on-site required")."""
    for ok in ("We build hybrid mobile apps with React Native", "Experiencia en apps híbridas (Ionic)",
               "Fully remote, no on-site required", "100% remoto, sin presencialidad",
               "Remote role. Zero days in the office.", "Remote first, not hybrid"):
        assert filtro.compatible_argentina("Worldwide", ok)[0], ok
    for no in ("This is a hybrid role in Madrid", "You must work on-site 3 days a week",
               "Modalidad presencial en Córdoba", "Esquema híbrido: 2 días en la oficina",
               "2 days per week in the office", "Relocation required"):
        assert not filtro.compatible_argentina("Worldwide", no)[0], no


def test_detecta_anios_al_principio_de_texto_largo():
    """"5+ years of experience" al comienzo de una descripción larga se detecta
    (antes la ventana de contexto arrancaba en un índice negativo y quedaba vacía)."""
    texto = "5+ years of experience with React. " + "We build web products for clients. " * 10
    assert filtro.anios_pedidos(texto) == 5
    assert filtro.excluido("Web Developer", texto, max_anios=2) == "pide 5+ años de experiencia"


def test_clave_dedup_vacia_sin_empresa():
    """Sin empresa no hay clave de dedup: no se juntan avisos de empresas distintas."""
    assert filtro.clave_dedup("React Developer", "") == "" and filtro.clave_dedup("React Developer", None) == ""
    assert filtro.clave_dedup("", "Acme") == ""


def test_url_segura_solo_http_sin_espacios_ni_comillas():
    """La ventana le pasa la url a Chrome: nada que pueda leerse como otro argumento."""
    assert filtro.url_segura("https://acme.example/jobs/1?x=1") == "https://acme.example/jobs/1?x=1"
    for mala in ("https://acme.example/a b", 'https://x.example/"--app=calc', "javascript:alert(1)",
                 "file:///C:/x", "ftp://x.example/a", "https://", "", None, "http://x.example/a\tb"):
        assert filtro.url_segura(mala) == "", mala


def test_prefiltro_rechaza_url_insegura():
    base = {"titulo": "React Developer", "descripcion": "Remote, part-time", "ubicacion": "LATAM",
            "empresa": "Acme"}
    assert "url" in filtro.prefiltro({**base, "url": "https://acme.example/a --incognito"}, {"palabras": ["react"]})


def test_excluido_por_titulo_mira_titulo_y_empresa():
    assert filtro.excluido_por_titulo("Senior React Developer") == "título con 'senior'"
    assert filtro.excluido_por_titulo("React Dev", empresa="ACME", empresas_excluidas=["acme"])
    assert filtro.excluido_por_titulo("Junior React Developer", ["ios"]) is None
