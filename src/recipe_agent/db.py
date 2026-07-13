"""SQLite 연결 헬퍼."""

from __future__ import annotations

import sqlite3

from .paths import db_path


def get_conn() -> sqlite3.Connection:
    path = db_path()
    if not path.exists():
        raise FileNotFoundError(
            f"DB가 없습니다: {path}. `recipe-agent init`(설치본) 또는 "
            "`uv run python scripts/generate_db.py`(개발)를 먼저 실행하세요."
        )
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def query(sql: str, params: tuple = ()) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
