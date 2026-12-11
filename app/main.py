import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, TypeVar

from fastapi import Body, Depends, FastAPI, Header, HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app.database import connect, init_db
from app.schemas import (
    CommentCreate,
    CommentResponse,
    IssueCreate,
    IssueResponse,
    IssueStatusUpdate,
    IssueUpdate,
    TriageResponse,
)
from app.services import (
    authenticate_user,
    create_comment,
    create_issue,
    ensure_manager_can_change,
    get_issue,
    get_issue_for_status_update,
    list_comments,
    list_issues,
    update_issue,
    update_issue_status,
)
from app.triage import (
    OllamaProvider,
    TextProvider,
    TriageService,
)

BodyModel = TypeVar("BodyModel", bound=BaseModel)


def validate_body(payload: object, model: type[BodyModel]) -> BodyModel:
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc


def create_app(
    db_path: str = "data/app.db",
    provider_mode: Literal["disabled", "mock", "llm"] | None = None,
    algorithm_mode: Literal["base", "agent"] | None = None,
    provider: TextProvider | None = None,
    cards_path: Path | str | None = None,
) -> FastAPI:
    # 1. Підключення та ініціалізація бази даних
    conn = connect(db_path)
    init_db(conn)

    # 2. Створення екземпляра FastAPI
    app = FastAPI(title="VerbaDesk API")
    app.state.db = conn

    resolved_provider_mode = provider_mode or os.getenv(
        "VERBADESK_TRIAGE_PROVIDER",
        "mock" if provider is not None else "disabled",
    )
    resolved_algorithm_mode = algorithm_mode or os.getenv(
        "VERBADESK_TRIAGE_MODE", "base"
    )
    resolved_provider = provider
    if resolved_provider_mode == "llm" and resolved_provider is None:
        resolved_provider = OllamaProvider()

    triage_service = TriageService(
        provider_mode=resolved_provider_mode,  # type: ignore[arg-type]
        algorithm_mode=resolved_algorithm_mode,  # type: ignore[arg-type]
        provider=resolved_provider,
        cards_path=cards_path,
    )
    app.state.triage_service = triage_service

    def require_user_id(
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> int:
        return authenticate_user(x_user_id)

    def require_manager_for_patch(user_id: int, payload: object) -> None:
        if isinstance(payload, dict) and {"priority", "assignee_id"}.intersection(
            payload
        ):
            ensure_manager_can_change(conn, user_id)

    # 3. Маршрут для перевірки стану системи (п. 1.1 з api-contract.md)
    @app.get("/health")
    def health_check(_user_id: int = Depends(require_user_id)):
        return {
            "status": "ok",
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        }

    # 4. Допоміжний маршрут (п. 1.2 з api-contract.md)
    @app.get("/users")
    def get_users(_user_id: int = Depends(require_user_id)):
        rows = conn.execute("SELECT * FROM users").fetchall()
        return [dict(row) for row in rows]

    @app.post("/issues", response_model=IssueResponse, status_code=201)
    def post_issue(
        issue: IssueCreate,
        user_id: int = Depends(require_user_id),
    ):
        return dict(create_issue(conn, issue.title, issue.description, user_id))

    @app.get("/issues", response_model=list[IssueResponse])
    def get_issues(
        status: Literal["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"] | None = None,
        priority: Literal["Low", "Normal", "High", "Critical", "null"] | None = None,
        is_important: bool | None = None,
        _user_id: int = Depends(require_user_id),
    ):
        issues = list_issues(conn, status, priority, is_important)
        return [dict(row) for row in issues]

    @app.post(
        "/issues/{issue_id}/comments",
        response_model=CommentResponse,
        status_code=201,
    )
    def post_comment(
        issue_id: int,
        comment: CommentCreate,
        user_id: int = Depends(require_user_id),
    ):
        return dict(create_comment(conn, issue_id, comment.text, user_id))

    @app.get(
        "/issues/{issue_id}/comments",
        response_model=list[CommentResponse],
    )
    def get_comments(
        issue_id: int,
        _user_id: int = Depends(require_user_id),
    ):
        return [dict(row) for row in list_comments(conn, issue_id)]

    @app.get("/issues/{issue_id}", response_model=IssueResponse)
    def get_issue_by_id(
        issue_id: int,
        _user_id: int = Depends(require_user_id),
    ):
        issue = get_issue(conn, issue_id)
        if issue is None:
            raise HTTPException(
                status_code=404,
                detail=f"Translation request with id {issue_id} not found",
            )
        return dict(issue)

    @app.patch("/issues/{issue_id}", response_model=IssueResponse)
    def patch_issue(
        issue_id: int,
        payload: Any = Body(...),
        user_id: int = Depends(require_user_id),
    ):
        issue = get_issue(conn, issue_id)
        if issue is None:
            raise HTTPException(
                status_code=404,
                detail=f"Translation request with id {issue_id} not found",
            )
        if isinstance(payload, dict) and set(payload).issubset(
            {"id", "created_at"}
        ):
            return dict(issue)
        if issue["status"] == "CLOSED":
            raise HTTPException(
                status_code=409,
                detail="Cannot update a request in CLOSED status",
            )
        require_manager_for_patch(user_id, payload)
        patch = validate_body(payload, IssueUpdate)
        updated = update_issue(
            conn,
            issue,
            user_id,
            patch.model_dump(exclude_unset=True),
        )
        return dict(updated)

    @app.patch("/issues/{issue_id}/status", response_model=IssueResponse)
    def patch_issue_status(
        issue_id: int,
        payload: Any = Body(...),
        user_id: int = Depends(require_user_id),
    ):
        issue = get_issue_for_status_update(conn, issue_id, user_id)
        patch = validate_body(payload, IssueStatusUpdate)
        updated = update_issue_status(conn, issue, patch.status)
        return dict(updated)

    @app.post("/issues/{issue_id}/triage", response_model=TriageResponse)
    def triage_issue_endpoint(
        issue_id: int,
        _user_id: int = Depends(require_user_id),
    ):
        issue = get_issue(conn, issue_id)
        if issue is None:
            raise HTTPException(
                status_code=404,
                detail=f"Translation request with id {issue_id} not found",
            )
        result = triage_service.triage_issue(
            issue["id"], issue["title"], issue["description"]
        )
        return result.to_response()

    return app