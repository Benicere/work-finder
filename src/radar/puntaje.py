"""Puntaje rápido (determinista, sin IA) y reglas de destino de cada oferta.

    prefiltro (servidor.filtro)  ->  puntaje rápido  ->  IA con esquema estricto  ->  destino

El puntaje rápido decide si vale la pena gastar IA y, si la IA no puede correr (PC ocupada),
si una oferta de media jornada es tan clara que merece ventana igual.

El texto de cada oferta se normaliza una sola vez; las variantes de cada nombre del perfil y sus
patrones compilados se calculan una vez por nombre (caché), no una vez por oferta.
"""
from __future__ import annotations

import re
from functools import lru_cache

from servidor import filtro
from servidor.filtro import GENERICAS, coincidencias, normalizar
from src.radar.perfil import Perfil

VENTANA = "ventana"
LISTA = "lista"
DESCARTADA = "descartada"
EVALUANDO = "evaluando"

_JUNIOR = ("junior", "jr", "jr.", "trainee", "sin experiencia", "entry level", "entry-level", "graduate",
           "intern", "internship", "pasante", "pasantia", "primer empleo", "no experience required",
           "early career", "aprendiz")
_INGLES_FLUIDO = ("fluent english", "native english", "english native", "c1 english", "c2 english",
                  "ingles fluido", "ingles nativo", "ingles avanzado excluyente", "native-level english",
                  "near-native english", "bilingual english")
# "associate" y "entry" indican nivel inicial solo en el TÍTULO ("Associate Backend Engineer",
# "Entry Developer"); en descripciones aparecen en otros sentidos ("associated with", "data entry").
_JUNIOR_EN_TITULO = re.compile(r"(?<![a-z0-9])(?:associate|(?<!data )entry)(?![a-z0-9])")
# Semi-senior en el TÍTULO: se descarta como un rol que no querés (decisión de Augusto, 12/12/2026).
# "Pleno"/"PL" es semi-senior en Brasil. "PL/SQL" no es "PL" y "Middle East" no es "middle".
_SEMI_SENIOR_EN_TITULO = re.compile(
    r"(?<![a-z0-9])(?:pleno|plena|pl(?![\s/-]?sql)|intermediate|mid[\s-]?(?:level|senior)|midlevel"
    r"|middle(?!\s+east)|semi[\s-]?senior|semisenior|semi[\s-]?sr\.?|ssr)(?![a-z0-9])")

# Variantes separadas de un mismo rol: "front end" / "front-end" -> "frontend", etc. Se unifican en
# el título y en los roles del perfil antes de compararlos ("Desarrollador Front End" encaja con
# "Desarrollador frontend junior"; "Full-Stack" con "Full Stack Developer"). Solo para comparar roles:
# el texto de habilidades y palabras clave no se toca.
_VARIANTES_SEPARADAS = tuple((re.compile(rf"(?<![a-z0-9]){a}[\s_-]*{b}(?![a-z0-9])"), a + b)
                             for a, b in (("front", "end"), ("back", "end"), ("full", "stack")))

# Títulos de desarrollo de software genéricos ("Software Engineer", "Backend Developer",
# "Desarrollador Front End"): si el título no encajó con ningún rol del perfil, cuentan como rol
# posible. Hace falta un oficio + un área de software, o una de las formas sueltas.
_DESARROLLO_OFICIO = frozenset({"developer", "engineer", "dev", "desarrollador", "desarrolladora", "ingeniero",
                                "ingeniera"})
_DESARROLLO_AREA = frozenset({"software", "backend", "frontend", "fullstack", "web", "python", "django",
                              "javascript", "typescript", "node", "node.js", "nodejs", "react", "next.js"})
_DESARROLLO_SUELTO = ("programador", "programadora", "programmer", "code reviewer")


def _tokens_norm(t: str) -> set[str]:
    return {x for x in re.split(r"[^a-z0-9.#+]+", t) if x}


@lru_cache(maxsize=4096)
def _variantes(nombre: str) -> tuple[str, ...]:
    salida = []
    sin_par = re.sub(r"\(.*?\)", " ", nombre).strip()
    for parte in re.split(r"\s*[/,]\s*", sin_par):
        salida.append(parte.strip())
    for dentro in re.findall(r"\((.*?)\)", nombre):
        for parte in re.split(r"\s*[/,]\s*", dentro):
            if parte[:1].isupper():          # "Vitest", "Claude Code"; no "sin seniority explícito"
                salida.append(parte.strip())
    return tuple(dict.fromkeys(p for p in salida if len(p) > 1))


