"""Tests de la capa de persistencia (SQLite). Usan una DB temporal."""

import src.storage.database as db


def _job(url, title="Web Dev", company="Acme"):
    return {
        "url": url,
        "title": title,
        "company": company,
        "location": "Remoto",
        "keyword_used": "web developer",
        "description": "desc",
    }


def _score(score, recommended=True):
    return {
        "score": score,
        "recommended": recommended,
        "match_reasons": ["r1"],
        "gap_reasons": [],
        "ats_keywords_found": ["React"],
        "language": "es",
    }


async def test_job_exists_finds_saved_url(temp_db):
    await db.init_db()
    await db.save_job(_job("u1"), _score(90, True))

    assert await db.job_exists("u1") is True
    assert await db.job_exists("inexistente") is False


async def test_top_jobs_returns_recommended_by_score(temp_db):
    """get_top_jobs: solo recomendados, ordenados por score desc."""
    await db.init_db()
    await db.save_job(_job("u1"), _score(90, True))
    await db.save_job(_job("u2"), _score(70, True))
    await db.save_job(_job("u3"), _score(30, False))  # no recomendado

    top = await db.get_top_jobs(10)
    urls = [j["url"] for j in top]
    assert urls == ["u1", "u2"]  # u3 excluido, orden por score
    assert await db.get_top_jobs(10) and top[0]["score"] == 90


async def test_resave_keeps_id_and_created_at(temp_db):
    """Re-guardar la misma URL hace UPDATE: conserva id y created_at, cambia score."""
    await db.init_db()
    await db.save_job(_job("u1"), _score(50, False))
    first = (await db.get_all_jobs())[0]

    await db.save_job(_job("u1", title="Web Dev v2"), _score(88, True))
    rows = await db.get_all_jobs()

    assert len(rows) == 1  # no se duplicó
    updated = rows[0]
    assert updated["id"] == first["id"]  # mismo id
    assert updated["created_at"] == first["created_at"]  # fecha original preservada
    assert updated["score"] == 88  # score actualizado
    assert updated["title"] == "Web Dev v2"


async def test_update_status_accepts_known_status(temp_db):
    await db.init_db()
    await db.save_job(_job("u1"), _score(80, True))

    assert await db.update_job_status("u1", "applied") is True
    assert (await db.get_all_jobs())[0]["status"] == "applied"


async def test_update_status_returns_false_for_unknown_url(temp_db):
    await db.init_db()
    assert await db.update_job_status("inexistente", "applied") is False


async def test_update_status_rejects_unknown_status(temp_db):
    import pytest

    await db.init_db()
    await db.save_job(_job("u1"), _score(80, True))

    with pytest.raises(ValueError):
        await db.update_job_status("u1", "estado_inventado")


async def test_recruiter_message_survives_updating_an_older_database(temp_db):
    import sqlite3

    await db.init_db()
    await db.save_job(_job("u1"), _score(90), recruiter_msg="Old draft")
    with sqlite3.connect(temp_db) as conn:
        conn.execute("ALTER TABLE jobs RENAME COLUMN recruiter_message TO old_message")
    conn.close()

    await db.init_db()
    await db.init_db()
    await db.save_job(_job("u1"), _score(85), recruiter_msg="New draft")
    row, = await db.get_all_jobs()
    assert row["old_message"] == "Old draft"
    assert row["recruiter_message"] == "New draft"
