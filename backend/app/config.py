"""Settings read from environment variables. Nothing secret has a default value."""

from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # A variable left blank counts as not set, so its default applies.
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    timezone: str = "Asia/Kolkata"

    # PostgreSQL: the only source of truth for money.
    database_url: SecretStr
    migration_database_url: SecretStr | None = None
    database_pool_size: int = 5
    database_max_overflow: int = 5

    # MongoDB: recent conversation and learned corrections.
    mongodb_url: SecretStr
    mongodb_database: str = "goalgullak"

    # Redis: cache and rate limits. Leave empty to run without it.
    redis_url: SecretStr | None = None

    # AI requests wait in PostgreSQL and are answered in the background, so a slow model never
    # makes a page wait or fail.
    run_worker_in_process: bool = True
    ai_tasks_at_once: int = Field(default=3, ge=1)
    worker_poll_seconds: float = 5.0

    # Authentication
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    # Browser origins allowed to call the API directly, comma separated.
    allowed_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    # Gemini. Without a key the app still works, with its own simple wording and text parser.
    gemini_api_key: SecretStr | None = None
    gemini_base_url: str | None = None
    gemini_text_model: str = "gemini-3.5-flash-lite"
    gemini_audio_model: str = "gemini-3.8-flash"
    gemini_speech_model: str = "gemini-3.8-flash-lite-tts"
    # How hard the voice and bill model thinks before answering: low, medium or high.
    gemini_audio_thinking_level: str = "low"
    # Generous on purpose: nobody waits on these, and a busy model can take minutes.
    gemini_timeout_seconds: int = 240
    gemini_attempts: int = Field(default=4, ge=1)
    gemini_give_up_after_seconds: int = 900
    # Shorter patience where the app has its own fallback, such as typed text.
    gemini_quick_give_up_after_seconds: int = 90
    gemini_daily_requests_per_user: int = 100

    # S3-compatible object storage. Leave empty to read bills without keeping the picture.
    storage_endpoint_url: str | None = None
    storage_region: str = "auto"
    storage_bucket: str | None = None
    storage_access_key_id: SecretStr | None = None
    storage_secret_access_key: SecretStr | None = None

    # Goal planning. docs/HOW_IT_CALCULATES.md explains each one.
    history_days: int = Field(default=60, ge=7)
    missing_day_average_days: int = Field(default=7, ge=1)
    days_to_learn_pace: int = Field(default=3, ge=1)
    starter_saving_percent: int = Field(default=20, ge=1, le=100)
    starter_trim_percent: int = Field(default=20, ge=1, le=100)
    deepest_trim_percent: int = Field(default=50, ge=1, le=100)
    big_purchase_income_percent: int = Field(default=5, ge=1, le=100)
    plan_buffer_percent: int = Field(default=5, ge=0, le=50)

    # The robot's suggestions.
    suggestion_trial_days: int = Field(default=28, ge=7)
    coach_every_days: int = Field(default=7, ge=1)
    max_open_ideas: int = Field(default=3, ge=1, le=6)
    # An idea that was settled or turned down is not repeated for this long.
    idea_rest_days: int = Field(default=30, ge=1)

    # End-of-day reminders. Without the two keys they only show inside the app.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    vapid_contact: str = "mailto:admin@example.com"
    # Lets an outside timer wake a sleeping server. See docs/SETUP.md.
    cron_secret: SecretStr | None = None

    max_audio_bytes: int = 4 * 1024 * 1024
    max_receipt_bytes: int = 4 * 1024 * 1024

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def reject_wildcard_origin(self) -> "Settings":
        if "*" in self.allowed_origins:
            raise ValueError("ALLOWED_ORIGINS must list exact origins, not '*'")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_storage_configured(self) -> bool:
        return all(
            (
                self.storage_endpoint_url,
                self.storage_bucket,
                self.storage_access_key_id,
                self.storage_secret_access_key,
            )
        )

    @property
    def is_push_configured(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key)

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
