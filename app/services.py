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


def create_comment(
    conn: sqlite3.Connection,
    request_id: int,
    text: str,
    author_id: int,
) -> sqlite3.Row:
    if get_issue(conn, request_id) is None:
        raise HTTPException(
            status_code=404,
            detail=f"Translation request with id {request_id} not found",
        )

    created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    cursor = conn.execute(
        """
        INSERT INTO comments (text, author_id, request_id, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (text, author_id, request_id, created_at),
    )
    conn.commit()
    return conn.execute(
        "SELECT * FROM comments WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()


def list_comments(
    conn: sqlite3.Connection,
    request_id: int,
) -> list[sqlite3.Row]:
    if get_issue(conn, request_id) is None:
        raise HTTPException(
            status_code=404,
            detail=f"Translation request with id {request_id} not found",
        )
    return conn.execute(
        """
        SELECT * FROM comments
        WHERE request_id = ?
        ORDER BY created_at ASC, id ASC
        """,
        (request_id,),
    ).fetchall()


def list_issues(
    conn: sqlite3.Connection,
    status: str | None = None,
    priority: str | None = None,
    is_important: bool | None = None,
) -> list[sqlite3.Row]:
    rows = conn.execute(
        "SELECT * FROM issues ORDER BY created_at ASC, id ASC"
    ).fetchall()
    filtered = []
    for row in rows:
        issue = dict(row)
        if not matches_status(issue, status):
            continue
        if priority == "null":
            if issue["priority"] is not None:
                continue
        elif not matches_priority(issue, priority):
            continue
        if not matches_importance(issue, is_important):
            continue
        filtered.append(row)
    return filtered


def get_issue(conn: sqlite3.Connection, issue_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM issues WHERE id = ?", (issue_id,)
    ).fetchone()


def get_issue_for_status_update(
    conn: sqlite3.Connection, issue_id: int, user_id: int
) -> sqlite3.Row:
    issue = get_issue(conn, issue_id)
    if issue is None:
        raise HTTPException(
            status_code=404,
            detail=f"Translation request with id {issue_id} not found",
        )
    if issue["assignee_id"] is None or issue["assignee_id"] != user_id:
        raise HTTPException(
            status_code=409,
            detail="Only the current assignee can change status",
        )
    return issue


def ensure_manager_can_change(
    conn: sqlite3.Connection, user_id: int
) -> None:
    user = conn.execute(
        "SELECT role FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if user is None or user["role"] != "Manager":
        raise HTTPException(
            status_code=403,
            detail="Only Manager can change priority or assignee",
        )


def update_issue(
    conn: sqlite3.Connection,
    issue: sqlite3.Row,
    user_id: int,
    updates: dict[str, object],
) -> sqlite3.Row:
    manager_fields = {"priority", "assignee_id"}
    if manager_fields.intersection(updates):
        ensure_manager_can_change(conn, user_id)

    if "priority" in updates:
        conn.execute(
            "UPDATE issues SET priority = ? WHERE id = ?",
            (updates["priority"], issue["id"]),
        )
        conn.commit()

    if "assignee_id" in updates and updates["assignee_id"] is not None:
        assignee = conn.execute(
            "SELECT role FROM users WHERE id = ?", (updates["assignee_id"],)
        ).fetchone()
        if assignee is None or assignee["role"] != "Translator":
            raise HTTPException(
                status_code=422,
                detail=[
                    {
                        "loc": ["body", "assignee_id"],
                        "msg": (
                            "Translator with id "
                            f"{updates['assignee_id']} does not exist"
                        ),
                        "type": "value_error",
                    }
                ],
            )

    if updates:
        new_title = updates.get("title", issue["title"])
        new_description = updates.get("description", issue["description"])
        new_priority = updates.get("priority", issue["priority"])
        new_assignee_id = updates.get("assignee_id", issue["assignee_id"])
        conn.execute(
            """
            UPDATE issues
            SET title = ?, description = ?, priority = ?, assignee_id = ?
            WHERE id = ?
            """,
            (
                new_title,
                new_description,
                new_priority,
                new_assignee_id,
                issue["id"],
            ),
        )
        conn.commit()
        return get_issue(conn, issue["id"])
    return issue


def update_issue_status(
    conn: sqlite3.Connection,
    issue: sqlite3.Row,
    status: str,
) -> sqlite3.Row:
    current_status = issue["status"]
    if current_status == status:
        return issue

    allowed_transitions = {
        "OPEN": {"IN_PROGRESS", "CLOSED"},
        "IN_PROGRESS": {"RESOLVED"},
        "RESOLVED": {"IN_PROGRESS", "CLOSED"},
        "CLOSED": set(),
    }
    if status not in allowed_transitions[current_status]:
        raise HTTPException(
            status_code=409,
            detail=f"Invalid status transition from {current_status} to {status}",
        )

    conn.execute(
        "UPDATE issues SET status = ? WHERE id = ?",
        (status, issue["id"]),
    )
    conn.commit()
    return get_issue(conn, issue["id"])


def matches_status(issue: dict, value: str | None) -> bool:
    if value is None:
        return True
    if issue["status"] == value:
        return True
    return False


def matches_priority(issue: dict, value: str | None) -> bool:
    if value is None:
        return True
    return issue["priority"] == value


def matches_importance(issue: dict, value: bool | None) -> bool:
    if value is None:
        return True
    important = (
        issue["priority"] in ("High", "Critical")
        and issue["status"] != "CLOSED"
    )
    return important == value