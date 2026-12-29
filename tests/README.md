# Tests

> **Para:** quien mantiene · **Clase:** VIVO · **Revisado:** 29/12/2026
> **Responde:** ¿cómo se corren los tests, qué no tocan y qué cubre cada archivo?

## Cómo correrlos

```bash
uv run pytest                          # todos (o: make test)
uv run pytest tests/test_filtro.py     # un archivo
uv run pytest -k jornada               # los que tengan "jornada" en el nombre
uv run pytest --collect-only -q        # la lista de tests, sin correrlos
```

En Windows, si hay otro entorno virtual activo: `$env:VIRTUAL_ENV=$null` antes de `uv run`.
El CI (`.github/workflows/ci.yml`) corre lo mismo: `ruff check` + `pytest`.

El nombre de cada test dice qué verifica; la lista sale de la herramienta, no de un índice a mano.
Los tests del radar van en español porque su código está en español; los de `src/` (bot clásico),
en inglés.

## Qué no tocan

- **Red**: ni las bolsas de empleo, ni Telegram, ni ssh. Las respuestas son fixtures o
  funciones falsas.
- **LLM**: ni Ollama, ni DeepSeek, ni Claude. La IA del radar se reemplaza por `IAFalsa`.
- **Datos reales**: no escriben en `data/`, `logs/app.log` ni `config/`, y no leen
  `config/perfil_match.yaml` (la única lectura real es `config/profile.yaml`). Cada base es un
  archivo temporal (`tmp_path`) y el log va a una carpeta temporal (`tests/conftest.py` fija
  `WORK_FINDER_LOG_DIR` antes de que se importe `src.settings`).
- **Ventanas**: `ventana.lanzar` y la detección de partida se reemplazan; no se abre nada.

## Fixtures y datos

| Qué | Dónde | Para qué |
|---|---|---|
| `temp_db` | `conftest.py` (raíz) | `src/storage/database.py` apunta a una base temporal |
| `WORK_FINDER_LOG_DIR` | `tests/conftest.py` | el log de los tests no pisa el real |
| `fixtures/perfil_match_prueba.yaml` | perfil ficticio con el esquema de `config/perfil_match.yaml` | perfil, puntaje, IA y motor del radar |
| `fixtures/fuentes.json` | respuestas guardadas de las 6 fuentes del VPS | normalizadores y `revisar()` |
| `config/profile.yaml` | en la PC, el real (ignorado); en el CI, copia de `profile.example.yaml` | `test_config.py` verifica su forma (solo lectura) |
| `config/profile.example.yaml` | plantilla versionada | el perfil del radar sin `perfil_match.yaml` |

## Qué cubre cada archivo

| Archivo | Módulo |
|---|---|
| `test_config.py` | `config/profile.py`, `src/settings.py`, `src/logging_config.py` |
| `test_validation.py` | `src/validation.py` |
| `test_ats_matcher.py` | `src/ats_optimizer/matcher.py` |
| `test_sources.py` | `src/sources.py` (filtro por keywords, mapeo, dedup y tope, con bolsas falsas) |
| `test_scorer.py` | `src/matcher/scorer.py` (filtro previo a la IA) |
| `test_database.py` | `src/storage/database.py` |
| `test_filtro.py` | `servidor/filtro.py` · C06 cubre horarios, otras duraciones, negaciones y contradicciones con la fuente |
| `test_radar_demo.py` | `src/radar/demo.py` (ejemplo aislado del perfil y la base personal) |
| `test_radar_vps.py` | `servidor/work_finder_vps.py` |
| `test_ai.py` | `src/ai.py` (payloads de Ollama/DeepSeek y fallas como `AIError`) |
| `test_radar_perfil.py` | `src/radar/perfil.py` |
| `test_radar_areas.py` | Cobertura de las nueve áreas, exclusiones y llegada a la IA |
| `test_radar_puntaje.py` | `src/radar/puntaje.py` |
| `test_radar_recursos.py` | `src/radar/recursos.py` (guardián de recursos) |
| `test_radar_ia.py` | `src/radar/ia.py` (evaluación y resumen en español) |
| `test_radar_motor.py` | `src/radar/motor.py` y `src/radar/almacen.py` · C03 comprueba los cuatro descartes previos a la IA, el ID repetido y dos ofertas válidas iguales · C04 corta el proceso a mitad de la evaluación y retoma las ofertas trabadas · C05 corta la aplicación de los clics de la ventana y comprueba que no se pierdan ni se dupliquen |
| `test_radar_ciclo.py` | `radar.py ciclo`: reparto de `WF_SEGUNDOS_IA` entre las fases, con reloj falso |
| `test_radar_almacen.py` | `src/radar/almacen.py` (también las columnas que se suman a una base anterior) |
| `test_radar_ventana.py` | `src/radar/ventana.py` (también lo que muestra "Más info") y, de `src/radar/util.py`, la escritura atómica y `lanzar_suelto` (por WMI, sin lanzar nada) |
| `test_pc_scripts.py` | `pc/*.ps1` (codificación) |

Los archivos del radar en la PC llevan el prefijo `test_radar_`: `tests/` no es un paquete y
dos `test_*.py` con el mismo nombre chocarían.
`radar_comun.py` no es un archivo de tests: guarda `oferta()`, `med()` e `IAFalsa`, que usan varios
archivos. Las fixtures `p` (perfil de prueba) y `motor` están en `tests/conftest.py`.
