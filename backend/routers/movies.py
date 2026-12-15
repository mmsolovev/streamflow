from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from backend.deps import EditorDep, SessionDep
from backend.repositories import movies as repo
from backend.schemas.common import Page
from backend.schemas.movie import MovieGroupView, MovieIn, MovieUpdate, MovieView
from database.models import Movie

router = APIRouter(prefix="/movies", tags=["movies"])


@router.get("/filters", response_model=dict)
async def movie_filters(session: SessionDep) -> dict:
    return {"tags": await repo.list_tags(session), "kinds": ["movie", "series"]}


@router.get("", response_model=Page[MovieGroupView])
async def list_movies(
    session: SessionDep,
    search: str | None = Query(None, max_length=100),
    kind: str | None = Query(None, pattern="^(movie|series)$"),
    tag: str | None = Query(None, max_length=40),
    sort: str | None = Query(None, max_length=30),
    direction: str | None = Query(None, pattern="^(asc|desc)$"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Page[MovieGroupView]:
    items, total, total_all, aggregates = await repo.list_movies(
        session, limit=limit, offset=offset, search=search, kind=kind, tag=tag,
        sort=sort, direction=direction,
    )
    return Page[MovieGroupView](items=items, total=total, total_all=total_all, aggregates=aggregates, limit=limit, offset=offset)


@router.post("", response_model=MovieView)
async def create_movie(body: MovieIn, session: SessionDep, _actor: EditorDep) -> MovieView:
    movie = await repo.save_movie(session, body.model_dump())
    await session.commit()
    await session.refresh(movie, ["tags", "recordings"])
    return MovieView(**repo._row(movie))


@router.patch("/{movie_id}", response_model=MovieView)
async def update_movie(movie_id: int, body: MovieUpdate, session: SessionDep, _actor: EditorDep) -> MovieView:
    movie = await session.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Фильм не найден.")
    movie = await repo.save_movie(session, body.model_dump(), movie)
    await session.commit()
    await session.refresh(movie, ["tags", "recordings"])
    return MovieView(**repo._row(movie))


@router.delete("/{movie_id}")
async def delete_movie(movie_id: int, session: SessionDep, _actor: EditorDep) -> dict[str, str]:
    movie = await session.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Фильм не найден.")
    await session.delete(movie)
    await session.commit()
    return {"outcome": "deleted"}
