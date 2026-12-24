"""Loader del perfil y la configuración de búsqueda.

Antes estos datos vivían hardcodeados como dicts de Python (con PII incluida).
Ahora se leen de config/profile.yaml para que:
  - el código no contenga datos personales,
  - cambiar de candidato sea editar un YAML, no tocar Python,
  - el perfil real quede fuera del versionado (.gitignore).

Expone CV_PROFILE y SEARCH_CONFIG con la misma forma que antes, así el resto
del código (scorer, generator, main) no necesita cambios.
"""

from __future__ import annotations

from pathlib import Path

import yaml

_CONFIG_DIR = Path(__file__).resolve().parent
_PROFILE_PATH = _CONFIG_DIR / "profile.yaml"
_EXAMPLE_PATH = _CONFIG_DIR / "profile.example.yaml"


def _load() -> dict:
    if not _PROFILE_PATH.exists():
        raise FileNotFoundError(
            f"No se encontró {_PROFILE_PATH}. "
            f"Copiá {_EXAMPLE_PATH.name} como profile.yaml y completá tus datos."
        )
    with _PROFILE_PATH.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}

    if "cv_profile" not in data or "search_config" not in data:
        raise ValueError("profile.yaml debe contener las claves 'cv_profile' y 'search_config'.")
    return data


_data = _load()

CV_PROFILE: dict = _data["cv_profile"]

SEARCH_CONFIG: dict = dict(_data["search_config"])
