from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class VipStealStatus(BaseModel):
    enabled: bool
    token_connected: bool
    pool_size: int
    pool_active: int
    mode: str
    base_reward_cost: int
    steal_costs: dict[str, int]
    timeouts: dict[str, int]


class VipStealStateUpdate(BaseModel):
    enabled: bool = Field(..., description="Включить или выключить механику")


class VipStealSettingsUpdate(BaseModel):
    pool_size: int | None = Field(None, ge=1, le=1000)
    base_reward_cost: int | None = Field(None, ge=1, le=1_000_000_000)
    steal_20_cost: int | None = Field(None, ge=1, le=1_000_000_000)
    steal_40_cost: int | None = Field(None, ge=1, le=1_000_000_000)
    steal_60_cost: int | None = Field(None, ge=1, le=1_000_000_000)
    steal_80_cost: int | None = Field(None, ge=1, le=1_000_000_000)
    timeout_20_seconds: int | None = Field(None, ge=1, le=1_209_600)
    timeout_40_seconds: int | None = Field(None, ge=1, le=1_209_600)
    timeout_60_seconds: int | None = Field(None, ge=1, le=1_209_600)
    timeout_80_seconds: int | None = Field(None, ge=1, le=1_209_600)


class VipMember(BaseModel):
    twitch_id: str
    login: str
    name: str
    source: Literal["lotto", "pool", "external", "review"]
    granted_at: datetime | None
    expires_at: datetime | None
    position: int | None


class VipRoster(BaseModel):
    members: list[VipMember]
    checked_at: datetime
    missing: int
