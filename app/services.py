import sqlite3
from datetime import datetime, timezone

from fastapi import HTTPException


def authenticate_user(user_id_header: str | None) -> int:
    try:
        user_id = int(user_id_header) if user_id_header is not None else None
    except ValueError:
        user_id = None

    if user_id not in (1, 2, 3):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: X-User-Id header missing or invalid",
        )
    return user_id


def create_issue(
    conn: sqlite3.Connection,
    title: str,
    description: str,
    author_id: int,
) -> sqlite3.Row:
    created_at = (
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    cursor = conn.execute(
        """
        INSERT INTO issues (
            title, description, status, priority, assignee_id, author_id, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (title, description, "OPEN", None, None, author_id, created_at),
    )
    conn.commit()
    return conn.execute(
        "SELECT * FROM issues WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()


def list_issues(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM issues ORDER BY created_at ASC, id ASC"
    ).fetchall()


def get_issue(conn: sqlite3.Connection, issue_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM issues WHERE id = ?", (issue_id,)
    ).fetchone()
