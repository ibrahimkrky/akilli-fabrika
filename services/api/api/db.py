"""Veritabanı bağlantı havuzu, ortak sorgu yardımcıları ve şema göçleri."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from fabrika_common.config import db_dsn

log = logging.getLogger("api.db")

pool = AsyncConnectionPool(db_dsn(), min_size=1, max_size=10, open=False,
                           kwargs={"row_factory": dict_row, "autocommit": True})

MIGRATIONS_DIR = Path(os.getenv("MIGRATIONS_DIR", "/app/migrations"))
MIGRATION_LOCK_ID = 727001


async def fetch(sql: str, params: dict | tuple | None = None, conn=None) -> list[dict]:
    if conn is not None:
        cur = await conn.execute(sql, params)
        return await cur.fetchall() if cur.description else []
    async with pool.connection() as c:
        cur = await c.execute(sql, params)
        return await cur.fetchall() if cur.description else []


async def fetch_one(sql: str, params: dict | tuple | None = None, conn=None) -> dict | None:
    rows = await fetch(sql, params, conn)
    return rows[0] if rows else None


def to_json(value) -> str | None:
    return None if value is None else json.dumps(value, default=str, ensure_ascii=False)


async def run_migrations() -> None:
    """db/migrations/*.sql dosyalarından uygulanmamış olanları sırayla, her biri tek işlemde uygular."""
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    async with pool.connection() as conn:
        await conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                                version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
        await conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK_ID,))
        try:
            applied = {r["version"] for r in await fetch("SELECT version FROM schema_migrations", conn=conn)}
            for f in files:
                if f.stem in applied:
                    continue
                async with conn.transaction():
                    await conn.execute(f.read_text(encoding="utf-8"))
                    await conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (f.stem,))
                log.info("Şema göçü uygulandı: %s", f.name)
        finally:
            await conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK_ID,))


async def audit(conn, user: dict | None, action: str, entity: str, entity_id: str,
                before: dict | None = None, after: dict | None = None) -> None:
    """Değişiklik kaydı; çağıran işlem (transaction) içinde yazılır."""
    await conn.execute(
        """INSERT INTO audit_log (user_id, user_email, action, entity, entity_id, before, after)
           VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)""",
        (user["id"] if user else None, user["email"] if user else None, action, entity, entity_id,
         to_json(before), to_json(after)))
