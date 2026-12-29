"""Reglas deterministas compartidas entre el VPS y la PC (solo libreria estandar).

Este archivo se copia tal cual al VPS junto a work_finder_vps.py, y la PC lo importa
como `servidor.filtro`. Por eso no puede depender de nada fuera de la stdlib.

Contiene:
  - normalizar(): minusculas, sin acentos, espacios colapsados.
  - detectar_jornada(): media jornada / por horas / jornada completa, en es y en.
  - compatible_argentina(): si un aviso se puede hacer viviendo en Argentina (remoto, hibrido
    de hasta 2 dias con oficina en Argentina, o mudanza a un pais de PAISES_MUDANZA).
  - excluido() / excluido_por_titulo(): seniority, anios de experiencia y palabras de exclusion.
  - coincidencias(): palabras clave presentes en un texto (limite de palabra).
  - url_segura(): solo http(s) sin espacios ni comillas (la ventana se la pasa a Chrome).
  - texto_plano(): HTML -> texto.

Los helpers que reciben texto aceptan `norm=True` cuando el llamador ya lo normalizo
(prefiltro normaliza la descripcion una sola vez y se la pasa a todos).
"""
from __future__ import annotations

import html
import re
import unicodedata
import urllib.parse
from functools import lru_cache

DIAS_DEDUP = 45   # la clave empresa+titulo deduplica entre fuentes durante 45 dias (VPS y PC)

# Palabras que no dicen que rol es: no alcanzan para que un titulo "encaje" con un rol del
# perfil, no cuentan como palabra clave del prefiltro y nunca se aprenden como exclusion.
GENERICAS = frozenset({
    # conectores
    "de", "y", "a", "en", "the", "and", "for", "of", "to", "with", "-", "|",
    # modalidad, nivel o contrato
    "remote", "remoto", "remota", "junior", "jr", "trainee", "freelance", "contractor", "latam",
    "media jornada", "part time", "part-time", "entry level",
    # el oficio en general
    "developer", "desarrollador", "desarrolladora", "engineer", "ingeniero", "web", "software",
    "programador", "analista",
})

# ---------------------------------------------------------------------------
# texto
# ---------------------------------------------------------------------------


def normalizar(texto: str | None) -> str:
    """minusculas + sin acentos + espacios colapsados."""
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip()


def _n(texto: str | None, norm: bool) -> str:
    return (texto or "") if norm else normalizar(texto)


_ETIQUETAS_BLOQUE = re.compile(r"<\s*(br|/p|/li|/div|/h\d|/tr|li)\b[^>]*>", re.I)
_ETIQUETAS = re.compile(r"<[^>]+>")


def texto_plano(fragmento: str | None, tope: int = 0) -> str:
    """HTML -> texto legible (saltos de linea en bloques, entidades resueltas)."""
    t = fragmento or ""
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", t, flags=re.S | re.I)
    t = _ETIQUETAS_BLOQUE.sub("\n", t)
    t = _ETIQUETAS.sub(" ", t)
    t = html.unescape(t).replace("\xa0", " ")
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r"\s*\n\s*", "\n", t).strip()
    return t[:tope] if tope else t


_URL_OK = re.compile(r"https?://[^\s\"'<>`^{}|\\]+", re.I)


def url_segura(url: str | None) -> str:
    """La url si es http(s):// sin espacios ni comillas; si no, "" (no se usa)."""
    u = (url or "").strip()
    if not _URL_OK.fullmatch(u):
        return ""
    try:
        if not urllib.parse.urlsplit(u).hostname:
            return ""
    except ValueError:
        return ""
    return u


@lru_cache(maxsize=8192)
def _patron(palabra: str) -> tuple[str, re.Pattern] | None:
    """(forma normalizada, patron compilado) de una palabra/frase. Se calcula una vez por palabra."""
    np_ = normalizar(palabra)
    if not np_:
        return None
    # \b falla con simbolos al borde (c#, .net, node.js): se usan bordes "no alfanumericos"
    return np_, re.compile(r"(?<![a-z0-9])" + re.escape(np_) + r"(?![a-z0-9])")


def coincidencias(texto: str, palabras: list[str] | tuple[str, ...], norm: bool = False) -> list[str]:
    """Palabras/frases de `palabras` presentes en `texto` (limite de palabra, sin acentos).
    Preserva el orden y la forma original, sin duplicados."""
    t = _n(texto, norm)
    vistas: set[str] = set()
    salida: list[str] = []
    for p in palabras or []:
        clave = _patron(str(p))
        if clave is None or clave[0] in vistas:
            continue
        if clave[1].search(t):
            salida.append(str(p))
            vistas.add(clave[0])
    return salida


# ---------------------------------------------------------------------------
# jornada
# ---------------------------------------------------------------------------

MEDIA = "media"          # media jornada / part-time / pocas horas
COMPLETA = "completa"    # jornada completa / full-time
DESCONOCIDA = "desconocida"

