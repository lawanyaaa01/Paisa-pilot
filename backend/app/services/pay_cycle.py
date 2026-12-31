"""Calendar maths for pay cycles and repeating payments. Handles 28 to 31 day months."""

from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from app.models import Frequency

MONTHS_BETWEEN_PAYMENTS = {
    Frequency.MONTHLY: 1,
    Frequency.QUARTERLY: 3,
    Frequency.YEARLY: 12,
}
PAYMENTS_PER_YEAR = {
    Frequency.WEEKLY: 52,
    Frequency.MONTHLY: 12,
    Frequency.QUARTERLY: 4,
    Frequency.YEARLY: 1,
}


@dataclass(frozen=True, slots=True)
class PayCycle:
    start: date
    end: date

    @property
    def total_days(self) -> int:
        return (self.end - self.start).days + 1


def add_months(anchor: date, months: int, day: int | None = None) -> date:
    """Move by whole months, clamping to the last day when the month is shorter."""
    month_index = anchor.year * 12 + anchor.month - 1 + months
    year, month = divmod(month_index, 12)
    wanted_day = day or anchor.day
    return date(year, month + 1, min(wanted_day, monthrange(year, month + 1)[1]))


def cycle_containing(day: date, payday: int) -> PayCycle:
    start = add_months(day, 0, payday)
    if day < start:
        start = add_months(day, -1, payday)
    return PayCycle(start, add_months(start, 1, payday) - timedelta(days=1))


def shift_cycle(cycle: PayCycle, cycles: int, payday: int) -> PayCycle:
    start = add_months(cycle.start, cycles, payday)
    return PayCycle(start, add_months(start, 1, payday) - timedelta(days=1))


def payment_dates(first_due_on: date, frequency: Frequency) -> Iterator[date]:
    """Every due date from the first one onwards, without end."""
    occurrence = 0
    while True:
        if frequency is Frequency.WEEKLY:
            yield first_due_on + timedelta(weeks=occurrence)
        else:
            yield add_months(first_due_on, occurrence * MONTHS_BETWEEN_PAYMENTS[frequency])
        occurrence += 1


def payment_dates_between(
    first_due_on: date, frequency: Frequency, start: date, end: date
) -> list[date]:
    dates: list[date] = []
    for due_on in payment_dates(first_due_on, frequency):
        if due_on > end:
            return dates
        if due_on >= start:
            dates.append(due_on)
    return dates


def monthly_cost(amount_paise: int, frequency: Frequency) -> int:
    return amount_paise * PAYMENTS_PER_YEAR[frequency] // 12


def next_payment_date(first_due_on: date, frequency: Frequency, today: date) -> date:
    return next(due_on for due_on in payment_dates(first_due_on, frequency) if due_on >= today)
