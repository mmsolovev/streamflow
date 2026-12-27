"""DTOs for the read-only chat log page."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ChatLogView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    login: str
    display_name: str | None = None
    message: str

