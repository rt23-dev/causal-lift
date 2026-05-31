"""SQLite persistence layer for the playground app.

Single-file database with three tables: users, login_tokens, experiments.
Designed to live on a Fly.io persistent volume — survives container restarts
but trivially migrates to Postgres later when the user count justifies it.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

DB_PATH = Path(os.getenv("CAUSAL_LIFT_DB", "./data/playground.sqlite"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    created_at INTEGER NOT NULL,
    last_login_at INTEGER
);

CREATE TABLE IF NOT EXISTS login_tokens (
    token TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,                -- random short id, also used in share URLs
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    type TEXT NOT NULL,                  -- 'mmm' | 'holdout_design' | 'holdout_result'
    state TEXT NOT NULL,                 -- 'designed' | 'completed'
    payload TEXT NOT NULL,               -- JSON: the design or result object
    parent_id TEXT,                      -- holdout_result links back to holdout_design
    is_public INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_experiments_user ON experiments(user_id);
CREATE INDEX IF NOT EXISTS idx_experiments_parent ON experiments(parent_id);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)


# ── Users ─────────────────────────────────────────────────────────────────────

def get_or_create_user(email: str) -> dict[str, Any]:
    email = email.strip().lower()
    now = int(time.time())
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None:
            cur = conn.execute(
                "INSERT INTO users (email, created_at) VALUES (?, ?)",
                (email, now),
            )
            return {"id": cur.lastrowid, "email": email, "created_at": now, "last_login_at": None}
        return dict(row)


def update_last_login(user_id: int) -> None:
    now = int(time.time())
    with db() as conn:
        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, user_id))


# ── Magic-link auth ───────────────────────────────────────────────────────────

LOGIN_TOKEN_TTL_SECONDS = 15 * 60       # 15 minutes
SESSION_TTL_SECONDS = 30 * 24 * 3600    # 30 days


def issue_login_token(email: str) -> str:
    """Generate a one-time login token. Returns the raw token (delivered by email)."""
    token = secrets.token_urlsafe(32)
    expires = int(time.time()) + LOGIN_TOKEN_TTL_SECONDS
    with db() as conn:
        conn.execute(
            "INSERT INTO login_tokens (token, email, expires_at, used) VALUES (?, ?, ?, 0)",
            (token, email.strip().lower(), expires),
        )
    return token


def consume_login_token(token: str) -> Optional[str]:
    """Validate and mark used. Returns the associated email, or None if invalid."""
    now = int(time.time())
    with db() as conn:
        row = conn.execute(
            "SELECT email, expires_at, used FROM login_tokens WHERE token = ?",
            (token,),
        ).fetchone()
        if row is None or row["used"] or row["expires_at"] < now:
            return None
        conn.execute("UPDATE login_tokens SET used = 1 WHERE token = ?", (token,))
        return row["email"]


def issue_session(user_id: int) -> str:
    """Create a session token for a logged-in user."""
    token = secrets.token_urlsafe(32)
    expires = int(time.time()) + SESSION_TTL_SECONDS
    with db() as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires),
        )
    return token


def user_from_session(token: str) -> Optional[dict[str, Any]]:
    now = int(time.time())
    with db() as conn:
        row = conn.execute(
            "SELECT u.id, u.email, u.created_at "
            "FROM sessions s JOIN users u ON s.user_id = u.id "
            "WHERE s.token = ? AND s.expires_at >= ?",
            (token, now),
        ).fetchone()
        return dict(row) if row else None


def revoke_session(token: str) -> None:
    with db() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


# ── Experiments ───────────────────────────────────────────────────────────────

def new_experiment_id() -> str:
    return secrets.token_urlsafe(8)  # ~12 chars, URL-safe


def save_experiment(
    *,
    user_id: int,
    name: str,
    type_: str,
    state: str,
    payload: dict[str, Any],
    parent_id: Optional[str] = None,
) -> dict[str, Any]:
    exp_id = new_experiment_id()
    now = int(time.time())
    with db() as conn:
        conn.execute(
            "INSERT INTO experiments "
            "(id, user_id, name, type, state, payload, parent_id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (exp_id, user_id, name, type_, state, json.dumps(payload), parent_id, now, now),
        )
    return get_experiment(exp_id)


def get_experiment(exp_id: str) -> Optional[dict[str, Any]]:
    with db() as conn:
        row = conn.execute("SELECT * FROM experiments WHERE id = ?", (exp_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["payload"] = json.loads(result["payload"])
        return result


def list_experiments(user_id: int) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            "SELECT id, name, type, state, parent_id, is_public, created_at, updated_at "
            "FROM experiments WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def update_experiment(
    exp_id: str,
    *,
    name: Optional[str] = None,
    state: Optional[str] = None,
    payload: Optional[dict[str, Any]] = None,
    is_public: Optional[bool] = None,
) -> Optional[dict[str, Any]]:
    fields = []
    params: list[Any] = []
    if name is not None:
        fields.append("name = ?")
        params.append(name)
    if state is not None:
        fields.append("state = ?")
        params.append(state)
    if payload is not None:
        fields.append("payload = ?")
        params.append(json.dumps(payload))
    if is_public is not None:
        fields.append("is_public = ?")
        params.append(int(is_public))
    if not fields:
        return get_experiment(exp_id)
    fields.append("updated_at = ?")
    params.append(int(time.time()))
    params.append(exp_id)
    with db() as conn:
        conn.execute(f"UPDATE experiments SET {', '.join(fields)} WHERE id = ?", params)
    return get_experiment(exp_id)


def delete_experiment(exp_id: str, user_id: int) -> bool:
    with db() as conn:
        cur = conn.execute(
            "DELETE FROM experiments WHERE id = ? AND user_id = ?",
            (exp_id, user_id),
        )
        return cur.rowcount > 0
