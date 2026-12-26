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


class StreamAward(BaseModel):
    stream_id: int
    started_at: datetime
    title: str | None
    value: int


class Clipmaker(BaseModel):
    image_url: str | None
    name: str
    views: int
    count: int


class ClipAwards(BaseModel):
    clips: list[RankedClip]
    clipmaker: Clipmaker | None


class YearRecap(Video):
    streams: int
    minutes: int
    peak: int | None
    messages: int
    chatters: list[RankedItem]
    games: list[RankedItem]
    marathon: StreamAward | None
    loudest: StreamAward | None
