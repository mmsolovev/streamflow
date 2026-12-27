from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class CalendarEvent(BaseModel):
    kind: Literal["streams", "releases"]
    id: int
    title: str
    starts_at: datetime


class CalendarHoliday(BaseModel):
    name: str
    desc: str
