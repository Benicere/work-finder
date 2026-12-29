"""Tests de la capa de validación LLM → App."""

import pytest

from src.validation import LLMValidationError, validate_score_result


def test_accepts_well_formed_response():
    """Una respuesta del LLM bien formada se valida y normaliza."""
    raw = """{
        "score": 82,
        "match_reasons": ["React", "Junior friendly"],
        "gap_reasons": ["sin TypeScript"],
        "ats_keywords_found": ["React", "Next.js"],
        "recommended": true,
        "language": "es"
    }"""
    r = validate_score_result(raw, min_fit_score=60)
    assert r.score == 82
    assert r.match_reasons == ["React", "Junior friendly"]
    assert r.language == "es"
    assert r.recommended is True


def test_score_is_coerced_to_int():
    """El score llega como string, float o '85/100' y se pasa a entero."""
    assert validate_score_result('{"score": "85"}', 60).score == 85
    assert validate_score_result('{"score": 92.7}', 60).score == 93
    assert validate_score_result('{"score": "70/100"}', 60).score == 70


def test_score_is_clamped_to_0_100():
    """Fuera de rango se recorta; null cuenta como 0."""
    assert validate_score_result('{"score": 250}', 60).score == 100  # clamp
    assert validate_score_result('{"score": -5}', 60).score == 0  # clamp
    assert validate_score_result('{"score": null}', 60).score == 0  # null -> 0


def test_reason_lists_become_str_lists():
    """match/gap/keywords se normalizan a list[str]: nulls fuera, dicts rescatados."""
    raw = """{
        "score": 50,
        "match_reasons": "una sola razón en string",
        "gap_reasons": [null, "gap real", {"reason": "gap en objeto"}],
        "ats_keywords_found": null
    }"""
    r = validate_score_result(raw, 60)
    assert r.match_reasons == ["una sola razón en string"]
    assert r.gap_reasons == ["gap real", "gap en objeto"]
    assert r.ats_keywords_found == []
    assert all(isinstance(x, str) for x in r.gap_reasons)


def test_rejects_response_without_valid_json():
    """Texto sin JSON o JSON inválido se rechaza con LLMValidationError."""
    with pytest.raises(LLMValidationError):
        validate_score_result("Lo siento, no puedo ayudarte con eso.", 60)
    with pytest.raises(LLMValidationError):
        validate_score_result('{"score": 80, esto no es json}', 60)


def test_recommended_comes_from_threshold_not_llm():
    """`recommended` lo decide el umbral del proyecto, NO el LLM."""
    # El modelo dice recommended=true pero el score está por debajo del umbral.
    r_low = validate_score_result('{"score": 40, "recommended": true}', min_fit_score=60)
    assert r_low.recommended is False
    # El modelo dice recommended=false pero el score lo supera.
    r_high = validate_score_result('{"score": 75, "recommended": false}', min_fit_score=60)
    assert r_high.recommended is True
