FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AMBER_OFFLINE=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY web ./web
COPY data ./data
RUN pip install --no-cache-dir '.[ingestion]'

EXPOSE 8010
CMD ["amber-agents", "serve", "--host", "0.0.0.0", "--port", "8010"]
