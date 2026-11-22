# -*- coding: utf-8 -*-
"""SQLite 持久层：建表、种子账号、连接管理。"""

import sqlite3
from contextlib import contextmanager
from typing import Iterator, Optional

from . import config, security
from .utils import utcnow_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt          TEXT NOT NULL,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'user',
    status        TEXT NOT NULL DEFAULT 'active',
    created_at    TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS quiz_attempts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    score        INTEGER NOT NULL,
    total        INTEGER NOT NULL,
    level_code   TEXT NOT NULL,
    level_title  TEXT NOT NULL,
    verdict      TEXT NOT NULL,
    duration_ms  INTEGER,
    detail_json  TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS detection_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER,
    mode        TEXT NOT NULL,
    source      TEXT,
    top1        TEXT,
    confidence  REAL,
    latency_ms  REAL,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_attempts_user ON quiz_attempts(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_attempts_created ON quiz_attempts(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_logs_created ON detection_logs(created_at DESC);
"""


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    config.ensure_dirs()
    conn = sqlite3.connect(str(config.DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    conn.execute('PRAGMA journal_mode = WAL')
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    config.ensure_dirs()
    with get_conn() as conn:
        conn.executescript(SCHEMA)
    seed_users()


def seed_users() -> None:
    with get_conn() as conn:
        for item in config.SEED_USERS:
            exists = conn.execute(
                'SELECT id FROM users WHERE username = ?', (item['username'],)
            ).fetchone()
            if exists:
                continue
            pwd_hash, salt = security.hash_password(item['password'])
            conn.execute(
                'INSERT INTO users (username, password_hash, salt, display_name, role, '
                'status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                (item['username'], pwd_hash, salt, item['display_name'],
                 item['role'], 'active', utcnow_iso()),
            )


def get_user_by_username(username: str) -> Optional[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            'SELECT * FROM users WHERE lower(username) = lower(?)', (username,)
        ).fetchone()


def get_user_by_id(user_id: int) -> Optional[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()


def touch_login(user_id: int) -> None:
    with get_conn() as conn:
        conn.execute('UPDATE users SET last_login_at = ? WHERE id = ?',
                     (utcnow_iso(), user_id))


def add_detection_log(user_id: Optional[int], mode: str, source: str,
                      top1: Optional[str], confidence: Optional[float],
                      latency_ms: Optional[float]) -> None:
    try:
        with get_conn() as conn:
            conn.execute(
                'INSERT INTO detection_logs (user_id, mode, source, top1, confidence, '
                'latency_ms, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                (user_id, mode, source, top1, confidence, latency_ms, utcnow_iso()),
            )
    except sqlite3.Error:
        # 统计日志失败不应影响识别主流程
        pass
