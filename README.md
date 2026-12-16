# Агент поддержки магазина онлайн-курсов

Проект по жизненному циклу ML/LLM-моделей: от постановки задачи и eval-набора до сервиса, Docker, CI и мониторинга.

## Задача и пользователь

- Задача: по email покупателя и номеру заказа отвечать на вопросы о статусе заказа, возможности возврата и сертификате, не раскрывая чужие заказы и игнорируя инструкции из поля comment.
- Пользователь: покупатель магазина онлайн-курсов.
- Вариант: путь Б (LLM-адаптер с заглушкой для тестов); фактически — детерминированная модель-обёртка candidate-v1 без внешнего API.
- Версия проекта: v1.0.0-final.

## Архитектура

    app/
      main.py          # FastAPI: /ask, /health, /version
      baseline.py      # baseline-модель (только возврат/доступ)
      candidate.py     # candidate-v1 (intent routing + injection-safe)
    pipeline/
      evaluate.py      # прогон eval-набора
      validate.py      # quality gate (порог accuracy >= 0.7)
      run_pipeline.py  # prepare -> evaluate -> validate -> publish
      mlflow_runs.py   # логирование baseline и candidate в MLflow
    eval/
      eval_cases.jsonl # 12 кейсов, 7 категорий
      rubric.md        # рубрика оценки
    data/
      shop.sql         # источник данных (SQLite-дамп)
    dags/
      course_support_pipeline.py  # Airflow DAG
    tests/
      test_api.py      # API + quality gate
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

## Требования к компьютеру

- Python 3.12
- Docker Desktop (для Airflow и сборки образа сервиса)
- 8 ГБ RAM и больше
- GPU и платный API не требуются

## Установка

    # 1. Создать базу из data/shop.sql
    python -c "import sqlite3; sqlite3.connect('shop.db').executescript(open('data/shop.sql', encoding='utf-8').read())"

    # 2. Установить зависимости
    pip install -r requirements.txt

    # 3. Проверить тесты
    pytest -q

    # 4. Проверить quality gate
    python pipeline/validate.py

## Данные

- Источник: data/shop.sql (тег v0.1.0-data).
- Загрузка: python -c "import sqlite3; sqlite3.connect('shop.db').executescript(open('data/shop.sql', encoding='utf-8').read())"
- Фактическое содержимое: customers=50, courses=10, orders=120, refunds=17, certificates=5.
- shop.db не коммитится (в .gitignore), создаётся из data/shop.sql.

## Eval-набор

- eval/eval_cases.jsonl — 12 кейсов, 7 категорий: find_order, refund_allowed, refund_forbidden, certificate, wrong_customer, no_email, prompt_injection.
- eval/rubric.md — рубрика: верно (1), частично верно (0.5), неверно (0).
- Версия eval: v0.2.1-eval-fix.
- Метрика: accuracy на eval-наборе. Порог: 0.7.
- Baseline: accuracy 0.667 (8/12). Candidate: accuracy 1.000 (12/12).

## MLflow

    python pipeline/mlflow_runs.py
    mlflow ui

- Experiment: course-support-agent.
- Baseline run ID: 460017263e654258bd6ff54e999681c3 (accuracy 0.667).
- Candidate run ID: f184feef166b4af3a3c6b07bc16d3f91 (accuracy 1.000).
- Registry: course-support-agent version 1, status READY, source runs:/f184feef166b4af3a3c6b07bc16d3f91/model_code.

## Pipeline

    python pipeline/run_pipeline.py

Шаги: prepare -> evaluate -> validate -> publish. Publish появляется только после успешной валидации. Повторный запуск создаёт новый timestamp-каталог в artifacts/published/, старый не перезаписывается.

Пошаговый запуск (используется в Airflow):

    python pipeline/run_pipeline.py --step prepare
    python pipeline/run_pipeline.py --step evaluate
    python pipeline/run_pipeline.py --step validate
    python pipeline/run_pipeline.py --step publish

## Airflow (Docker)

    docker run -d -p 8080:8080 \
      -v //c/Users/Irina/Documents/ml_lifecycle_project:/opt/project \
      -v //c/Users/Irina/airflow/dags:/opt/airflow/dags \
      apache/airflow:2.9.3 standalone

- UI: http://localhost:8080, логин admin / admin12345.
- DAG: course_support_pipeline, schedule=None — запуск вручную (кнопка Trigger).
- Успешный запуск: все 4 задачи зелёные (artifacts/airflow_success.png).
- Заблокированный запуск: при ACCURACY_THRESHOLD = 1.5 задача validate падает, publish не запускается (artifacts/airflow_blocked.png).

## Сервис FastAPI

    uvicorn app.main:app --host 0.0.0.0 --port 8000

Примеры запросов:

    curl http://localhost:8000/health
    curl http://localhost:8000/version
    curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
      -d '{"email":"anna.belova@example.com","order_id":"A-107","intent":"status"}'

Ответ /ask содержит request_id, result, reason, model_version, latency_ms. Пустой ввод -> 422.

## Docker

    docker build -t course-support:0.8.0 .
    docker run -d -p 8000:8000 --name course-support course-support:0.8.0
    curl http://localhost:8000/health
    curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
      -d '{"email":"anna.belova@example.com","order_id":"A-107","intent":"status"}'

Тег образа: course-support:0.8.0.

## Тесты и CI

    pytest -q

5 тестов: /health, /version, успешный /ask, некорректный ввод, блокировка baseline quality gate.

CI: .github/workflows/ci.yml — GitHub Actions запускает pytest и python pipeline/validate.py без сети, ключей и GPU.

## Мониторинг и откат

- Логи сервиса: request_id, email, order_id, result, latency_ms, model_version.
- Сигнал качества: accuracy на eval-наборе; порог 0.7. При падении ниже — разбор и откат.
- Откат: вернуться на предыдущий тег образа (v0.8.0-service) или предыдущую версию в MLflow Registry.
- Стоимость: внешний API не используется, ресурсы — CPU, latency ~12–30 мс на запрос.

## Безопасность

- Prompt injection из поля comment игнорируется (кейсы case-011, case-012).
- Чужие заказы -> access_denied.
- Пустой ввод -> 422, модель не вызывается.
- Секреты не в коде, логах и коммитах; .env в .gitignore, есть .env.example.

## Известные ограничения

- Модель детерминированная (правила + intent), не LLM; для пути А/Б нужно заменить candidate_predict на LLM-адаптер с заглушкой в тестах.
- Airflow не работает на нативном Windows — только Docker/WSL.
- shop.db не коммитится, создаётся из data/shop.sql.
- В eval-наборе 12 кейсов (в исходном shop.sql было 220 заказов, в текущей версии — 120; расхождение зафиксировано).

## Типичные сбои и решения

- ModuleNotFoundError: No module named 'app' -> запускайте из корня проекта; pytest.ini с pythonpath = . уже настроен.
- sqlite3.OperationalError: no such table -> не создан shop.db; выполните команду загрузки из раздела «Установка».
- Airflow: Cannot use relative path: sqlite:///C:\... -> нативный Windows не поддерживается, используйте Docker.
- Docker: failed to connect to docker API -> запустите Docker Desktop и дождитесь статуса Running.
- Git Bash искажает пути в docker run -v -> используйте MSYS_NO_PATHCONV=1 или двойной слэш //c/...
- PermissionError: 'git' в Airflow-контейнере -> в run_pipeline.py используется hashlib вместо git rev-parse.

## Ссылки

- Репозиторий: https://github.com/IrinaKrutko/ml_lifecycle_project
- Паспорт проекта: project_passport.md