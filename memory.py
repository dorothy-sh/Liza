"""Долговременная память Лизы (SQLite).

Хранит:
- всю историю переписки с каждым человеком;
- факты о человеке (имя, увлечения, работа, важные мелочи);
- служебное состояние (когда последний раз писала первой).
"""
import asyncio
import difflib
import random
import sqlite3
import time
from datetime import datetime, timezone

import config


class Memory:
    def __init__(self, db_path=config.DB_PATH):
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    # ---------- служебное ----------

    async def init(self) -> None:
        def _create():
            # check_same_thread=False: запросы идут из разных потоков,
            # но всегда по очереди — их сериализует self._lock
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    role TEXT NOT NULL,          -- 'user' | 'assistant'
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id, id);

                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    fact TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_facts_user ON facts(user_id);

                CREATE TABLE IF NOT EXISTS pokes (
                    user_id INTEGER PRIMARY KEY,
                    last_poke_at REAL NOT NULL
                );
                """
            )
            conn.commit()
            return conn

        self._conn = await asyncio.to_thread(_create)

    def _run(self, query: str, params: tuple = (), *, fetch: str | None = None):
        assert self._conn is not None, "memory.init() не был вызван"
        cur = self._conn.execute(query, params)
        rows = None
        if fetch == "all":
            rows = cur.fetchall()
        elif fetch == "one":
            rows = cur.fetchone()
        self._conn.commit()
        return rows

    async def _call(self, query, params=(), *, fetch=None):
        async with self._lock:
            return await asyncio.to_thread(self._run, query, params, fetch=fetch)

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    # ---------- история переписки ----------

    async def add_message(self, user_id: int, role: str, content: str) -> None:
        await self._call(
            "INSERT INTO messages (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (user_id, role, content.strip(), self._now()),
        )

    async def recent_messages(self, user_id: int, limit: int = config.CONTEXT_LIMIT):
        rows = await self._call(
            "SELECT role, content FROM (SELECT id, role, content FROM messages "
            "WHERE user_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
            (user_id, limit),
            fetch="all",
        )
        return [(r[0], r[1]) for r in rows]

    async def count_user_messages(self, user_id: int) -> int:
        row = await self._call(
            "SELECT COUNT(*) FROM messages WHERE user_id = ? AND role = 'user'",
            (user_id,),
            fetch="one",
        )
        return int(row[0])

    # ---------- факты о человеке ----------

    async def facts(self, user_id: int) -> list[str]:
        rows = await self._call(
            "SELECT fact FROM facts WHERE user_id = ? ORDER BY id ASC", (user_id,), fetch="all"
        )
        return [r[0] for r in rows]

    async def add_fact(self, user_id: int, fact: str) -> bool:
        """Добавляет факт, если похожего ещё нет. Возвращает True, если добавлен."""
        fact = fact.strip()
        if not fact:
            return False
        existing = [f.lower() for f in await self.facts(user_id)]
        low = fact.lower()
        for e in existing:
            # дубликат: точное совпадение или почти совпадающий текст
            # (подстроку намеренно НЕ проверяем — «Люблю кошек» не должно
            #  блокировать «Люблю кошек и собак»)
            if low == e or difflib.SequenceMatcher(None, low, e).ratio() >= 0.9:
                return False
        await self._call(
            "INSERT INTO facts (user_id, fact, created_at) VALUES (?, ?, ?)",
            (user_id, fact, self._now()),
        )
        # держим количество фактов в разумных пределах
        rows = await self._call(
            "SELECT id FROM facts WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
            fetch="all",
        )
        extra = rows[config.FACTS_LIMIT:]
        if extra:
            marks = ",".join("?" for _ in extra)
            await self._call(f"DELETE FROM facts WHERE id IN ({marks})", tuple(r[0] for r in extra))
        return True

    async def random_fact(self, user_id: int) -> str | None:
        """Случайный факт (кроме имени) — чтобы Лиза могла упомянуть его, напоминая о себе."""
        facts = await self.facts(user_id)
        facts = [f for f in facts if not f.lower().startswith("имя:")]
        return random.choice(facts) if facts else None

    async def user_name(self, user_id: int, fallback: str = "") -> str:
        facts = await self.facts(user_id)
        for f in facts:
            if f.lower().startswith("имя:"):
                return f.split(":", 1)[1].strip() or fallback
        return fallback

    # ---------- стирание памяти ----------

    async def wipe(self, user_id: int) -> None:
        await self._call("DELETE FROM messages WHERE user_id = ?", (user_id,))
        await self._call("DELETE FROM facts WHERE user_id = ?", (user_id,))
        await self._call("DELETE FROM pokes WHERE user_id = ?", (user_id,))

    # ---------- сообщения первой ----------

    async def users_to_poke(self, hours: float) -> list[int]:
        """Люди, молчащие дольше `hours` часов, которым Лиза ещё не писала после их последнего сообщения."""
        cutoff = int(time.time() - hours * 3600)
        rows = await self._call(
            """
            SELECT m.user_id, MAX(m.created_at) AS last_seen
            FROM messages m
            WHERE m.role = 'user'
            GROUP BY m.user_id
            HAVING MAX(CAST(strftime('%s', m.created_at) AS INTEGER)) <= ?
            """,
            (cutoff,),
            fetch="all",
        )
        result = []
        for user_id, _last_seen in rows:
            poke_row = await self._call(
                "SELECT last_poke_at FROM pokes WHERE user_id = ?", (user_id,), fetch="one"
            )
            last_poke = poke_row[0] if poke_row else 0.0
            if last_poke < cutoff:
                await self._call(
                    "INSERT INTO pokes (user_id, last_poke_at) VALUES (?, ?) "
                    "ON CONFLICT(user_id) DO UPDATE SET last_poke_at = excluded.last_poke_at",
                    (user_id, time.time()),
                )
                result.append(user_id)
        return result
