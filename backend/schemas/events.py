from datetime import datetime

from pydantic import BaseModel, Field


class VideoInput(BaseModel):
    url: str | None = Field(max_length=2048)


class Video(BaseModel):
    youtube_id: str | None


class RankedItem(BaseModel):
    name: str
    value: int
    image_url: str | None


class RankedClip(BaseModel):
    title: str
    url: str
    thumbnail_url: str | None
    views: int | None


class RankedStream(BaseModel):
    stream_id: int
    started_at: datetime
    title: str | None
    duration_minutes: int


class LoudStream(RankedStream):
    seconds_per_message: float


class Clipmaker(BaseModel):
    image_url: str | None
    name: str
    views: int
    count: int


class ClipAwards(BaseModel):
    clips: list[RankedClip]
    clipmakers: list[Clipmaker]


class YearRecap(Video):
    streams: int
    minutes: int
    peak: int | None
    messages: int
    chatters: list[RankedItem]
    games: list[RankedItem]
    marathons: list[RankedStream]
    loudest: list[LoudStream]
