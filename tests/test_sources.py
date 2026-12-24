"""Tests of src/sources.py: the classic bot's job source (offline, the boards are faked)."""

from src.sources import dedup_key, fetch_jobs, matches_keyword, to_job


def board_offer(title="Junior React Developer", company="Acme", url="https://example.com/1", **extra):
    return {"titulo": title, "empresa": company, "url": url, "ubicacion": ["Argentina", "LATAM"],
            "remoto": True, "descripcion": "React and Next.js.", "fuente": "remotive", "etiquetas": "",
            **extra}


def test_dedup_key_collapses_reposted_variants():
    a = dedup_key("Desarrollador Web", "Acme")
    b = dedup_key("desarrollador  web ", " ACME")
    c = dedup_key("Diseño Web", "Acme")
    assert a == b
    assert a != c


def test_keyword_needs_every_word_in_title_or_tags():
    offer = board_offer(title="Junior Frontend Engineer", etiquetas="react, typescript")
    assert matches_keyword(offer, "junior react")
    assert not matches_keyword(offer, "junior react native")
    assert not matches_keyword(offer, "")


def test_keyword_ignores_accents_and_case():
    assert matches_keyword(board_offer(title="Desarrollador Web Júnior"), "desarrollador web junior")


def test_to_job_maps_board_fields_to_classic_bot_fields():
    job = to_job(board_offer(), "react developer")
    assert job == {"title": "Junior React Developer", "company": "Acme", "location": "Argentina, LATAM",
                   "url": "https://example.com/1", "description": "React and Next.js.",
                   "keyword_used": "react developer", "source": "remotive"}


def test_to_job_without_location_says_remote():
    assert to_job(board_offer(ubicacion=""), "react")["location"] == "Remote"


def test_fetch_jobs_filters_dedups_and_caps():
    boards = {
        "a": [board_offer(url="https://a/1"), board_offer(title="Sales Manager", url="https://a/2")],
        "b": [board_offer(company="ACME ", url="https://b/1"),            # same posting, another board
              board_offer(title="React Developer", company="Beta", url="https://b/2"),
              board_offer(title="React Developer", company="Gamma", url="https://b/3")],
    }
    jobs = fetch_jobs(["react developer"], max_jobs=2, sources=["a", "b"], fetch=boards.__getitem__, pause=0)
    assert [j["url"] for j in jobs] == ["https://a/1", "https://b/2"]


def test_missing_company_deduplicates_by_url_only():
    offers = [
        board_offer(company="", url="https://a/1"),
        board_offer(company="", url="https://a/2"),
        board_offer(company="Acme", url="https://a/1"),
    ]
    jobs = fetch_jobs(["react"], 5, sources=["a"], fetch=lambda _: offers)
    assert [j["url"] for j in jobs] == ["https://a/1", "https://a/2"]


async def test_saved_urls_do_not_consume_the_next_search_limit(temp_db):
    from src.storage import database

    await database.init_db()
    saved = board_offer(url="https://a/1")
    await database.save_job(to_job(saved, "react"), {"score": 70})
    boards = {"a": [saved], "b": [board_offer(company="Beta", url="https://b/2")]}
    jobs = fetch_jobs(
        ["react"], 1, sources=boards, fetch=boards.__getitem__, pause=0,
        known_urls=await database.get_job_urls(),
    )
    assert [j["url"] for j in jobs] == ["https://b/2"]


def test_fetch_jobs_skips_a_failing_board():
    def fetch(name):
        if name == "down":
            raise OSError("timeout")
        return [board_offer()]

    jobs = fetch_jobs(["react"], max_jobs=10, sources=["down", "up"], fetch=fetch, pause=0)
    assert len(jobs) == 1


def test_fetch_jobs_drops_offers_without_url():
    jobs = fetch_jobs(["react"], max_jobs=10, sources=["a"], fetch=lambda _n: [board_offer(url="")], pause=0)
    assert jobs == []


def test_empty_search_does_not_request_boards():
    def unexpected(_):
        raise AssertionError("board requested")

    assert fetch_jobs([" "], 5, fetch=unexpected, pause=0) == []
    assert fetch_jobs(["react"], 0, fetch=unexpected, pause=0) == []


def test_search_and_calibration_reuse_feed_until_refresh(monkeypatch, tmp_path):
    from src import sources
    from src.radar.calibracion import traer_fuentes

    calls = []
    now = 1000
    monkeypatch.setattr(sources, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sources.time, "time", lambda: now)
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)

    def fetch(name):
        calls.append(name)
        return [board_offer()]

    monkeypatch.setattr(sources, "_fetch_board", fetch)
    assert len(fetch_jobs(["react"], 5, sources=["remotive"])) == 1
    now += sources.boards.INTERVALOS["remotive"] - 1
    assert traer_fuentes(["remotive"]) == ({"remotive": [board_offer()]}, {})
    assert fetch_jobs(["rust"], 5, sources=["remotive"]) == []
    assert calls == ["remotive"]
    now += 1
    assert len(fetch_jobs(["react"], 5, sources=["remotive"])) == 1
    assert calls == ["remotive", "remotive"]


def test_failed_feed_respects_retry_after(monkeypatch, tmp_path):
    from src import sources

    calls = []
    now = 1000
    monkeypatch.setattr(sources, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sources.time, "time", lambda: now)

    def fetch(name):
        calls.append(name)
        raise sources.boards.ErrorHTTP(429, 86400)

    monkeypatch.setattr(sources, "_fetch_board", fetch)
    assert fetch_jobs(["react"], 5, sources=["remotive"]) == []
    now += 86399
    assert fetch_jobs(["react"], 5, sources=["remotive"]) == []
    assert calls == ["remotive"]
