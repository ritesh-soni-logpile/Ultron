"""
memory.py - Local SQLite persistent memory for ULTRON.
Stores chat history, tasks, meeting notes, and key-value facts.
"""

from contextlib import contextmanager
import sqlite3
from datetime import datetime
from typing import Any, Iterator
from backend import config


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        try:
            mode = "DELETE" if config.IS_PORTABLE else "WAL"
            conn.execute(f"PRAGMA journal_mode={mode}")
        except sqlite3.Error:
            pass
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    """Create tables if they do not exist."""
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                raw_text TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS facts (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# --- Chat Messages ---

def add_message(role: str, content: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
            (role, content, _now()),
        )


def get_recent_messages(limit: int = 12, query: str = "") -> list[dict[str, Any]]:
    clean_q = query.strip()
    with _connect() as conn:
        if clean_q:
            rows = conn.execute(
                "SELECT id, role, content, created_at FROM messages WHERE content LIKE ? ORDER BY id DESC LIMIT ?",
                (f"%{clean_q}%", limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, role, content, created_at FROM messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [dict(r) for r in reversed(rows)]


def clear_messages() -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM messages")


# --- Tasks ---

def add_task(title: str) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (title, status, created_at) VALUES (?, 'open', ?)",
            (title.strip(), _now()),
        )
        return int(cur.lastrowid)


def list_tasks(status: str | None = None) -> list[dict[str, Any]]:
    with _connect() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE status = ? ORDER BY id DESC", (status,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def toggle_task(task_id: int) -> bool:
    with _connect() as conn:
        row = conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return False
        new_status = "done" if row["status"] == "open" else "open"
        conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (new_status, task_id))
        return True


def set_task_status(task_id: int, status: str) -> bool:
    if status not in ("open", "done"):
        return False
    with _connect() as conn:
        cur = conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task_id))
        return cur.rowcount > 0


def delete_task(task_id: int) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cur.rowcount > 0


# --- Meeting Notes ---

def add_note(title: str, summary: str, raw_text: str = "") -> int:
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO notes (title, summary, raw_text, created_at) VALUES (?, ?, ?, ?)",
            (title.strip(), summary.strip(), raw_text, _now()),
        )
        return int(cur.lastrowid)


def list_notes(limit: int = 20) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, title, summary, created_at FROM notes ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_note(note_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, title, summary, raw_text, created_at FROM notes WHERE id = ?",
            (note_id,),
        ).fetchone()
    return dict(row) if row else None


def delete_note(note_id: int) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return cur.rowcount > 0


# --- Key-Value Facts ---

def set_fact(key: str, value: str) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO facts (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key.strip(), value.strip(), _now()),
        )


def delete_fact(key: str) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM facts WHERE key = ?", (key.strip(),))
        return cur.rowcount > 0


def get_all_facts() -> dict[str, str]:
    with _connect() as conn:
        rows = conn.execute("SELECT key, value FROM facts ORDER BY key").fetchall()
    return {r["key"]: r["value"] for r in rows}
