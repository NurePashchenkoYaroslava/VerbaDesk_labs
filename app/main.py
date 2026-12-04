from fastapi import FastAPI
from app.database import connect, init_db
from datetime import datetime, timezone

def create_app(db_path: str = "data/app.db") -> FastAPI:
    # 1. Підключення та ініціалізація бази даних
    conn = connect(db_path)
    init_db(conn)

    # 2. Створення екземпляра FastAPI
    app = FastAPI(title="VerbaDesk API")

    # 3. Маршрут для перевірки стану системи (п. 1.1 з api-contract.md)
    @app.get("/health")
    def health_check():
        return {
            "status": "ok",
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        }

    # 4. Допоміжний маршрут (п. 1.2 з api-contract.md)
    @app.get("/users")
    def get_users():
        rows = conn.execute("SELECT * FROM users").fetchall()
        return [dict(row) for row in rows]

    return app