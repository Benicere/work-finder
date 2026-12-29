"""Generación de cover letters y mensajes para reclutadores con IA.

Todo el resumen del CV se construye desde config/profile.yaml (CV_PROFILE);
no hay datos del candidato hardcodeados, así que cambiar de persona es solo
editar el YAML (igual que en el resto del sistema).
"""

import re

from config.profile import CV_PROFILE
from src.ai import complete
from src.logging_config import get_logger

log = get_logger("generator")

# Resumen del CV armado 100% desde el perfil (educación e idiomas incluidos):
# antes estaban hardcodeados "UAI/Harvard/Inglés" y rompían el de-hardcode.
_education = "; ".join(f"{e['title']} ({e['institution']})" for e in CV_PROFILE["education"])
_languages = ", ".join(f"{lang}: {level}" for lang, level in CV_PROFILE["languages"].items())
_CV_SUMMARY = (
    f"Candidato: {CV_PROFILE['name']} | "
    f"Skills: {', '.join(CV_PROFILE['skills'][:12])} | "
    f"Experiencia: {'; '.join(e['title'] + ' en ' + e['company'] for e in CV_PROFILE['experience'])} | "
    f"Educación: {_education} | "
    f"Idiomas: {_languages}"
)

_SYSTEM_ES = f"""Eres experto en redacción de cartas de presentación optimizadas para ATS y reclutadores con IA.
CV del candidato: {_CV_SUMMARY}

REGLAS:
- Máximo 200 palabras
- Primera línea: entusiasmo específico por el rol/empresa
- Incluí keywords del aviso naturalmente (ATS matching)
- 2-3 skills que coincidan con los requisitos
- Cierre con CTA: disponibilidad y expectativa de entrevista
- Tono profesional pero cercano. Sin clichés.
- Responde SOLO con el texto de la carta."""

_SYSTEM_EN = f"""You are an expert at writing cover letters optimized for ATS and AI-powered recruiters.
Candidate CV: {_CV_SUMMARY}

RULES:
- Maximum 200 words
- First line: specific enthusiasm for the role/company
- Include job keywords naturally (ATS matching)
- 2-3 skills that match the requirements exactly
- Close with a clear CTA: availability and interview expectation
- Professional but warm tone. No clichés.
- Respond ONLY with the letter text."""

_MSG_SYSTEM_ES = "Escribís mensajes cortos para reclutadores. Máximo 300 caracteres. Específico y personal."
_MSG_SYSTEM_EN = "You write short messages to recruiters. Maximum 300 characters. Specific and personal."


async def generate_cover_letter(job: dict, score_result: dict) -> str:
    """Genera una cover letter (<=200 palabras) en el idioma del aviso, usando
    las keywords ATS y razones de match detectadas en el scoring."""
    lang = score_result.get("language", "es")
    system = _SYSTEM_EN if lang == "en" else _SYSTEM_ES
    log.debug("Generando cover letter (lang=%s) para %s", lang, job.get("title", ""))
    keywords = ", ".join(score_result.get("ats_keywords_found", []))
    reasons = "; ".join(score_result.get("match_reasons", []))

    job_ctx = (
        f"Job: {job.get('title')} at {job.get('company')} ({job.get('location')})\n"
        f"Description:\n{job.get('description', '')[:2000]}\n"
        f"Matching keywords: {keywords}\n"
        f"Why candidate fits: {reasons}"
    )

    if lang == "en":
        prompt = f"Write a cover letter for this position:\n{job_ctx}"
    else:
        prompt = f"Escribí una carta de presentación para este puesto:\n{job_ctx}"

    return await complete(system, prompt, max_tokens=500)


