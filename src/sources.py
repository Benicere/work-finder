"""Job postings for the classic bot, from the public job-board APIs and feeds the radar already uses.

The boards (Get on Board, Himalayas, Remote OK, Jobicy, We Work Remotely, Remotive) publish an
API or RSS feed for this purpose. The fetch and normalization code lives in
`servidor/work_finder_vps.py` and is shared, so both tools read the boards the same way.
"""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterable

from servidor import work_finder_vps as boards
from servidor.filtro import clave_dedup as dedup_key
from servidor.filtro import normalizar as _norm
from src.logging_config import get_logger
from src.radar.util import escribir_json_atomico
from src.settings import DATA_DIR

log = get_logger("sources")

SOURCES = tuple(boards.CONSULTAS)


def matches_keyword(offer: dict, keyword: str) -> bool:
    """True when every word of the keyword (3+ letters) appears in the title or the tags."""
    text = _norm(f"{offer.get('titulo', '')} {offer.get('etiquetas', '')}")
    words = [w for w in _norm(keyword).split() if len(w) >= 3]
    return bool(words) and all(re.search(rf"\b{re.escape(w)}", text) for w in words)


def to_job(offer: dict, keyword: str) -> dict:
    """Board offer (radar format, Spanish keys) -> classic bot job (English keys)."""
    location = offer.get("ubicacion") or ""
    if isinstance(location, list):
        location = ", ".join(map(str, location))
    return {
        "title": offer.get("titulo", ""),
        "company": offer.get("empresa", ""),
        "location": location or ("Remote" if offer.get("remoto") else ""),
        "url": offer.get("url", ""),
        "description": offer.get("descripcion", ""),
        "keyword_used": keyword,
        "source": offer.get("fuente", ""),
    }


def _fetch_board(name: str) -> list[dict]:
    if name == "himalayas":   # first page only: the feed is long and paginated
        return boards.consultar_himalayas(boards.FILTRO_BASE, None, lambda _id: True)
    return boards.CONSULTAS[name](boards.FILTRO_BASE, None)


def read_board(name: str) -> list[dict]:
    """Share each feed between manual searches and radar calibration until its next refresh."""
    if name not in SOURCES:
        raise ValueError(f"Unknown board: {name}")
    path = DATA_DIR / "feeds" / f"{name}.json"
    if path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached["next_fetch"] > time.time():
            if cached.get("failed"):
                raise RuntimeError(f"{name}: waiting to retry after a failed request")
            return cached["offers"]

    interval = boards.INTERVALOS[name]
    try:
        offers = _fetch_board(name)
    except Exception as exc:
        wait = max(interval, getattr(exc, "espera", None) or 0)
        escribir_json_atomico(path, {"next_fetch": time.time() + wait, "failed": True})
        raise
    escribir_json_atomico(path, {"next_fetch": time.time() + interval, "offers": offers})
    return offers


def fetch_jobs(
    keywords: Iterable[str],
    max_jobs: int,
    sources: Iterable[str] = SOURCES,
    fetch: Callable[[str], list[dict]] = read_board,
    pause: float = 1.0,
    *,
    known_urls: Iterable[str] = (),
) -> list[dict]:
    """Up to max_jobs new, matching postings across all boards.

    A board that fails is logged and skipped: the others still count.
    """
    keywords = [k for k in keywords if k and k.strip()]
    if not keywords or max_jobs <= 0:
        return []
    jobs: list[dict] = []
    seen_urls = set(known_urls)
    seen_keys: set[str] = set()
    for i, name in enumerate(sources):
        if i and pause:
            time.sleep(pause)
        try:
            offers = fetch(name)
        except Exception as e:  # one board down does not stop the search
            log.warning("%s: %s", name, repr(e)[:200])
            continue
        for offer in offers:
            url = offer.get("url")
            if not url or url in seen_urls:
                continue
            keyword = next((k for k in keywords if matches_keyword(offer, k)), None)
            if keyword is None:
                continue
            key = dedup_key(offer.get("titulo", ""), offer.get("empresa", ""))
            if key and key in seen_keys:
                continue
            seen_urls.add(url)
            if key:
                seen_keys.add(key)
            jobs.append(to_job(offer, keyword))
            if len(jobs) >= max_jobs:
                return jobs
        log.info("%s: %s offers, %s matching so far", name, len(offers), len(jobs))
    return jobs
