"""One definition of "today", in the users' timezone rather than the server's."""

from datetime import date, datetime

from app.config import get_settings


def current_date() -> date:
    return datetime.now(get_settings().zone).date()
