import pytest


def _create_issue(client):
    response = client.post(
        "/issues",
        headers={"X-User-Id": "1"},
        json={"title": "Translate contract", "description": "Translate it."},
    )
    assert response.status_code == 201
    return response.json()


def test_t11_create_comment_and_list_comments_in_order(client):
    issue = _create_issue(client)
    created_comments = [
        client.post(
            f"/issues/{issue['id']}/comments",
            headers={"X-User-Id": author_id},
            json={"text": text},
        )
        for author_id, text in (
            ("1", "  First comment  "),
            ("2", "Second comment"),
            ("3", "Third comment"),
        )
    ]

    assert all(response.status_code == 201 for response in created_comments)
    first, second, third = [response.json() for response in created_comments]
    assert first["text"] == "First comment"
    assert first["request_id"] == issue["id"]
    assert first["author_id"] == 1
    assert second["request_id"] == issue["id"]
    assert second["author_id"] == 2
    assert "issue_id" not in first

    db = client.app.state.db
    db.execute(
        "UPDATE comments SET created_at = ? WHERE id = ?",
        ("2026-01-02T00:00:00Z", first["id"]),
    )
    db.execute(
        "UPDATE comments SET created_at = ? WHERE id = ?",
        ("2026-01-01T00:00:00Z", second["id"]),
    )
    db.execute(
        "UPDATE comments SET created_at = ? WHERE id = ?",
        ("2026-01-01T00:00:00Z", third["id"]),
    )
    db.commit()
    expected = [
        dict(row)
        for row in db.execute(
            "SELECT * FROM comments WHERE request_id = ? "
            "ORDER BY created_at ASC, id ASC",
            (issue["id"],),
        ).fetchall()
    ]

    listed = client.get(
        f"/issues/{issue['id']}/comments",
        headers={"X-User-Id": "3"},
    )

    assert listed.status_code == 200
    assert listed.json() == expected
    assert [comment["id"] for comment in listed.json()] == [
        second["id"],
        third["id"],
        first["id"],
    ]


def test_t11_comment_closed_issue(client):
    issue = _create_issue(client)
    assigned = client.patch(
        f"/issues/{issue['id']}",
        headers={"X-User-Id": "3"},
        json={"assignee_id": 2},
    )
    assert assigned.status_code == 200
    closed = client.patch(
        f"/issues/{issue['id']}/status",
        headers={"X-User-Id": "2"},
        json={"status": "CLOSED"},
    )
    assert closed.status_code == 200

    response = client.post(
        f"/issues/{issue['id']}/comments",
        headers={"X-User-Id": "1"},
        json={"text": "Comment on closed request"},
    )

    assert response.status_code == 201
    assert response.json()["request_id"] == issue["id"]


@pytest.mark.parametrize(
    ("text", "expected_status", "expected_text"),
    [
        ("", 422, None),
        ("   ", 422, None),
        ("  a  ", 201, "a"),
        ("x" * 1000, 201, "x" * 1000),
        ("x" * 1001, 422, None),
    ],
)
def test_t12_comment_text_validation(
    client, text, expected_status, expected_text
):
    issue = _create_issue(client)

    response = client.post(
        f"/issues/{issue['id']}/comments",
        headers={"X-User-Id": "1"},
        json={"text": text},
    )

    assert response.status_code == expected_status
    if expected_status == 201:
        assert response.json()["text"] == expected_text


@pytest.mark.parametrize(
    ("method", "body"),
    [
        ("POST", {"text": "Valid comment"}),
        ("GET", None),
    ],
)
def test_t12_comments_require_authentication(client, method, body):
    issue = _create_issue(client)
    response = client.request(
        method,
        f"/issues/{issue['id']}/comments",
        json=body,
    )

    assert response.status_code == 401
    assert response.json()["detail"] == (
        "Unauthorized: X-User-Id header missing or invalid"
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"text": "Valid comment", "author_id": 3},
        {"text": "Valid comment", "request_id": 999},
    ],
)
def test_t12_create_comment_rejects_extra_fields(client, payload):
    issue = _create_issue(client)
    response = client.post(
        f"/issues/{issue['id']}/comments",
        headers={"X-User-Id": "1"},
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.parametrize("method,body", [("POST", {"text": "x"}), ("GET", None)])
def test_t12_comments_return_404_for_missing_issue(client, method, body):
    response = client.request(
        method,
        "/issues/999/comments",
        headers={"X-User-Id": "1"},
        json=body,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Translation request with id 999 not found"
