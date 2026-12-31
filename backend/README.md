# GoalGullak API

```
app/
  main.py            creates the FastAPI app, includes routers
  config.py          settings from environment variables
  db.py              PostgreSQL engine, session, get_db dependency
  models.py          ORM tables
  schemas.py         Pydantic request and response models
  routers/           endpoints grouped by resource, HTTP only
  services/          business logic, no HTTP details
  prompts/           versioned Gemini prompts
  dependencies.py    what routes can ask for with Depends
  resources.py       long-lived clients: Redis, MongoDB, Gemini, storage, AI queue
  cache.py           Redis cache and rate limiter
  security.py        password hashing and JWT
  errors.py          errors services raise
  error_handlers.py  maps those errors to HTTP responses
  middleware.py      request ids, access logs, size cap, security headers
  worker.py          answers AI requests in the background
  vapid_keys.py      makes the keys for notifications
migrations/          Alembic
tests/
```

Read these first, in this order:

1. `services/spending_history.py`: what a normal day, habit and lighter week look like
2. `services/goal_planner.py`: whether goals fit, and the three ways forward
3. `services/finance_service.py`: loads one person's money and runs both

## Commands

```bash
uv sync                                         # install
uv run alembic upgrade head                     # create or update tables
uv run uvicorn app.main:app --reload            # start, then open http://localhost:8000/docs
uv run pytest                                   # needs the databases from docker compose
uv run ruff check . && uv run mypy              # lint and type-check
uv run alembic revision --autogenerate -m "..." # after changing models.py
```

First-time setup is in [../docs/SETUP.md](../docs/SETUP.md).
