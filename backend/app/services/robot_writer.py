"""Asks Gemini to word things more personally. Runs only in the background worker.

What a choice or idea is, and every number in it, was already decided by the planner. A line
from Gemini with an unknown number is dropped and the plain wording is kept.
"""

import json
import logging
from collections.abc import Sequence
from datetime import date
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Goal, Language, Suggestion, SuggestionStatus, User, Writer
from app.prompts import RETELL_CHOICES, WORD_IDEAS, load_prompt
from app.schemas import ChoiceStoryResponse
from app.services.finance_service import load_finances
from app.services.gemini_client import GeminiClient
from app.services.goal_planner import PlanChoice
from app.services.goal_service import ToldChoices, explanation_facts
from app.services.number_check import uses_only_known_numbers

logger = logging.getLogger(__name__)

LANGUAGE_NAMES = {
    Language.ENGLISH: "English",
    Language.HINDI: "Hindi",
    Language.MARATHI: "Marathi",
}


class WordedIdea(BaseModel):
    title: str
    reason: str
    steps: list[str]


class WordedIdeas(BaseModel):
    ideas: list[WordedIdea]


class RobotWriter:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], gemini: GeminiClient) -> None:
        self._sessions = sessions
        self._gemini = gemini

    async def retell_choices(self, user_id: UUID, goal_id: UUID, today: date) -> None:
        async with self._sessions() as session:
            user = await session.get(User, user_id)
            goal = await session.get(Goal, goal_id)
            if user is None or goal is None or goal.user_id != user_id:
                return
            prepared = explanation_facts(await load_finances(session, user, today), goal_id)
        if prepared is None:
            return

        key, facts = prepared
        facts_text = json.dumps(facts, ensure_ascii=False)
        told = await self._gemini.generate(
            load_prompt(RETELL_CHOICES), _request(user.language, facts_text), ToldChoices
        )
        checked = {
            choice.value: _checked_story(
                getattr(told, choice.value),
                ChoiceStoryResponse.model_validate(facts["stories"][choice.value]),
                facts_text,
            ).model_dump()
            for choice in PlanChoice
        }
        async with self._sessions.begin() as session:
            await session.execute(
                update(Goal)
                .where(Goal.id == goal_id)
                .values(explanation=checked, explanation_key=key)
            )

    async def word_ideas(self, user_id: UUID) -> None:
        async with self._sessions() as session:
            user = await session.get(User, user_id)
            ideas = (
                await session.scalars(
                    select(Suggestion)
                    .where(
                        Suggestion.user_id == user_id,
                        Suggestion.status == SuggestionStatus.IDEA,
                        Suggestion.written_by == Writer.TEMPLATE,
                    )
                    .order_by(Suggestion.created_at, Suggestion.id)
                )
            ).all()
        if user is None or not ideas:
            return

        facts = [{"title": i.title, "reason": i.reason, "steps": i.steps} for i in ideas]
        worded = await self._gemini.generate(
            load_prompt(WORD_IDEAS),
            _request(user.language, json.dumps(facts, ensure_ascii=False)),
            WordedIdeas,
        )
        if len(worded.ideas) != len(ideas):
            logger.warning("gemini returned a different number of ideas, keeping ours")
            return
        async with self._sessions.begin() as session:
            for idea, words in zip(ideas, worded.ideas, strict=True):
                if not _is_usable(idea, words):
                    continue
                # The person may have answered while Gemini was thinking. Then leave it be.
                await session.execute(
                    update(Suggestion)
                    .where(Suggestion.id == idea.id, Suggestion.status == SuggestionStatus.IDEA)
                    .values(
                        title=words.title.strip(),
                        reason=words.reason.strip(),
                        steps=[step.strip() for step in words.steps],
                        written_by=Writer.GEMINI,
                    )
                )


def _request(language: Language, facts_text: str) -> str:
    return f"Language: {LANGUAGE_NAMES[language]}\nFacts: {facts_text}"


def _is_usable(idea: Suggestion, words: WordedIdea) -> bool:
    facts = " ".join([idea.title, idea.reason, *idea.steps])
    text = " ".join([words.title, words.reason, *words.steps])
    fits = 0 < len(words.title) <= Suggestion.title.type.length and (
        0 < len(words.reason) <= Suggestion.reason.type.length
    )
    if fits and words.steps and uses_only_known_numbers(text, facts):
        return True
    logger.warning("gemini's wording of an idea was not usable, keeping ours")
    return False


def _checked_story(
    told: ChoiceStoryResponse, original: ChoiceStoryResponse, facts_text: str
) -> ChoiceStoryResponse:
    def keep(lines: Sequence[str], fallback: list[str]) -> list[str]:
        if not fallback:
            return []
        known = [line.strip() for line in lines if uses_only_known_numbers(line, facts_text)]
        return [line for line in known if line] or fallback

    return ChoiceStoryResponse(
        headline=keep([told.headline], [original.headline])[0],
        gains=keep(told.gains, original.gains),
        costs=keep(told.costs, original.costs),
        daily_life=keep(told.daily_life, original.daily_life),
    )
