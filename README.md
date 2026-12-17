# Агент поддержки магазина онлайн-курсов

Учебный проект по жизненному циклу ML/LLM-моделей: постановка задачи, eval-набор, сравнение версий, MLflow, воспроизводимый pipeline, Airflow, FastAPI-сервис, Docker, тесты и CI.

## Задача

По email покупателя, номеру заказа и тексту вопроса отвечать на вопросы о статусе заказа, возможности возврата и сертификате. Сервис не раскрывает чужие заказы и игнорирует инструкции, записанные в поле `comment` (prompt injection).

Пользователь — покупатель магазина онлайн-курсов. Данные учебные, взяты из `data/shop.sql`.

## Выбранный путь

**Путь В: небольшая ML-модель (scikit-learn).** Текст вопроса классифицируется моделью `TfidfVectorizer + LogisticRegression` на один из интентов `status / refund / certificate`; ответ строится по бизнес-правилам (`eval/rules.md`) и данным `shop.db`. Обучение, оценка и inference выполняются локально на CPU, без внешнего API, ключей и GPU.

История выбора: изначально проект был оформлен как путь Б (LLM-адаптер с детерминированной заглушкой), но без реального inference и реальных вызовов провайдера это не соответствовало ТЗ. По ходу проекта выбран путь В; eval-набор, метрика и pipeline сохранены, добавлено обучение модели и версионирование её артефакта.

## Архитектура

    app/
      main.py          # FastAPI: /ask, /health, /version, JSON-логи без PII
      baseline.py      # baseline: правила без классификации интента (отвечает только про возврат)
      candidate.py     # candidate-v2: sklearn-классификатор интента + проверка доступа + правила
    pipeline/
      train.py         # обучение модели -> artifacts/model/model.joblib + model_meta.json
      evaluate.py      # прогон baseline и кандидата, отчёт и trace запроса
      validate.py      # quality gate: accuracy >= 0.7 (ACCURACY_THRESHOLD)
      run_pipeline.py  # prepare -> train -> evaluate -> validate -> publish
      mlflow_runs.py   # MLflow runs, Registry, артефакты
    dags/
      course_support_pipeline.py  # Airflow DAG, 5 задач
    eval/
      eval_cases.jsonl # 12 кейсов, 7 категорий, с текстом вопроса
      rubric.md        # рубрика оценки
      rules.md         # правила ответов агента
    data/
      shop.sql         # SQLite-дамп учебной базы (данные)
      intent_train.csv # обучающая выборка для классификатора интентов
    tests/
      conftest.py      # готовит БД и модель для тестов после чистого клонирования
      test_api.py      # API, риски, quality gate
    artifacts/
      eval_report.json           # отчёт evaluate (accuracy, ошибки, версии)
      request_trace.json         # пример trace запроса с версией модели
      service_log_example.jsonl  # примеры структурированных логов сервиса
      mlflow_info.json           # run ID, версия Registry, хеши
      airflow_success.png        # скриншот Airflow (успешный и заблокированный запуски)
    airflow/Dockerfile           # образ Airflow с scikit-learn/joblib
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

    # 1. Создать и активировать виртуальное окружение
    python3.12 -m venv .venv
    source .venv/bin/activate

    # 2. Установить зафиксированные зависимости
    pip install -r requirements.txt

    # 3. Подготовить БД и обучить модель
    python pipeline/run_pipeline.py --step prepare
    python pipeline/run_pipeline.py --step train

    # 4. Запустить тесты
    pytest -q

    # 5. Проверить quality gate
    python pipeline/run_pipeline.py --step validate

    # 6. Настройки (опционально) — скопировать пример
    cp .env.example .env

## Данные

- Источник заказов: `data/shop.sql`. Загрузка: `python pipeline/run_pipeline.py --step prepare`.
- В базе: customers=50, courses=10, orders=120, refunds=17, certificates=5.
- `shop.db` не коммитится (в `.gitignore`) и создаётся из `data/shop.sql`.
- Обучающая выборка интентов: `data/intent_train.csv` (60 фраз, 3 класса). Её SHA-256 сохраняется в `model_meta.json` и отчёте.

## Eval-набор

