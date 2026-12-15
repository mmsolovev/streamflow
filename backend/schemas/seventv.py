from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class SevenTvStatus(BaseModel):
    enabled: bool
    seventv_token_connected: bool
    streamer_token_connected: bool
    emote_set_id: str | None = None
    pool_size: int
    pool_active: int
    reward_cost: int
    reward_configured: bool


class SevenTvStateUpdate(BaseModel):
    enabled: bool


class SevenTvSettingsUpdate(BaseModel):
    emote_set_id: str | None = Field(None, max_length=64)
    pool_size: int | None = Field(None, ge=1, le=1000)
    reward_cost: int | None = Field(None, ge=1, le=1_000_000_000)

    @field_validator("emote_set_id")
    @classmethod
    def normalize_set_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None
