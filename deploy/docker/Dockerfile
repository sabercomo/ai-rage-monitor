FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    RAGE_DB=/data/rage.sqlite

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN pip install --no-cache-dir . \
    && groupadd --gid 10001 rage \
    && useradd --uid 10001 --gid rage --create-home --shell /usr/sbin/nologin rage \
    && mkdir -p /data \
    && chown -R rage:rage /data

USER rage

EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/health', timeout=2)"

CMD ["rage", "serve", "--host", "0.0.0.0", "--port", "8787"]
