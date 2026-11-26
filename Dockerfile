# Runs the Portfolio Manager API (api/) — lets Railway build from the repo
# root without any dashboard settings.
FROM python:3.12-slim

WORKDIR /app

COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api/ .

ENV PYTHONUNBUFFERED=1

# Migrations run on every boot, then uvicorn serves on Railway's $PORT.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
