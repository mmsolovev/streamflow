from __future__ import annotations

from datetime import datetime
from typing import Literal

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


class SevenTvPopularity(BaseModel):
    counts: dict[str, int]
    partial: bool


class SevenTvEmote(BaseModel):
    added_at: datetime | None = None
    id: str
    alias: str
    defaultName: str
    tags: list[str]
    preview: str | None = None


class SevenTvSet(BaseModel):
    id: str
    name: str
    capacity: int | None
    items: list[SevenTvEmote]


class SevenTvSearch(BaseModel):
    totalCount: int
    pageCount: int
    items: list[SevenTvEmote]


class SevenTvSetChoice(BaseModel):
    id: str
    name: str
    owner: str | None
    count: int


class SevenTvChange(BaseModel):
    model_config = {"from_attributes": True}

    id: str
    set_id: str
    emote_id: str
    created_at: datetime
    kind: Literal["add", "remove", "rename"]
    old_alias: str | None
    alias: str | None


class SevenTvHistory(BaseModel):
    items: list[SevenTvChange]
    has_more: bool
    total: int
    synced_at: datetime | None
    failed: bool
