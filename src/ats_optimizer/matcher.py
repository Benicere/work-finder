"""Matcher ATS determinístico.

El scoring por IA es no-determinista y a veces alucina las keywords. Este módulo
calcula, de forma 100% determinística y sin gastar tokens, qué keywords ATS del
perfil aparecen realmente en la descripción del aviso. Sirve para:
  - dar una señal estable (reproducible en tests),
  - corregir/complementar las ats_keywords_found que reporta el LLM,
  - medir la "cobertura ATS" de un aviso respecto al perfil.
"""

from __future__ import annotations

import re
import unicodedata


def _normalize(text: str) -> str:
    """minúsculas + sin acentos, para matchear 'Diseño' con 'diseno' y variantes."""
    text = text.lower()
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def find_keywords(text: str, keywords: list[str]) -> list[str]:
    """Devuelve las keywords del perfil presentes en `text`.

    Match por límite de palabra para no contar 'react' dentro de 'reactivo'.
    Preserva el orden y la forma original de `keywords`, sin duplicados.
    """
    if not text:
        return []
    norm_text = _normalize(text)
    found: list[str] = []
    seen: set[str] = set()
    for kw in keywords:
        norm_kw = _normalize(kw).strip()
        if not norm_kw or norm_kw in seen:
            continue
        pattern = r"\b" + re.escape(norm_kw) + r"\b"
        if re.search(pattern, norm_text):
            found.append(kw)
            seen.add(norm_kw)
    return found


def coverage(found: list[str], keywords: list[str]) -> float:
    """Proporción 0.0-1.0 de keywords del perfil cubiertas por el aviso."""
    if not keywords:
        return 0.0
    return round(len(found) / len(keywords), 3)


def merge_keywords(deterministic: list[str], llm_reported: list[str]) -> list[str]:
    """Une las keywords determinísticas (confiables) con las del LLM, sin duplicar
    (case-insensitive). Las determinísticas van primero."""
    out = list(deterministic)
    seen = {k.lower() for k in deterministic}
    for kw in llm_reported:
        if kw.lower() not in seen:
            out.append(kw)
            seen.add(kw.lower())
    return out
