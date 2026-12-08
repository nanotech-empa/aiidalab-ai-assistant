"""Private, provider-independent conversation storage shared by notebook kernels."""

import fcntl
import json
import os
import sqlite3
import time
import uuid
from contextlib import ExitStack, contextmanager
from pathlib import Path


class SessionStore:
    PREFERENCES = {"provider", "model", "effort", "endpoint"}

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
                CREATE TABLE IF NOT EXISTS images (
                    id TEXT PRIMARY KEY, session TEXT, name TEXT, mime TEXT,
                    width INTEGER, height INTEGER, data BLOB);
                CREATE TRIGGER IF NOT EXISTS delete_session_images
                    AFTER DELETE ON sessions BEGIN
                        DELETE FROM images WHERE session=OLD.id;
                    END;
            """)
        self.path.chmod(0o600)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.execute("PRAGMA secure_delete=ON")
        return db

    def _preferences(self, db):
        row = db.execute("SELECT value FROM state WHERE key='preferences'").fetchone()
        if row:
            return json.loads(row[0])
        # Migrate the existing model choices without copying conversation context.
        row = db.execute(
            "SELECT settings FROM sessions ORDER BY "
            "(id=(SELECT value FROM state WHERE key='active')) DESC, created DESC "
            "LIMIT 1"
        ).fetchone()
        settings = json.loads(row[0]) if row else {}
        return {key: settings[key] for key in self.PREFERENCES if key in settings}

    def create(self, title="New conversation"):
        sid = str(uuid.uuid4())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            preferences = json.dumps(self._preferences(db))
            db.execute(
                "INSERT OR REPLACE INTO state VALUES ('preferences',?)",
                (preferences,),
            )
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?,?)",
                (sid, title, time.time(), preferences),
            )
            db.execute("INSERT OR REPLACE INTO state VALUES ('active',?)", (sid,))
        return sid

    def active(self):
        with self.connect() as db:
            row = db.execute(
                "SELECT value FROM state WHERE key='active' "
                "AND value IN (SELECT id FROM sessions)"
            ).fetchone()
        return row[0] if row else self.create()

    def select(self, sid):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone():
                raise ValueError("Unknown conversation")
            db.execute("INSERT OR REPLACE INTO state VALUES ('active',?)", (sid,))

    def list(self, include_empty=True):
        with self.connect() as db:
            return db.execute(
                "SELECT id,title FROM sessions WHERE ? OR title!='New conversation' "
                "OR EXISTS (SELECT 1 FROM events WHERE session=sessions.id) "
                "ORDER BY created DESC",
                (include_empty,),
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
        allowed = {
            "provider",
            "model",
            "effort",
            "endpoint",
            "selection",
            "profile",
            "transfer",
        }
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
            preferences = self._preferences(db)
            preferences.update(
                {
                    key: value
                    for key, value in changes.items()
                    if key in self.PREFERENCES
                }
            )
            db.execute(
                "INSERT OR REPLACE INTO state VALUES ('preferences',?)",
                (json.dumps(preferences),),
            )

    def append(self, sid, role, content, *, images=(), **metadata):
        from .images import validate_images

        if images and role != "user":
            raise ValueError("Only user messages may attach images.")
        images = validate_images(images)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone():
                raise ValueError("This conversation was deleted. Start a new chat.")
            if images:
                metadata["images"] = [
                    self._insert_image(db, sid, image) for image in images
                ]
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

    @staticmethod
    def _insert_image(db, sid, image):
        identifier = str(uuid.uuid4())
        db.execute(
            "INSERT INTO images VALUES (?,?,?,?,?,?,?)",
            (
                identifier,
                sid,
                image["name"],
                image["mime"],
                image["width"],
                image["height"],
                image["data"],
            ),
        )
        return {
            "id": identifier,
            **{key: image[key] for key in ("name", "mime", "width", "height")},
        }

    def save_preview(self, sid, name, content):
        from .images import validate_image

        image = validate_image(name, content)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone():
                raise ValueError("This conversation was deleted.")
            return self._insert_image(db, sid, image)

    def images(self, sid, records):
        result = []
        with self.connect() as db:
            for record in records:
                row = db.execute(
                    "SELECT name,mime,width,height,data FROM images "
                    "WHERE id=? AND session=?",
                    (record["id"], sid),
                ).fetchone()
                if row is None:
                    raise ValueError(
                        "An image for this conversation is no longer available."
                    )
                result.append(
                    dict(
                        zip(
                            ("name", "mime", "width", "height", "data"),
                            row,
                            strict=True,
                        )
                    )
                )
        return result

    def history(self, sid, limit=50, *, keep_messages=False):
        query = (
            "SELECT role,content,metadata,created FROM events WHERE session=:sid "
            "ORDER BY id DESC LIMIT :limit"
        )
        if keep_messages:
            # A laboratory lookup can produce many tool calls between two replies.
            query = """
                SELECT role,content,metadata,created FROM events WHERE id IN (
                    SELECT id FROM (
                        SELECT id FROM events WHERE session=:sid
                        ORDER BY id DESC LIMIT :limit
                    ) UNION SELECT id FROM (
                        SELECT id FROM events WHERE session=:sid
                        AND role IN ('user','assistant') ORDER BY id DESC LIMIT :limit
                    )
                ) ORDER BY id DESC
            """
        with self.connect() as db:
            rows = db.execute(query, {"sid": sid, "limit": limit}).fetchall()
        return [
            dict(role=r, content=c, metadata=json.loads(m), created=t)
            for r, c, m, t in reversed(rows)
        ]

    @contextmanager
    def _history_lock(self, exclusive=False):
        with (self.directory / ".history.lock").open("a") as handle:
            mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            try:
                fcntl.flock(handle, mode | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError(
                    "Chat history is in use in another page. "
                    "Wait for its current operation to finish, then try again."
                ) from exc
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    @contextmanager
    def turn(self, sid):
        with self._history_lock(), self._turn_lock(sid):
            self.settings(sid)  # A deleted chat cannot execute pending actions.
            yield

    @contextmanager
    def _turn_lock(self, sid):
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

    def delete(self, sid):
        with self.turn(sid), self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM events WHERE session=?", (sid,))
            db.execute("DELETE FROM images WHERE session=?", (sid,))
            db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            db.execute("DELETE FROM state WHERE key='active' AND value=?", (sid,))

    def delete_all(self):
        with (
            self._history_lock(exclusive=True),
            ExitStack() as locks,
            self.connect() as db,
        ):
            db.execute("BEGIN IMMEDIATE")
            # Also respect turns in kernels running the earlier per-chat lock code.
            for (sid,) in db.execute("SELECT id FROM sessions ORDER BY id").fetchall():
                locks.enter_context(self._turn_lock(sid))
            preferences = json.dumps(self._preferences(db))
            db.execute(
                "INSERT OR REPLACE INTO state VALUES ('preferences',?)",
                (preferences,),
            )
            db.execute("DELETE FROM events")
            db.execute("DELETE FROM images")
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM state WHERE key='active'")
