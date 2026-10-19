"""Private, provider-independent conversation storage shared by notebook kernels."""

import fcntl
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


class SessionStore:
    def __init__(self, directory=None):
        self.directory = Path(
            directory
            or os.environ.get(
                "AIIDALAB_ASSISTANT_STATE",
                Path.home() / ".local/share/aiidalab-assistant",
            )
        )
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.directory / "conversations.sqlite"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, title TEXT, created REAL, settings TEXT);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, session TEXT, role TEXT,
                    content TEXT, metadata TEXT, created REAL);
                CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
            """)
        self.path.chmod(0o600)

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def create(self, title="New conversation"):
        sid = str(uuid.uuid4())
        with self.connect() as db:
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?)", (sid, title, time.time(), "{}")
            )
            db.execute("INSERT OR REPLACE INTO state VALUES ('active',?)", (sid,))
        return sid

    def active(self):
        with self.connect() as db:
            row = db.execute("SELECT value FROM state WHERE key='active'").fetchone()
        return row[0] if row else self.create()

    def select(self, sid):
        self.settings(sid)
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO state VALUES ('active',?)", (sid,))

    def list(self):
        with self.connect() as db:
            return db.execute(
                "SELECT id,title FROM sessions ORDER BY created DESC"
            ).fetchall()

    def settings(self, sid):
        with self.connect() as db:
            row = db.execute(
                "SELECT settings FROM sessions WHERE id=?", (sid,)
            ).fetchone()
        if row is None:
            raise ValueError("Unknown conversation")
        return json.loads(row[0])

    def configure(self, sid, **changes):
        # Credentials are never accepted by this persistence boundary.
        allowed = {"provider", "model", "effort", "endpoint", "selection", "profile"}
        if changes.keys() - allowed:
            raise ValueError("Unsupported conversation setting")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT settings FROM sessions WHERE id=?", (sid,)
            ).fetchone()
            if row is None:
                raise ValueError("Unknown conversation")
            settings = json.loads(row[0])
            settings.update(changes)
            db.execute(
                "UPDATE sessions SET settings=? WHERE id=?", (json.dumps(settings), sid)
            )

    def append(self, sid, role, content, **metadata):
        with self.connect() as db:
            db.execute(
                (
                    "INSERT INTO "
                    "events(session,role,content,metadata,created) VALUES "
                    "(?,?,?,?,?)"
                ),
                (sid, role, content, json.dumps(metadata), time.time()),
            )
            if role == "user":
                db.execute(
                    (
                        "UPDATE sessions SET title=? WHERE id=? AND title='New "
                        "conversation'"
                    ),
                    (content[:70], sid),
                )

    def history(self, sid, limit=50):
        with self.connect() as db:
            rows = db.execute(
                "SELECT role,content,metadata,created FROM events WHERE session=? "
                "ORDER BY id DESC LIMIT ?",
                (sid, limit),
            ).fetchall()
        return [
            dict(role=r, content=c, metadata=json.loads(m), created=t)
            for r, c, m, t in reversed(rows)
        ]

    @contextmanager
    def turn(self, sid):
        # OS locks are released on kernel death; no stale turn flags to recover.
        sid = str(uuid.UUID(sid))
        with (self.directory / (sid + ".lock")).open("a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError(
                    (
                        "This conversation is answering in another app. Try "
                        "again when it finishes."
                    )
                ) from exc
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