_NUM = r"(\d{1,2}(?:[.,]5)?)"
_RANGO = _NUM + r"(?:\s*(?:-|a|to|–|/)\s*" + _NUM + r")?"
_UNIDAD = r"\s*(?:horas|hora|hs|h|hrs|hr|hours|hour)\b\.?"

_SEMANA = re.compile(
    _RANGO + _UNIDAD
    + r"\s*(?:semanales|por semana|a la semana|x semana|/\s*semana|per week|a week|each week|"
      r"/\s*week|/\s*wk|weekly|pw)\b"
)
_DIA = re.compile(
    _RANGO + _UNIDAD
    + r"\s*(?:diarias|diarios|por dia|al dia|x dia|/\s*dia|per day|a day|each day|/\s*day|daily)\b"
)
# "N horas" suelto (sin "por dia"): solo cuenta si N es chico y no habla de husos/solapamiento.
_SUELTO = re.compile(r"(?<![\d.,])" + _RANGO + _UNIDAD)
_NO_JORNADA_SIEMPRE = (
    r"de diferencia|de solapamiento|de overlap|of overlap|overlap(?:ping)?|de superposicion|time ?zone|zona horaria|"
    r"gmt|utc|est|pst|cet|(?:de |of )?(?:intervalo|pausa|descanso|almuerzo|lunch|break|entrevista|interview|"
    r"assessment|prueba|test)|ate o bebe|hasta que el bebe"
)
# Para "N horas" suelto, además, los plazos ("4 horas antes", "24 h de respuesta").
_NO_JORNADA = re.compile(
    r"^\s*(?:" + _NO_JORNADA_SIEMPRE + r"|de respuesta|response|ahead|behind|antes|despues|de anticipacion)(?![a-z])")
# "4 horas diarias" o "20 h por semana" ya dicen jornada: "antes del mediodia" no la anula.
_NO_JORNADA_UNIDAD = re.compile(r"^\s*(?:" + _NO_JORNADA_SIEMPRE + r")(?![a-z])")
# Delante del numero: "dentro de las 24 h", "GMT-3 +/- 4 horas" -> no es jornada.
_NO_JORNADA_ANTES = re.compile(
    r"(?:dentro de|within|en menos de|in less than|en un plazo de|\+/-|±|gmt|utc)(?:\s+(?:las|los|the|unas|about))?\s*$")

# Acotar el contexto a la misma frase evita descartar un horario válido posterior.
_AJENAS = (r"\b(?:assessment|prueba|entrevista|interview|practical test|coding test|pausa|descanso|almuerzo|"
           r"lunch|break|intervalo|solapamiento|superposicion|overlap(?:ping)?|sit up to)\b")
_DURACION_AJENA = re.compile(_AJENAS + r"[^.;!?]{0,100}$")
# Con unidad explícita ("20 hours per week") una coma ya separa: "overlap with US hours, working
# 20 hours per week" sigue siendo jornada.
_DURACION_AJENA_CERCA = re.compile(_AJENAS + r"[^.;!?,]{0,100}$")
_NEGACION_MEDIA = re.compile(
    r"\b(?:no|not|sin)(?: (?:a|an|es|hay|se ofrece|ofrecemos|admite|una|de|un|for))?\s+$"
)

_FRASES_MEDIA = (
    "part time", "part-time", "parttime", "medio tiempo", "media jornada", "jornada parcial",
    "tiempo parcial", "half time", "half-time", "halftime", "medio turno", "jornada reducida",
    "horario reducido", "pocas horas",
)
_MENCION_MEDIA = re.compile(r"\b(?:" + "|".join(map(re.escape, _FRASES_MEDIA)) + r")\b")
_FRASES_COMPLETA = (
    "full time", "full-time", "fulltime", "jornada completa", "tiempo completo", "full time position",
    "dedicacion completa", "dedicacion exclusiva", "40 horas semanales", "40 hours per week",
    "40 hours a week", "40hs semanales",
)
_TIPOS_MEDIA = {"part_time", "part-time", "parttime", "part time", "media jornada", "medio tiempo",
                "half_time", "media_jornada"}
_TIPOS_COMPLETA = {"full_time", "full-time", "fulltime", "full time", "jornada completa",
                   "tiempo completo"}


