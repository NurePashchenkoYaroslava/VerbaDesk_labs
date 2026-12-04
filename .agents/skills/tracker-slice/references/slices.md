# Зрізи VerbaDesk

## А. Створення й читання

- Код: `app/schemas.py`, `app/services.py`, `app/main.py`, `app/database.py`
- Тести: `tests/conftest.py`, `tests/test_issues.py`
- Читати: `docs/api-contract.md` (POST /issues, GET /issues, GET /issues/{id})
- Критерії: `docs/requirements.md` (US-01, US-02)
- Сценарії: T01, T02, T03, T13

## В. Зміни й стани

- Код: `app/schemas.py`, `app/services.py`, `app/main.py`
- Тести: `tests/test_issues.py`
- Читати: `docs/api-contract.md` (PATCH /issues/{id}, PATCH /issues/{id}/status)
- Критерії: `docs/requirements.md` (US-03, US-04, US-05, правила PATCH)
- Сценарії: T07, T08, T09, T10, T14

## С. Коментарі

- Код: `app/schemas.py`, `app/services.py`, `app/main.py`
- Тести: `tests/test_comments.py`
- Читати: `docs/api-contract.md` (POST & GET /issues/{id}/comments)
- Критерії: `docs/requirements.md` (US-06)
- Сценарії: T11, T12

## D. Фільтри

- Код: `app/schemas.py`, `app/services.py`, `app/main.py`
- Тести: `tests/test_issues.py`
- Читати: `docs/api-contract.md` (GET /issues, параметри status, priority, is_important)
- Критерії: `docs/requirements.md` (D-04, US-02)
- Сценарії: T04, T05, T06
