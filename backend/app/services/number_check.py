"""Makes sure text written by AI never contains a number the planner did not produce."""

import re

from app.services.offline_parser import DEVANAGARI_DIGITS

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def uses_only_known_numbers(text: str, facts_text: str) -> bool:
    return _numbers_in(text) <= _numbers_in(facts_text)


def _numbers_in(text: str) -> set[str]:
    found = NUMBER.findall(text.translate(DEVANAGARI_DIGITS))
    return {number.replace(",", "").removesuffix(".00") for number in found}
