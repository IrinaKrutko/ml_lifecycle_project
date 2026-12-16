FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir fastapi uvicorn pydantic

COPY app ./app
COPY pipeline ./pipeline
COPY eval ./eval
COPY data ./data

RUN python -c "import sqlite3; sqlite3.connect('shop.db').executescript(open('data/shop.sql', encoding='utf-8').read())"

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
