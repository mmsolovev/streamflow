from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class MovieView(BaseModel):
    id: int
    viewed_at: datetime
    title: str
    original_title: str | None = None
    year: int | None = None
    kind: str
    series_title: str | None = None
    series_original_title: str | None = None
    season_number: int | None = None
    episode_number: int | None = None
    kinopoisk_rating: float | None = None
    imdb_rating: float | None = None
    url: str | None = None
    tags: list[str] = Field(default_factory=list)
    recordings: list[str] = Field(default_factory=list)


class MovieGroupView(MovieView):
    """A movie or a series grouped with all watched episodes."""

    group_key: str
    episode_count: int
    episodes: list[MovieView] = Field(default_factory=list)


class MovieIn(BaseModel):
    viewed_at: datetime
    title: str = Field(min_length=1, max_length=500)
    original_title: str | None = Field(default=None, max_length=500)
    year: int | None = Field(default=None, ge=1800, le=2200)
    kind: str = Field(default="movie", pattern="^(movie|series)$")
    series_title: str | None = Field(default=None, max_length=500)
    series_original_title: str | None = Field(default=None, max_length=500)
    season_number: int | None = Field(default=None, ge=1)
    episode_number: int | None = Field(default=None, ge=1)
    kinopoisk_rating: float | None = Field(default=None, ge=0, le=10)
    imdb_rating: float | None = Field(default=None, ge=0, le=10)
    url: str | None = Field(default=None, max_length=2000)
    recordings: list[str] = Field(default_factory=list, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=50)


class MovieUpdate(MovieIn):
    pass
