# work_finder — a job radar that pops up remote part-time offers the moment they appear

[![tests](https://github.com/Benicere/work-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/Benicere/work-finder/actions/workflows/ci.yml)

[Español](README.es.md) · [Operations manual](docs/MANUAL.md) · [Filtering rules](docs/ARCHITECTURE.md#5-reglas-del-radar)

## Try the radar in a terminal

```bash
uv run python radar.py demo
```

Follow four fictional postings through the actual radar. One would open a window, one
goes to the shortlist, one fails the seniority filter and one is a duplicate. The demo
uses the sample profile, deterministic scoring and a temporary database. Once dependencies
are installed it runs offline, without personal settings, a server, a model or pop-ups.

![Two sample jobs in the Windows notification window](docs/demo.png)

The Windows preview uses a separate set of sample jobs. Run
`powershell -STA -File pc/ventana.ps1 -Demo` and press Esc to close it.

## Daily use

A VPS polls six public feeds. The PC filters new postings, scores them with a local
model and shows the best matches. The classic bot (`main.py`) can also search the same
boards on demand and draft cover letters from your PC.

## Quick start

```bash
uv sync                                                   # Python 3.11+, deps managed with uv
cp config/profile.example.yaml config/profile.yaml
cp .env.example .env
uv run python radar.py estado                             # radar status (or: uv run python main.py search)
```

Deploying the radar (VPS cron, forced-command SSH key, Windows scheduled task) and turning it off
again: [docs/MANUAL.md](docs/MANUAL.md) (Spanish).

## Tests

```bash
uv run pytest        # or: make test · make ci = ruff + pytest, same as CI
```

Offline and deterministic: no network, no LLM, no browser, no real data. Covers the radar rules
(work schedule, location, seniority, scams, dedup), the VPS sources and queue, the
resource guardian, LLM output validation and the classic bot's pure functions.
How to run a subset and what each file covers: [tests/README.md](tests/README.md).

## How it works

```
VPS (cron, stdlib only) ── 6 job boards ─→ prefilter + dedup ─→ queue (SQLite)
                                                                    │ ssh, forced command
PC (task every minute) ─────────────────────────────────────────────┤
                                                                    ▼
                                        dedup → prefilter → fast score → local LLM
                                          (resource guardian: ≤75% VRAM/RAM, no GPU in-game)
                                        → always-on-top window → "Open posting" / feedback
```

- By default, the radar prioritizes part-time work. A high quick score can trigger an alert without AI. Full-time, hybrid and relocation offers have separate rules.
- Everything the model returns goes through a Pydantic validator before it is used.
- Each alert gets a short Spanish summary (tasks, schedule, contract, pay). Figures in that summary that don't appear in the posting are withheld.
- Only sources with a public API or feed, each with its own interval and backoff on errors.

Full detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (Spanish).

## Project structure

| Folder | What lives there |
|---|---|
| `radar.py` | Radar entry point: `demo`, `ciclo`, `calibrar`, `lista`, `estado`, `exportar-filtro` |
| `src/radar/` | Radar on the PC: config, profile, fast score, resource guardian, LLM, engine, window bridge |
| `servidor/` | VPS script and the deterministic rules shared by VPS and PC (stdlib only) |
| `pc/` | WPF window (PowerShell), hidden launcher and scheduled-task installer |
| `main.py`, `src/` | Classic bot: sources, scorer, ATS matcher, validation, cover letters, SQLite |
| `config/` | Profile loader and template (real profiles are git-ignored) |
| `tests/` | pytest suite and fixtures |
| `docs/` | Architecture, manual, roadmap, pitfalls, decisions |

The radar code is written in Spanish (its domain and user are Argentine); the classic bot, in English.

## Documentation

| Doc | Answers |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built and which radar rules never break |
| [docs/MANUAL.md](docs/MANUAL.md) | How to deploy, operate and turn everything off |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Where it stands and what comes next |
| [docs/PITFALLS.md](docs/PITFALLS.md) | What already bit us and known constraints |
| [docs/decisions/](docs/decisions/) | Why: local LLM, DeepSeek off |
| [tests/README.md](tests/README.md) | How to run the tests and what each file covers |

All docs except this README are in Spanish.

## License

MIT. See [LICENSE](LICENSE).