def _num(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def _mayor(a: str | None, b: str | None) -> float | None:
    """En un rango "4 a 6 horas" se toma el extremo alto (lo mas exigente)."""
    va, vb = _num(a), _num(b)
    return max(v for v in (va, vb) if v is not None) if (va is not None or vb is not None) else None


def _fmt(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else str(n).replace(".", ",")


def _horas_laborales(t: str):
    """Cada duración se examina una vez, con su unidad diaria o semanal si la tiene."""
    fin_anterior = 0
    for horas in _SUELTO.finditer(t):
        inicio = horas.start()
        m = _SEMANA.match(t, inicio) or _DIA.match(t, inicio) or horas
        antes = t[max(fin_anterior, inicio - 125):inicio]
        fin_anterior = m.end()
        con_unidad = m is not horas
        despues = (_NO_JORNADA_UNIDAD if con_unidad else _NO_JORNADA).match(t[m.end():])
        ajena = (_DURACION_AJENA_CERCA if con_unidad else _DURACION_AJENA).search(antes)
        if despues or ajena or _NO_JORNADA_ANTES.search(antes):
            continue
        yield m


def detectar_jornada(texto: str | None, tipo_fuente: str | list | None = None) -> dict:
    """Detecta la jornada de un aviso. Devuelve:
        {"tipo": "media"|"completa"|"desconocida", "horas_dia": float|None,
         "horas_semana": float|None, "etiqueta": str, "evidencia": str}

    Orden de prioridad: horas explicitas > frases (part-time / full-time) > tipo de la fuente.
    Un aviso que ofrece "full-time o part-time" cuenta como media (la opcion existe).
    """
    t = normalizar(texto)
    horas_dia: float | None = None
    horas_semana: float | None = None
    evidencia = ""

    sueltas = None
    minimo_semanal = False
    for m in _horas_laborales(t):
        n = _mayor(m.group(1), m.group(2))
        if m.re is _SEMANA and horas_semana is None:
            horas_semana = n
            minimo_semanal = t[:m.start()].endswith(("minimum ", "at least ", "minimo ", "al menos "))
            evidencia = m.group(0)
        elif m.re is _DIA and horas_dia is None:
            horas_dia = n
            evidencia = evidencia or m.group(0)
        elif m.re is _SUELTO and sueltas is None and n is not None and 1 <= n <= 6:
            sueltas = (n, m.group(0))
    # Una cuota diaria de coincidencia no acorta un mínimo semanal de jornada completa.
    if minimo_semanal and horas_semana is not None and horas_semana >= 35 and horas_dia is not None and horas_dia <= 6:
        horas_dia = None
    if horas_dia is None and horas_semana is None and sueltas:
        horas_dia, evidencia = sueltas

    frase_media = ""
    niega_media = False
    for m in _MENCION_MEDIA.finditer(t):
        if _NEGACION_MEDIA.search(t[max(0, m.start() - 30):m.start()]):
            niega_media = True
        else:
            frase_media = m.group(0)
            break
    # "This is not a full-time position" no es jornada completa (misma negación que la media).
    frase_completa = next((f for f in _FRASES_COMPLETA for m in re.finditer(re.escape(f), t)
                           if not _NEGACION_MEDIA.search(t[max(0, m.start() - 30):m.start()])), "")

    tipos = tipo_fuente if isinstance(tipo_fuente, (list, tuple)) else [tipo_fuente]
    tipos_n = {normalizar(str(x)).replace("-", "_").replace(" ", "_") for x in tipos if x}
    tipos_n |= {normalizar(str(x)) for x in tipos if x}

    tipo = DESCONOCIDA
    if horas_dia is not None and horas_dia <= 6:
        tipo = MEDIA
    elif horas_semana is not None and horas_semana <= 30:
        tipo = MEDIA
    elif horas_semana is not None and horas_semana >= 35:
        tipo = COMPLETA
    elif horas_dia is not None and horas_dia >= 7:
        tipo = COMPLETA
    elif frase_media:
        tipo, evidencia = MEDIA, frase_media
    elif frase_completa:
        tipo, evidencia = COMPLETA, frase_completa
    elif not niega_media and tipos_n & _TIPOS_MEDIA:
        tipo, evidencia = MEDIA, "tipo de la fuente: part-time"
    elif tipos_n & _TIPOS_COMPLETA:
        tipo, evidencia = COMPLETA, "tipo de la fuente: full-time"

    if tipo == MEDIA:
        if horas_dia is not None:
            etiqueta = f"Media jornada ({_fmt(horas_dia)} h por día)"
        elif horas_semana is not None:
            etiqueta = f"Media jornada ({_fmt(horas_semana)} h por semana)"
        else:
            etiqueta = "Media jornada / part-time"
    elif tipo == COMPLETA:
        etiqueta = "Jornada completa"
    else:
        etiqueta = "Jornada sin especificar"
    return {"tipo": tipo, "horas_dia": horas_dia, "horas_semana": horas_semana,
            "etiqueta": etiqueta, "evidencia": evidencia.strip()}


def es_ventana_por_jornada(jornada: dict) -> bool:
    """Media jornada o 4 h por dia (o menos) detectadas."""
    if jornada.get("tipo") == MEDIA:
        return True
    hd = jornada.get("horas_dia")
    return hd is not None and hd <= 4


# ---------------------------------------------------------------------------
# ubicacion: se puede trabajar desde Argentina?
# ---------------------------------------------------------------------------

def _alternativas(frases) -> re.Pattern:
    """Una sola regex con todas las frases (normalizadas, la mas larga primero), con limite de palabra."""
    partes = sorted({normalizar(f) for f in frases}, key=len, reverse=True)
    return re.compile(r"(?<![a-z])(?:" + "|".join(re.escape(p) for p in partes) + r")(?![a-z])")


# Lugares de Argentina: cuentan como zona remota aceptada y como oficina valida para un hibrido.
_LUGARES_AR = (
    "argentina", "buenos aires", "caba", "capital federal", "gba", "amba", "cordoba", "rosario", "mendoza",
    "la plata", "mar del plata", "tucuman", "neuquen", "salta", "bahia blanca",
)
_EN_ARGENTINA = _alternativas(_LUGARES_AR)
# Zonas EXPLICITAS que incluyen Argentina. "Remote" a secas no esta aca: "USA (Remote)" no sirve.
_OK_ZONAS = _alternativas(_LUGARES_AR + (
    "worldwide", "anywhere", "global", "latam", "lat am", "latin america", "latinoamerica",
    "america latina", "south america", "sudamerica", "americas", "the americas", "todo el mundo",
    "cualquier lugar", "international", "internacional", "mercosur", "south-america",
))
# Zonas que excluyen Argentina. Solo se aplican si la ubicacion NO menciona una zona OK.
_NO_ZONAS = _alternativas((
    "us only", "usa only", "u.s. only", "united states only", "us-only", "usa", "united states",
    "u.s.", "us", "canada", "uk only", "uk", "united kingdom", "europe", "european", "emea", "eu only", "eu",
    "asia", "apac", "africa", "australia", "india", "germany", "spain", "espana", "mexico only",
    "brazil only", "brasil only", "chile only", "colombia only", "north america", "california",
    "new york", "philippines", "pakistan", "israel", "poland", "portugal", "france", "netherlands",
    "ireland", "oceania", "middle east", "mena", "uae", "singapore", "japan",
))
# Lo que puede acompanar a "remoto" en la ubicacion sin restringir el pais (las palabras de
# modalidad que quedan ya pasaron por presencialidad(): estan negadas, "Remote (no hybrid)").
_SOLO_REMOTO = re.compile(r"(?<![a-z])(?:remote|remoto|remota|fully|full|totally|totalmente|first|only|"
                          r"work from home|wfh|home office|teletrabajo|no|not|non|sin|hybrid|hibrid[oa]|"
                          r"on-?site|in-office|presencial)(?![a-z])")
# En el campo de ubicacion alcanza la palabra sola.
_NO_MODALIDAD_UBICACION = re.compile(r"(?<![a-z])(?:hybrid|hibrid[oa]|on-?site|in-office|presencial)(?![a-z])")

# Senales en la descripcion de que hay que estar en otro pais (frase literal, sin negaciones:
# "not authorized to work in the US will not be considered" sigue excluyendo).
_AUTORIZACION = tuple(normalizar(f) for f in (
    "must be a us citizen", "us citizens only", "us citizenship", "security clearance",
    "authorized to work in the united states", "authorized to work in the us",
    "work authorization in the us", "eu work permit", "right to work in the uk",
))
_NO_DESCRIPCION_PAIS = _AUTORIZACION + tuple(normalizar(f) for f in (
    "must be located in the us", "must be based in the us", "must reside in the us",
    "must be located in europe", "must be based in europe", "must be based in the uk",
    "must be located in canada",
))

# --- presencialidad (decision del 24/12/2026) -----------------------------------
# Se acepta hibrido con hasta MAX_DIAS_OFICINA dias de oficina por semana, con la oficina en
# Argentina. Un hibrido que no dice cuantos dias pasa (la IA y la ventana lo marcan).
MAX_DIAS_OFICINA = 2
# Palabras sueltas de modalidad que el perfil puede traer como exclusion o dealbreaker. Las quita
# src/radar/perfil.py: la modalidad la decide compatible_argentina(), no una palabra suelta.
PALABRAS_MODALIDAD = frozenset(normalizar(p) for p in (
    "on-site", "onsite", "on site", "hybrid", "híbrido", "híbrida", "hibrido", "hibrida", "presencial",
    "presencialidad", "in-office", "relocation", "relocation required", "relocate", "mudanza",
))

_NUM_DIAS = r"(\d|zero|one|two|three|four|five|cero|un|uno|una|dos|tres|cuatro|cinco)"
_RANGO_DIAS = _NUM_DIAS + r"(?:\s*(?:-|a|to|or|o|/)\s*" + _NUM_DIAS + r")?"
_PALABRA_DIAS = {"zero": 0, "cero": 0, "one": 1, "un": 1, "uno": 1, "una": 1, "two": 2, "dos": 2,
                 "three": 3, "tres": 3, "four": 4, "cuatro": 4, "five": 5, "cinco": 5}
# "office hours" (horario de atencion) y "home office" (trabajo desde casa) no son la oficina.
_OFICINA = r"(?:(?<!home )(?<!home-)office(?!\s*hours)|oficinas?|on-?site|in[- ]person|presencial(?:es)?)"
_DIAS_OFICINA = re.compile(
    r"(?<![a-z0-9])" + _RANGO_DIAS + r"\s*(?:\(\d\)\s*)?(?:days?|dias?)\b[^.;!?\n]{0,30}?" + _OFICINA
    + r"|" + _OFICINA + r"[^.;!?\n]{0,25}?(?<![a-z0-9])" + _RANGO_DIAS + r"\s*(?:days?|dias?)\b"
)
# "2 days per quarter at the office" es una visita, no una jornada hibrida.
_FRECUENCIA_NO_SEMANAL = re.compile(r"(?<![a-z])(?:month|quarter|year|annual|mes|meses|trimestre|ano|anual)")
_FRECUENCIA_DESPUES = re.compile(r"\s*(?:a|per|por|each|every|al|cada|a la|of the)?\s*(?:month|quarter|year|mes|trimestre|ano)")
# Presencialidad total (sin una cifra de dias que la acote).
_PRESENCIAL_TOTAL = re.compile("|".join((
    r"\b(?:fully|100%)\s+on-?site\b",
    r"\b(?:role|position|job)\s+is\s+(?:fully\s+)?on-?site\b",
    r"\bon-?site\s+(?:role|position|job|only|basis)\b",
    r"\bin-office\s+(?:role|position|job)\b",
    r"\b(?:must|required\s+to|need\s+to|expected\s+to|will)\s+(?:be\s+able\s+to\s+)?(?:work|be|report|come)\s+"
    r"(?:on-?site|in\s+(?:the|our)\s+office|to\s+(?:the|our)\s+office)",
    r"\b(?:modalidad|trabajo|puesto|empleo|esquema|formato|rol|posicion|jornada|regimen)\s+"
    r"(?:de\s+trabajo\s+)?(?:es\s+)?presencial\b",
    r"100%\s+presencial\b", r"\bpresencial\s+en\b",
)))
# Hibrido o "algunos dias en la oficina", con contexto de modalidad: "hybrid mobile apps" o
# "apps hibridas" no cuentan. Se respetan negaciones simples.
_HIBRIDO = re.compile("|".join((
    r"\bhybrid\s+(?:role|work|working|model|position|schedule|setup|set-up|arrangement|environment|job|"
    r"mode|format|policy|opportunity|basis)\b",
    r"\b(?:role|position|job)\s+is\s+(?:fully\s+)?hybrid\b",
    r"\b(?:modalidad|trabajo|esquema|formato|puesto|empleo|rol|posicion|modelo|regimen|jornada)\s+"
    r"(?:de\s+trabajo\s+)?(?:es\s+)?hibrid[oa]\b",
    r"\bon-?site\s+(?:work|working|presence|attendance|requirement|required|schedule|days?)\b",
    r"\bin-office\s+(?:work|presence|attendance|days?|requirement)\b",
    r"\bdays?\s+(?:a|per)\s+week\s+(?:in|at)\s+(?:the\s+|our\s+)?office\b",
    r"\bdays?\s+in\s+(?:the|our)\s+office\b",
    r"\bpresencialidad\b",
    r"\bdias?\s+(?:a\s+la\s+semana\s+|por\s+semana\s+)?(?:en|de)\s+(?:la|las|nuestra|nuestras)\s+oficinas?\b",
)))

# --- mudanza (decision del 24/12/2026) --------------------------------------------
# Solo a paises de habla inglesa, nordicos u otros muy desarrollados. Con mudanza aceptada no
# importa la presencialidad: ir a la oficina es lo normal.
PAISES_MUDANZA = (
    "Estados Unidos", "Canadá", "Reino Unido", "Irlanda", "Australia", "Nueva Zelanda", "Noruega", "Suecia",
    "Dinamarca", "Finlandia", "Islandia", "Suiza", "Países Bajos", "Alemania", "Austria", "Luxemburgo",
    "Bélgica", "Singapur",
)
# Esos paises y las ciudades que mas aparecen en avisos. "US" suelto no esta: en una descripcion
# es el pronombre ("join us"); en el campo de ubicacion se mira aparte (_US_UBICACION).
_DESTINOS_MUDANZA = _alternativas((
    "united states", "usa", "u.s.", "u.s.a.", "estados unidos", "eeuu", "canada", "united kingdom", "uk",
    "u.k.", "england", "scotland", "great britain", "reino unido", "inglaterra", "ireland", "irlanda",
    "australia", "new zealand", "nueva zelanda", "norway", "noruega", "sweden", "suecia", "denmark",
    "dinamarca", "finland", "finlandia", "iceland", "islandia", "switzerland", "suiza", "netherlands",
    "the netherlands", "holland", "paises bajos", "holanda", "germany", "alemania", "austria",
    "luxembourg", "luxemburgo", "belgium", "belgica", "singapore", "singapur",
    "new york", "nyc", "san francisco", "bay area", "seattle", "boston", "austin", "los angeles",
    "chicago", "toronto", "vancouver", "montreal", "london", "londres", "manchester", "edinburgh",
    "dublin", "sydney", "melbourne", "auckland", "oslo", "stockholm", "estocolmo", "copenhagen",
    "copenhague", "helsinki", "reykjavik", "zurich", "geneva", "ginebra", "amsterdam", "rotterdam",
    "berlin", "munich", "hamburg", "vienna", "viena", "brussels", "bruselas",
))
_US_UBICACION = re.compile(r"(?<![a-z])us(?![a-z])")
_MUDANZA = re.compile(r"(?<![a-z])(?:relocat(?:e|ed|es|ion|ing)|visa sponsorship|sponsor(?:s|ing)?\s+(?:a\s+|your\s+)?"
                      r"visas?|reubicacion|relocalizacion|mudanza|mudarte|mudarse)(?![a-z])")
_NEGACION_MUDANZA_ANTES = re.compile(r"(?:^|[^a-z])(?:no|not|sin|without|never|nunca|cannot|can't|won't|unable to|nor)"
                                     r"(?:[\s-]+[a-z0-9%']+){0,3}[\s-]*$")
_NEGACION_MUDANZA_DESPUES = re.compile(r"\s*(?:package\s+|support\s+|assistance\s+)?(?:is\s+|are\s+)?(?:not|no)\s+"
                                       r"(?:offered|available|provided|possible|supported|included)")

_NEGACION_ANTES = re.compile(r"(?:^|[^a-z])(?:no|not|sin|without|never|nunca|ni|zero|cero|non)"
                             r"(?:[\s-]+[a-z0-9%]+){0,2}[\s-]*$")
_NEGACION_DESPUES = re.compile(r"\s*(?:is\s+|es\s+)?(?:not|no)\s+(?:required|needed|necessary|requerid|"
                               r"necesari|obligatori|exigid)")


def _modalidad_presencial(t: str, patron: re.Pattern) -> str:
    """Primera mencion de presencialidad/hibrido que no este negada ("no on-site required")."""
    for m in patron.finditer(t):
        if _NEGACION_ANTES.search(t[max(0, m.start() - 30):m.start()]):
            continue
        if _NEGACION_DESPUES.match(t, m.end()):
            continue
        return m.group(0)
    return ""


def _valor_dias(g: str) -> int:
    return int(g) if g.isdigit() else _PALABRA_DIAS[g]


def presencialidad(ubicacion: str, descripcion: str, remoto: bool | None = True) -> tuple[str, int | None, str]:
    """("remoto" | "hibrido" | "presencial", dias de oficina por semana o None, evidencia).
    Recibe ubicacion y descripcion ya normalizadas. Una cifra de dias manda sobre las frases."""
    dias, evidencia = None, ""
    for m in _DIAS_OFICINA.finditer(descripcion):
        if _FRECUENCIA_NO_SEMANAL.search(m.group(0)) or _FRECUENCIA_DESPUES.match(descripcion, m.end()):
            continue
        valores = [_valor_dias(g) for g in m.groups() if g]
        if valores and (dias is None or max(valores) > dias):
            dias, evidencia = max(valores), m.group(0)
    if dias is not None:
        if dias == 0:
            return "remoto", 0, evidencia
        return ("hibrido" if dias <= MAX_DIAS_OFICINA else "presencial"), dias, evidencia
    for modo, patron in (("presencial", _PRESENCIAL_TOTAL), ("hibrido", _HIBRIDO)):
        frase = _modalidad_presencial(descripcion, patron)
        if frase:
            return modo, None, frase
    frase = _modalidad_presencial(ubicacion, _NO_MODALIDAD_UBICACION)
    if frase:
        return ("hibrido" if frase.startswith(("hybrid", "hibrid")) else "presencial"), None, frase
    if remoto is False:
        return "presencial", None, "la fuente dice que no es remoto"
    return "remoto", None, ""


def mudanza(ubicacion: str, descripcion: str) -> tuple[str, str]:
    """(frase de mudanza, destino aceptado). ("", "") si no ofrece ni pide mudanza. Textos normalizados.
    El destino se busca en la ubicacion y cerca de la mencion, no en toda la descripcion: "somos una
    empresa de EE.UU." no dice adonde es la mudanza."""
    for texto in (descripcion, ubicacion):
        for m in _MUDANZA.finditer(texto):
            if _NEGACION_MUDANZA_ANTES.search(texto[max(0, m.start() - 40):m.start()]):
                continue
            if _NEGACION_MUDANZA_DESPUES.match(texto, m.end()):
                continue
            cerca = texto[max(0, m.start() - 100):m.end() + 100]
            destino = (_DESTINOS_MUDANZA.search(ubicacion) or _US_UBICACION.search(ubicacion)
                       or _DESTINOS_MUDANZA.search(cerca))
            return m.group(0), destino.group(0) if destino else ""
    return "", ""


def compatible_argentina(ubicacion: str | list | None, descripcion: str | None = "",
                         remoto: bool | None = True, norm: bool = False) -> tuple[bool, str]:
    """(ok, motivo). Trabajable viviendo en Argentina: remoto con zona que incluye Argentina, hibrido
    de hasta MAX_DIAS_OFICINA dias con oficina en Argentina, o con mudanza a un pais de PAISES_MUDANZA.

    `ubicacion` puede ser texto ("US Only", "Worldwide", "LATAM, Europe") o una lista de
    paises/regiones (Himalayas). Lista vacia o texto vacio = sin restriccion (mundial).
    `norm=True`: la descripcion ya viene normalizada.
    """
    lista = isinstance(ubicacion, (list, tuple))
    loc = normalizar(", ".join(str(x) for x in ubicacion if x) if lista else ubicacion)
    d = _n(descripcion, norm)

    frase, destino = mudanza(loc, d)
    if frase:
        if not destino:
            return False, f"pide mudanza ('{frase}') a un país fuera de la lista"
        autorizacion = next((f for f in _AUTORIZACION if f in d), "")
        if autorizacion and "visa" not in frase:
            return False, f"la descripción dice '{autorizacion}'"
        return True, f"mudanza a {destino}"

    modo, dias, evidencia = presencialidad(loc, d, remoto)
    if modo == "presencial":
        return False, f"presencial ('{evidencia}')" if evidencia else "presencial"
    for f in _NO_DESCRIPCION_PAIS:
        if f in d:
            return False, f"la descripción dice '{f}'"
    if modo == "hibrido":
        if not (_EN_ARGENTINA.search(loc) or _EN_ARGENTINA.search(d)):
            return False, f"híbrido fuera de Argentina ('{evidencia}')"
        if dias is None:
            return True, "híbrido en Argentina (días de oficina sin aclarar)"
        return True, f"híbrido en Argentina ({dias} día{'s' if dias > 1 else ''} de oficina)"

    if lista:
        partes = [normalizar(str(x)) for x in ubicacion if x]
        if not partes:
            return True, "remoto mundial"
        if any(p in ("argentina", "latam", "latin america", "south america", "americas", "worldwide",
                     "anywhere") for p in partes):
            return True, "incluye Argentina"
        return False, "restringido a: " + ", ".join(str(x) for x in ubicacion[:4])
    if not loc:
        return True, "remoto sin restricción de país"
    if _OK_ZONAS.search(loc):
        return True, f"remoto ({ubicacion})"
    if _NO_ZONAS.search(loc):
        return False, f"restringido a {ubicacion}"
    if not re.sub(r"[^a-z]+", " ", _SOLO_REMOTO.sub(" ", loc)).strip():
        return True, "remoto sin restricción de país"
    # Pais/ciudad concreto que no es Argentina (p. ej. "Toronto", "Bogota").
    return False, f"ubicación {ubicacion}"


# ---------------------------------------------------------------------------
# exclusiones (seniority, anios, palabras)
# ---------------------------------------------------------------------------

EXCLUIR_TITULO_BASE = (
    "senior", "sr", "sr.", "ssr", "semi senior", "semisenior", "semi-senior", "lead", "tech lead",
    "team lead", "leader", "lider", "principal", "staff", "architect", "arquitecto", "head of",
    "director", "manager", "gerente", "vp", "chief", "expert", "experto",
)
_ANIOS = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:anos|years|yrs|year|ano)\b"
    r"(?:\s*(?:de|of)?\s*(?:experiencia|experience|professional|profesional|relevant|hands-on|"
    r"commercial|proven|work))?"
)
_ANIOS_CONTEXTO = re.compile(r"experien|professional|profesional|relevant|hands-on|commercial|proven|work")


