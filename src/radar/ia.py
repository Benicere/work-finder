"""IA del radar: evaluación con esquema estricto, resumen del aviso y nota para el reclutador.

Cada llamada pasa primero por el guardián de recursos (recursos.plan_actual). Si el plan es
"esperar", no se llama a nada y la oferta queda en cola.
Nada de lo que devuelve el modelo se usa crudo: EvaluacionIA lo valida y normaliza, y las
reglas de rechazo (senior, más años de los que el perfil respalda, no trabajable desde
Argentina, señales de estafa) se aplican en código, no se le "piden" al modelo.
Que la IA no recomiende aplicar es una duda blanda, no un rechazo: la decide el motor con el
puntaje final (ver duda() y Motor.decidir).
"""
from __future__ import annotations

import asyncio
import re
import textwrap
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from servidor import filtro
from src.radar import recursos
from src.radar.config import RadarConfig
from src.radar.perfil import Perfil, texto_para_ia
from src.validation import as_str_list, coerce_score, validate_llm

# Requisito obligatorio que el perfil no tiene (en un faltante): el puntaje no pasa de TOPE_EXCLUYENTE.
# 60 queda bajo WF_UMBRAL (72) y sobre WF_UMBRAL_DUDA (55): la oferta va a la lista, sin ventana.
TOPE_EXCLUYENTE = 60
_EXCLUYENTE = re.compile(r"excluyente|obligatori|mandatory|required|must[- ]have", re.I)


class EvaluacionIA(BaseModel):
    decision: str = "descartar"
    puntaje: int = Field(default=0, ge=0, le=100)
    seniority: str = "no_especifica"
    anios_experiencia_pedidos: int | None = None
    trabajable_desde_argentina: bool | None = None
    jornada: str = "desconocida"
    senales_estafa: list[str] = Field(default_factory=list)
    motivos: list[str] = Field(default_factory=list)
    faltantes: list[str] = Field(default_factory=list)
    justificacion: str = ""
    idioma: str = "es"

    @field_validator("decision", mode="before")
    @classmethod
    def _decision(cls, v: Any) -> str:
        t = str(v or "").strip().lower()
        return "aplicar" if t in ("aplicar", "apply", "si", "sí", "yes", "true", "postular") else "descartar"

    @field_validator("puntaje", mode="before")
    @classmethod
    def _puntaje(cls, v: Any) -> int:
        return coerce_score(v)

    @field_validator("seniority", mode="before")
    @classmethod
    def _seniority(cls, v: Any) -> str:
        t = str(v or "").strip().lower().replace("-", "_").replace(" ", "_")
        if "semi" in t or t in ("mid", "mid_level", "ssr"):
            return "semi_senior"
        if t in ("jr", "jr.", "entry", "entry_level"):
            return "junior"
        if t in ("sr", "sr."):
            return "senior"
        for k in ("trainee", "junior", "senior"):
            if k in t:
                return k
        if t in ("lead", "principal", "staff", "manager", "expert"):
            return "senior"
        return "no_especifica"

    @field_validator("anios_experiencia_pedidos", mode="before")
    @classmethod
    def _anios(cls, v: Any) -> int | None:
        try:
            return int(float(str(v).strip("+ "))) if v not in (None, "", "null") else None
        except (TypeError, ValueError):
            return None

    @field_validator("trabajable_desde_argentina", mode="before")
    @classmethod
    def _bool(cls, v: Any) -> bool | None:
        if isinstance(v, bool) or v is None:
            return v
        t = str(v).strip().lower()
        return True if t in ("true", "si", "sí", "yes") else False if t in ("false", "no") else None

    @field_validator("jornada", mode="before")
    @classmethod
    def _jornada(cls, v: Any) -> str:
        t = str(v or "").lower()
        return "media" if ("media" in t or "part" in t) else "completa" if ("complet" in t or "full" in t) \
            else "desconocida"

    @field_validator("senales_estafa", "motivos", "faltantes", mode="before")
    @classmethod
    def _listas(cls, v: Any) -> list[str]:
        return as_str_list(v)[:5]

    @field_validator("justificacion", mode="before")
    @classmethod
    def _texto(cls, v: Any) -> str:
        return str(v or "").strip()[:600]

    @field_validator("idioma", mode="before")
    @classmethod
    def _idioma(cls, v: Any) -> str:
        return "en" if str(v or "").lower().startswith("en") else "es"

    @model_validator(mode="after")
    def _tope_por_excluyente(self) -> EvaluacionIA:
        """Un requisito excluyente que falta deja el puntaje en TOPE_EXCLUYENTE o menos.

        Está en código y no solo en el prompt: el 24/12/2026 qwen3.5:9b listó "Firebase
        excluyente" entre los faltantes de una oferta y le puso 85 igual."""
        if any(_EXCLUYENTE.search(f) for f in self.faltantes):
            self.puntaje = min(self.puntaje, TOPE_EXCLUYENTE)
        return self


