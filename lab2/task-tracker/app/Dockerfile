# ---------- общий этап: зависимости и код ----------
FROM python:3.12-slim AS base
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# ---------- этап тестов: собирается только по запросу ----------
FROM base AS test
RUN pip install --no-cache-dir pytest httpx
RUN python -m pytest -q tests

# ---------- итоговый образ (этап по умолчанию) ----------
FROM base AS prod
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
