import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import aiosqlite

from bot.config import AppConfig


class Database:
    def __init__(self, config: AppConfig):
        self.db_path = str(config.db_path)
        self._conn: Optional[aiosqlite.Connection] = None

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._create_tables()

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()

    async def _create_tables(self) -> None:
        await self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS topics (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                name         TEXT UNIQUE NOT NULL,
                prompt       TEXT,
                image_prompt TEXT,
                provider     TEXT,
                schedule     TEXT,
                enabled      INTEGER DEFAULT 1,
                created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS pending_posts (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_name          TEXT NOT NULL,
                text                TEXT NOT NULL,
                image_path          TEXT,
                channel_message_id  INTEGER,
                admin_message_id    INTEGER,
                status              TEXT DEFAULT 'pending',
                scheduled_for       TIMESTAMP,
                created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        await self._conn.commit()

    # ── Settings ────────────────────────────────────────────────────────────

    async def get_setting(self, key: str, default: Any = None) -> Any:
        async with self._conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except (json.JSONDecodeError, TypeError):
            return row["value"]

    async def set_setting(self, key: str, value: Any) -> None:
        serialized = json.dumps(value) if not isinstance(value, str) else value
        await self._conn.execute(
            """INSERT INTO settings (key, value, updated_at)
               VALUES (?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP""",
            (key, serialized),
        )
        await self._conn.commit()

    async def get_all_settings(self) -> dict:
        async with self._conn.execute("SELECT key, value FROM settings") as cur:
            rows = await cur.fetchall()
        result = {}
        for row in rows:
            try:
                result[row["key"]] = json.loads(row["value"])
            except (json.JSONDecodeError, TypeError):
                result[row["key"]] = row["value"]
        return result

    # ── Topics ──────────────────────────────────────────────────────────────

    async def upsert_topic(self, name: str, **kwargs) -> None:
        existing = await self.get_topic(name)
        if existing:
            sets = ", ".join(f"{k}=?" for k in kwargs)
            sets += ", updated_at=CURRENT_TIMESTAMP"
            values = list(kwargs.values()) + [name]
            await self._conn.execute(
                f"UPDATE topics SET {sets} WHERE name=?", values
            )
        else:
            cols = ["name"] + list(kwargs.keys())
            placeholders = ", ".join("?" * len(cols))
            values = [name] + list(kwargs.values())
            await self._conn.execute(
                f"INSERT INTO topics ({', '.join(cols)}) VALUES ({placeholders})",
                values,
            )
        await self._conn.commit()

    async def get_topic(self, name: str) -> Optional[dict]:
        async with self._conn.execute(
            "SELECT * FROM topics WHERE name=?", (name,)
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def get_all_topics(self) -> list[dict]:
        async with self._conn.execute("SELECT * FROM topics ORDER BY name") as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def delete_topic(self, name: str) -> bool:
        async with self._conn.execute(
            "DELETE FROM topics WHERE name=?", (name,)
        ) as cur:
            deleted = cur.rowcount > 0
        await self._conn.commit()
        return deleted

    async def get_enabled_topics(self) -> list[dict]:
        async with self._conn.execute(
            "SELECT * FROM topics WHERE enabled=1 AND schedule IS NOT NULL"
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ── Pending Posts ────────────────────────────────────────────────────────

    async def create_pending_post(
        self,
        topic_name: str,
        text: str,
        image_path: Optional[str],
        channel_message_id: Optional[int],
        admin_message_id: Optional[int],
        scheduled_for: datetime,
    ) -> int:
        async with self._conn.execute(
            """INSERT INTO pending_posts
               (topic_name, text, image_path, channel_message_id, admin_message_id,
                status, scheduled_for)
               VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
            (
                topic_name,
                text,
                image_path,
                channel_message_id,
                admin_message_id,
                scheduled_for.isoformat(),
            ),
        ) as cur:
            post_id = cur.lastrowid
        await self._conn.commit()
        return post_id

    async def get_pending_post(self, post_id: int) -> Optional[dict]:
        async with self._conn.execute(
            "SELECT * FROM pending_posts WHERE id=?", (post_id,)
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def get_pending_post_by_admin_msg(self, admin_message_id: int) -> Optional[dict]:
        async with self._conn.execute(
            "SELECT * FROM pending_posts WHERE admin_message_id=? AND status='pending'",
            (admin_message_id,),
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def update_post_status(
        self,
        post_id: int,
        status: str,
        channel_message_id: Optional[int] = None,
    ) -> None:
        if channel_message_id is not None:
            await self._conn.execute(
                """UPDATE pending_posts
                   SET status=?, channel_message_id=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (status, channel_message_id, post_id),
            )
        else:
            await self._conn.execute(
                """UPDATE pending_posts
                   SET status=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (status, post_id),
            )
        await self._conn.commit()

    async def get_all_pending(self) -> list[dict]:
        async with self._conn.execute(
            "SELECT * FROM pending_posts WHERE status='pending' ORDER BY created_at"
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_recent_posts(self, limit: int = 10) -> list[dict]:
        async with self._conn.execute(
            "SELECT * FROM pending_posts ORDER BY created_at DESC LIMIT ?", (limit,)
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]
