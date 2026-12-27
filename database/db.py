import os

from dotenv import load_dotenv

load_dotenv()

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/mishgan_bot",
)

# Async engine (primary for new code)
async_engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(
    async_engine, class_=AsyncSession, expire_on_commit=False
)

# Sync engine (legacy, kept for backward compatibility until Phase 4)
_SYNC_DATABASE_URL = DATABASE_URL.replace("+asyncpg", "")
engine = create_engine(_SYNC_DATABASE_URL, echo=False)
SessionLocal = sessionmaker(bind=engine)

Base = declarative_base()


async def limit_editor_lock_wait(session: AsyncSession) -> None:
    """Do not tie up a web connection for the duration of a bulk import."""
    await session.execute(text("SET LOCAL lock_timeout = '2s'"))