def anios_pedidos(texto: str | None, norm: bool = False) -> int | None:
    """Mayor cantidad de anios de experiencia pedida ("3+ years", "5 anos de experiencia")."""
    t = _n(texto, norm)
    maximo = None
    for m in _ANIOS.finditer(t):
        cola = t[max(0, m.end() - 30):m.end() + 40]
        if not _ANIOS_CONTEXTO.search(cola):
            continue
        n = int(m.group(1))
        if n > 25:
            continue
        maximo = n if maximo is None else max(maximo, n)
    return maximo


_ESTAFA = tuple((f, normalizar(f)) for f in (
    "pay for training", "training fee", "registration fee", "pay a fee", "upfront payment",
    "deposit required", "buy equipment with a check", "send you a check", "cheque para comprar",
    "pago por adelantado", "pago inicial", "inversion inicial", "costo de inscripcion",
    "abonar una matricula", "abonar la capacitacion", "contact us on telegram", "contact via telegram",
    "contactanos por telegram", "whatsapp only", "solo por whatsapp", "per day guaranteed",
    "ingresos garantizados", "sin experiencia gana", "crypto wallet",
    "billetera cripto", "mlm", "multinivel", "network marketing", "marketing multinivel",
    "envianos tu dni", "send your id", "copy of your passport", "foto de tu dni", "data entry from home",
    "trabajo desde casa sin experiencia", "reshipping", "package forwarding",
))


