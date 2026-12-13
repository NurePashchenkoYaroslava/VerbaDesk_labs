# Mini Translation Tracker - VerbaDesk

Автори: Нікітіна Олександра Володимирівна, Пащенко Ярослава Олегівна

## Про проєкт

VerbaDesk — це внутрішня MVP вебсистема для невеликого бюро перекладів. Вона призначена для централізованої реєстрації, відстеження та координації виконання запитів на переклад від клієнтів.

## Локальний запуск і перевірки (Python 3.13)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt

# Запуск API (Swagger: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs))
python -m uvicorn app.main:create_app --factory --reload --host 127.0.0.1

# Тести, лінтер і перевірка безпеки
python -m pytest -q
python -m ruff check app tests --select E4,E7,E9,F,I
python -m bandit -r app
```

## AI-тріаж заявок (`FR-08`, ЛР4)

Маршрут `POST /issues/{id}/triage` пропонує категорію (`frontend`, `backend`, `account`, `other`), пріоритет (`low`, `medium`, `high`) та короткий підсумок українською мовою без зміни записів у БД (`needs_review = true`).

> **Предметна область тріажу:** VerbaDesk керує заявками бюро перекладів, а модуль `FR-08` (`POST /issues/{id}/triage`) класифікує **технічні звернення й інциденти щодо роботи самої платформи VerbaDesk** за чотирма компонентами: `frontend` (інтерфейс і верстка), `backend` (сервер, API, БД, експорт), `account` (вхід, сесії, права доступу) та `other` (документація, побажання чи звернення без уточненого компонента).

### Як працюють правила (`RuleBasedClassifier`) та добір карток

1. **Картки категорій (`data/category_cards.json`):** містять 4 правила (`C-ACCOUNT`, `C-BACKEND`, `C-FRONTEND`, `C-OTHER`) та списки ключових слів і основ слів.
2. **Пошук карток (`select_cards`):** текст `title + description` токенізується у нижньому регістрі; рахуються збіги ключових фраз і префіксів слів. Обираються до **2 карток** із балом `> 0` (за рівних балів діє порядок: `account`, `backend`, `frontend`, `other`). Якщо збігів немає, обирається лише `C-OTHER`.
3. **Класифікація категорії:** проблеми доступу, входу, паролів або перегляду чужих приватних записів мають пріоритет `account` (зокрема над `backend`); далі перемагає категорія з найбільшою кількістю збігів ключових слів, а за відсутності збігів — `other`.
4. **Класифікація пріоритету:**
   - `high` — підтверджена втрата даних, порушення розмежування доступу або повна недоступність основної функції всім користувачам без обхідного шляху;
   - `low` — косметичні дефекти, документація, побажання нових можливостей або явна вказівка, що всі функції працюють і збоїв немає;
   - `medium` — часткова працездатність, вплив на одного користувача, наявний обхідний шлях або брак відомостей про наслідки.
5. **Підсумок (`summary`):** нормалізований текст опису заявки (до 160 символів по межі слова).
6. **Надійність та fallback:** сира відповідь провайдера перевіряється на розмір `<= 4096` байтів UTF-8 **до** парсингу JSON, далі валідується Pydantic-схемою (`Suggestion` або `ReadCard`/`Finish`). За будь-якого збою (`timeout`, `unavailable`, `invalid_output`) або при `provider=disabled` сервіс повертає `HTTP 200` із порадою від правил (`source = "rule_based"`, `fallback_used = true`).

### Налаштування та запуск без мережі

- `VERBADESK_TRIAGE_PROVIDER`: `disabled` (типово, правила без викликів провайдера), `mock` (тестовий двійник `MockLLM`) або `llm` (опційний локальний адаптер `OllamaProvider`, таймаут `8` с).
- `VERBADESK_TRIAGE_MODE`: `base` (типово, до 2 карток і 1 виклик) або `agent` (до 2 викликів із можливістю одноразового `lookup_card`).

```powershell
# Локальний запуск сервера в автономному режимі (правила)
$env:VERBADESK_TRIAGE_PROVIDER="disabled"
$env:VERBADESK_TRIAGE_MODE="base"
.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --reload

# Демонстрація та перевірка агентного режиму (finish та одноразовий lookup_card)
$env:VERBADESK_TRIAGE_MODE="agent"
.venv\Scripts\python.exe -m pytest tests/test_triage_agent.py -q

# Оцінювання на контрольних наборах (D01-D04 та TRI-01..TRI-20) та збереження звітів у reports/lr4/
.venv\Scripts\python.exe scripts/evaluate_triage.py

# Повна перевірка тестів, лінтера та статичного аналізатора безпеки
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check app tests scripts --select E4,E7,E9,F,I
.venv\Scripts\python.exe -m bandit -r app scripts
```
