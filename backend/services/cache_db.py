from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "scholartrace_cache.db"


class CacheDB:
    """Thread-safe local SQLite cache for DOI metadata, OpenAlex search results, and CSL strings."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self._connect() as conn:
            for table in ("doi_cache", "search_cache", "csl_cache"):
                conn.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {table} (
                        key TEXT PRIMARY KEY,
                        json_payload TEXT NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )
            conn.commit()

    def get(self, table: str, key: str) -> Optional[Any]:
        if table not in {"doi_cache", "search_cache", "csl_cache"}:
            raise ValueError(f"Invalid cache table: {table}")
        with self._lock:
            try:
                with self._connect() as conn:
                    row = conn.execute(
                        f"SELECT json_payload FROM {table} WHERE key = ?",
                        (key,),
                    ).fetchone()
                    if row is None:
                        return None
                    return json.loads(row["json_payload"])
            except sqlite3.OperationalError:
                self._init_db_unlocked()
                return None

    def set(self, table: str, key: str, payload: Any) -> None:
        if table not in {"doi_cache", "search_cache", "csl_cache"}:
            raise ValueError(f"Invalid cache table: {table}")
        serialized = json.dumps(payload, ensure_ascii=False)
        now = time.time()
        with self._lock:
            for attempt in range(2):
                try:
                    with self._connect() as conn:
                        conn.execute(
                            f"""
                            INSERT INTO {table} (key, json_payload, created_at)
                            VALUES (?, ?, ?)
                            ON CONFLICT(key) DO UPDATE SET
                                json_payload = excluded.json_payload,
                                created_at = excluded.created_at
                            """,
                            (key, serialized, now),
                        )
                        conn.commit()
                    return
                except sqlite3.OperationalError:
                    if attempt == 0:
                        self._init_db_unlocked()
                    else:
                        raise

    def _init_db_unlocked(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            for table in ("doi_cache", "search_cache", "csl_cache"):
                conn.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS {table} (
                        key TEXT PRIMARY KEY,
                        json_payload TEXT NOT NULL,
                        created_at REAL NOT NULL
                    )
                    """
                )
            conn.commit()

    def get_doi(self, doi: str) -> Optional[Any]:
        return self.get("doi_cache", doi.strip().lower())

    def set_doi(self, doi: str, payload: Any) -> None:
        self.set("doi_cache", doi.strip().lower(), payload)

    def get_search(self, query_key: str) -> Optional[Any]:
        return self.get("search_cache", query_key.strip().lower())

    def set_search(self, query_key: str, payload: Any) -> None:
        self.set("search_cache", query_key.strip().lower(), payload)

    def get_csl(self, doi: str, style: str) -> Optional[Any]:
        return self.get("csl_cache", f"{style.lower()}::{doi.strip().lower()}")

    def set_csl(self, doi: str, style: str, payload: Any) -> None:
        self.set("csl_cache", f"{style.lower()}::{doi.strip().lower()}", payload)


cache_db = CacheDB()
