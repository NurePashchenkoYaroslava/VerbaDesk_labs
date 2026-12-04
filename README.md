# Mini Translation Tracker - VerbaDesk

Автори: Нікітіна Олександра Володимирівна, Пащенко Ярослава Олегівна

## Про проєкт

VerbaDesk — це внутрішня MVP вебсистема для невеликого бюро перекладів. Вона призначена для централізованої реєстрації, відстеження та координації виконання запитів на переклад від клієнтів.

## Локальний запуск і перевірки (Python 3.13)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt

# Запуск API (Swagger: http://127.0.0.1:8000/docs)
python -m uvicorn app.main:create_app --factory --reload --host 127.0.0.1

# Тести, лінтер і перевірка безпеки
python -m pytest -q
python -m ruff check app tests --select E4,E7,E9,F,I
python -m bandit -r app
```
