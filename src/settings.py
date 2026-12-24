"""Configuración centralizada del proyecto.

Antes cada módulo leía os.getenv(...) a nivel de import, lo que "congelaba"
la configuración en el momento de importar y la dispersaba por el código.
Acá toda la lectura de entorno ocurre en un solo lugar, detrás de get_settings(),
que cachea el resultado pero permite recargarlo (útil en tests).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Raíz del proyecto: .../work_finder
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
EXPORTS_DIR = ROOT_DIR / "exports"
# WORK_FINDER_LOG_DIR solo lo usan los tests (tests/conftest.py) para no escribir en el log real.
LOG_DIR = Path(os.getenv("WORK_FINDER_LOG_DIR") or ROOT_DIR / "logs")
DB_PATH = DATA_DIR / "jobs.db"
LOG_PATH = LOG_DIR / "app.log"


@dataclass(frozen=True)
class Settings:
    """Snapshot inmutable de la configuración de entorno."""

    ai_backend: str = "ollama"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    claude_model: str = "claude-haiku-4-5-20251001"
    log_level: str = "INFO"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            ai_backend=os.getenv("AI_BACKEND", "ollama").lower(),
            ollama_url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen3:8b"),
            claude_model=os.getenv("CLAUDE_MODEL", "claude-haiku-4-5-20251001"),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", "").strip(),
            deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        )


_settings: Settings | None = None


def get_settings() -> Settings:
    """Devuelve la configuración cacheada (la lee del entorno la primera vez)."""
    global _settings
    if _settings is None:
        _settings = Settings.from_env()
    return _settings


def reload_settings() -> Settings:
    """Fuerza una relectura del entorno. Pensado para tests."""
    global _settings
    _settings = Settings.from_env()
    return _settings
