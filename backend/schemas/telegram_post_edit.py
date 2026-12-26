"""DTOs for the Telegram post-stream editing admin section."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class PostEditSettingsView(BaseModel):
    enabled: bool
    delay_seconds: int
    header: str
    item: str
    separator: str
    footer: str
    link_label: str
    updated_at: Optional[datetime] = None


class PostEditSettingsPatch(BaseModel):
    enabled: Optional[bool] = None
    delay_seconds: Optional[int] = Field(None, ge=0, le=86400)
    header: Optional[str] = Field(None, max_length=1000)
    item: Optional[str] = Field(None, max_length=1000)
    separator: Optional[str] = Field(None, max_length=200)
    footer: Optional[str] = Field(None, max_length=1000)
    link_label: Optional[str] = Field(None, max_length=200)


class AnnouncementOption(BaseModel):
    id: int
    message_id: int
    posted_at: datetime
    media_kind: Optional[str]
    status: str
    manually_edited: bool
    preview: str
    link_urls: list[str]
    original_text: Optional[str] = None
    current_text: Optional[str] = None
    original_html: Optional[str] = None
    current_html: Optional[str] = None
    image_url: Optional[str] = None
    binding_count: int = 0
    bindings: list["AnnouncementBindingView"] = Field(default_factory=list)


class RecordingView(BaseModel):
    id: int
    url: str
    twitch_video_id: Optional[str] = None
    twitch_stream_id: Optional[str] = None
    title: Optional[str] = None
    duration_minutes: Optional[int] = None
    recorded_at: Optional[datetime] = None
    is_available: bool


class AnnouncementBindingView(BaseModel):
    job_id: int
    stream_id: str
    stream_db_id: Optional[int] = None
    stream_title: Optional[str] = None
    stream_started_at: Optional[datetime] = None
    stream_ended_at: Optional[datetime] = None
    status: str
    recordings: list[RecordingView] = Field(default_factory=list)


class PostEditRunView(BaseModel):
    id: int
    stream_id: str
    stream_title: Optional[str]
    stream_started_at: Optional[datetime]
    stream_ended_at: Optional[datetime]
    announcement_id: Optional[int]
    recording_id: Optional[int]
    twitch_video_id: Optional[str]
    recordings: list[RecordingView] = Field(default_factory=list)
    status: str
    vod_url: Optional[str]
    last_error: Optional[str]
    selected_by_admin: bool
    activity_since: Optional[datetime] = None
    check_at: Optional[datetime]
    applied_at: Optional[datetime]
    undone_at: Optional[datetime]


class PreviewView(BaseModel):
    text: str
    html: str
    media_kind: Optional[str]
    image_url: Optional[str] = None
    character_count: int = 0
    character_limit: int = 0
    is_sample: bool = False
    vod_urls: list[str] = Field(default_factory=list)


class OperationView(BaseModel):
    id: int
    job_id: int
    announcement_id: int
    kind: str
    status: str
    before_text: Optional[str] = None
    after_text: Optional[str] = None
    before_urls: list[str] = Field(default_factory=list)
    after_urls: list[str] = Field(default_factory=list)
    error: Optional[str] = None
    created_at: Optional[datetime] = None
    applied_at: Optional[datetime] = None


class PostStreamVersion(BaseModel):
    version: str


class PostStreamView(PostStreamVersion):
    settings: PostEditSettingsView
    target: Optional[PostEditRunView]
    runs: list[PostEditRunView]
    announcements: list[AnnouncementOption]
    preview: PreviewView
    operations: list[OperationView] = Field(default_factory=list)
    runs_total: int = 0
    announcements_total: int = 0
    runs_offset: int = 0
    runs_limit: int = 30
    announcements_offset: int = 0
    announcements_limit: int = 50
    announcement_search: Optional[str] = None


class RunActionIn(BaseModel):
    run_id: int


class ReviewIn(RunActionIn):
    operation_id: int
    outcome: Literal["applied", "not_applied", "manual"]


class SetTargetIn(BaseModel):
    run_id: int
    announcement_id: int


class VodCheckOut(BaseModel):
    available: bool
    run_id: Optional[int] = None
    stream_id: Optional[str] = None
    recording_id: Optional[int] = None
    twitch_video_id: Optional[str] = None
    vod_url: Optional[str] = None
    duration_minutes: Optional[int] = None
    error: Optional[str] = None
    checked_at: datetime


class ActionAcceptedOut(BaseModel):
    accepted: bool
    message: str
    run_id: Optional[int] = None


class TemplatePreviewIn(BaseModel):
    run_id: int
    header: str = Field(max_length=1000)
    item: str = Field(max_length=1000)
    separator: str = Field(max_length=200)
    footer: str = Field(max_length=1000)
    link_label: str = Field(max_length=200)