ESQUEMA = """{
  "decision": "aplicar" | "descartar",
  "puntaje": 0-100,
  "seniority": "trainee" | "junior" | "semi_senior" | "senior" | "no_especifica",
  "anios_experiencia_pedidos": número o null,
  "trabajable_desde_argentina": true | false | null,
  "jornada": "media" | "completa" | "desconocida",
  "senales_estafa": ["..."],
  "motivos": ["2 o 3 motivos A FAVOR: por qué encaja (lo que pide y el perfil respalda). CORTOS (máx. 12 palabras cada uno), en español"],
  "faltantes": ["las contras: lo que pide y el perfil no respalda, o lo que no coincide con lo que busca (jornada, modalidad)"],
  "justificacion": "una o dos oraciones, en español",
  "idioma": "es" | "en"   (idioma del aviso)
}"""


def prompt_evaluacion(perfil_txt: str) -> str:
    return f"""Sos un reclutador técnico exigente. Decidís si vale la pena que este candidato se postule YA.

PERFIL DEL CANDIDATO:
{perfil_txt}

El candidato vive en Argentina. "trabajable_desde_argentina" es true si el puesto es remoto desde
Argentina, si es híbrido con hasta {filtro.MAX_DIAS_OFICINA} días de oficina por semana y la oficina está en
Argentina, o si ofrece mudanza (relocation o visa) a uno de estos países: {", ".join(filtro.PAISES_MUDANZA)}.
Es false si pide más días de oficina, presencialidad en Argentina o mudanza a otro país.

Reglas:
- "descartar" si el aviso es senior/lead, si pide más años de experiencia de los que el perfil respalda,
  si no es trabajable desde Argentina (definición de arriba), si tiene señales de estafa (pagar para empezar,
  contacto solo por Telegram/WhatsApp, sueldos irreales) o si las tareas no coinciden con lo que sabe.
- No inventes experiencia ni habilidades que el perfil no tenga.
- "motivos" lleva SOLO razones a favor; toda contra va en "faltantes", nunca en "motivos". El candidato
  ve los motivos con un tilde verde: una contra ahí se lee como algo a favor.
- Un requisito obligatorio o excluyente ("excluyente", "required", "must have") que el perfil no tiene
  deja el puntaje en {TOPE_EXCLUYENTE} o menos.
- "puntaje" mide el encaje real (habilidades pedidas vs. las que tiene y su nivel), y es independiente
  de "decision": aunque recomiendes "descartar", poné el puntaje que corresponde al encaje, no uno bajo
  para justificar la decisión.
- "justificacion" dice concretamente qué falta o qué no encaja (p. ej. "pide Go y Kubernetes, que el
  perfil no tiene"), no frases genéricas como "no encaja con el perfil".

Respondé SOLO con un JSON válido con exactamente esta estructura:
{ESQUEMA}"""


def texto_oferta(o: dict, tope: int = 3500) -> str:
    ubic = o.get("ubicacion")
    if isinstance(ubic, list):
        ubic = ", ".join(ubic[:8]) or "sin restricción"
    return (f"TÍTULO: {o.get('titulo', '')}\nEMPRESA: {o.get('empresa', '')}\n"
            f"UBICACIÓN/RESTRICCIÓN: {ubic or 'sin restricción'}\nTIPO (fuente): {o.get('tipo_fuente') or '-'}\n"
            f"DESCRIPCIÓN:\n{(o.get('descripcion') or '')[:tope]}")


def validar(raw: str | dict) -> EvaluacionIA:
    return validate_llm(raw, EvaluacionIA)


