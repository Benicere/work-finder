from config.profile import CV_PROFILE
from src.ai import complete
from src.ats_optimizer import find_keywords, merge_keywords
from src.logging_config import get_logger
from src.validation import ScoreResult, validate_score_result

log = get_logger("scorer")

_CV_TEXT = f"""
NOMBRE: {CV_PROFILE['name']}
UBICACIÓN: {CV_PROFILE['location']}
RESUMEN: {CV_PROFILE['summary']}
ROLES QUE BUSCA: {', '.join(CV_PROFILE['roles_target'])}
SKILLS: {', '.join(CV_PROFILE['skills'])}
EXPERIENCIA: {'; '.join(e['title'] + ' en ' + e['company'] for e in CV_PROFILE['experience'])}
EDUCACIÓN: {'; '.join(e['title'] + ' (' + e['institution'] + ')' for e in CV_PROFILE['education'])}
IDIOMAS: {', '.join(f"{k}: {v}" for k, v in CV_PROFILE['languages'].items())}
KEYWORDS ATS: {', '.join(CV_PROFILE['ats_keywords'])}
"""

_SYSTEM_PROMPT = f"""Eres un experto en recursos humanos y ATS (Applicant Tracking Systems).
Evalúa qué tan bien encaja un candidato con una oferta de empleo.

CV DEL CANDIDATO:
{_CV_TEXT}

Responde SIEMPRE con un JSON válido con exactamente esta estructura:
{{
  "score": <número 0-100>,
  "match_reasons": ["razón 1", "razón 2"],
  "gap_reasons": ["gap 1", "gap 2"],
  "ats_keywords_found": ["keyword1", "keyword2"],
  "recommended": <true|false>,
  "language": "<es|en>"
}}
Solo JSON, sin texto extra."""


def _excluded_by_filters(job: dict) -> str | None:
    """Devuelve la keyword de exclusión que matchea, o None si el aviso pasa el filtro."""
    title = job.get("title", "").lower()
    for kw in CV_PROFILE.get("exclude_title_keywords", []):
        if kw.lower() in title:
            return kw
    description = job.get("description", "").lower()
    for kw in CV_PROFILE.get("exclude_description_keywords", []):
        if kw.lower() in description:
            return kw
    return None


def _augment_with_ats(result: ScoreResult, job: dict) -> ScoreResult:
    """Complementa las keywords del LLM con el match determinístico contra la descripción."""
    deterministic = find_keywords(job.get("description", ""), CV_PROFILE.get("ats_keywords", []))
    result.ats_keywords_found = merge_keywords(deterministic, result.ats_keywords_found)
    return result


async def score_job(job: dict) -> dict:
    # Filtro barato antes de gastar una llamada de IA
    excluded = _excluded_by_filters(job)
    if excluded:
        log.info("Excluido por filtro '%s': %s", excluded, job.get("title", ""))
        return ScoreResult(
            score=0,
            gap_reasons=[f"Excluido por filtro: '{excluded}'"],
            recommended=False,
            language="es",
        ).to_dict()

    job_text = (
        f"TÍTULO: {job.get('title', '')}\n"
        f"EMPRESA: {job.get('company', '')}\n"
        f"UBICACIÓN: {job.get('location', '')}\n"
        f"DESCRIPCIÓN:\n{job.get('description', '')[:3000]}"
    )
    raw = await complete(
        _SYSTEM_PROMPT,
        f"Evalúa este empleo:\n{job_text}",
        max_tokens=600,
        json_mode=True,
    )

    # Toda salida del LLM pasa por la capa de validación antes de usarse.
    result = validate_score_result(raw, min_fit_score=CV_PROFILE["min_fit_score"])
    result = _augment_with_ats(result, job)
    log.debug("Score %s para %s", result.score, job.get("title", ""))
    return result.to_dict()
