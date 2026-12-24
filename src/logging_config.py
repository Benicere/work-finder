"""Logging unificado: archivo rotativo en logs/app.log + consola con rich.

Reemplaza los console.print() sueltos como mecanismo de diagnóstico.
La consola sigue siendo linda (rich) para uso interactivo, pero ahora TODO
queda persistido en logs/app.log para poder diagnosticar corridas fallidas
(incluidas las ejecuciones automáticas sin consola).
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from rich.logging import RichHandler

from src.settings import LOG_DIR, LOG_PATH, get_settings

_configured = False


def setup_logging() -> logging.Logger:
    """Configura el logger raíz del proyecto. Idempotente."""
    global _configured
    logger = logging.getLogger("work_finder")
    if _configured:
        return logger

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, get_settings().log_level, logging.INFO)
    logger.setLevel(level)
    logger.propagate = False

    # Consola: bonita, nivel configurable.
    console_handler = RichHandler(rich_tracebacks=True, show_path=False, markup=True)
    console_handler.setLevel(level)
    console_handler.setFormatter(logging.Formatter("%(message)s", datefmt="[%X]"))

    # Archivo: rotativo, siempre DEBUG para tener el detalle completo post-mortem.
    file_handler = RotatingFileHandler(
        LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
    )

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    _configured = True
    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Devuelve un logger hijo del logger del proyecto."""
    setup_logging()
    return logging.getLogger(f"work_finder.{name}" if name else "work_finder")
