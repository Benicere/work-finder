# work_finder — un radar que te muestra ofertas remotas de media jornada en cuanto aparecen

[![tests](https://github.com/Benicere/work-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/Benicere/work-finder/actions/workflows/ci.yml)

> **Estado:** en uso personal · Revisado: 24/12/2026 · 🇬🇧 [English](README.md)

## Qué es

Los buenos puestos remotos para un junior se llenan rápido, y la mayoría de los avisos que parecen
remotos no aceptan a alguien que trabaja desde Argentina o piden más años de los que tiene un
junior. Leer los portales a mano es llegar tarde y filtrar ruido.

work_finder tiene dos herramientas. El **radar** corre solo: cada 10 minutos un script en el VPS
revisa cuáles de los seis portales con API o RSS toca consultar. La PC filtra los avisos con reglas
deterministas estrictas, puntúa con un modelo local y abre una ventana siempre encima con un botón
directo a la oferta. Primero velocidad, después calidad: pocas ventanas, y todas valen la pena. El
**bot clásico** (`main.py`) es una búsqueda a demanda en esos mismos portales que puntúa con IA y
arma cover letters pensadas para los ATS.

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

- Abre ventana solo para puestos remotos trabajables desde Argentina, de media jornada o ≤ 4 h por
  día, con puntaje final sobre el umbral y "aplicar" según el modelo. Los de jornada completa que
  encajan van a una lista.
- Todo lo que devuelve el modelo pasa por un validador Pydantic antes de usarse.
- Solo fuentes con API o feed público, cada una con su intervalo y backoff ante errores.

Detalle completo: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Estructura del proyecto

| Carpeta | Qué vive ahí |
|---|---|
| `radar.py` | Entrada del radar: `ciclo`, `calibrar`, `lista`, `estado`, `exportar-filtro` |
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

Propietaria, todos los derechos reservados. Ver [LICENSE](LICENSE).
