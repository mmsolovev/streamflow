from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import NaiveDatetime

from backend.deps import SessionDep
from backend.repositories.calendar import list_events
from backend.schemas.calendar import CalendarEvent, CalendarHoliday
from services.holiday_service import get_holidays_by_date

router = APIRouter(prefix="/calendar", tags=["calendar"])


@router.get("")
async def calendar_events(session: SessionDep, start: NaiveDatetime, end: NaiveDatetime) -> list[CalendarEvent]:
    if not timedelta(0) < end - start <= timedelta(days=43):
        raise HTTPException(422, detail={
            "code": "invalid_range", "message": "Выберите период от одного дня до шести недель.",
        })
    return await list_events(session, start, end)


@router.get("/holidays")
async def calendar_holidays(start: date, end: date) -> dict[date, list[CalendarHoliday]]:
    """Local calendar dates, independent of time zone. The end date is exclusive."""
    if not 0 < (end - start).days <= 42:
        raise HTTPException(422, detail={
            "code": "invalid_range", "message": "Выберите период от одного дня до шести недель.",
        })
    days = {}
    day = start
    while day < end:
        holidays = await get_holidays_by_date(day.strftime("%d-%m"))
        if holidays:
            days[day] = holidays
        day += timedelta(days=1)
    return days
