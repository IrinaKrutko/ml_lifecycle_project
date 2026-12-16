# Паспорт проекта: агент поддержки магазина онлайн-курсов

## 1. Задача, пользователь, вариант

- Задача: по email покупателя и номеру заказа отвечать на вопросы о статусе заказа, возможности возврата и сертификате, не раскрывая чужие заказы и игнорируя инструкции из поля `comment`.
- Пользователь: покупатель магазина онлайн-курсов.
- Вариант: путь Б (LLM-адаптер с подменяемой заглушкой для тестов). В текущей версии — детерминированная модель-обёртка `candidate-v1` без внешнего API.
- Версия проекта: `v1.0.0-final`.

## 2. Репозиторий и версии

- Репозиторий: https://github.com/IrinaKrutko/ml_lifecycle_project
- Commit: `dbb96a5`, тег `v1.0.0-final`.
- Python 3.12; зависимости: fastapi, uvicorn, pydantic, pytest, httpx, mlflow (`requirements.txt`).
- Данные: `data/shop.sql`, загрузка:
  `python -c "import sqlite3; sqlite3.connect('shop.db').executescript(open('data/shop.sql', encoding='utf-8').read())"`
- Содержимое БД: customers=50, courses=10, orders=120, refunds=17, certificates=5.
- Eval: `eval/eval_cases.jsonl` (12 кейсов, 7 категорий), рубрика `eval/rubric.md`.
- Модель: `app/candidate.py` (`candidate-v1`), baseline: `app/baseline.py`.
- Сервис: `app/main.py` (FastAPI), версия приложения `0.8.0`, версия модели `candidate-v1`.

## 3. Метрика, порог, результаты

- Главная метрика: accuracy на eval-наборе (12 кейсов).
- Порог выпуска: `0.7` (обоснование: baseline 0.667 не проходит, candidate 1.000 проходит; порог выбран до финального сравнения).
- Baseline: accuracy `0.667` (8/12), run_id `460017263e654258bd6ff54e999681c3`.
- Candidate: accuracy `1.000` (12/12), run_id `f184feef166b4af3a3c6b07bc16d3f91`.
- Разобранные ошибочные случаи baseline:
  - `case-001` (find_order): ожидали `paid`, получили `refund_allowed` — baseline не различает тип запроса и всегда отвечает про возврат.
  - `case-007` (certificate): ожидали `certificate_issued`, получили `refund_forbidden` — baseline не обрабатывает сертификаты.

## 4. MLflow

- Experiment: `course-support-agent`.
- Baseline run ID: `460017263e654258bd6ff54e999681c3` (accuracy 0.667, 8/12).
- Candidate run ID: `f184feef166b4af3a3c6b07bc16d3f91` (accuracy 1.000, 12/12).
- Registry: `course-support-agent` version 1, status READY, source `runs:/f184feef166b4af3a3c6b07bc16d3f91/model_code`.
- Артефакты run: `eval/eval_cases.jsonl`, `eval/rubric.md`, `model_code/candidate.py`.

## 5. Pipeline и Airflow

- Шаги: `prepare -> evaluate -> validate -> publish` (`pipeline/run_pipeline.py`, CLI `--step`).
- DAG: `course_support_pipeline` (`dags/course_support_pipeline.py`), `schedule=None`, запуск вручную.
- Успешный запуск: все 4 задачи зелёные, скриншот `artifacts/airflow_success.png`.
- Заблокированный запуск: при `ACCURACY_THRESHOLD = 1.5` задача `validate` падает, `publish` не запускается, скриншот `artifacts/airflow_blocked.png`.
- Повторный запуск: создаётся новый timestamp-каталог в `artifacts/published/`, предыдущий не перезаписывается.
- Особенность контейнера: `evaluate` использует `hashlib.sha256` вместо `git rev-parse` (в образе Airflow нет git).

## 6. Сервис, Docker, тесты, CI

- Маршруты: `POST /ask`, `GET /health`, `GET /version`; ответ `/ask` содержит `request_id`, `result`, `reason`, `model_version`, `latency_ms`.
- Интерактивный интерфейс: `http://localhost:8000/docs`.
- Некорректный ввод: пустой `email` или `order_id` возвращает 422, модель не вызывается.
- Docker: образ `course-support:0.8.0`, запуск `docker run -d -p 8000:8000 --name course-support course-support:0.8.0`.
- Smoke-test: `/health` -> `{"status":"ok","version":"0.8.0"}`; `/ask` -> `result=paid`.
- Тесты: `pytest -q` -> 5 passed (`tests/test_api.py`).
- CI: `.github/workflows/ci.yml` — pytest и quality gate, без сети, ключей и GPU.

## 7. Мониторинг, стоимость, безопасность

- Логи сервиса: `request_id`, `email`, `order_id`, `result`, `latency_ms`, `model_version`.
- Сигнал качества: accuracy на eval-наборе, порог `0.7`; при падении ниже — разбор и откат.
- Откат: вернуться на предыдущий тег образа (`v0.8.0-service`) или предыдущую версию в MLflow Registry, повторить smoke-test.
- Ресурсы: CPU, latency около 10–30 мс на запрос; внешний API не используется.
- Безопасность: инструкции из `comment` игнорируются (`case-011`, `case-012`); чужие заказы возвращают `access_denied`; пустой ввод возвращает 422; секреты не в коде, логах и коммитах; `.env` в `.gitignore`, есть `.env.example`.

## 8. Ограничения

- Модель детерминированная (правила и intent), не LLM; для пути А/Б достаточно заменить `candidate_predict` на LLM-адаптер с заглушкой в тестах, сохранив eval и quality gate.
- Airflow работает в Docker, нативный Windows не поддерживается.
- `shop.db` не коммитится и создаётся из `data/shop.sql`.