import os
import json
import sqlite3
from contextlib import closing
from pathlib import Path

STATE_FILE = Path(os.getenv("RESQ_STATE_FILE") or Path(__file__).resolve().parent / ".resq-local" / "operations.sqlite3")


class StateConflict(Exception):
    pass


def load_operations():
    if not STATE_FILE.exists():
        return 0, {}
    with closing(sqlite3.connect(STATE_FILE)) as db:
        row = db.execute("SELECT revision, data FROM operations WHERE id = 1").fetchone()
    return (row[0], json.loads(row[1])) if row else (0, {})


def save_operations(revision, state):
    STATE_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    data = json.dumps(state, ensure_ascii=False, allow_nan=False)
    with closing(sqlite3.connect(STATE_FILE)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS operations (id INTEGER PRIMARY KEY, revision INTEGER, data TEXT)")
        current = db.execute("SELECT revision FROM operations WHERE id = 1").fetchone()
        if revision != (current[0] if current else 0):
            raise StateConflict
        db.execute(
            "INSERT OR REPLACE INTO operations VALUES (1, ?, ?)",
            (revision + 1, data),
        )
    return revision + 1


def update_operations(change):
    """Apply a report registration under one database write lock."""
    STATE_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(STATE_FILE, timeout=30)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS operations (id INTEGER PRIMARY KEY, revision INTEGER, data TEXT)")
        row = db.execute("SELECT revision, data FROM operations WHERE id = 1").fetchone()
        revision, state = (row[0], json.loads(row[1])) if row else (0, {})
        snapshot, updated = change(revision, state)
        if updated is not None:
            db.execute(
                "INSERT OR REPLACE INTO operations VALUES (1, ?, ?)",
                (revision + 1, json.dumps(updated, ensure_ascii=False, allow_nan=False)),
            )
    return snapshot
