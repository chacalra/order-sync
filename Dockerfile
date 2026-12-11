FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache && mkdir /data && chown nobody /data
COPY . .
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DATABASE_FILE=/data/orders.db DEMO_FOLDER=/data
USER nobody
VOLUME /data
# Only one worker: it delivers the orders one by one.
CMD ["uvicorn", "--factory", "order_sync.main:app", "--host", "0.0.0.0", "--port", "8000"]