def senales_estafa(texto: str | None, norm: bool = False) -> list[str]:
    """Frases tipicas de estafa / pago por adelantado / esquemas piramidales."""
    t = _n(texto, norm)
    return [f for f, nf in _ESTAFA if nf in t]


def excluido_por_titulo(titulo: str, excluir_titulo=(), empresa: str = "", empresas_excluidas=(),
                        norm: bool = False) -> str | None:
    """Lo que se puede decidir solo con titulo y empresa (seniority, palabras, empresa excluida)."""
    if empresa and empresas_excluidas:
        ne = normalizar(empresa)
        if any(normalizar(e) == ne for e in empresas_excluidas if e):
            return f"empresa excluida ({empresa})"
    for p in coincidencias(titulo, EXCLUIR_TITULO_BASE + tuple(excluir_titulo or ()), norm=norm):
        return f"título con '{p}'"
    return None


def excluido(titulo: str, descripcion: str = "", excluir_titulo=(), excluir_descripcion=(),
             max_anios: int = 4, empresa: str = "", empresas_excluidas=(), norm: bool = False) -> str | None:
    """Motivo de exclusion o None si pasa. `norm=True`: titulo y descripcion ya normalizados."""
    t, d = _n(titulo, norm), _n(descripcion, norm)
    motivo = excluido_por_titulo(t, excluir_titulo, empresa, empresas_excluidas, norm=True)
    if motivo:
        return motivo
    for p in coincidencias(d, list(excluir_descripcion or []), norm=True):
        return f"descripción con '{p}'"
    n = anios_pedidos(d, norm=True)
    if n is not None and n > max_anios:
        return f"pide {n}+ años de experiencia"
    estafa = senales_estafa(f"{t} {d}", norm=True)
    if estafa:
        return f"señal de estafa ('{estafa[0]}')"
    return None


