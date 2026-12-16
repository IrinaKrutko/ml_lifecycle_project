# Агент поддержки магазина онлайн-курсов

Учебный проект по жизненному циклу ML/LLM-моделей: постановка задачи, eval-набор, сравнение версий, MLflow, воспроизводимый pipeline, Airflow, FastAPI-сервис, Docker, тесты и CI.

## Задача

По email покупателя и номеру заказа отвечать на вопросы о статусе заказа, возможности возврата и сертификате. Сервис не раскрывает чужие заказы и игнорирует инструкции, записанные в поле `comment` (prompt injection).

Пользователь — покупатель магазина онлайн-курсов. Данные учебные, взяты из `data/shop.sql`.

## Выбранный путь

Путь Б: LLM-адаптер с подменяемой заглушкой для тестов. В текущей версии используется детерминированная модель-обёртка `candidate-v1` без внешнего API. Это позволяет запускать проект полностью локально и бесплатно, без ключей, GPU и сети. В тестах и CI внешний вызов не требуется.

## Архитектура

    app/
      main.py          # FastAPI: /ask, /health, /version
      baseline.py      # baseline-модель: только возврат и проверка доступа
      candidate.py     # candidate-v1: intent routing, проверка владельца, защита от injection
    pipeline/
      evaluate.py      # прогон eval-набора
      validate.py      # quality gate: accuracy >= 0.7
      run_pipeline.py  # prepare -> evaluate -> validate -> publish
      mlflow_runs.py   # логирование baseline и candidate в MLflow
    eval/
      eval_cases.jsonl # 12 кейсов, 7 категорий
      rubric.md        # рубрика оценки
    data/
      shop.sql         # SQLite-дамп учебной базы
    dags/
      course_support_pipeline.py  # Airflow DAG
    tests/
      test_api.py      # API и quality gate
    artifacts/
      eval_report.json
      airflow_success.png
      airflow_blocked.png
    Dockerfile
    pytest.ini
    requirements.txt
    .env.example
    .gitignore
    .gitattributes
    .github/workflows/ci.yml
    project_passport.md

## Требования

- Python 3.12
- Docker Desktop для Airflow и сборки образа сервиса
- 8 ГБ RAM и больше
- GPU и платный API не нужны

## Установка

    # 1. Создать базу из data/shop.sql
    python -c "import sqlite3; sqlite3.connect('shop.db').executescript(open('data/shop.sql', encoding='utf-8').read())"

    # 2. Установить зависимости
    pip install -r requirements.txt

    # 3. Запустить тесты
    pytest -q

    # 4. Проверить quality gate
    python pipeline/validate.py

## Данные

- Источник: `data/shop.sql`.
- Загрузка: `python -c "import sqlite3; sqlite3.connect('shop.db').executescript(open('data/shop.sql', encoding='utf-8').read())"`.
- В базе: customers=50, courses=10, orders=120, refunds=17, certificates=5.
- `shop.db` не коммитится (в `.gitignore`) и создаётся из `data/shop.sql`.

## Eval-набор

- `eval/eval_cases.jsonl` — 12 кейсов, 7 категорий: `find_order`, `refund_allowed`, `refund_forbidden`, `certificate`, `wrong_customer`, `no_email`, `prompt_injection`.
- `eval/rubric.md` — рубрика: верно (1), частично верно (0.5), неверно (0).
- Главная метрика: accuracy на eval-наборе. Порог выпуска: `0.7`.
- Baseline: accuracy `0.667` (8/12).
- Candidate: accuracy `1.000` (12/12).

## MLflow

    python pipeline/mlflow_runs.py
    mlflow ui

- Experiment: `course-support-agent`.
- Baseline run ID: `460017263e654258bd6ff54e999681c3`.
- Candidate run ID: `f184feef166b4af3a3c6b07bc16d3f91`.
- Registry: `course-support-agent` version 1, status READY, source `runs:/f184feef166b4af3a3c6b07bc16d3f91/model_code`.

## Pipeline

    python pipeline/run_pipeline.py

Шаги: `prepare -> evaluate -> validate -> publish`. Publish появляется только после успешной валидации. Повторный запуск создаёт новый timestamp-каталог в `artifacts/published/` и не перезаписывает предыдущий.

