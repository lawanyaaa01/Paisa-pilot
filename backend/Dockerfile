FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    PATH="/service/.venv/bin:$PATH"

WORKDIR /service
RUN pip install --no-cache-dir "uv>=0.9,<1"

# Dependencies change rarely, so they get their own cached layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

RUN useradd --create-home --uid 10001 service
USER service

EXPOSE 8000

# The proxy in front (Render or nginx) terminates HTTPS and sets the forwarded headers.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips '*'"]
