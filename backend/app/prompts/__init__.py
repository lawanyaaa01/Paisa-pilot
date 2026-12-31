"""Versioned prompts. Add a new file for a new version and switch the constant below."""

from pathlib import Path

PROMPT_FOLDER = Path(__file__).parent

UNDERSTAND_MESSAGE = "understand_message_v2"
READ_RECEIPT = "read_receipt_v2"
RETELL_CHOICES = "retell_choices_v1"
WORD_IDEAS = "word_ideas_v1"


def load_prompt(name: str) -> str:
    return (PROMPT_FOLDER / f"{name}.txt").read_text(encoding="utf-8")
