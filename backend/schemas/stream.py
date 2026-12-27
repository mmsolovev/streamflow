"""Stream DTOs (mirror of the СТРИМЫ worksheet)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class StreamParticipant(BaseModel):
    """Участник стрима со ссылкой на профиль Twitch."""

    user_id: int
    login: str | None = None
    display_name: str | None = None
    twitch_url: str | None = None


class StreamView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    ended_at: Optional[datetime]
    duration_minutes: Optional[int]
    duration_hours: float
    title: str
    games: list[str]
    tags: list[str]
    participants: list[StreamParticipant]
    vod_url: Optional[str]
    vod_urls: list[str] = []
    avg_viewers: Optional[int]
    max_viewers: Optional[int]


class StreamTagOverride(BaseModel):
    name: str
    decision: str


class StreamTagsView(BaseModel):
    stream_id: int
    stream_title: str
    tags: list[str]
    overrides: list[StreamTagOverride]


class StreamTagsUpdateIn(BaseModel):
    tags: list[str]
    expected_tags: list[str] | None = None
    reset_tags: list[str] | None = None


class CurrentStreamView(BaseModel):
    """Текущая трансляция, собранная из runtime-сессии и сэмплов."""

    id: int
    started_at: datetime
    title: str
    games: list[str]
    duration_minutes: int
    channel_url: str
    mentioned_logins: list[str]
    mentioned_display_names: dict[str, str] = Field(default_factory=dict)
    last_sample_at: Optional[datetime] = None


class StreamParticipantAddIn(BaseModel):
    """Добавление участника на стрим по логину Twitch."""

    user_login: str


class StreamParticipantActionOut(BaseModel):
    outcome: str
    message: str
    participant: StreamParticipant | None = None


class StreamParticipantDeleteOut(BaseModel):
    outcome: str
    message: str
