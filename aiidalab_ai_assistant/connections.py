"""Private credentials shared by app kernels, separate from conversation data."""

import os
import sqlite3
from pathlib import Path

from .providers import check_endpoint


class ConnectionStore:
    def __init__(self, directory):
        self.directory = Path(directory) / "connections"
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory.chmod(0o700)
        self.path = self.directory / "credentials.sqlite"
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS connections "
                "(provider TEXT, endpoint TEXT, key TEXT, "
                "PRIMARY KEY (provider, endpoint))"
            )

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.execute("PRAGMA secure_delete=ON")
        return db

    @staticmethod
    def identity(provider, endpoint):
        if provider not in {"openai", "anthropic", "cscs"}:
            raise ValueError("Unknown API provider")
        check_endpoint(endpoint)
        return provider, endpoint.rstrip("/")

    def get(self, provider, endpoint):
        identity = self.identity(provider, endpoint)
        with self.connect() as db:
            row = db.execute(
                "SELECT key FROM connections WHERE provider=? AND endpoint=?",
                identity,
            ).fetchone()
        return row[0] if row else ""

    def save(self, provider, endpoint, key):
        identity = self.identity(provider, endpoint)
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Enter an API key")
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO connections VALUES (?,?,?)",
                (*identity, key.strip()),
            )

    def forget(self, provider, endpoint):
        identity = self.identity(provider, endpoint)
        with self.connect() as db:
            db.execute(
                "DELETE FROM connections WHERE provider=? AND endpoint=?", identity
            )
