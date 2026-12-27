from __future__ import annotations

"""
Google Sheets delivery utilities.

This module combines:
- transport-level helpers (open/create worksheet, upload table)
- small helpers shared by multiple Sheets exporters
"""

from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
import re

from gspread.exceptions import WorksheetNotFound
from sqlalchemy import func, select

from services.sheets_service import get_client
from config import settings
from config.settings import SPREADSHEET_NAME
from database.db import async_engine


@asynccontextmanager
async def sheets_publish_slot():
    """Coordinate scheduled publication with the existing bot publisher."""
    if not settings.DATA_SYNC_SHEETS_ENABLED:
        yield True
        return
    key = (4701, 2)
    async with async_engine.connect() as connection:
        acquired = await connection.scalar(select(func.pg_try_advisory_lock(*key)))
        try:
            await connection.commit()
            yield acquired
        finally:
            if acquired:
                try:
                    await connection.execute(select(func.pg_advisory_unlock(*key)))
                    await connection.commit()
                except BaseException:
                    await connection.invalidate()
                    raise


def format_dt(dt: datetime | None, with_time: bool = False) -> str:
    if not dt:
        return ""
    return dt.strftime("%Y-%m-%d %H:%M") if with_time else dt.strftime("%Y-%m-%d")


def upload_table(
    *,
    sheet_name: str,
    headers: list,
    rows: list,
    spreadsheet_name: str = "Tabula Streams",
):
    """
    Universal table uploader.
    - creates worksheet if missing
    - clears sheet
    - uploads headers+rows in one update
    """
    client = get_client()
    spreadsheet = client.open(spreadsheet_name)

    try:
        sheet = spreadsheet.worksheet(sheet_name)
    except Exception:
        sheet = spreadsheet.add_worksheet(title=sheet_name, rows="1000", cols="20")

    sheet.clear()
    sheet.update("A1", [headers] + rows)
    sheet.format(
        "A1:Z1",
        {"textFormat": {"bold": True, "fontSize": 11}, "horizontalAlignment": "CENTER"},
    )

    print(f"Uploaded {len(rows)} rows to '{sheet_name}'")


def open_spreadsheet():
    return get_client().open(SPREADSHEET_NAME)


def get_or_create_worksheet(spreadsheet, sheet_name: str, *, rows: str = "1000", cols: str = "20"):
    try:
        return spreadsheet.worksheet(sheet_name)
    except WorksheetNotFound:
        return spreadsheet.add_worksheet(title=sheet_name, rows=rows, cols=cols)


@dataclass(frozen=True)
class Links:
    """Several labeled links sharing one cell."""

    items: tuple[tuple[str, str], ...]


def _cell_data(value, *, formula: bool) -> dict:
    if isinstance(value, Links):
        text = ""
        runs = []
        for label, url in value.items:
            if not url:
                continue
            if text:
                text += "\n"
            # Sheets measures textFormatRuns offsets in UTF-16 code units.
            start = len(text.encode("utf-16-le")) // 2
            runs.append({"startIndex": start, "format": {"link": {"uri": url}}})
            text += label.replace("\n", " ").strip() or url
        if not text:
            return {}
        return {"userEnteredValue": {"stringValue": text}, "textFormatRuns": runs}
    if value is None or value == "":
        return {}
    if isinstance(value, bool):
        entered = {"boolValue": value}
    elif isinstance(value, (int, float, Decimal)):
        entered = {"numberValue": float(value)}
    elif formula and isinstance(value, str) and value.startswith("="):
        entered = {"formulaValue": value}
    else:
        entered = {"stringValue": str(value)}
    return {"userEnteredValue": entered}


def replace_table_rows(
    sheet,
    rows: list[list],
    *,
    width: int,
    start_row: int = 9,
    formula_columns: tuple[int, ...] = (),
    hyperlink_columns: tuple[int, ...] = (),
    merge_columns: tuple[int, int] | None = None,
    unmerge_body: bool = False,
    layout: tuple[dict, ...] = (),
    format_rows: Callable | None = None,
) -> None:
    """Replace the managed grid range atomically, including any stale tail."""
    first = start_row - 1
    end = first + len(rows)
    row_count = max(sheet.row_count, end)
    if format_rows:
        if row_count > sheet.row_count:
            sheet.resize(rows=row_count)
        format_rows(sheet, len(rows))

    requests = []
    if row_count > sheet.row_count:
        requests.append({"appendDimension": {
            "sheetId": sheet.id, "dimension": "ROWS", "length": row_count - sheet.row_count,
        }})
    grid = {"sheetId": sheet.id, "startRowIndex": first, "endRowIndex": row_count,
            "startColumnIndex": 0, "endColumnIndex": width}
    if unmerge_body:
        requests.append({"unmergeCells": {"range": grid}})
    if merge_columns:
        merged = dict(grid, startColumnIndex=merge_columns[0], endColumnIndex=merge_columns[1])
        requests.append({"unmergeCells": {"range": merged}})
    for column in hyperlink_columns if rows else ():
        link_range = dict(grid, endRowIndex=end, startColumnIndex=column, endColumnIndex=column + 1)
        # Changing the display type alone leaves unchanged HYPERLINK formulas inactive.
        requests.extend([
            {"repeatCell": {
                "range": link_range,
                "cell": {"userEnteredFormat": {"hyperlinkDisplayType": "LINKED"}},
                "fields": "userEnteredFormat.hyperlinkDisplayType",
            }},
            {"updateCells": {"range": link_range, "fields": "userEnteredValue,textFormatRuns"}},
        ])
    requests.append({"updateCells": {
        "range": grid,
        "rows": [{"values": [
            _cell_data(value, formula=index in formula_columns) for index, value in enumerate(row)
        ]} for row in rows],
        "fields": "userEnteredValue,textFormatRuns",
    }})
    if merge_columns and rows:
        requests.append({"mergeCells": {"range": dict(merged, endRowIndex=end), "mergeType": "MERGE_ROWS"}})
    sheet.spreadsheet.batch_update({"requests": requests + list(layout)})