def clave_dedup(titulo: str | None, empresa: str | None) -> str:
    """Empresa + titulo normalizados, sin ruido ("remote", "(m/f/d)", codigos de referencia).
    El mismo aviso en Jobicy y en Remotive da la misma clave.
    Sin empresa (o sin titulo) devuelve "": no se deduplica por clave, solo por id
    (si no, "|react developer" juntaria avisos de empresas distintas)."""
    t = normalizar(titulo)
    t = re.sub(r"\((?:m/w/d|m/f/d|f/m/d|h/m|remote|remoto|remota)\)", " ", t)
    t = re.sub(r"\bref\s*#?\s*\d+\b|#\d+", " ", t)
    t = re.sub(r"[-|–—:]\s*(?:remote|remoto|remota|100% remote|full remote|latam|worldwide)\b.*$", " ", t)
    t = re.sub(r"\b(?:remote|remoto|remota)\b", " ", t)
    t = re.sub(r"[^a-z0-9#+.]+", " ", t).strip()
    e = normalizar(empresa)
    e = re.sub(r"\b(?:inc|llc|ltd|s\.?a\.?|s\.?r\.?l\.?|gmbh|corp|corporation|co)\b\.?", " ", e)
    e = re.sub(r"[^a-z0-9]+", " ", e).strip()
    if not e or not t:
        return ""
    return f"{e}|{re.sub(r' +', ' ', t)}"


