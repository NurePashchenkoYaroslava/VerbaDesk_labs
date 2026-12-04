from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException

from app.database import connect, init_db
from app.schemas import IssueCreate, IssueResponse
from app.services import authenticate_user, create_issue, get_issue, list_issues


def create_app(db_path: str = "data/app.db") -> FastAPI:
    # 1. Підключення та ініціалізація бази даних
    conn = connect(db_path)
    init_db(conn)

    # 2. Створення екземпляра FastAPI
    app = FastAPI(title="VerbaDesk API")
    app.state.db = conn

    def require_user_id(
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> int:
        return authenticate_user(x_user_id)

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
    def get_issues(_user_id: int = Depends(require_user_id)):
        return [dict(row) for row in list_issues(conn)]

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

    return app