def rechazo(ev: EvaluacionIA, max_anios: int) -> str | None:
    """Reglas duras sobre la evaluación validada (no dependen de que el modelo las respete).

    Si alguna se cumple, la oferta se descarta sin importar el puntaje. Que la IA no recomiende
    aplicar NO está acá: es un juicio blando (ver duda())."""
    if ev.senales_estafa:
        return f"señales de estafa: {ev.senales_estafa[0]}"
    if ev.trabajable_desde_argentina is False:
        return "no se puede hacer desde Argentina"
    if ev.seniority == "senior" or (ev.seniority == "semi_senior" and max_anios < 3):
        return f"seniority {ev.seniority.replace('_', ' ')}"
    if ev.anios_experiencia_pedidos is not None and ev.anios_experiencia_pedidos > max_anios:
        return f"pide {ev.anios_experiencia_pedidos} años de experiencia"
    return None


def duda(ev: EvaluacionIA) -> str | None:
    """Duda blanda: la IA no recomienda aplicar, sin ninguna regla dura. Devuelve el porqué recortado
    (para mostrarlo) o None si la IA dice "aplicar".

    No descarta por sí sola: el motor la manda a la lista si el puntaje final llega a WF_UMBRAL_DUDA,
    porque un "descartar" del modelo es una opinión y el usuario merece ver las razonables."""
    if ev.decision == "aplicar":
        return None
    if ev.justificacion:
        return ev.justificacion[:160]
    return ("le falta: " + ", ".join(ev.faltantes))[:160] if ev.faltantes else "sin justificación"


def preparar(perfil: Perfil, cfg: RadarConfig) -> tuple[recursos.Plan, str | None, dict]:
    """Guardián -> (plan, perfil en texto, kwargs para src.ai.complete). Con ESPERAR: (plan, None, {}).

    La regla de privacidad vive solo acá: a una API externa (DeepSeek) no van el resumen libre
    ni la evidencia de cada habilidad."""
    p, _ = recursos.plan_actual(cfg)
    if p.modo == recursos.ESPERAR:
        return p, None, {}
    perfil_txt = texto_para_ia(perfil, privado=p.modo != recursos.DEEPSEEK, max_anios=cfg.max_anios_de(perfil))
    return p, perfil_txt, {"backend": p.backend, "ollama_model": cfg.modelo, "options": p.options,
                           "keep_alive": p.keep_alive, "think": p.think, "timeout": p.timeout}


def evaluar(oferta: dict, perfil: Perfil, cfg: RadarConfig) -> tuple[EvaluacionIA | None, recursos.Plan]:
    """Evalúa con la IA si el guardián lo permite. (None, plan) si hay que esperar."""
    from src.ai import complete

    p, perfil_txt, ai = preparar(perfil, cfg)
    if perfil_txt is None:
        return None, p
    raw = asyncio.run(complete(prompt_evaluacion(perfil_txt), f"Evaluá este aviso:\n{texto_oferta(oferta)}",
                               max_tokens=700, json_mode=True, **ai))
    return validar(raw), p


# --- resumen en español -------------------------------------------------------------------

REVISAR = "revisalo en el aviso"     # hay un dato, pero el resumen de la IA no es confiable
_NO_FIGURA = re.compile(r"(?:no (?:figura|especific|menciona|indica|informa|se (?:especific|menciona|indica|informa))"
                        r"|sin especificar|null$|none$|n/?a$|-*$)", re.I)
_PM = re.compile(r"(\d{1,2})(?::\d{2})?\s*p\.?\s?m\b", re.I)
_MONTO = re.compile(r"(?:[$€£]|\b(?:usd|ars|eur|gbp)\b)\s*\d|\d\s*(?:usd|ars|eur|gbp)\b", re.I)
_EN_LETRAS = {p: str(n) for n, ps in {
    1: "one un una uno", 2: "two dos", 3: "three tres", 4: "four cuatro", 5: "five cinco", 6: "six seis",
    7: "seven siete", 8: "eight ocho", 9: "nine nueve", 10: "ten diez", 11: "eleven once", 12: "twelve doce",
    20: "twenty veinte", 30: "thirty treinta", 40: "forty cuarenta"}.items() for p in ps.split()}


