# work_finder — a job radar that pops up remote part-time offers the moment they appear

[![tests](https://github.com/Benicere/work-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/Benicere/work-finder/actions/workflows/ci.yml)

> **Status:** in personal use · Reviewed: 24/12/2026 · 🇪🇸 [Español](README.es.md)

## What it is

Good remote junior roles fill up fast, and most postings that look remote are not open to someone
working from Argentina, or ask for more years than a junior has. Reading job boards by hand means
arriving late and wading through noise.

work_finder has two tools. The **radar** runs on its own: every 10 minutes a VPS script checks which
of six public APIs and RSS feeds are due for a refresh. The PC filters new postings with strict
deterministic rules, scores with a local LLM and opens an always-on-top window with a button
straight to the posting. Speed first, then quality: few windows, all of them worth opening. The
**classic bot** (`main.py`) is an on-demand search over the same boards that scores postings with AI
and drafts ATS-friendly cover letters.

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

- A window opens only for remote roles workable from Argentina, part-time or ≤ 4 h/day, final score
  over the threshold and an "apply" verdict from the model. Full-time matches go to a list.
- Everything the model returns goes through a Pydantic validator before it is used.
- Only sources with a public API or feed, each with its own interval and backoff on errors.

Full detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (Spanish).

## Project structure

| Folder | What lives there |
|---|---|
| `radar.py` | Radar entry point: `ciclo`, `calibrar`, `lista`, `estado`, `exportar-filtro` |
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

Proprietary, all rights reserved. See [LICENSE](LICENSE).
