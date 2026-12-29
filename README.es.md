# work_finder — un radar que te muestra ofertas remotas de media jornada en cuanto aparecen

[![tests](https://github.com/Benicere/work-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/Benicere/work-finder/actions/workflows/ci.yml)

[English](README.md) · [Manual](docs/MANUAL.md) · [Reglas del radar](docs/ARCHITECTURE.md#5-reglas-del-radar)

## Probalo en una terminal

```bash
uv run python radar.py demo
```

Cuatro avisos ficticios pasan por el motor real. Uno abriría una ventana, otro va a la lista,
un puesto senior queda afuera y el radar reconoce una publicación repetida. La demo usa el
perfil de ejemplo, puntaje rápido y una base temporal que se borra al salir. Una vez instaladas
las dependencias, funciona sin red, perfil personal, VPS ni modelo. No abre ventanas.

![Ventana de Windows con dos ofertas ficticias de ejemplo](docs/demo.png)

La captura usa otros datos de ejemplo. Para ver esa ventana en Windows, ejecutá
`powershell -STA -File pc/ventana.ps1 -Demo` y cerrala con Esc.

## Para qué lo uso

El radar recorre seis fuentes públicas desde un VPS. En la PC aplica filtros, puntúa
con un modelo local y muestra las mejores coincidencias. El bot clásico (`main.py`)
permite buscar a pedido y preparar cartas de presentación desde la PC.

## Inicio rápido

```bash
uv sync                                                   # Python 3.11+, dependencias con uv
cp config/profile.example.yaml config/profile.yaml
cp .env.example .env
uv run python radar.py estado                             # estado del radar (o: uv run python main.py search)
```

Desplegar el radar (cron en el VPS, clave SSH con comando forzado, tarea programada de Windows) y
apagarlo: [docs/MANUAL.md](docs/MANUAL.md).

## Tests

```bash
uv run pytest        # o: make test · make ci = ruff + pytest, igual que el CI
```

Offline y deterministas: sin red, sin LLM, sin navegador, sin datos reales. Cubren las reglas del
radar (jornada, ubicación, seniority, estafas, dedup), las fuentes y la cola del VPS, el
guardián de recursos, la validación de la salida del modelo y las
funciones puras del bot clásico. Cómo correr una parte y qué cubre cada archivo:
[tests/README.md](tests/README.md).

## Cómo funciona

```
VPS (cron, solo stdlib) ── 6 portales ─→ prefiltro + dedup ─→ cola (SQLite)
                                                                  │ ssh, comando forzado
PC (tarea cada minuto) ───────────────────────────────────────────┤
                                                                  ▼
                                        dedup → prefiltro → puntaje rápido → modelo local
                                          (guardián: ≤75 % VRAM/RAM, sin GPU en partida)
                                        → ventana siempre encima → "Abrir oferta" / feedback
```

- Por defecto, el radar prioriza la media jornada. Puede avisar sin IA si el puntaje rápido es suficiente. La jornada completa, el trabajo híbrido y la mudanza tienen reglas propias.
- Todo lo que devuelve el modelo pasa por un validador Pydantic antes de usarse.
- Cada aviso lleva un resumen corto en español (tareas, horario, contrato y sueldo). Las cifras de ese resumen que no están en el aviso no se muestran.
- Solo fuentes con API o feed público, cada una con su intervalo y backoff ante errores.

Detalle completo: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Estructura del proyecto

| Carpeta | Qué vive ahí |
|---|---|
| `radar.py` | Entrada del radar: `demo`, `ciclo`, `calibrar`, `lista`, `estado`, `exportar-filtro` |
| `src/radar/` | Radar en la PC: config, perfil, puntaje rápido, guardián de recursos, IA, motor, puente con la ventana |
| `servidor/` | Script del VPS y reglas deterministas compartidas VPS/PC (solo stdlib) |
| `pc/` | Ventana WPF (PowerShell), lanzador oculto e instalador de la tarea programada |
| `main.py`, `src/` | Bot clásico: fuentes, puntaje, matcher ATS, validación, cover letters, SQLite |
| `config/` | Cargador y plantilla del perfil (los perfiles reales están en `.gitignore`) |
| `tests/` | Suite de pytest y fixtures |
| `docs/` | Arquitectura, manual, hoja de ruta, trampas, decisiones |

El código del radar está en español (su dominio y su usuario son argentinos); el del bot clásico, en inglés.

## Documentación

| Doc | Responde |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Cómo está armado y qué reglas del radar no se rompen |
| [docs/MANUAL.md](docs/MANUAL.md) | Cómo se despliega, se opera y se apaga todo |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Dónde está y qué sigue |
| [docs/PITFALLS.md](docs/PITFALLS.md) | Lo que ya mordió y los límites conocidos |
| [docs/decisions/](docs/decisions/) | Por qué: modelo local, DeepSeek apagado |
| [tests/README.md](tests/README.md) | Cómo correr los tests y qué cubre cada archivo |

## Licencia

MIT. Ver [LICENSE](LICENSE).