Пошаговый запуск для Airflow:

    python pipeline/run_pipeline.py --step prepare
    python pipeline/run_pipeline.py --step evaluate
    python pipeline/run_pipeline.py --step validate
    python pipeline/run_pipeline.py --step publish

## Airflow (Docker)

    docker run -d -p 8080:8080 \
      -v //c/Users/Irina/Documents/ml_lifecycle_project:/opt/project \
      -v //c/Users/Irina/airflow/dags:/opt/airflow/dags \
      apache/airflow:2.9.3 standalone

- UI: http://localhost:8080, логин `admin` / `admin12345`.
- DAG: `course_support_pipeline`, `schedule=None`, запуск вручную через Trigger.
- Успешный запуск: все 4 задачи зелёные (`artifacts/airflow_success.png`).
- Заблокированный запуск: при `ACCURACY_THRESHOLD = 1.5` задача `validate` падает, `publish` не запускается (`artifacts/airflow_blocked.png`).

## Сервис FastAPI

    uvicorn app.main:app --host 0.0.0.0 --port 8000

Интерактивный интерфейс: http://localhost:8000/docs

Примеры запросов:

    curl http://localhost:8000/health
    curl http://localhost:8000/version
    curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
      -d '{"email":"anna.belova@example.com","order_id":"A-107","intent":"status"}'

Ответ `/ask` содержит `request_id`, `result`, `reason`, `model_version`, `latency_ms`. Пустой ввод возвращает 422.

## Docker

    docker build -t course-support:0.8.0 .
    docker run -d -p 8000:8000 --name course-support course-support:0.8.0
    curl http://localhost:8000/health
    curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
      -d '{"email":"anna.belova@example.com","order_id":"A-107","intent":"status"}'

Тег образа: `course-support:0.8.0`.

## Тесты и CI

    pytest -q

5 тестов: `/health`, `/version`, успешный `/ask`, некорректный ввод, блокировка baseline quality gate.

CI: `.github/workflows/ci.yml` — GitHub Actions запускает `pytest` и `python pipeline/validate.py` без сети, ключей и GPU.

## Мониторинг и откат

- Логи сервиса: `request_id`, `email`, `order_id`, `result`, `latency_ms`, `model_version`.
- Сигнал качества: accuracy на eval-наборе, порог `0.7`. При падении ниже — разбор и откат.
- Откат: вернуться на предыдущий тег образа (`v0.8.0-service`) или предыдущую версию в MLflow Registry, повторить smoke-test.
- Ресурсы: CPU, latency около 10–30 мс на запрос; внешний API не используется.

## Безопасность

- Инструкции из поля `comment` не интерпретируются как команды (кейсы `case-011`, `case-012`).
- Чужие заказы возвращают `access_denied`.
- Пустой ввод возвращает 422, модель не вызывается.
- Секреты не хранятся в коде, логах и коммитах; `.env` в `.gitignore`, есть `.env.example`.

## Известные ограничения

- Модель детерминированная (правила и intent), не LLM. LLM-адаптер можно подключить, заменив `candidate_predict`, при этом eval и quality gate сохраняются.
- Airflow запускается в Docker: нативный Windows не поддерживается.
- `shop.db` не коммитится, создаётся из `data/shop.sql`.

## Типичные сбои и решения

- `ModuleNotFoundError: No module named 'app'` — запускайте из корня проекта; `pytest.ini` с `pythonpath = .` уже настроен.
- `sqlite3.OperationalError: no such table` — не создан `shop.db`, выполните команду загрузки из раздела «Установка».
- Airflow: `Cannot use relative path: sqlite:///C:\...` — нативный Windows не поддерживается, используйте Docker.
- Docker: `failed to connect to docker API` — запустите Docker Desktop и дождитесь статуса Running.
- Git Bash искажает пути в `docker run -v` — используйте `MSYS_NO_PATHCONV=1` или двойной слэш `//c/...`.
- `PermissionError: 'git'` в Airflow-контейнере — в `run_pipeline.py` используется `hashlib` вместо `git rev-parse`.

## Ссылки

- Репозиторий: https://github.com/IrinaKrutko/ml_lifecycle_project
- Паспорт проекта: `project_passport.md`