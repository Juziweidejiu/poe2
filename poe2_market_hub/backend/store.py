"""SQLite price cache, thread-safe custom entry store, and catalog loader."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from .models import CATEGORIES, DATA_DIR


class PriceCacheStore:
    """SQLite-backed price cache store keyed by cache_key."""

    def __init__(self, db_path: Path = DATA_DIR / "price_cache.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> closing[sqlite3.Connection]:
        return closing(sqlite3.connect(self.db_path, timeout=10.0))

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS price_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def get(self, cache_key: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, updated_at FROM price_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if not row:
            return None
        payload = json.loads(row[0])
        if isinstance(payload, dict) and "updated_at" not in payload:
            payload["updated_at"] = row[1]
        return payload

    def get_many(self, cache_keys: list[str]) -> dict[str, dict[str, Any]]:
        if not cache_keys:
            return {}
        unique_keys = list(dict.fromkeys(cache_keys))
        result: dict[str, dict[str, Any]] = {}
        chunk_size = 500
        with self._lock, self._connect() as conn:
            for i in range(0, len(unique_keys), chunk_size):
                chunk = unique_keys[i : i + chunk_size]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT cache_key, payload_json, updated_at FROM price_cache WHERE cache_key IN ({placeholders})",
                    chunk,
                ).fetchall()
                for key, payload_json, updated_at in rows:
                    payload = json.loads(payload_json)
                    if isinstance(payload, dict) and "updated_at" not in payload:
                        payload["updated_at"] = updated_at
                    result[key] = payload
        return result

    def set(self, cache_key: str, payload: dict[str, Any]) -> dict[str, Any]:
        updated_at = datetime.now(timezone.utc).isoformat()
        stored = dict(payload)
        stored["updated_at"] = updated_at
        payload_json = json.dumps(stored, ensure_ascii=False, separators=(",", ":"))
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO price_cache (cache_key, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (cache_key, payload_json, updated_at),
            )
            conn.commit()
        return stored

    def clear_expired(self, max_age_sec: int) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=max_age_sec)
        expired_keys: list[str] = []
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT cache_key, updated_at FROM price_cache").fetchall()
            for cache_key, updated_at in rows:
                try:
                    ts = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                except ValueError:
                    expired_keys.append(cache_key)
                    continue
                if ts <= cutoff:
                    expired_keys.append(cache_key)

            if not expired_keys:
                return 0
            chunk_size = 500
            for i in range(0, len(expired_keys), chunk_size):
                chunk = expired_keys[i : i + chunk_size]
                placeholders = ",".join("?" for _ in chunk)
                conn.execute(
                    f"DELETE FROM price_cache WHERE cache_key IN ({placeholders})",
                    chunk,
                )
            conn.commit()
        return len(expired_keys)


class CustomEntryStore:
    """Thread-safe UTF-8 JSON array store for user custom market entries."""

    def __init__(self, path: Path = DATA_DIR / "custom_entries.json") -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def _read_unlocked(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        raw = self.path.read_text(encoding="utf-8").strip()
        if not raw:
            return []
        data = json.loads(raw)
        return data if isinstance(data, list) else []

    def _write_unlocked(self, entries: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(entries, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self.path)

    @staticmethod
    def _build_search_text(entry: dict[str, Any]) -> str:
        parts: list[str] = []
        for field in ("name", "name_cn", "name_en", "category", "sub_type", "base_type", "note", "notes"):
            val = entry.get(field)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip())
        tags = entry.get("tags")
        if isinstance(tags, list):
            parts.extend(str(t).strip() for t in tags if str(t).strip())
        return " ".join(parts).lower()

    def list_all(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._read_unlocked()

    def add(self, entry_data: dict[str, Any]) -> dict[str, Any]:
        entry = dict(entry_data)
        entry["id"] = f"custom:{uuid4().hex[:8]}"
        entry["is_custom"] = True
        if not entry.get("search_text"):
            entry["search_text"] = self._build_search_text(entry)
        with self._lock:
            entries = self._read_unlocked()
            entries.append(entry)
            self._write_unlocked(entries)
        return entry

    def delete(self, entry_id: str) -> bool:
        with self._lock:
            entries = self._read_unlocked()
            filtered = [item for item in entries if item.get("id") != entry_id]
            if len(filtered) == len(entries):
                return False
            self._write_unlocked(filtered)
            return True


class CatalogStore:
    """Loader for pre-generated category catalogs, metadata, and custom entries."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.data_dir = Path(data_dir)

    def load_category(self, category: str) -> list[dict[str, Any]]:
        path = self.data_dir / f"catalog_{category}s.json"
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []

    def load_meta(self, category: str) -> dict[str, Any]:
        path = self.data_dir / f"meta_{category}s.json"
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    def load_all(self, include_custom: bool = True) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for cat in CATEGORIES:
            entries.extend(self.load_category(cat))
        if include_custom:
            custom_store = CustomEntryStore(self.data_dir / "custom_entries.json")
            entries.extend(custom_store.list_all())
        return entries
