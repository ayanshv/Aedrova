import sqlite3
from datetime import UTC, datetime

from app.models import Note


class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, owner TEXT, title TEXT,"
            " body TEXT, created_at TEXT)"
        )

    def add(self, owner, title, body):
        now = datetime.now(UTC).isoformat()
        cur = self.db.execute(
            "INSERT INTO notes (owner, title, body, created_at) VALUES (?, ?, ?, ?)",
            (owner, title, body, now),
        )
        self.db.commit()
        return Note(cur.lastrowid, owner, title, body, now)

    def list(self, owner):
        rows = self.db.execute(
            "SELECT id, owner, title, body, created_at FROM notes WHERE owner=? ORDER BY id",
            (owner,),
        )
        return [Note(*row) for row in rows]
