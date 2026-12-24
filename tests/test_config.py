"""Tests de configuración: perfil, settings y logging."""


def test_profile_has_required_keys():
    """El perfil (config/profile.yaml) carga y expone CV_PROFILE y
    SEARCH_CONFIG con las claves mínimas que el resto del sistema asume."""
    from config.profile import CV_PROFILE, SEARCH_CONFIG

    for key in ("name", "skills", "ats_keywords", "min_fit_score", "exclude_title_keywords"):
        assert key in CV_PROFILE, f"Falta '{key}' en CV_PROFILE"
    assert isinstance(CV_PROFILE["skills"], list) and CV_PROFILE["skills"]
    assert isinstance(CV_PROFILE["min_fit_score"], int)

    for key in ("keywords", "max_jobs_per_run"):
        assert key in SEARCH_CONFIG, f"Falta '{key}' en SEARCH_CONFIG"


def test_example_env_disables_ssh_by_default():
    from dotenv import dotenv_values

    from src.settings import ROOT_DIR

    # dotenv interpreta un comentario tras un valor vacío como parte del destino.
    assert dotenv_values(ROOT_DIR / ".env.example")["WF_VPS"] == ""


def test_settings_defaults_without_env(monkeypatch):
    """Sin variables de entorno: Ollama local."""
    from src.settings import reload_settings

    monkeypatch.delenv("AI_BACKEND", raising=False)
    s = reload_settings()
    assert s.ai_backend == "ollama"  # default
    reload_settings()  # restaurar


def test_settings_normalizes_env_values(monkeypatch):
    """Settings lee el entorno una vez y normaliza lo que trae."""
    from src.settings import reload_settings

    monkeypatch.setenv("AI_BACKEND", "CLAUDE")
    s2 = reload_settings()
    assert s2.ai_backend == "claude"  # normalizado a minúscula
    reload_settings()  # restaurar


def test_logging_creates_app_log():
    """setup_logging crea logs/app.log y persiste lo que se loguea."""
    import logging

    from src.logging_config import get_logger
    from src.settings import LOG_PATH

    log = get_logger("tests")
    log.info("test marker")
    # El file handler vive en el logger raíz del proyecto; lo flusheamos.
    for h in logging.getLogger("work_finder").handlers:
        h.flush()
    assert LOG_PATH.exists(), "No se creó logs/app.log"
