"""
BRUNO — Conversation Store (SQLite)
Persistent storage of ALL conversations with full text search.
"""

import time
import json
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from pathlib import Path

from config import settings
from config.logging_config import get_logger

logger = get_logger("memory.conversation_store")


class ConversationStore:
    """SQLite-backed conversation storage with async/sync compatibility."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.memory.sqlite_db_path
        self._connection = None
        self._initialized = False
        self._is_async = False

        logger.info(f"ConversationStore created: {self.db_path}")

    async def initialize(self):
        if self._initialized:
            return

        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        # Try async first, fallback to sync
        try:
            import aiosqlite
            self._connection = await aiosqlite.connect(self.db_path)
            self._is_async = True
            await self._connection.execute("PRAGMA journal_mode=WAL")
            await self._create_tables_async()
            await self._connection.commit()
            logger.info("ConversationStore initialized (async)")
        except ImportError:
            logger.warning("aiosqlite not available, using sync sqlite3")
            import sqlite3
            self._connection = sqlite3.connect(self.db_path)
            self._is_async = False
            self._connection.execute("PRAGMA journal_mode=WAL")
            self._create_tables_sync()
            self._connection.commit()
            logger.info("ConversationStore initialized (sync)")

        self._initialized = True

    # ─── TABLE CREATION ───

    def _create_tables_sync(self):
        c = self._connection.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                turn_count INTEGER DEFAULT 0,
                topics TEXT DEFAULT '[]',
                summary TEXT DEFAULT '',
                metadata TEXT DEFAULT '{}'
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                intent TEXT DEFAULT '',
                metadata TEXT DEFAULT '{}',
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                topics TEXT DEFAULT '[]',
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_messages_timestamp ON messages(timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at)")
        self._connection.commit()

    async def _create_tables_async(self):
        await self._connection.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                turn_count INTEGER DEFAULT 0,
                topics TEXT DEFAULT '[]',
                summary TEXT DEFAULT '',
                metadata TEXT DEFAULT '{}'
            )
        """)
        await self._connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                intent TEXT DEFAULT '',
                metadata TEXT DEFAULT '{}',
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
        """)
        await self._connection.execute("""
            CREATE TABLE IF NOT EXISTS summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                topics TEXT DEFAULT '[]',
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
        """)
        await self._connection.execute("CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id)")
        await self._connection.execute("CREATE INDEX IF NOT EXISTS idx_messages_timestamp ON messages(timestamp)")
        await self._connection.execute("CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at)")

    def _ensure_initialized(self):
        if not self._initialized:
            raise RuntimeError("ConversationStore not initialized")

    # ─── UNIFIED EXECUTE HELPER ───

    async def _execute(self, sql: str, params: tuple = ()):
        """Execute SQL — works with both async and sync connections."""
        if self._is_async:
            return await self._connection.execute(sql, params)
        else:
            return self._connection.execute(sql, params)

    async def _commit(self):
        if self._is_async:
            await self._connection.commit()
        else:
            self._connection.commit()

    async def _fetchall(self, sql: str, params: tuple = ()) -> list:
        if self._is_async:
            cursor = await self._connection.execute(sql, params)
            return await cursor.fetchall()
        else:
            cursor = self._connection.execute(sql, params)
            return cursor.fetchall()

    async def _fetchone(self, sql: str, params: tuple = ()):
        if self._is_async:
            cursor = await self._connection.execute(sql, params)
            return await cursor.fetchone()
        else:
            cursor = self._connection.execute(sql, params)
            return cursor.fetchone()

    # ════════════════════════════════════════════════════════
    # SESSION MANAGEMENT
    # ════════════════════════════════════════════════════════

    async def create_session(self, session_id: str, metadata: Optional[Dict] = None):
        self._ensure_initialized()
        try:
            await self._execute(
                "INSERT OR IGNORE INTO sessions (id, started_at, metadata) VALUES (?, ?, ?)",
                (session_id, datetime.now().isoformat(), json.dumps(metadata or {})),
            )
            await self._commit()
        except Exception as e:
            logger.error(f"Failed to create session: {e}")

    async def end_session(self, session_id: str, summary: str = "", topics: Optional[List[str]] = None):
        self._ensure_initialized()
        try:
            await self._execute(
                "UPDATE sessions SET ended_at=?, summary=?, topics=? WHERE id=?",
                (datetime.now().isoformat(), summary, json.dumps(topics or []), session_id),
            )
            await self._commit()
        except Exception as e:
            logger.error(f"Failed to end session: {e}")

    # ════════════════════════════════════════════════════════
    # MESSAGE STORAGE
    # ════════════════════════════════════════════════════════

    async def store_message(self, session_id: str, role: str, content: str,
                           intent: str = "", metadata: Optional[Dict] = None):
        self._ensure_initialized()
        await self.create_session(session_id)
        try:
            await self._execute(
                "INSERT INTO messages (session_id, role, content, timestamp, intent, metadata) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, role, content, datetime.now().isoformat(), intent, json.dumps(metadata or {})),
            )
            if role == "user":
                await self._execute(
                    "UPDATE sessions SET turn_count = turn_count + 1 WHERE id=?",
                    (session_id,),
                )
            await self._commit()
        except Exception as e:
            logger.error(f"Failed to store message: {e}")

    async def store_exchange(self, session_id: str, user_input: str,
                            assistant_response: str, intent: str = ""):
        await self.store_message(session_id, "user", user_input, intent)
        await self.store_message(session_id, "assistant", assistant_response, intent)

    # ════════════════════════════════════════════════════════
    # RETRIEVAL
    # ════════════════════════════════════════════════════════

    async def get_session_messages(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        self._ensure_initialized()
        try:
            sql = "SELECT role, content, timestamp, intent, metadata FROM messages WHERE session_id=? ORDER BY timestamp ASC"
            params = (session_id,)
            if limit:
                sql += f" LIMIT {limit}"
            rows = await self._fetchall(sql, params)
            return [
                {"role": r[0], "content": r[1], "timestamp": r[2],
                 "intent": r[3], "metadata": json.loads(r[4]) if r[4] else {}}
                for r in rows
            ]
        except Exception as e:
            logger.error(f"Failed to get session messages: {e}")
            return []

    async def get_recent_sessions(self, limit: int = 10) -> List[Dict[str, Any]]:
        self._ensure_initialized()
        try:
            rows = await self._fetchall(
                "SELECT id, started_at, ended_at, turn_count, topics, summary FROM sessions ORDER BY started_at DESC LIMIT ?",
                (limit,),
            )
            return [
                {"id": r[0], "started_at": r[1], "ended_at": r[2],
                 "turn_count": r[3], "topics": json.loads(r[4]) if r[4] else [],
                 "summary": r[5] or ""}
                for r in rows
            ]
        except Exception as e:
            logger.error(f"Failed to get recent sessions: {e}")
            return []

    async def search_messages(self, query: str, limit: int = 20,
                             role: Optional[str] = None,
                             days_back: Optional[int] = None) -> List[Dict[str, Any]]:
        self._ensure_initialized()
        try:
            sql = "SELECT session_id, role, content, timestamp, intent FROM messages WHERE content LIKE ?"
            params = [f"%{query}%"]

            if role:
                sql += " AND role=?"
                params.append(role)
            if days_back:
                cutoff = (datetime.now() - timedelta(days=days_back)).isoformat()
                sql += " AND timestamp > ?"
                params.append(cutoff)

            sql += " ORDER BY timestamp DESC LIMIT ?"
            params.append(limit)

            rows = await self._fetchall(sql, tuple(params))
            return [
                {"session_id": r[0], "role": r[1], "content": r[2],
                 "timestamp": r[3], "intent": r[4]}
                for r in rows
            ]
        except Exception as e:
            logger.error(f"Search error: {e}")
            return []

    async def get_message_count(self) -> int:
        self._ensure_initialized()
        try:
            row = await self._fetchone("SELECT COUNT(*) FROM messages")
            return row[0] if row else 0
        except Exception:
            return 0

    # ════════════════════════════════════════════════════════
    # SUMMARY STORAGE
    # ════════════════════════════════════════════════════════

    async def store_summary(self, session_id: str, summary: str,
                           topics: Optional[List[str]] = None):
        self._ensure_initialized()
        try:
            await self._execute(
                "INSERT INTO summaries (session_id, summary, created_at, topics) VALUES (?, ?, ?, ?)",
                (session_id, summary, datetime.now().isoformat(), json.dumps(topics or [])),
            )
            await self._commit()
        except Exception as e:
            logger.error(f"Failed to store summary: {e}")

    async def get_summaries(self, limit: int = 10) -> List[Dict[str, Any]]:
        self._ensure_initialized()
        try:
            rows = await self._fetchall(
                "SELECT session_id, summary, created_at, topics FROM summaries ORDER BY created_at DESC LIMIT ?",
                (limit,),
            )
            return [
                {"session_id": r[0], "summary": r[1], "created_at": r[2],
                 "topics": json.loads(r[3]) if r[3] else []}
                for r in rows
            ]
        except Exception as e:
            logger.error(f"Failed to get summaries: {e}")
            return []

    # ════════════════════════════════════════════════════════
    # LIFECYCLE
    # ════════════════════════════════════════════════════════

    async def shutdown(self):
        if self._connection:
            try:
                if self._is_async:
                    await self._connection.close()
                else:
                    self._connection.close()
            except Exception:
                pass
            self._connection = None
            self._initialized = False
            logger.info("ConversationStore shut down")

    def get_stats(self) -> Dict[str, Any]:
        return {"db_path": self.db_path, "initialized": self._initialized, "async": self._is_async}