from __future__ import annotations

"""
Google Sheets delivery: Releases worksheet sync (upcoming + unknown release date).
"""


from utils.time_utils import utc_now_naive
from database.db import AsyncSessionLocal
from pipeline.delivery.game_data import recommended_games
from config.settings import RELEASES_SHEET_NAME
from services.streamer_service import resolve_primary_streamer_id
from pipeline.delivery.sheets_utils import (
    build_hyperlink_formula,
    build_recommenders_text,
    build_tags_text,
    open_spreadsheet,
    get_or_create_worksheet as _get_or_create_worksheet,
    protect_columns,
    replace_table_rows,
)


def _truncate_description(value: str | None, limit: int = 200) -> str:
    text = (value or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(limit - 3, 0)].rstrip() + "..."

# F — «Интересует». Управляется только на сайте.
_RELEASES_FLAG_COLUMNS = (5,)
_RELEASES_FLAG_PROTECTION = "Флаг «Интересует» меняется только на сайте"


def _format_releases_sheet(sheet, row_count):
    if row_count <= 0:
        return

    start_row = 9
    end_row = start_row + row_count - 1

    sheet.spreadsheet.batch_update({"requests": [{
        "setDataValidation": {
            "range": {
                "sheetId": sheet.id,
                "startRowIndex": start_row - 1,
                "endRowIndex": end_row,
                "startColumnIndex": _RELEASES_FLAG_COLUMNS[0],
                "endColumnIndex": _RELEASES_FLAG_COLUMNS[0] + 1,
            },
            "rule": {
                "condition": {"type": "BOOLEAN"},
                "showCustomUi": True,
                "strict": True,
            },
        },
    }]})

    sheet.format(
        f"A{start_row}:L{end_row}",
        {
            "wrapStrategy": "WRAP",
            "verticalAlignment": "MIDDLE",
            "textFormat": {
                "fontFamily": "Montserrat",
                "fontSize": 14,
                "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255},
            },
        },
    )

    sheet.format(
        f"A{start_row}:B{end_row}",
        {"horizontalAlignment": "CENTER", "verticalAlignment": "MIDDLE"},
    )

    sheet.format(f"E{start_row}:E{end_row}", {
        "hyperlinkDisplayType": "LINKED",
        "textFormat": {
            "fontFamily": "Orbitron",
            "fontSize": 14,
            "bold": True,
            "foregroundColor": {"red": 102 / 255, "green": 192 / 255, "blue": 244 / 255},
        },
        "horizontalAlignment": "CENTER",
        "verticalAlignment": "MIDDLE",
    })

    sheet.format(f"F{start_row}:F{end_row}", {
        "horizontalAlignment": "CENTER",
        "verticalAlignment": "MIDDLE",
    })

    sheet.format(f"G{start_row}:J{end_row}", {
        "horizontalAlignment": "CENTER",
        "verticalAlignment": "MIDDLE",
    })

    sheet.format(f"D{start_row}:D{end_row}", {
        "textFormat": {
            "fontFamily": "Montserrat",
            "fontSize": 12,
            "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255}, },
    })

    sheet.format(f"K{start_row}:K{end_row}", {
        "textFormat": {
            "fontFamily": "Montserrat",
            "fontSize": 10,
            "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255}, },
    })

    sheet.format(f"L{start_row}:L{end_row}", {
        "textFormat": {
            "fontFamily": "Montserrat",
            "fontSize": 12,
            "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255}, },
    })


def _format_release_value(release_date):
    if not release_date:
        return ""
    return release_date.strftime("%d.%m.%Y\n%H:%M")


def _format_release_delta(release_date):
    if not release_date:
        return ""

    today = utc_now_naive().date()
    release_day = release_date.date()
    days = (release_day - today).days

    if days < 0:
        return ""
    if days == 0:
        return "сегодня"
    return f"{days} д."


def _build_release_row(data):
    steam = build_hyperlink_formula(data.get("steam_url"))
    description = _truncate_description(data.get("description_short") or data.get("description_ru") or data.get("description_en"))
    return [
        _format_release_value(data.get("release_date")),
        _format_release_delta(data.get("release_date")),
        data["name"],
        description,
        steam,
        data.get("streamer_interested", False),
        "",
        "",
        "",
        "",
        build_tags_text(data.get("platforms_text"), data.get("genres_text")),
        build_recommenders_text(data.get("recommenders") or []),
    ]


async def sync_releases_safe(*, spreadsheet=None) -> None:
    if spreadsheet is None:
        spreadsheet = open_spreadsheet()
    sheet = _get_or_create_worksheet(spreadsheet, RELEASES_SHEET_NAME)

    async with AsyncSessionLocal() as session:
        streamer_id = await resolve_primary_streamer_id(session)
        dataset_rows = await recommended_games(session, utc_now_naive(), upcoming=True, streamer_id=streamer_id)

    rows = []
    for offset, data in enumerate(dataset_rows, start=9):
        row = _build_release_row(data)
        row[6] = f'=IF(F{offset}=TRUE;"👍";"")'
        rows.append(row)

    replace_table_rows(
        sheet, rows, width=12, formula_columns=(4, 6), hyperlink_columns=(4,), merge_columns=(6, 10),
        format_rows=_format_releases_sheet,
    )

    protect_columns(
        sheet,
        _RELEASES_FLAG_COLUMNS,
        description=_RELEASES_FLAG_PROTECTION,
    )

    print(f"Releases synced: {len(rows)}")


__all__ = ["sync_releases_safe"]
