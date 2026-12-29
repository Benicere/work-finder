"""Perfil para el puntaje del radar.

Fuente preferida: config/perfil_match.yaml (lo arma otro proceso; acá solo se lee).
Si no existe, se arma uno equivalente desde config/profile.yaml.
El loader es tolerante con los tipos: listas de textos o de objetos, niveles en texto o número.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from servidor.filtro import PALABRAS_MODALIDAD, coincidencias, normalizar
from src.radar.util import intercalar
from src.settings import ROOT_DIR

CONFIG_DIR = ROOT_DIR / "config"
PERFIL_MATCH = CONFIG_DIR / "perfil_match.yaml"
# Misma ruta que config/profile.py, sin importarlo: ese módulo carga y valida profile.yaml al
# importarse (y falla si no existe, justo el caso en que acá se usa perfil_match.yaml).
PROFILE = CONFIG_DIR / "profile.yaml"


@dataclass
class Habilidad:
    nombre: str
    nivel: str = ""
    peso: float = 0.6
    evidencia: str = ""


@dataclass
class Perfil:
    resumen: str = ""
    nivel_general: str = ""
    idiomas: dict[str, str] = field(default_factory=dict)
    roles_objetivo: list[str] = field(default_factory=list)
    roles_posibles: list[str] = field(default_factory=list)
    roles_descartados: list[str] = field(default_factory=list)
    habilidades: list[Habilidad] = field(default_factory=list)
    palabras_es: list[str] = field(default_factory=list)
    palabras_en: list[str] = field(default_factory=list)
    busquedas: list[str] = field(default_factory=list)
    excluir_titulo: list[str] = field(default_factory=list)
    excluir_descripcion: list[str] = field(default_factory=list)
    dealbreakers: list[str] = field(default_factory=list)
    jornada_ideal: str = ""
    acepta_jornada_completa_remota: bool = True
    umbral: int | None = None
    origen: str = ""

    @property
    def palabras(self) -> list[str]:
        return list(dict.fromkeys(self.palabras_es + self.palabras_en))

    @property
    def max_anios(self) -> int:
        """Años de experiencia que el perfil puede respaldar, según nivel_general."""
        n = normalizar(self.nivel_general)
        if not n:
            return 2
        if any(p in n for p in ("trainee", "sin experiencia", "inicial", "estudiante", "entry", "pasant")):
            return 1
        if "semi" in n or "mid" in n or "intermedio" in n:
            return 4
        if "senior" in n:
            return 8
        return 2   # junior y desconocido

    def ingles(self) -> str:
        for k, v in self.idiomas.items():
            if normalizar(k).startswith(("ingles", "english", "en")):
                return normalizar(v)
        return ""


def _textos(valor) -> list[str]:
    """Lista de strings desde: str, lista de str, lista de dicts ({nombre|texto|keywords|...})."""
    if valor is None:
        return []
    if isinstance(valor, str):
        return [valor.strip()] if valor.strip() else []
    if isinstance(valor, dict):
        return [str(x).strip() for x in valor.values() if isinstance(x, str) and x.strip()]
    salida = []
    for x in valor:
        if isinstance(x, str):
            if x.strip():
                salida.append(x.strip())
        elif isinstance(x, dict):
            for k in ("keywords", "texto", "consulta", "busqueda", "nombre", "rol", "titulo"):
                if isinstance(x.get(k), str) and x[k].strip():
                    salida.append(x[k].strip())
                    break
    return salida


def peso_nivel(nivel) -> float:
    if isinstance(nivel, (int, float)):
        n = float(nivel)
        return max(0.2, min(1.0, n / 5 if n <= 5 else n / 10))
    t = normalizar(str(nivel or ""))
    m = re.search(r"(\d+(?:\.\d+)?)\s*/\s*(\d+)", t)
    if m:
        return max(0.2, min(1.0, float(m.group(1)) / float(m.group(2))))
    if any(p in t for p in ("experto", "avanzad", "alto", "solido", "fuerte", "expert", "advanced", "strong")):
        return 1.0
    if any(p in t for p in ("intermedi", "medio", "intermediate", "bueno", "comodo")):
        return 0.7
    if any(p in t for p in ("basic", "inicial", "aprendiendo", "nocion", "bajo", "beginner", "learning")):
        return 0.4
    return 0.6


def _habilidades(valor) -> list[Habilidad]:
    salida = []
    for h in valor or []:
        if isinstance(h, str):
            salida.append(Habilidad(h.strip()))
        elif isinstance(h, dict) and h.get("nombre"):
            salida.append(Habilidad(str(h["nombre"]).strip(), str(h.get("nivel") or ""),
                                    peso_nivel(h.get("nivel")), str(h.get("evidencia") or "")))
    return [h for h in salida if h.nombre]


def _idiomas(valor) -> dict[str, str]:
    if isinstance(valor, dict):
        return {str(k): str(v) for k, v in valor.items()}
    salida = {}
    for x in valor or []:
        if isinstance(x, dict):
            nombre = x.get("idioma") or x.get("nombre") or x.get("lengua")
            if nombre:
                salida[str(nombre)] = str(x.get("nivel") or "")
        elif isinstance(x, str) and ":" in x:
            k, v = x.split(":", 1)
            salida[k.strip()] = v.strip()
    return salida


def desde_perfil_match(datos: dict, origen: str = "") -> Perfil:
    pref = datos.get("preferencias") or {}
    palabras = datos.get("palabras_clave") or {}
    if isinstance(palabras, list):
        palabras = {"es": palabras, "en": []}
    acepta = pref.get("acepta_jornada_completa_remota", True)
    if isinstance(acepta, str):
        acepta = normalizar(acepta) not in ("no", "false", "0", "nunca")
    umbral = datos.get("umbral")
    return Perfil(
        resumen=str(datos.get("resumen") or "").strip(),
        nivel_general=str(datos.get("nivel_general") or "").strip(),
        idiomas=_idiomas(datos.get("idiomas")),
        roles_objetivo=_textos(datos.get("roles_objetivo")),
        roles_posibles=_textos(datos.get("roles_posibles_con_esfuerzo")),
        roles_descartados=_textos(datos.get("roles_descartados")),
        habilidades=_habilidades(datos.get("habilidades")),
        palabras_es=_textos(palabras.get("es")),
        palabras_en=_textos(palabras.get("en")),
        busquedas=_textos(datos.get("busquedas_sugeridas")),
        excluir_titulo=_textos(datos.get("excluir_titulo")),
        excluir_descripcion=_textos(datos.get("excluir_descripcion")),
        dealbreakers=_textos(datos.get("dealbreakers")),
        jornada_ideal=str(pref.get("jornada_ideal") or ""),
        acepta_jornada_completa_remota=bool(acepta),
        umbral=int(umbral) if isinstance(umbral, (int, float)) else None,
        origen=origen,
    )


def desde_profile(datos: dict, origen: str = "") -> Perfil:
    cv = datos.get("cv_profile") or {}
    busq = datos.get("search_config") or {}
    return Perfil(
        resumen=str(cv.get("summary") or "").strip(),
        nivel_general="junior",
        idiomas=_idiomas(cv.get("languages")),
        roles_objetivo=_textos(cv.get("roles_target")),
        habilidades=_habilidades(cv.get("skills")),
        palabras_en=_textos(cv.get("ats_keywords")),
        busquedas=_textos(busq.get("keywords")),
        excluir_titulo=_textos(cv.get("exclude_title_keywords")),
        excluir_descripcion=_textos(cv.get("exclude_description_keywords")),
        umbral=cv.get("min_fit_score") if isinstance(cv.get("min_fit_score"), int) else None,
        origen=origen,
    )


def _con_areas(perfil: Perfil) -> Perfil:
    """Amplía el perfil local en memoria. El archivo personal lo regenera otro proceso."""
    with (CONFIG_DIR / "areas_radar.yaml").open(encoding="utf-8") as fh:
        cobertura = yaml.safe_load(fh)
    areas = cobertura["areas"]
    # Una consulta por área antes de repetir. Los nueve roles principales
    # van primero porque texto_para_ia incluye hasta quince.
    busquedas = intercalar(a["consultas"] for a in areas.values())
    variantes = [v for a in areas.values() for v in a["variantes"]]
    excluir = cobertura["excluir_titulo"]
    perfil.busquedas = list(dict.fromkeys([*busquedas, *perfil.busquedas]))
    perfil.roles_objetivo = list(dict.fromkeys([*areas, *perfil.roles_objetivo, *variantes]))
    perfil.excluir_titulo = list(dict.fromkeys(perfil.excluir_titulo + excluir))
    perfil.roles_posibles = [r for r in perfil.roles_posibles if not coincidencias(r, excluir)]
    return perfil


def _sin_modalidad(perfil: Perfil) -> Perfil:
    """Quita de las exclusiones y los dealbreakers las palabras sueltas de modalidad ("híbrido",
    "on-site", "relocation required"). La modalidad la decide una sola regla, filtro.compatible_argentina
    (híbrido de hasta 2 días en Argentina, mudanza a ciertos países): con esas palabras en el perfil,
    cualquier aviso que dijera "hybrid" se descartaría antes de llegar a ella. El archivo no se toca."""
    def fuera(lista: list[str]) -> list[str]:
        return [x for x in lista if normalizar(x) not in PALABRAS_MODALIDAD]
    perfil.excluir_descripcion = fuera(perfil.excluir_descripcion)
    perfil.dealbreakers = fuera(perfil.dealbreakers)
    return perfil


def cargar(ruta: str | Path | None = None) -> Perfil:
    """perfil_match.yaml -> profile.yaml. WF_PERFIL permite apuntar a otro archivo."""
    ruta = ruta or os.getenv("WF_PERFIL") or None
    candidatos = [Path(ruta)] if ruta else [PERFIL_MATCH, PROFILE]
    for p in candidatos:
        if not p.exists():
            continue
        with p.open(encoding="utf-8") as fh:
            datos = yaml.safe_load(fh) or {}
        lector = desde_profile if "cv_profile" in datos else desde_perfil_match
        perfil = _sin_modalidad(lector(datos, str(p)))
        return perfil if ruta else _con_areas(perfil)
    raise FileNotFoundError(
        "No hay perfil: falta config/perfil_match.yaml y config/profile.yaml "
        "(copiá config/profile.example.yaml como profile.yaml)."
    )


def texto_para_ia(p: Perfil, privado: bool = True, max_anios: int | None = None) -> str:
    """Perfil en texto para el modelo. Nunca lleva nombre ni contacto (el esquema no los tiene).
    Con privado=False (API externa) tampoco va el resumen libre ni la evidencia de cada habilidad.
    `max_anios`: el tope efectivo (WF_MAX_ANIOS si está); por defecto, lo que respalda el perfil."""
    max_anios = p.max_anios if max_anios is None else max_anios
    hab = []
    for h in p.habilidades[:40]:
        linea = f"- {h.nombre}" + (f" ({h.nivel})" if h.nivel else "")
        if privado and h.evidencia:
            linea += f": {h.evidencia[:140]}"
        hab.append(linea)
    partes = [
        f"Nivel general: {p.nivel_general or 'junior'} (respalda hasta {max_anios} años de experiencia pedida)",
        "Idiomas: " + (", ".join(f"{k}: {v}" for k, v in p.idiomas.items()) or "español nativo"),
        "Roles objetivo: " + ", ".join(p.roles_objetivo[:15]),
    ]
    if p.roles_posibles:
        partes.append("Roles posibles con esfuerzo: " + ", ".join(p.roles_posibles[:10]))
    if p.roles_descartados:
        partes.append("Roles que NO quiere: " + ", ".join(p.roles_descartados[:10]))
    partes.append("Habilidades:\n" + "\n".join(hab))
    if p.dealbreakers:
        partes.append("Descartes absolutos: " + "; ".join(p.dealbreakers[:10]))
    partes.append("Vive en Argentina y no se muda: solo trabajo 100% remoto que se pueda hacer desde Argentina.")
    if p.jornada_ideal:
        partes.append(f"Jornada ideal: {p.jornada_ideal}")
    if privado and p.resumen:
        partes.insert(0, f"Resumen: {p.resumen[:800]}")
    return "\n".join(partes)