def protect_columns(
    sheet,
    column_indexes,
    *,
    description: str,
    start_row: int = 9,
    end_row: int = 1000,
) -> None:
    """
    Makes the given columns read-only in the Sheets UI so they cannot be edited
    by accident (only the spreadsheet owner can still change them).

    Idempotent: a protection with exactly the same range is not added twice.
    """
    metadata = sheet.spreadsheet.fetch_sheet_metadata()
    existing = set()
    for grid_sheet in metadata.get("sheets", []):
        if grid_sheet.get("properties", {}).get("sheetId") != sheet.id:
            continue
        for protected in grid_sheet.get("protectedRanges", []) or []:
            grid_range = protected.get("range") or {}
            existing.add(
                (
                    grid_range.get("startRowIndex"),
                    grid_range.get("endRowIndex"),
                    grid_range.get("startColumnIndex"),
                    grid_range.get("endColumnIndex"),
                )
            )

    requests = []
    for column_index in column_indexes:
        grid_range = (start_row - 1, end_row, column_index, column_index + 1)
        if grid_range in existing:
            continue
        requests.append(
            {
                "addProtectedRange": {
                    "protectedRange": {
                        "range": {
                            "sheetId": sheet.id,
                            "startRowIndex": grid_range[0],
                            "endRowIndex": grid_range[1],
                            "startColumnIndex": grid_range[2],
                            "endColumnIndex": grid_range[3],
                        },
                        "description": description,
                        "warningOnly": False,
                    }
                }
            }
        )

    if requests:
        try:
            sheet.spreadsheet.batch_update({"requests": requests})
        except Exception as exc:  # защита колонок не должна ломать синхронизацию
            print(f"Warning: failed to protect columns {column_indexes}: {exc}")


def build_hyperlink_formula(url, label: str = "Steam") -> str:
    normalized_url = str(url or "").strip()
    if not normalized_url:
        return ""

    normalized_url = re.sub(r"[\u200B-\u200D\uFEFF]", "", normalized_url)
    normalized_url = re.sub(r"[\r\n\t]+", "", normalized_url)
    normalized_url = re.sub(r"\s+", " ", normalized_url).strip()
    normalized_url = normalized_url.replace('\"', "")

    safe_label = str(label).replace('\"', "")
    return f'=HYPERLINK(\"{normalized_url}\"; \"{safe_label}\")'


def build_tags_text(platforms_text: str = None, genres_text: str = None) -> str:
    parts = [platforms_text, genres_text]
    parts = [part for part in parts if part]
    return " | ".join(parts)


def build_recommenders_text(recommender_data: list[dict]) -> str:
    """Build recommenders text from a list of dicts with 'user_login' and 'display_name' keys."""
    tabula_present = False
    twitch_present = False
    users = []

    for entry in recommender_data or []:
        login = (entry.get("user_login") or "").casefold()
        if login == "tabula":
            tabula_present = True
            continue
        if login == "twitch":
            twitch_present = True
            continue
        display_name = entry.get("display_name")
        if display_name:
            users.append(display_name)

    result = []
    if tabula_present:
        result.append("Tabula")
    if twitch_present:
        result.append("Twitch")
    result.extend(users)
    return ", ".join(result)


def format_rating_value(value: str | int | float | None) -> str:
    value = "" if value is None else str(value).strip()
    if not value:
        return ""
    return value.split("|", 1)[0].strip()


def comparable_row(row: list, width: int) -> list[str]:
    """
    Normalize Sheets row values into a stable comparable vector.
    """
    out: list[str] = []
    row = list(row or [])
    row = row[:width] + [""] * max(0, width - len(row))
    for value in row:
        if value is True:
            out.append("TRUE")
        elif value is False:
            out.append("FALSE")
        else:
            out.append(str(value))
    return out


__all__ = [
    "build_hyperlink_formula",
    "build_recommenders_text",
    "build_tags_text",
    "comparable_row",
    "format_dt",
    "format_rating_value",
    "get_client",
    "get_or_create_worksheet",
    "open_spreadsheet",
    "protect_columns",
    "upload_table",
]