async def generate_recruiter_message(job: dict, score_result: dict) -> str:
    """Genera un mensaje corto para el reclutador (<=300 caracteres) en el
    idioma del aviso, mencionando 1 skill relevante del match."""
    lang = score_result.get("language", "es")
    system = _MSG_SYSTEM_EN if lang == "en" else _MSG_SYSTEM_ES

    if lang == "en":
        prompt = (
            f"Write a short message to the recruiter to apply for '{job.get('title')}' "
            f"at {job.get('company')}. Mention 1 relevant skill from: "
            f"{', '.join(score_result.get('ats_keywords_found', [])[:3])}. "
            f"Max 300 characters."
        )
    else:
        prompt = (
            f"Escribí un mensaje breve para el reclutador para aplicar al puesto "
            f"'{job.get('title')}' en {job.get('company')}. "
            f"Mencioná 1 skill relevante de: "
            f"{', '.join(score_result.get('ats_keywords_found', [])[:3])}. "
            f"Máximo 300 caracteres."
        )

    # 300 caracteres ≈ 80-110 tokens; 200 da margen para no cortar a mitad de frase
    return await complete(system, prompt, max_tokens=200)


_NOTE_SYSTEM_ES = """Escribís notas de postulación MUY cortas para un reclutador (máximo 450 caracteres).
Perfil del candidato (lo único que podés afirmar):
{perfil}

REGLAS:
- Solo mencioná habilidades y experiencia que estén en el perfil. NO inventes años, empresas ni proyectos.
- Si el aviso pide algo que el perfil no tiene, no lo menciones.
- Nombrá 1 o 2 coincidencias concretas con el aviso y la disponibilidad para la jornada que ofrecen.
- Sin saludo genérico largo, sin firma, sin [corchetes], sin contar caracteres.
- Respondé SOLO con el texto de la nota."""

_NOTE_SYSTEM_EN = """You write VERY short application notes for a recruiter (max 450 characters).
Candidate profile (the only facts you may state):
{perfil}

RULES:
- Only mention skills and experience present in the profile. Do NOT invent years, companies or projects.
- If the posting asks for something the profile lacks, don't mention it.
- Name 1 or 2 concrete matches with the posting and availability for the offered schedule.
- No long generic greeting, no signature, no [brackets], no character counts.
- Respond ONLY with the note text."""


def clean_note(text: str, limit: int = 600) -> str:
    """Quita los vicios conocidos del modelo: meta-comentarios, comillas envolventes, placeholders."""
    t = (text or "").strip().strip('"').strip("“”").strip()
    t = re.sub(r"\(\s*\d+\s*(caracteres|characters|chars)\s*\)", "", t, flags=re.I)
    t = re.sub(r"\[[^\]]{1,40}\]", "", t)
    t = re.sub(r"[ \t]+", " ", t).strip()
    return t[:limit].rstrip()


async def generate_recruiter_note(job: dict, perfil_texto: str, match_reasons: list[str], lang: str = "es",
                                  ai_kwargs: dict | None = None) -> str:
    """Nota corta para el reclutador / campo "mensaje" de la postulación.

    `job` con los nombres del bot (title, company, description). El perfil llega ya armado por
    el llamador (sin nombre ni datos de contacto), así sirve también para una API externa.
    `ai_kwargs` se pasa tal cual a complete() (backend, ollama_model, options...): lo decide el
    guardián de recursos del radar."""
    system = (_NOTE_SYSTEM_EN if lang == "en" else _NOTE_SYSTEM_ES).format(perfil=perfil_texto)
    reasons = "; ".join(match_reasons[:3])
    ctx = (
        f"Job: {job.get('title', '')} at {job.get('company', '')}\n"
        f"Description:\n{(job.get('description') or '')[:1800]}\n"
        f"Why it matches: {reasons}"
    )
    prompt = (f"Write the note for this posting:\n{ctx}" if lang == "en"
              else f"Escribí la nota para este aviso:\n{ctx}")
    log.debug("Generando nota para reclutador (lang=%s)", lang)
    return clean_note(await complete(system, prompt, max_tokens=260, **(ai_kwargs or {})))
