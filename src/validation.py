"""Capa de validación entre la IA y el resto del sistema.

    LLM  →  validation.py  →  Aplicación

Ningún dato generado por el modelo se usa sin pasar por acá. El modelo puede
devolver basura (score como string, listas con objetos raros, nulls, idiomas
inventados, texto antes/después del JSON); esta capa lo normaliza a un
ScoreResult estricto o falla con un error claro.
"""

from __future__ import annotations

import json
from typing import Any, TypeVar

from pydantic import BaseModel, Field, ValidationError, field_validator

M = TypeVar("M", bound=BaseModel)


class LLMValidationError(ValueError):
    """La respuesta del LLM no pudo convertirse en el modelo esperado (ScoreResult, EvaluacionIA...)."""


def as_str_list(value: Any) -> list[str]:
    """Convierte cualquier cosa en una lista de strings limpia.

    - None -> []
    - "texto" -> ["texto"]
    - [{"reason": "x"}] -> ["x"] (rescata strings de dicts)
    - filtra vacíos y elementos no representables como texto
    """
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []

    out: list[str] = []
    for item in value:
        if isinstance(item, str):
            text = item.strip()
        elif isinstance(item, dict):
            # algunos modelos devuelven [{"reason": "..."}] en vez de ["..."]
            text = " ".join(str(v).strip() for v in item.values() if v)
        elif item is None:
            continue
        else:
            text = str(item).strip()
        if text:
            out.append(text)
    return out


def coerce_score(v: Any) -> int:
    """Puntaje 0-100 desde 85, "85", 85.0 o "85/100"; null o basura -> 0; se clampa."""
    if v is None:
        return 0
    if isinstance(v, str):
        v = v.split("/")[0].strip()
    try:
        n = int(round(float(v)))
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, n))


class ScoreResult(BaseModel):
    """Resultado de scoring validado y normalizado."""

    score: int = Field(ge=0, le=100)
    match_reasons: list[str] = Field(default_factory=list)
    gap_reasons: list[str] = Field(default_factory=list)
    ats_keywords_found: list[str] = Field(default_factory=list)
    recommended: bool = False
    language: str = "es"

    @field_validator("score", mode="before")
    @classmethod
    def _coerce_score(cls, v: Any) -> int:
        return coerce_score(v)

    @field_validator("match_reasons", "gap_reasons", "ats_keywords_found", mode="before")
    @classmethod
    def _coerce_lists(cls, v: Any) -> list[str]:
        return as_str_list(v)

    @field_validator("language", mode="before")
    @classmethod
    def _coerce_language(cls, v: Any) -> str:
        return v if v in ("es", "en") else "es"

    def to_dict(self) -> dict:
        return self.model_dump()


def extract_json(raw: str) -> dict:
    """Aísla el primer objeto JSON {...} del texto del modelo."""
    start = raw.find("{")
    end = raw.rfind("}") + 1
    if start == -1 or end == 0:
        raise LLMValidationError("La respuesta del LLM no contiene un objeto JSON.")
    try:
        parsed = json.loads(raw[start:end])
    except json.JSONDecodeError as e:
        raise LLMValidationError(f"JSON inválido en la respuesta del LLM: {e}") from e
    if not isinstance(parsed, dict):
        raise LLMValidationError("El JSON del LLM no es un objeto.")
    return parsed


# Nombres viejos (privados), por si algún módulo o test los sigue importando.
_as_str_list = as_str_list
_extract_json_block = extract_json


def validate_llm(raw: str | dict, model: type[M]) -> M:
    """Texto crudo del LLM (o un dict ya parseado) -> instancia validada de `model`.
    Cualquier problema sale como LLMValidationError."""
    data = extract_json(raw) if isinstance(raw, str) else raw
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise LLMValidationError(f"Estructura inesperada del LLM ({model.__name__}): {e}") from e


def validate_score_result(raw: str | dict, min_fit_score: int) -> ScoreResult:
    """Punto de entrada de la capa. Recibe texto crudo del LLM (o un dict ya parseado),
    valida estrictamente y recalcula `recommended` con el umbral del proyecto
    (nunca se confía en el `recommended` que diga el modelo)."""
    result = validate_llm(raw, ScoreResult)
    result.recommended = result.score >= min_fit_score
    return result
