# work_finder — guía para Claude

> **Para:** IA y mantenedor · **Clase:** VIVO · **Revisado:** 04/12/2026
> Este archivo **apunta, no copia**. Las reglas universales están en [engineering-principles](https://github.com/Benicere/engineering-principles)
> (`00_RULES.md` + `10_python_bot_cli.md`, **Arquetipo: 10**, bot / CLI Python); la documentación sigue
> `50_DOCUMENTATION.md` y los tests, `55_TEST_NAMING.md`. Acá va solo lo propio.

## Qué es

Dos herramientas para la búsqueda de empleo de Augusto: el **radar de ofertas** (`radar.py`,
`src/radar/`, `servidor/`, `pc/`), que corre solo en el VPS y en la PC y abre una ventana al instante
con las ofertas remotas de media jornada que encajan, y el **bot clásico** (`main.py`), búsqueda a
demanda en las mismas bolsas públicas con puntaje por IA y cover letters. Vidriera: [README.md](README.md) /
[README.es.md](README.es.md).

## Leer antes de tocar

| Doc | Cuándo leerlo |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | antes de cambiar un flujo, una regla del radar o una tabla |
| [docs/ROADMAP.md](docs/ROADMAP.md) | antes de proponer trabajo nuevo |
| [docs/decisions/](docs/decisions/) | antes de re-litigar la IA local |
| [docs/PITFALLS.md](docs/PITFALLS.md) | si algo "no tiene sentido" |
| [docs/MANUAL.md](docs/MANUAL.md) | para desplegar, operar o apagar |
| [tests/README.md](tests/README.md) | antes de agregar o mover tests |

## Stack y comandos

Python 3.11+ con **uv** (`pyproject.toml`), SQLite, Ollama local,
PowerShell/WPF para la ventana, cron + ssh en el VPS.

```powershell
$env:VIRTUAL_ENV=$null            # si hay otro venv activo
uv sync                           # make install
uv run pytest                     # make test (offline)
uv run ruff check                 # make lint;  make ci = lint + tests, igual que el CI
uv run python radar.py estado     # estado del radar (imprime la IP del VPS: no copiarla a docs)
```

## Reglas duras de este proyecto

- **Hay una tarea programada ("Work Finder Radar") que corre `radar.py ciclo` cada minuto desde esta
  carpeta.** No romper el código del radar a mitad de un cambio ni mover `data/`, `config/`, `pc/` o
  `servidor/`. Verificar con `radar.py estado` después de tocar `src/radar/` o `radar.py`.
- `pc/instalar_tarea.ps1` lo corre Augusto, no Claude.
- **No crear ni editar** `config/perfil_match.yaml`, `config/perfil_completo.md` ni `docs/private/`:
  los maneja otro proceso. Son solo lectura.
- **Nunca leer ni copiar secretos de otros proyectos** (la clave de DeepSeek del bot de trading, el
  token de Telegram de alpha_bot).
- **`servidor/` es solo biblioteca estándar**: corre con el python3 del sistema del VPS, sin venv ni
  pip (y puede ser < 3.11: por eso `timezone.utc`, regla `UP017` ignorada ahí).
- **Solo fuentes con API o feed público** (`servidor/work_finder_vps.py`, compartido por el radar y el
  bot clásico vía `src/sources.py`). No bajar los intervalos por debajo de lo que pide cada API.
- **Nada de la IA se usa crudo**: todo pasa por `src/validation.py` (`validate_llm` + Pydantic).
  `recommended` siempre se recalcula con `min_fit_score`.
- La regla de privacidad del perfil (qué sale hacia una API externa) vive **solo** en `ia.preparar`.
- Los `.ps1` van en UTF-8 **con BOM** y CRLF (`.gitattributes`).
- La IP del VPS va solo en `.env` (`WF_VPS`). En docs: `$VPS` / `botuser@IP_DEL_VPS`.
- Idioma: el código del radar y sus tests en español; `src/` del bot clásico y sus tests en inglés.
  Lo que lee una persona (ventana, mensajes) en español rioplatense.

## Dónde se cambia cada cosa

| Quiero cambiar | Dónde |
|---|---|
| Perfil, keywords o exclusiones del bot clásico | `config/profile.yaml` (`min_fit_score`, `exclude_title_keywords`, `exclude_description_keywords`) |
| Umbrales, topes, horarios y modelo del radar | variables `WF_*` en `.env` (defaults en `src/radar/config.py`) |
| Backend de IA y modelo del bot clásico | `.env` (mapeado en `src/settings.py`) |
| Reglas de jornada, ubicación, seniority, estafa | `servidor/filtro.py` (y volver a copiarlo al VPS) |
| Fuentes de ofertas (las dos herramientas) | `servidor/work_finder_vps.py` (`CONSULTAS`) |

## Excepciones declaradas

| Regla | Qué no se cumple | Motivo |
|---|---|---|
| 5 y arquetipo 10 (migraciones versionadas) | No hay Alembic ni migraciones numeradas: cada base se crea con `CREATE TABLE IF NOT EXISTS` desde el código (`almacen.ESQUEMA`, `database.init_db`, `work_finder_vps.abrir`). | SQLite local de un solo usuario, bases que se pueden regenerar. Un cambio de esquema va como `ALTER` idempotente en ese mismo código, con test que compare columnas (como `test_columnas_coincide_con_la_tabla`). |
| 7 (todo borde con esquema) | El VPS normaliza las fuentes con funciones a mano, no con Pydantic. Las variables `WF_*` se leen con helpers que vuelven al default si el valor es inválido. La respuesta del VPS por ssh se usa como JSON sin esquema. | El VPS es solo stdlib. Las `WF_*` son de Augusto y tienen default seguro. El JSON del VPS lo produce código propio; validarlo con un modelo está en `docs/ROADMAP.md`. |
| 8 (ningún error tragado) | Siete `except <excepción concreta>: pass` en `servidor/work_finder_vps.py` y uno en `src/radar/recursos.py`. | Son casos normales, no errores: archivo que no existe (`filtro.json`, `.env`), header `Retry-After` mal formado, `chmod`/`setrlimit` que el sistema no permite, no poder escribir el propio log, botón de Telegram vencido, `/api/ps` de Ollama sin respuesta (= nada cargado). Ninguno es `except:` ni `except Exception: pass`. |
| 13 (inglés en lo que se publica) | El código del radar y sus tests están en español. | Decisión del 03/12/2026: no se traduce código existente; los tests siguen al código. |
| Arquetipo 10 (config en capas `user.yaml`/`infra.yaml`) | Perfil en `config/profile.yaml` y el resto en `.env`. | La config de infraestructura son dos o tres valores (`WF_VPS`, clave ssh): no justifica otro archivo. |
| 4 (datos de terceros) | No hay política de retención escrita para `radar.db`. | Guarda avisos públicos de empresas, no datos personales de terceros. La cola del VPS descarta lo no entregado a los 7 días (`DIAS_COLA`). |

## Trampas (las más frecuentes)

- **`uv run` toma otro entorno** → `VIRTUAL_ENV` de otro proyecto activo → `$env:VIRTUAL_ENV=$null`.
- **pytest "import file mismatch"** → dos `test_*.py` con el mismo nombre → prefijo `test_radar_`.
- **Acentos rotos en la ventana** → `.ps1` sin BOM → guardarlo con BOM.
- Resto: [docs/PITFALLS.md](docs/PITFALLS.md).

## Cuando cambiás algo, actualizá

| Cambió | Actualizar |
|---|---|
| archivo nuevo o borrado | `docs/ARCHITECTURE.md` §3 |
| regla del radar, flujo, tabla | `docs/ARCHITECTURE.md` (+ tests) |
| cómo se instala, despliega, opera o apaga | `docs/MANUAL.md` |
| `servidor/*.py` | copiarlo al VPS (`docs/MANUAL.md` §4) |
| decisión técnica o de producto | `docs/decisions/NNNN-*.md` |
| trampa nueva | `docs/PITFALLS.md` |
| qué sigue / qué se terminó | `docs/ROADMAP.md` |
| test nuevo o archivo de tests | `tests/README.md` (tabla archivo → módulo) |
| `README.md` | `README.es.md` el mismo día (y la fecha de revisión) |

## Qué entra en este archivo y qué no

Entra: reglas propias, excepciones, trampas frecuentes, punteros. **No entra**: estado (va en
ROADMAP), bitácora (git log), datos personales (el perfil está en `config/perfil_completo.md`,
ignorado), números que cambian.
