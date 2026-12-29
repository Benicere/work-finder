"""Configuración compartida de los tests.

Su sola presencia en la raíz hace que pytest inserte el directorio del proyecto
en sys.path, de modo que `import src...` y `import config...` funcionen.
"""

import pytest


@pytest.fixture
def temp_db(monkeypatch, tmp_path):
    """Apunta la base de datos a un archivo temporal aislado por test."""
    import src.storage.database as db

    test_db = tmp_path / "jobs_test.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    return test_db
