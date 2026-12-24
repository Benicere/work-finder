"""Tests de src/radar/ia.py: evaluación con esquema estricto, reglas duras y armado del pedido. Sin modelo."""

import pytest

from src.radar import ia, recursos
from src.radar.config import RadarConfig
from src.validation import LLMValidationError

RAW = ('Acá va: {"decision": "Aplicar", "puntaje": "84/100", "seniority": "Jr", "anios_experiencia_pedidos": "1+",'
       ' "trabajable_desde_argentina": "si", "jornada": "Part-time", "senales_estafa": null,'
       ' "motivos": [{"m": "React"}, "Next.js"], "justificacion": "Encaja.", "idioma": "english"}')


def test_validar_normaliza_la_evaluacion():
    """Tipos raros y texto alrededor del JSON se limpian antes de usarse."""
    ev = ia.validar(RAW)
    assert (ev.decision, ev.puntaje, ev.seniority, ev.anios_experiencia_pedidos) == ("aplicar", 84, "junior", 1)
    assert ev.trabajable_desde_argentina is True and ev.jornada == "media" and ev.idioma == "en"
    assert ev.motivos == ["React", "Next.js"] and ev.senales_estafa == []


def test_rechazo_aplica_reglas_duras():
    """Senior, años de más, no trabajable desde Argentina o estafa rechazan aunque el puntaje sea alto."""
    ev = ia.validar(RAW)
    assert ia.rechazo(ev, 2) is None
    assert "seniority" in ia.rechazo(ev.model_copy(update={"seniority": "senior"}), 2)
    assert "semi" in ia.rechazo(ev.model_copy(update={"seniority": "semi_senior"}), 2)
    assert "años" in ia.rechazo(ev.model_copy(update={"anios_experiencia_pedidos": 3}), 2)
    assert "Argentina" in ia.rechazo(ev.model_copy(update={"trabajable_desde_argentina": False}), 2)
    assert "estafa" in ia.rechazo(ev.model_copy(update={"senales_estafa": ["pagar curso"]}), 2)


def test_descartar_de_la_ia_no_es_rechazo_duro():
    """Que la IA no recomiende aplicar es una duda: rechazo() no la cuenta, duda() devuelve el porqué."""
    ev = ia.validar(RAW).model_copy(update={"decision": "descartar", "justificacion": "Pide Go y Kubernetes."})
    assert ia.rechazo(ev, 2) is None
    assert ia.duda(ev) == "Pide Go y Kubernetes."


def test_duda_es_none_si_la_ia_dice_aplicar():
    assert ia.duda(ia.validar(RAW)) is None


def test_duda_sin_justificacion_usa_los_faltantes():
    ev = ia.validar(RAW).model_copy(update={"decision": "descartar", "justificacion": "", "faltantes": ["Go", "título"]})
    assert ia.duda(ev) == "le falta: Go, título"


def test_prompt_no_pide_descartar_ante_la_duda_y_separa_puntaje_de_decision():
    txt = ia.prompt_evaluacion("perfil")
    assert "ante la duda" not in txt
    assert "aunque recomiendes \"descartar\"" in txt and "qué falta" in txt


def test_validar_sin_json_lanza_error():
    with pytest.raises(LLMValidationError):
        ia.validar("sin json")


# preparar() es el único lugar que decide la privacidad del perfil según el backend.

def test_preparar_arma_los_kwargs_del_plan_gpu(p, monkeypatch):
    """WF_MAX_ANIOS llega al texto para la IA y el plan del guardián pasa entero a complete()."""
    cfg = RadarConfig(max_anios=5)
    gpu = recursos.Plan(recursos.GPU, {"num_gpu": 10}, keep_alive="30s", think=False, timeout=180)
    monkeypatch.setattr(recursos, "plan_actual", lambda _c: (gpu, None))
    plan, txt, kw = ia.preparar(p, cfg)
    assert "respalda hasta 5 años" in txt and "Resumen" in txt and "proyecto de prueba" in txt
    assert kw == {"backend": "ollama", "ollama_model": cfg.modelo, "options": {"num_gpu": 10},
                  "keep_alive": "30s", "think": False, "timeout": 180}


def test_preparar_para_deepseek_saca_resumen_y_evidencia(p, monkeypatch):
    monkeypatch.setattr(recursos, "plan_actual", lambda _c: (recursos.Plan(recursos.DEEPSEEK), None))
    _, txt, kw = ia.preparar(p, RadarConfig(max_anios=5))
    assert "Resumen" not in txt and "proyecto de prueba" not in txt and kw["backend"] == "deepseek"


def test_preparar_sin_recursos_no_arma_nada(p, monkeypatch):
    monkeypatch.setattr(recursos, "plan_actual", lambda _c: (recursos.Plan(recursos.ESPERAR), None))
    assert ia.preparar(p, RadarConfig(max_anios=5))[1:] == (None, {})


def test_prompt_separa_motivos_a_favor_de_las_contras(p):
    """La ventana muestra los motivos con tilde verde: una contra ahí se lee como algo a favor."""
    texto = ia.prompt_evaluacion("perfil") + ia.ESQUEMA
    assert "motivos A FAVOR" in texto and "toda contra va en \"faltantes\"" in texto


@pytest.mark.parametrize("faltante", ["Requisito excluyente de Firebase", "Firebase is required",
                                      "Must-have: Go", "Inglés obligatorio"],
                         ids=["excluyente", "required", "must-have", "obligatorio"])
def test_faltante_excluyente_topea_el_puntaje(faltante):
    """Grupo Pose (24/12/2026): la IA listó "Firebase excluyente" como faltante y puntuó 85."""
    ev = ia.validar({"decision": "aplicar", "puntaje": 85, "faltantes": [faltante]})
    assert ev.puntaje == ia.TOPE_EXCLUYENTE


def test_faltante_deseable_no_topea_el_puntaje():
    ev = ia.validar({"decision": "aplicar", "puntaje": 85, "faltantes": ["GCP es deseable"]})
    assert ev.puntaje == 85
