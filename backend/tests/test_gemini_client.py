"""Patience with slow models: when to try again, when to stop, and how to be interrupted."""

import asyncio
from types import SimpleNamespace

import pytest
from google.genai import errors
from pydantic import BaseModel

from app.config import get_settings
from app.services import gemini_client
from app.services.gemini_client import AiUnavailableError, GeminiClient, MediaInput


class Answer(BaseModel):
    amount: int


class ScriptedModels:
    """Plays back one result per request: text to return, an error to raise, or a long wait."""

    def __init__(self, *results):
        self.results = list(results)
        self.requests = []

    async def generate_content(self, **request):
        self.requests.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        if result == "slow":
            await asyncio.sleep(60)
        return SimpleNamespace(text=result)


@pytest.fixture
def make_client(monkeypatch):
    monkeypatch.setattr(gemini_client, "LONGEST_WAIT_SECONDS", 0)

    def make(*results):
        client = GeminiClient(get_settings())
        models = ScriptedModels(*results)
        client._client = SimpleNamespace(aio=SimpleNamespace(models=models))
        return client, models

    return make


def busy(code=504):
    return errors.ServerError(code, {"error": {"message": "Deadline expired"}})


async def test_a_slow_model_is_asked_again_until_it_answers(make_client):
    client, models = make_client(busy(), busy(503), "not json", '{"amount": 120}')
    assert (await client.generate("Read it", "text", Answer)).amount == 120
    assert len(models.requests) == 4


async def test_it_gives_up_after_the_last_attempt(make_client):
    client, _ = make_client(*[busy()] * 4)
    with pytest.raises(AiUnavailableError):
        await client.generate("Read it", "text", Answer)


async def test_a_wrong_key_is_not_worth_repeating(make_client):
    client, models = make_client(errors.ClientError(403, {"error": {"message": "Bad key"}}))
    with pytest.raises(AiUnavailableError):
        await client.generate("Read it", "text", Answer)
    assert len(models.requests) == 1


async def test_typed_text_can_give_up_sooner_than_the_model(make_client):
    client, _ = make_client("slow", "slow")
    async with asyncio.timeout(5):
        with pytest.raises(AiUnavailableError):
            await client.generate("Read it", "text", Answer, give_up_after_seconds=0.05)


async def test_a_server_that_stops_is_not_held_up_by_a_slow_model(make_client):
    client, models = make_client("slow", "slow")
    task = asyncio.create_task(client.generate("Read it", "text", Answer))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(models.requests) == 1


async def test_recordings_keep_the_same_model_with_light_thinking(make_client):
    client, models = make_client('{"amount": 1}')
    await client.generate("Listen", "text", Answer, MediaInput(b"OggS", "audio/ogg"))
    [request] = models.requests
    assert request["model"] == "gemini-3.8-flash"
    assert request["config"].thinking_config.thinking_level.value == "LOW"
    assert request["config"].response_json_schema is None
    assert '"amount"' in request["config"].system_instruction
