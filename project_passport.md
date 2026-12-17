# Паспорт проекта: агент поддержки магазина онлайн-курсов

## 1. Задача, пользователь, вариант

- Задача: по email покупателя, номеру заказа и тексту вопроса отвечать на вопросы о статусе заказа, возможности возврата и сертификате, не раскрывая чужие заказы и игнорируя инструкции из поля `comment`.
- Пользователь: покупатель магазина онлайн-курсов.
- Вариант: путь В (небольшая ML-модель, scikit-learn). Текст вопроса → интент (`status` / `refund` / `certificate`) классификатором TF-IDF + LogisticRegression; ответ — по правилам `eval/rules.md`. Реальный inference локально на CPU, без внешнего API.
- Версия проекта: `v1.1.0-final`.

## 2. Репозиторий и версии

- Репозиторий: https://github.com/IrinaKrutko/ml_lifecycle_project
- Commit: `34c3ee7` (базовая версия до исправлений), тег `v1.1.0-final` — на финальном коммите с исправлениями.
- Python 3.12; зависимости зафиксированы в `requirements.txt` (fastapi 0.115.6, uvicorn 0.34.0, pydantic 2.10.4, scikit-learn 1.6.0, joblib 1.4.2, pytest 8.3.4, httpx 0.28.1, mlflow 2.19.0).
- Данные: `data/shop.sql` (создаёт `shop.db` командой `python pipeline/run_pipeline.py --step prepare`); обучающая выборка интентов `data/intent_train.csv` (60 строк), её SHA-256 — в `model_meta.json` и `artifacts/eval_report.json`.
- Eval: `eval/eval_cases.jsonl` (12 кейсов, 7 категорий, поля `email`, `order_id`, `question`), рубрика `eval/rubric.md`, правила `eval/rules.md`. SHA-256 eval: `92333f53ebfc9a1ccdbd85698227977e47f51d66d234b27de6c444409c405f10`.
- Модель: `pipeline/train.py` → `artifacts/model/model.joblib`; версия `candidate-v2-1c87514c` (семантический хеш данных/параметров/seeds/sklearn); seed 42; гиперпараметры: TF-IDF ngram_range=(1,2), LogisticRegression max_iter=1000, C=5.0.
- Baseline: `app/baseline.py` (правила без классификации интента).
- Сервис: `app/main.py` (FastAPI), версия приложения `0.9.0`, версия модели `candidate-v2-1c87514c`.

## 3. Метрика, порог, результаты

- Главная метрика: accuracy на eval-наборе (12 кейсов, точное совпадение `result` с `expected`).
- Порог выпуска: `0.7` (ACCURACY_THRESHOLD; обоснование: baseline 0.667 не проходит, кандидат 1.000 проходит; порог выбран до финального сравнения).
- Baseline: accuracy `0.667` (8/12).
- Candidate: accuracy `1.000` (12/12), средняя латентность на кейс ~0.2 мс.
- Разобранные ошибочные случаи baseline:
  - `case-001` (find_order): ожидали `paid`, получили `refund_allowed` — baseline не различает тип запроса и всегда отвечает про возврат.
  - `case-007` (certificate): ожидали `certificate_issued`, получили `refund_forbidden` — baseline не обрабатывает сертификаты.
- Рубрика: `eval/rubric.md` (верно/частично/неверно); правила ответов: `eval/rules.md`.
- Изменение eval: добавлено поле `question`; удалена подсказка интента из категории кейса, модель классифицирует вопрос сама.

## 4. MLflow

- Experiment: `course-support-agent`.
- Baseline run ID: `281f0cb7d706498c8bc6d7dd8b0d15be` (accuracy 0.667).
- Candidate run ID: `f3a2130a03f14d168810e618e53cf648` (accuracy 1.000).
- Registry: зарегистрированная модель `course-support-intent`, версия 2, привязана к candidate run (`runs:/<candidate_run_id>/model`).
- Артефакты run: `eval/eval_cases.jsonl`, `eval/rubric.md`, `eval/rules.md`, `model_code/candidate.py`, `trace/request_trace.json`, у кандидата — модель `model/`.
- Trace/лог: `artifacts/request_trace.json` (request_id, хеш email, вопрос, prediction, версия модели, eval_sha, латентность).
- Теги run: `git_commit`, `eval_sha`, `eval_version`, `model_version`, `vectorizer`, `classifier`, `sklearn_version`.
- Актуальные ID пишутся в `artifacts/mlflow_info.json` после каждого запуска `pipeline/mlflow_runs.py`.

