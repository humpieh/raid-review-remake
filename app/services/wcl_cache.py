"""Local cache of raw Warcraft Logs API responses, so re-ingesting a report (e.g.
after adding a tracked ability or changing an ingestion rule) needs no download.

Responses are stored per report. A report can still change after it's first
seen — live logging appends fights — so every ingest fetches the report metadata
fresh and calls `sync_report` with its endTime: if that moved, the report's cached
responses are dropped and everything is downloaded again.

Separate SQLite file from the app database: it's disposable (delete it any time).
"""
import json
import sqlite3
import threading
import zlib
from pathlib import Path
from typing import Optional


class WCLCache:
    def __init__(self, path: Path):
        self.path = path
        self._local = threading.local()   # one connection per thread (ingestion is multi-threaded)
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("""CREATE TABLE IF NOT EXISTS responses (
                key TEXT PRIMARY KEY, report_code TEXT NOT NULL, body BLOB NOT NULL)""")
            c.execute("CREATE INDEX IF NOT EXISTS ix_responses_report ON responses(report_code)")
            c.execute("""CREATE TABLE IF NOT EXISTS reports (
                report_code TEXT PRIMARY KEY, end_time INTEGER NOT NULL)""")

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._local.conn = sqlite3.connect(self.path, timeout=30)
        return conn

    def sync_report(self, report_code: str, end_time: Optional[int]) -> None:
        """Drop the report's cached responses if it changed since they were cached."""
        with self._conn() as c:
            row = c.execute("SELECT end_time FROM reports WHERE report_code = ?", (report_code,)).fetchone()
            if row and row[0] == end_time:
                return
            c.execute("DELETE FROM responses WHERE report_code = ?", (report_code,))
            if end_time is None:
                c.execute("DELETE FROM reports WHERE report_code = ?", (report_code,))
            else:
                c.execute("INSERT OR REPLACE INTO reports (report_code, end_time) VALUES (?, ?)",
                          (report_code, end_time))

    def get(self, key: str) -> Optional[dict]:
        row = self._conn().execute("SELECT body FROM responses WHERE key = ?", (key,)).fetchone()
        return json.loads(zlib.decompress(row[0])) if row else None

    def put(self, report_code: str, key: str, data: dict) -> None:
        body = zlib.compress(json.dumps(data, separators=(",", ":")).encode())
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO responses (key, report_code, body) VALUES (?, ?, ?)",
                      (key, report_code, body))