def variantes(nombre: str) -> list[str]:
    """Formas buscables de un nombre del perfil.
    'Next.js (App Router)' -> Next.js · 'senior / sr.' -> senior, sr. ·
    'Testing (Vitest, pytest)' -> Testing, Vitest · 'HTML / CSS / diseño responsive' -> HTML, CSS, ..."""
    return list(_variantes(nombre))


def _unificar(t: str) -> str:
    """Texto ya normalizado con las variantes separadas unidas ('front end' -> 'frontend')."""
    for patron, junto in _VARIANTES_SEPARADAS:
        t = patron.sub(junto, t)
    return t


@lru_cache(maxsize=4096)
def _variantes_rol(rol: str) -> tuple[str, ...]:
    """Variantes de un rol del perfil, normalizadas y unificadas, para comparar con el título."""
    return tuple(dict.fromkeys(_unificar(normalizar(v)) for v in _variantes(rol)))


@lru_cache(maxsize=4096)
def _clave_rol(variante: str) -> frozenset[str]:
    """Palabras no genéricas de una variante de rol ('Junior Frontend Developer' -> {frontend})."""
    clave = frozenset(_tokens_norm(_unificar(normalizar(variante))) - GENERICAS)
    # Al quitar «engineer» o «analista» quedarían solo «support» o «datos».
    # Para esos roles se conserva la coincidencia por frase de rol_del_titulo.
    return frozenset() if clave in ({"support"}, {"datos"}) else clave


def rol_del_titulo(perfil: Perfil, titulo: str, norm: bool = False) -> tuple[str, str]:
    """('objetivo'|'posible'|'descartado'|'', rol). Coincidencia exacta o por palabras no genéricas.
    Los descartados se revisan primero: "Senior Backend Developer" es descartado aunque sea de desarrollo."""
    t = _unificar(titulo if norm else normalizar(titulo))
    tt = _tokens_norm(t)
    for tipo, roles in (("descartado", perfil.roles_descartados), ("objetivo", perfil.roles_objetivo),
                        ("posible", perfil.roles_posibles)):
        for rol in roles:
            if coincidencias(t, _variantes_rol(rol), norm=True):
                return tipo, rol
        for rol in roles:
            for v in _variantes_rol(rol):
                clave = _clave_rol(v)
                if clave and clave <= tt:
                    return tipo, rol
    return "", ""


def es_desarrollo_generico(titulo: str, norm: bool = False) -> bool:
    """True si el título es de desarrollo de software genérico ('Software Engineer', 'Backend Developer',
    'Programador'). No mira roles descartados: eso lo resuelve antes `rol_del_titulo`."""
    t = _unificar(titulo if norm else normalizar(titulo))
    tt = {x.strip(".") for x in _tokens_norm(t)}   # "Developer." -> developer
    if tt & _DESARROLLO_OFICIO and tt & _DESARROLLO_AREA:
        return True
    return bool(coincidencias(t, _DESARROLLO_SUELTO, norm=True))


