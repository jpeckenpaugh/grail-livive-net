FROM python:3.14-slim

RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
COPY src ./src
COPY schema.sql ./
COPY config ./config
COPY web ./web

ENV PYTHONPATH=/app/src

EXPOSE 8765
CMD ["python3", "-m", "http.server", "8765", "-d", "web"]