## 5. Pipeline и Airflow

- Шаги: `prepare -> train -> evaluate -> validate -> publish` (`pipeline/run_pipeline.py`, CLI `--step`).
- DAG: `course_support_pipeline` (`dags/course_support_pipeline.py`), `schedule=None`, запуск вручную, 5 BashOperator-задач.
- Образ Airflow: `airflow/Dockerfile` (apache/airflow:2.9.3 + scikit-learn/joblib).
- Успешный запуск: все 5 задач зелёные.
- Заблокированный запуск: при `ACCURACY_THRESHOLD=1.5` задача `validate` падает, `publish` не запускается; на скриншоте `artifacts/airflow_success.png` видны оба запуска (успешный и с упавшей validate).
- Повторный запуск: создаётся новый timestamp-каталог в `artifacts/published/` (с суффиксом при совпадении секунды), предыдущий не перезаписывается.

## 6. Сервис, Docker, тесты, CI

- Маршруты: `POST /ask`, `GET /health`, `GET /version`; ответ `/ask` содержит `request_id`, `result`, `reason`, `intent`, `confidence`, `model_version`, `latency_ms`.
- Интерактивный интерфейс: `http://localhost:8000/docs`.
- Некорректный ввод: пустой `email`, `order_id` или `question` возвращает 422, модель не вызывается. При отсутствии БД или модели — 503 с понятным сообщением.
- Настройки из переменных окружения (`.env.example`): `APP_VERSION`, `LOG_LEVEL`, `DB_PATH`, `MODEL_PATH`, `MODEL_VERSION`, `TODAY`, `INTENT_CONFIDENCE_MIN`, `ACCURACY_THRESHOLD`.
- Docker: образ `course-support:0.9.0`, запуск `docker run -d -p 8000:8000 --name course-support course-support:0.9.0`.
- Smoke-test: `/health` → `{"status":"ok","version":"0.9.0"}`; `/ask` → `result=paid`; `/version` → `model_version=candidate-v2-1c87514c`.
- Тесты: `pytest -q` → 7 passed (`tests/test_api.py`, `tests/conftest.py` готовит БД и модель).
- CI: `.github/workflows/ci.yml` — установка зависимостей, prepare, train, pytest, evaluate, validate без сети, ключей и GPU.

## 7. Мониторинг, стоимость, безопасность

- Логи сервиса: структурированный JSON — `ts`, `request_id`, `email_hash` (SHA-256, без сырого email), `order_id`, `question_len`, `result`, `intent`, `confidence`, `latency_ms`, `model_version`, `app_version`, `status`. Примеры — `artifacts/service_log_example.jsonl`.
- Сигнал качества: accuracy на eval-наборе, порог `0.7`; дополнительно доля `clarification_needed`, доля `access_denied`, доля 5xx, латентность. Порог разбора: accuracy < 0.7 или доля `clarification_needed` > 10 % → разбор и откат.
- Сбор истинных ответов: фактические статусы заказов и обращения поддержки; выборочная ручная проверка; накопленный батч добавляется в eval новой версией с фиксацией SHA-256.
- Откат: предыдущий каталог `artifacts/published/<timestamp>/` или предыдущая версия в Registry `course-support-intent`; перезапуск с `MODEL_PATH` и `MODEL_VERSION` на этот артефакт + smoke-test (`/health`, `/version`, `/ask`).
- Ресурсы: CPU, модель ~20 КБ, latency ~0.1–1 мс на запрос, внешний API не используется; денежная стоимость нулевая, затраты — CPU-время.
- Безопасность: инструкции из `comment` игнорируются (`case-011`, `case-012`); чужие заказы → `access_denied`; пустой ввод → 422; сырой email в логи не пишется; секретов в коде, логах и коммитах нет; `.env` в `.gitignore`, есть `.env.example`.

## 8. Ограничения

- Модель — небольшой TF-IDF + логистическая регрессия на 60 синтетических фразах: классифицирует только интент; ответы формируются правилами `eval/rules.md`.
- Поле `orders.comment` в правилах не используется — это защита от prompt injection.
- `shop.db`, `artifacts/model/`, `artifacts/published/` не коммитятся и создаются командами pipeline.
- Airflow запускается в Docker, нативный Windows не поддерживается.
