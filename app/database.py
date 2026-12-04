import sqlite3
from pathlib import Path

# Схема БД суворо за контрактом ЛР1
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS issues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN',
    priority TEXT DEFAULT NULL,
    assignee_id INTEGER REFERENCES users(id),
    author_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    author_id INTEGER NOT NULL REFERENCES users(id),
    request_id INTEGER NOT NULL REFERENCES issues(id),
    created_at TEXT NOT NULL
);
"""

# Наші 3 користувачі з ЛР1
USERS = [
    (1, "Agent A", "Translator"),
    (2, "Agent B", "Translator"),
    (3, "Team Lead", "Manager")
]

def connect(db_path: str) -> sqlite3.Connection:
    """Створює з'єднання з БД та вмикає підтримку зовнішніх ключів."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row  # Щоб звертатися до колонок за іменами (row['title'])
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db(conn: sqlite3.Connection) -> None:
    """Ініціалізує таблиці та додає користувачів, якщо їх ще немає."""
    conn.executescript(SCHEMA)
    conn.executemany("INSERT OR IGNORE INTO users (id, name, role) VALUES (?, ?, ?)", USERS)
    conn.commit()