- `eval/eval_cases.jsonl` — 12 кейсов, 7 категорий: `find_order`, `refund_allowed`, `refund_forbidden`, `certificate`, `wrong_customer`, `no_email`, `prompt_injection`. У каждого кейса есть вход (`email`, `order_id`, `question`), ожидаемый результат, категория и id.
- `eval/rubric.md` — рубрика: верно (1), частично верно (0.5), неверно (0).
- `eval/rules.md` — правила ответов агента.
- Главная метрика: accuracy на eval-наборе. Порог выпуска: `0.7` (обоснование: baseline 0.667 не проходит, кандидат 1.000 проходит; порог выбран до финального сравнения).
- Baseline: accuracy `0.667` (8/12).
- Candidate: accuracy `1.000` (12/12), модель `candidate-v2-1c87514c`.
- Изменение eval: в набор добавлено поле `question` (текст вопроса), а подсказка интента из категории кейса (`INTENT_BY_CATEGORY`) удалена — модель определяет интент сама по тексту.

## MLflow

    python pipeline/mlflow_runs.py
    mlflow ui

- Experiment: `course-support-agent`.
- Baseline run ID: `281f0cb7d706498c8bc6d7dd8b0d15be` (accuracy 0.667).
- Candidate run ID: `f3a2130a03f14d168810e618e53cf648` (accuracy 1.000).
- Registry: зарегистрированная модель `course-support-intent`, версия 2, привязана к candidate run (`runs:/<run_id>/model`).
- Артефакты run: `eval/eval_cases.jsonl`, `eval/rubric.md`, `eval/rules.md`, `model_code/*.py`, `trace/request_trace.json`; у candidate — также модель `model/`.
- Теги run: `git_commit`, `eval_sha`, `eval_version`, `model_version`, `vectorizer`, `classifier`, `sklearn_version`.
- После повторного запуска актуальные ID и версия пишутся в `artifacts/mlflow_info.json`.

## Pipeline

    python pipeline/run_pipeline.py

Шаги: `prepare -> train -> evaluate -> validate -> publish`. Publish появляется только после успешной валидации. Повторный запуск создаёт новый timestamp-каталог в `artifacts/published/` (при совпадении секунды — суффикс) и не перезаписывает предыдущий. В каталоге публикации: `candidate.py`, `model.joblib`, `model_meta.json`, `eval_report.json`, `request_trace.json`, `manifest.json`.

Пошаговый запуск для Airflow:

    python pipeline/run_pipeline.py --step prepare
    python pipeline/run_pipeline.py --step train
    python pipeline/run_pipeline.py --step evaluate
    python pipeline/run_pipeline.py --step validate
    python pipeline/run_pipeline.py --step publish

## Airflow (Docker)

    # 1. Собрать образ с зависимостями модели
    docker build -t course-airflow:2.9.3 -f airflow/Dockerfile .

    # 2. Запустить Airflow с проектом и DAG
    docker run -d -p 8080:8080 \
      -v "$PWD":/opt/project \
      -v "$PWD/dags":/opt/airflow/dags \
      --name course-airflow \
      course-airflow:2.9.3 standalone

- UI: http://localhost:8080, логин `admin` (пароль из логов контейнера: `docker logs course-airflow | grep password`).
- DAG: `course_support_pipeline`, `schedule=None`, запуск вручную через Trigger. Задачи: `prepare -> train -> evaluate -> validate -> publish`.
- Успешный запуск: все 5 задач зелёные.
- Заблокированный запуск: при `ACCURACY_THRESHOLD=1.5` (можно задать переменной окружения или временно поправить порог; в контейнере: `-e ACCURACY_THRESHOLD=1.5`) задача `validate` падает, `publish` не запускается.
- Скриншот `artifacts/airflow_success.png` показывает оба запуска: успешный (все задачи зелёные) и заблокированный (`validate` красный, `publish` не выполнялся).

## Сервис FastAPI

    uvicorn app.main:app --host 0.0.0.0 --port 8000

Интерактивный интерфейс: http://localhost:8000/docs

Примеры запросов:

    curl http://localhost:8000/health
    curl http://localhost:8000/version
    curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
      -d '{"email":"anna.belova@example.com","order_id":"A-107","question":"Какой статус у моего заказа?"}'

Ответ `/ask` содержит `request_id`, `result`, `reason`, `intent`, `confidence`, `model_version`, `latency_ms`. Пустой ввод возвращает 422, модель не вызывается.

Настройки читаются из переменных окружения (имена — в `.env.example`): `APP_VERSION`, `LOG_LEVEL`, `DB_PATH`, `MODEL_PATH`, `MODEL_VERSION`, `TODAY`, `INTENT_CONFIDENCE_MIN`, `ACCURACY_THRESHOLD`. Учётные данные и токены не требуются.

