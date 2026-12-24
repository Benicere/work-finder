import json
from datetime import datetime

import aiosqlite

from src.logging_config import get_logger
from src.settings import DB_PATH

log = get_logger("db")

# Estados válidos del ciclo de vida de un aviso (workflow `status`).
VALID_STATUSES = ("found", "analyzed", "applied", "interview", "rejected", "discarded")


async def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT UNIQUE NOT NULL,
                title TEXT,
                company TEXT,
                location TEXT,
                keyword_used TEXT,
                description TEXT,
                score INTEGER DEFAULT 0,
                recommended INTEGER DEFAULT 0,
                match_reasons TEXT,
                gap_reasons TEXT,
                ats_keywords_found TEXT,
                cover_letter TEXT,
                recruiter_message TEXT,
                language TEXT DEFAULT 'es',
                status TEXT DEFAULT 'found',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT
            )
        """)
        # Las bases anteriores conservan sus borradores en la columna original.
        async with db.execute("PRAGMA table_info(jobs)") as cursor:
            columns = {row[1] for row in await cursor.fetchall()}
        if "recruiter_message" not in columns:
            await db.execute("ALTER TABLE jobs ADD COLUMN recruiter_message TEXT")
        # Índice para que get_top_jobs/get_all_jobs no hagan full scan al ordenar.
        await db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(score DESC)")
        await db.commit()


async def get_job_urls() -> set[str]:
    """Load only the URLs so saved postings can be skipped before the search limit."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT url FROM jobs") as cursor:
            return {row[0] async for row in cursor}


async def job_exists(url: str) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT 1 FROM jobs WHERE url = ?", (url,)) as cursor:
            return await cursor.fetchone() is not None


async def save_job(job: dict, score_result: dict, cover_letter: str = "", recruiter_msg: str = ""):
    """UPSERT por URL. Al reanalizar un aviso existente actualiza score/contenido,
    pero preserva el id, created_at y el status (no se pisa el ciclo de vida)."""
    now = datetime.now().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO jobs
            (url, title, company, location, keyword_used, description,
             score, recommended, match_reasons, gap_reasons, ats_keywords_found,
             cover_letter, recruiter_message, language, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                title=excluded.title,
                company=excluded.company,
                location=excluded.location,
                keyword_used=excluded.keyword_used,
                description=excluded.description,
                score=excluded.score,
                recommended=excluded.recommended,
                match_reasons=excluded.match_reasons,
                gap_reasons=excluded.gap_reasons,
                ats_keywords_found=excluded.ats_keywords_found,
                cover_letter=excluded.cover_letter,
                recruiter_message=excluded.recruiter_message,
                language=excluded.language,
                updated_at=excluded.updated_at
        """, (
            job.get("url", ""),
            job.get("title", ""),
            job.get("company", ""),
            job.get("location", ""),
            job.get("keyword_used", ""),
            job.get("description", "")[:5000],
            score_result.get("score", 0),
            1 if score_result.get("recommended") else 0,
            json.dumps(score_result.get("match_reasons", []), ensure_ascii=False),
            json.dumps(score_result.get("gap_reasons", []), ensure_ascii=False),
            json.dumps(score_result.get("ats_keywords_found", []), ensure_ascii=False),
            cover_letter,
            recruiter_msg,
            score_result.get("language", "es"),
            "analyzed",
            now,
            now,
        ))
        await db.commit()


async def get_top_jobs(limit: int = 20) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT * FROM jobs
            WHERE recommended = 1
            ORDER BY score DESC
            LIMIT ?
        """, (limit,)) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_all_jobs() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM jobs ORDER BY score DESC") as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def update_job_status(url: str, status: str) -> bool:
    """Actualiza el status de un aviso. Devuelve True si se modificó alguna fila."""
    if status not in VALID_STATUSES:
        raise ValueError(f"Status inválido '{status}'. Válidos: {', '.join(VALID_STATUSES)}")
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "UPDATE jobs SET status = ?, updated_at = ? WHERE url = ?",
            (status, datetime.now().isoformat(), url),
        )
        await db.commit()
        changed = cursor.rowcount > 0
    log.info("status='%s' aplicado a %s (%s)", status, url, "ok" if changed else "sin match")
    return changed