def puntuar(perfil: Perfil, oferta: dict, jornada: dict | None = None, max_anios: int | None = None) -> dict:
    """Puntaje 0-100 + motivos legibles + alertas. No llama a nada externo.
    `max_anios`: tope efectivo de años (WF_MAX_ANIOS); por defecto, el del perfil."""
    max_anios = perfil.max_anios if max_anios is None else max_anios
    titulo = oferta.get("titulo", "")
    desc = oferta.get("descripcion", "")
    jornada = jornada or filtro.detectar_jornada(f"{titulo}\n{desc}", oferta.get("tipo_fuente"))
    # Se normaliza una vez por oferta; todo lo demás busca sobre texto ya normalizado.
    nt, nd = normalizar(titulo), normalizar(desc)
    texto = f"{nt} {normalizar(str(oferta.get('etiquetas', '')))} {nd}"
    puntos = 0.0
    motivos: list[str] = []
    alertas: list[str] = []

    tipo_rol, rol = rol_del_titulo(perfil, nt, norm=True)
    if tipo_rol == "descartado":
        return {"puntaje": 0, "motivos": [], "alertas": [f"Rol que no querés: {rol}"], "descartar": True}
    semi = _SEMI_SENIOR_EN_TITULO.search(nt)
    if semi:
        return {"puntaje": 0, "motivos": [], "alertas": [f"Semi-senior («{semi.group(0)}»)"], "descartar": True}
    if tipo_rol == "objetivo":
        puntos += 35
        motivos.append(f"El puesto encaja con «{rol}»")
    elif tipo_rol == "posible":
        puntos += 18
        motivos.append(f"Rol posible con esfuerzo («{rol}»)")
    elif es_desarrollo_generico(nt, norm=True):
        tipo_rol = "generico"
        puntos += 18
        motivos.append(f"Título de desarrollo genérico («{titulo.strip()}»)")

    # Habilidades: suman según el nivel que el perfil respalda.
    en_texto, en_titulo, suma = [], 0, 0.0
    for h in perfil.habilidades:
        formas = _variantes(h.nombre)
        if coincidencias(texto, formas, norm=True):
            en_texto.append(h)
            suma += 9 * h.peso
            if coincidencias(nt, formas, norm=True):
                en_titulo += 1
    puntos += min(36.0, suma) + min(8, en_titulo * 4)
    if en_texto:
        mejores = sorted(en_texto, key=lambda h: -h.peso)[:4]
        motivos.append("Pide lo que sabés: " + ", ".join(h.nombre for h in mejores))

    claves = coincidencias(texto, perfil.palabras, norm=True)
    puntos += min(12, 3 * len(claves))

    if coincidencias(texto, _JUNIOR, norm=True) or _JUNIOR_EN_TITULO.search(nt):
        puntos += 10
        motivos.append("Busca perfil junior / trainee")

    n = filtro.anios_pedidos(nd, norm=True)
    if n is not None and n >= max_anios:
        puntos -= 8
        alertas.append(f"Pide {n} años de experiencia")

    if filtro.es_ventana_por_jornada(jornada):
        puntos += 5
        motivos.append(jornada["etiqueta"])

    ingles = perfil.ingles()
    if coincidencias(nd, _INGLES_FLUIDO, norm=True) and not any(p in ingles for p in ("nativo", "native", "c2", "fluido")):
        puntos -= 8
        alertas.append("Pide inglés fluido")

    # Híbrido o mudanza aceptados: van primero, la ventana muestra solo dos alertas.
    ok, lugar = filtro.compatible_argentina(oferta.get("ubicacion"), nd, oferta.get("remoto", True), norm=True)
    if ok and lugar.startswith(("híbrido", "mudanza")):
        alertas.insert(0, lugar[0].upper() + lugar[1:])

    if perfil.dealbreakers:
        roto = coincidencias(texto, perfil.dealbreakers, norm=True)
        if roto:
            return {"puntaje": 0, "motivos": motivos, "alertas": [f"Descarte absoluto: {roto[0]}"],
                    "descartar": True}

    if not tipo_rol and not en_texto:
        alertas.append("No coincide con tus roles ni habilidades")

    return {"puntaje": int(max(0, min(100, round(puntos)))), "motivos": motivos[:3], "alertas": alertas,
            "descartar": False}


def filtro_cfg(perfil: Perfil, aprendido: dict, max_anios: int) -> dict:
    """Config del prefiltro (la misma forma que filtro.json del VPS)."""
    palabras = [p for p in perfil.palabras if normalizar(p) not in GENERICAS]
    palabras += [v for h in perfil.habilidades for v in _variantes(h.nombre)]
    palabras += [v for r in perfil.roles_objetivo for v in _variantes(r)]
    return {
        "palabras": list(dict.fromkeys(p for p in palabras if p)),
        "excluir_titulo": list(dict.fromkeys(perfil.excluir_titulo + list(aprendido.get("titulo", [])))),
        "excluir_descripcion": list(perfil.excluir_descripcion),
        "empresas_excluidas": list(aprendido.get("empresas", [])),
        "max_anios": max_anios,
    }


def palabras_fuertes(perfil: Perfil) -> list[str]:
    """Para Telegram: roles objetivo + habilidades de nivel medio o alto (en sus formas buscables)."""
    fuertes = [v for r in perfil.roles_objetivo for v in _variantes(r)]
    fuertes += [v for h in perfil.habilidades if h.peso >= 0.6 for v in _variantes(h.nombre)]
    return list(dict.fromkeys(fuertes))


def combinar(puntaje_rapido: int, puntaje_ia: int | None) -> int:
    if puntaje_ia is None:
        return puntaje_rapido
    return int(round(0.65 * puntaje_ia + 0.35 * puntaje_rapido))


def destino_final(puntaje: int, jornada: dict, umbral: int, ventana_jornada_completa: bool = False,
                  acepta_completa: bool = True) -> tuple[str, str]:
    """(destino, motivo) una vez que hay puntaje final (con o sin IA)."""
    media = filtro.es_ventana_por_jornada(jornada)
    if puntaje < umbral:
        return DESCARTADA, f"puntaje {puntaje} < {umbral}"
    if media:
        return VENTANA, "remoto + media jornada + buen puntaje"
    if jornada.get("tipo") == filtro.COMPLETA and not acepta_completa:
        return DESCARTADA, "jornada completa (el perfil no la acepta)"
    if ventana_jornada_completa:
        return VENTANA, "remoto + buen puntaje (ventana también para jornada completa)"
    return LISTA, "remoto + buen puntaje, sin media jornada"