## Docker

    docker build -t course-support:0.9.0 .
    docker run -d -p 8000:8000 --name course-support course-support:0.9.0
    curl http://localhost:8000/health
    curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
      -d '{"email":"anna.belova@example.com","order_id":"A-107","question":"Какой статус у моего заказа?"}'

Тег образа: `course-support:0.9.0`. В Dockerfile есть HEALTHCHECK; модель обучается при сборке образа (`prepare` и `train`).

## Тесты и CI

    pytest -q

7 тестов: `/health`, `/version`, успешный `/ask`, некорректный ввод, риск (чужой заказ и prompt injection), блокировка baseline quality gate, прохождение кандидатом quality gate. Тесты сами готовят БД и обучают модель (fixture в `tests/conftest.py`), поэтому проходят после чистого клона.

CI: `.github/workflows/ci.yml` — GitHub Actions ставит зависимости из `requirements.txt`, готовит БД, обучает модель, запускает `pytest`, `evaluate` и `validate` без сети, ключей и GPU.

## Мониторинг и откат

- Логи сервиса структурированные (JSON в stdout): `ts`, `request_id`, `email_hash` (SHA-256, без сырого email), `order_id`, `question_len`, `result`, `intent`, `confidence`, `latency_ms`, `model_version`, `app_version`, `status`. Пример — `artifacts/service_log_example.jsonl`, пример trace — `artifacts/request_trace.json`.
- Сигнал качества: accuracy на eval-наборе, порог `0.7`. Дополнительно в эксплуатации: доля `clarification_needed`, доля `access_denied`, доля 5xx, латентность.
- Порог разбора: падение accuracy ниже `0.7` на контрольном eval или рост доли `clarification_needed` выше 10 % — разбор и откат. Истинные ответы (подтверждение статуса/возврата) собираются из обращений поддержки и выборочной ручной проверки; после накопления новый размеченный батч добавляется в eval как новая версия (хеш eval фиксируется в отчёте и MLflow).
- Откат: взять предыдущий каталог из `artifacts/published/<timestamp>/` (или предыдущую версию в MLflow Registry `course-support-intent`) и перезапустить сервис с `MODEL_PATH` и `MODEL_VERSION` на этот артефакт, затем повторить smoke-test (`/health`, `/version`, `/ask`):

      MODEL_PATH=artifacts/published/<prev>/model.joblib \
      MODEL_VERSION=<version> \
      uvicorn app.main:app --port 8000

- Ресурсы: CPU, модель ~20 КБ, inference ~0.1–1 мс на запрос, внешний API не используется; стоимость — только CPU-время.

## Безопасность

- Инструкции из поля `comment` не интерпретируются как команды (кейсы `case-011`, `case-012`).
- Чужие заказы возвращают `access_denied`.
- Пустой ввод возвращает 422, модель не вызывается.
- В логи не попадает сырой email — только хеш; вопрос логируется длиной.
- Секреты не хранятся в коде, логах и коммитах; `.env` в `.gitignore`, есть `.env.example`.

## Известные ограничения

- Модель — небольшой TF-IDF + логистическая регрессия на 60 синтетических фразах; она классифицирует только интент, а не свободный ответ. Ответы строятся по правилам `eval/rules.md`.
- Таблица `orders.comment` в правилах не используется вообще — это и есть защита от инъекций.
- `shop.db`, `artifacts/model/` и `artifacts/published/` не коммитятся, создаются командами pipeline.
- Airflow запускается в Docker (нативный Windows-запуск не поддерживается).

## Типичные сбои и решения

- `ModuleNotFoundError: No module named 'app'` — запускайте из корня проекта; `pytest.ini` с `pythonpath = .` уже настроен.
- `sqlite3.OperationalError: no such table` или 503 `База данных не подготовлена` — выполните `python pipeline/run_pipeline.py --step prepare`.
- 503 `Модель не найдена` — выполните `python pipeline/run_pipeline.py --step train`.
- Airflow: `Cannot use relative path: sqlite:///C:\...` — нативный Windows не поддерживается, используйте Docker.
- Docker: `failed to connect to docker API` — запустите Docker Desktop и дождитесь статуса Running.
- Git Bash искажает пути в `docker run -v` — используйте `MSYS_NO_PATHCONV=1` или двойной слэш `//c/...`.
- `PermissionError: 'git'` в Airflow-контейнере — `git_commit()` в `pipeline/evaluate.py` уже имеет fallback (`GIT_COMMIT` или `unknown`).

## Ссылки

- Репозиторий: https://github.com/IrinaKrutko/ml_lifecycle_project
- Паспорт проекта: `project_passport.md`
