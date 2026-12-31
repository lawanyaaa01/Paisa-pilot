"""Rupee and paise helpers."""

from decimal import ROUND_HALF_UP, Decimal

PAISE_PER_RUPEE = 100
MAX_AMOUNT_PAISE = 100_00_00_000 * PAISE_PER_RUPEE


def rupees_to_paise(rupees: float) -> int:
    # Going through str keeps 19.99 exact instead of 19.989999999999998.
    return int((Decimal(str(rupees)) * PAISE_PER_RUPEE).quantize(Decimal(1), ROUND_HALF_UP))


def group_indian_digits(whole: int) -> str:
    """Write 1234567 as 12,34,567."""
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*groups, tail])


def format_rupees(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    whole, fraction = divmod(abs(paise), PAISE_PER_RUPEE)
    decimals = f".{fraction:02d}" if fraction else ""
    return f"{sign}₹{group_indian_digits(whole)}{decimals}"


def format_about(paise: int) -> str:
    """For averages and estimates, where paise would only pretend to be exact."""
    return format_rupees(round(paise / PAISE_PER_RUPEE) * PAISE_PER_RUPEE)