class ResumenIA(BaseModel):
    """Lo que se necesita para decidir sin leer el aviso entero. Vacío = no figura."""
    tareas: str = ""
    horario: str = ""
    contrato: str = ""
    sueldo: str = ""

    @field_validator("*", mode="before")
    @classmethod
    def _texto(cls, v: Any) -> str:
        t = textwrap.shorten("; ".join(as_str_list(v)), 220, placeholder="…")
        for crudo, jornada in (("part", "media jornada"), ("full", "jornada completa")):   # copia el TIPO de la fuente
            t = re.sub(rf"\b{crudo}[-_ ]time\b", jornada, t, flags=re.I)
        return "" if _NO_FIGURA.match(t) else t


PROMPT_RESUMEN = """Resumís avisos de trabajo en español rioplatense para alguien que decide si se postula.

Reglas:
- Usá SOLO lo que dice el aviso. Si un dato no figura, dejá "". No supongas ni completes con lo habitual.
- "tareas": una sola oración, máximo 25 palabras, con lo que haría la persona en el día a día. No describas a la
  empresa ni enumeres requisitos.
- "horario": días, turnos y horas, con la zona horaria del aviso. Copiá las horas tal cual, sin convertirlas.
- "contrato": tipo y duración (relación de dependencia, contratado independiente, plazo fijo, pasantía), solo si
  el aviso los nombra. Que sea jornada completa no dice qué tipo de contrato es: en ese caso, "".
- "sueldo": monto, moneda y período, tal cual. Sin un monto, "".
- Escribí en español aunque el aviso esté en otro idioma; no traduzcas nombres de tecnologías ni de empresas.

Respondé SOLO con un JSON válido con exactamente esta estructura:
{"tareas": "...", "horario": "...", "contrato": "...", "sueldo": "..."}"""


def _numeros(texto: str) -> set[str]:
    t = re.sub(r"(?<=\d)[.,](?=\d{3}(?!\d))", "", texto.lower())     # 230,000 = 230.000 = 230000
    return {str(int(n)) for n in re.findall(r"\d+", t)} | {_EN_LETRAS[p] for p in re.findall(r"[a-z]+", t) if p in _EN_LETRAS}


def _horas_pm(texto: str) -> set[str]:
    """"2PM" también habilita "14": el modelo escribe las horas en formato de 24."""
    return {str(int(h) % 12 + 12) for h in _PM.findall(texto)}


def comprobar_resumen(r: ResumenIA, aviso: str) -> ResumenIA:
    """Un número que no está en el aviso es un invento o una conversión del modelo: ese dato no se
    muestra. Tampoco se dice que no hay sueldo si el aviso nombra un monto."""
    hay = _numeros(aviso) | _horas_pm(aviso) | {"0", "1"}     # "9:00" donde el aviso dice "9 am"; "un contrato"
    campos = {k: REVISAR if v and not _numeros(v) <= hay else v for k, v in r.model_dump().items()}
    if campos["tareas"] == REVISAR:
        campos["tareas"] = ""
    if not campos["sueldo"] and _MONTO.search(aviso):
        campos["sueldo"] = REVISAR
    return ResumenIA(**campos)


def resumir(oferta: dict, perfil: Perfil, cfg: RadarConfig) -> tuple[dict | None, recursos.Plan]:
    """Resumen del aviso en español, sin el perfil: lo que importa es qué ofrecen, no si encaja."""
    from src.ai import complete

    p, perfil_txt, ai = preparar(perfil, cfg)
    if perfil_txt is None:
        return None, p
    aviso = texto_oferta(oferta, tope=8000)     # entero: el sueldo y el horario suelen ir al final
    raw = asyncio.run(complete(PROMPT_RESUMEN, f"Resumí este aviso:\n{aviso}", max_tokens=350, json_mode=True, **ai))
    return comprobar_resumen(validate_llm(raw, ResumenIA), aviso).model_dump(), p


def generar_mensaje(oferta: dict, perfil: Perfil, cfg: RadarConfig, motivos: list[str],
                    idioma: str = "es") -> tuple[str | None, recursos.Plan]:
    """Nota corta para el reclutador (generador existente, sin inventar experiencia)."""
    from src.generator.cover_letter import generate_recruiter_note

    p, perfil_txt, ai = preparar(perfil, cfg)
    if perfil_txt is None:
        return None, p
    # El generador usa los nombres del bot clásico (title/company/description).
    job = {"title": oferta.get("titulo", ""), "company": oferta.get("empresa", ""),
           "description": oferta.get("descripcion") or ""}
    texto = asyncio.run(generate_recruiter_note(job, perfil_txt, motivos, idioma, ai_kwargs=ai))
    return texto, p