_SENIORITY_FUENTE = ("senior", "expert", "lead", "director", "manager", "executive", "principal", "staff")


def prefiltro(oferta: dict, cfg: dict) -> str | None:
    """Filtro determinista (VPS y PC). Devuelve el motivo de descarte o None si pasa.

    cfg: {"palabras": [...], "excluir_titulo": [...], "excluir_descripcion": [...],
          "empresas_excluidas": [...], "max_anios": int}
    """
    if not url_segura(oferta.get("url")):
        return "url inválida (no es http/https o tiene espacios)"
    if normalizar(oferta.get("seniority_fuente")) in _SENIORITY_FUENTE:
        return f"seniority de la fuente: {oferta.get('seniority_fuente')}"
    # Se normaliza una sola vez y todos los helpers reciben el texto ya normalizado.
    titulo = normalizar(oferta.get("titulo"))
    descripcion = normalizar(oferta.get("descripcion"))
    motivo = excluido(titulo, descripcion, cfg.get("excluir_titulo", ()),
                      cfg.get("excluir_descripcion", ()), int(cfg.get("max_anios", 4)),
                      oferta.get("empresa", ""), cfg.get("empresas_excluidas", ()), norm=True)
    if motivo:
        return motivo
    ok, motivo = compatible_argentina(oferta.get("ubicacion"), descripcion, oferta.get("remoto", True), norm=True)
    if not ok:
        return motivo
    palabras = cfg.get("palabras") or []
    etiquetas = oferta.get("etiquetas", "")
    if palabras and not coincidencias(f"{titulo} {normalizar(str(etiquetas))}", palabras, norm=True) \
            and len(coincidencias(descripcion, palabras, norm=True)) < 2:
        # una palabra clave en el titulo/etiquetas, o al menos dos distintas en la descripcion
        return "sin palabras clave del perfil"
    return None


def coincidencia_estricta(oferta: dict, palabras_fuertes) -> bool:
    """Para avisar por Telegram: media jornada (o <=4 h) + palabra clave fuerte en el titulo
    (o dos en la descripcion). Se asume que ya paso prefiltro()."""
    jornada = oferta.get("jornada") or detectar_jornada(
        f"{oferta.get('titulo', '')}\n{oferta.get('descripcion', '')}", oferta.get("tipo_fuente"))
    if not es_ventana_por_jornada(jornada):
        return False
    if coincidencias(oferta.get("titulo", ""), palabras_fuertes):
        return True
    return len(coincidencias(oferta.get("descripcion", ""), palabras_fuertes)) >= 2
