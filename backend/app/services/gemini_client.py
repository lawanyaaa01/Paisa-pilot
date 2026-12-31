"""The only module that talks to Gemini.

A busy model can take minutes, so these calls run in the background worker and are patient:
each has a generous timeout, and temporary failures are tried again with growing random waits.
A call either returns validated data or raises AiUnavailableError so the caller can fall back.
"""

import asyncio
import base64
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

from app.config import Settings

logger = logging.getLogger(__name__)

LONGEST_WAIT_SECONDS = 60
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
PROGRAMMING_ERRORS = (TypeError, ValueError, AttributeError)
SPEECH_VOICE = "Kore"


class AiUnavailableError(Exception):
    """Gemini could not give a usable answer."""


@dataclass(frozen=True, slots=True)
class MediaInput:
    data: bytes
    mime_type: str


def _status_code(error: BaseException) -> int | None:
    """The SDK has two error families that name this attribute differently."""
    status = getattr(error, "code", None) or getattr(error, "status_code", None)
    return status if isinstance(status, int) else None


def _is_temporary(error: BaseException) -> bool:
    """Broken JSON, timeouts and dropped connections carry no status code but are worth a retry."""
    if isinstance(error, ValidationError):
        return True
    if not isinstance(error, Exception):
        # Giving up and shutting down both arrive as a cancellation, which must get through.
        return False
    if isinstance(error, PROGRAMMING_ERRORS):
        return False
    status = _status_code(error)
    return status is None or status in RETRYABLE_STATUS_CODES


class GeminiClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: genai.Client | None = None
        if settings.gemini_api_key is not None:
            self._client = genai.Client(
                api_key=settings.gemini_api_key.get_secret_value(),
                http_options=types.HttpOptions(
                    base_url=settings.gemini_base_url,
                    timeout=settings.gemini_timeout_seconds * 1000,
                    # Retrying happens in one place, _with_retries below.
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def _require_client(self) -> genai.Client:
        if self._client is None:
            raise AiUnavailableError("GEMINI_API_KEY is not set")
        return self._client

    async def generate[Answer: BaseModel](
        self,
        instructions: str,
        text: str,
        answer_type: type[Answer],
        media: MediaInput | None = None,
        *,
        give_up_after_seconds: int | None = None,
    ) -> Answer:
        """Ask for JSON that matches `answer_type`.

        The schema goes in the instructions. Gemini's own schema mode made the voice model
        many times slower, and the answer is validated here either way.
        """
        client = self._require_client()
        model = self._settings.gemini_audio_model if media else self._settings.gemini_text_model
        contents: list[types.Part] = [types.Part.from_text(text=text)]
        thinking = None
        if media is not None:
            contents.append(types.Part.from_bytes(data=media.data, mime_type=media.mime_type))
            level = types.ThinkingLevel(self._settings.gemini_audio_thinking_level.upper())
            thinking = types.ThinkingConfig(thinking_level=level)
        schema = json.dumps(answer_type.model_json_schema(), ensure_ascii=False)
        config = types.GenerateContentConfig(
            system_instruction=f"{instructions}\n\nAnswer with JSON for this schema:\n{schema}",
            response_mime_type="application/json",
            thinking_config=thinking,
        )

        async def request() -> Answer:
            response = await client.aio.models.generate_content(
                model=model, contents=types.Content(role="user", parts=contents), config=config
            )
            return answer_type.model_validate_json(response.text or "")

        patience = give_up_after_seconds or self._settings.gemini_give_up_after_seconds
        return await self._with_retries(request, patience)

    async def speak(self, text: str) -> bytes:
        """Return WAV audio. The model works out the language from the text itself."""
        client = self._require_client()

        async def request() -> str:
            interaction = await client.aio.interactions.create(
                model=self._settings.gemini_speech_model,
                input=text,
                response_format={"type": "audio"},
                generation_config={"speech_config": [{"voice": SPEECH_VOICE}]},
                store=False,
            )
            audio = getattr(interaction, "output_audio", None)
            return str(audio.data) if audio and audio.data else ""

        audio_base64 = await self._with_retries(
            request, self._settings.gemini_quick_give_up_after_seconds
        )
        if not audio_base64:
            raise AiUnavailableError("Gemini returned no audio")
        return base64.b64decode(audio_base64)

    async def _with_retries[Result](
        self, request: Callable[[], Awaitable[Result]], give_up_after_seconds: int
    ) -> Result:
        try:
            async with asyncio.timeout(give_up_after_seconds):
                async for attempt in AsyncRetrying(
                    stop=stop_after_attempt(self._settings.gemini_attempts),
                    wait=wait_random_exponential(max=LONGEST_WAIT_SECONDS),
                    retry=retry_if_exception(_is_temporary),
                    reraise=True,
                ):
                    with attempt:
                        return await request()
        except ValidationError as error:
            raise AiUnavailableError("Gemini did not return the JSON it was asked for") from error
        except PROGRAMMING_ERRORS:
            raise
        except Exception as error:
            logger.warning(
                "gemini request failed",
                extra={"status": _status_code(error), "error_type": type(error).__name__},
            )
            raise AiUnavailableError("Gemini could not answer") from error
        raise AiUnavailableError("Gemini gave no answer")
