"""Configuración común de los tests.

El log de los tests va a un directorio temporal, no a logs/app.log (el de las corridas reales).
Se fija acá, a nivel de módulo, porque src.settings lee WORK_FINDER_LOG_DIR al importarse y
pytest carga este archivo antes que los tests.
"""
import os
import tempfile

os.environ.setdefault("WORK_FINDER_LOG_DIR", tempfile.mkdtemp(prefix="work_finder_tests_logs_"))

import pytest  # noqa: E402  (después de fijar WORK_FINDER_LOG_DIR)


@pytest.fixture
def p():
    """Perfil ficticio del radar (fixtures/perfil_match_prueba.yaml)."""
    from radar_comun import PERFIL

    from src.radar import perfil

    return perfil.cargar(PERFIL)


@pytest.fixture
def motor(tmp_path, p, monkeypatch):
    """Motor del radar con base temporal, IA falsa, sin partida y sin abrir la ventana."""
    from radar_comun import IAFalsa

    from src.radar import recursos, ventana
    from src.radar.almacen import Almacen
    from src.radar.config import RadarConfig
    from src.radar.motor import Motor

    monkeypatch.setattr(recursos, "partida_en_curso", lambda _j: False)
    monkeypatch.setattr(ventana, "lanzar", lambda _d: None)
    cfg = RadarConfig(datos=tmp_path, tope_ventanas_dia=2)
    return Motor(cfg, p, Almacen(tmp_path / "radar.db"), ia_mod=IAFalsa())
