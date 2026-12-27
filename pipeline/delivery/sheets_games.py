from __future__ import annotations

"""
Google Sheets delivery: Games worksheet sync.
"""

from database.db import AsyncSessionLocal
from pipeline.delivery.game_data import played_games
from config.settings import GAMES_SHEET_NAME
from services.streamer_service import resolve_primary_streamer_id
from utils.time_utils import utc_to_tracker
from pipeline.delivery.sheets_utils import (
    build_hyperlink_formula,
    format_dt,
    open_spreadsheet,
    protect_columns,
    replace_table_rows,
)

# H — «Понравилось», J — «Пройдено». Управляются только на сайте.
_GAMES_FLAG_COLUMNS = (7, 9)
_GAMES_FLAG_PROTECTION = "Флаги «Понравилось» и «Пройдено» меняются только на сайте"


def _build_games_dataset(rows):
    rows.sort(key=lambda r: (-(r["duration_minutes"] or 0), r["name"].casefold()))

    ranked = []
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
        ranked.append(row)

    ranked.sort(
        key=lambda r: (
            r["last_stream"] is None,
            -(r["last_stream"].timestamp()) if r["last_stream"] else 0,
            r["name"].casefold(),
        )
    )
    return ranked


def _build_game_row(data):
    steam = build_hyperlink_formula(data.get("steam_url"))

    return [
        format_dt(utc_to_tracker(data["last_stream"])) if data["last_stream"] else "",
        int(data["streams_count"] or 0),
        data["name"],
        data["rank"],
        round((data["duration_minutes"] or 0) / 60, 1),
        data["hltb_all_styles"] if data["hltb_all_styles"] else "",
        steam,
        data["liked"],
        '=IF(HROW()=TRUE;"❤️";"")',
        data["completed"],
        '=IF(JROW()=TRUE;"✅";"")',
        data["tags"],
    ]


def _finalize_game_row_formulas(rows, start_row=9):
    for offset, row in enumerate(rows):
        sheet_row = start_row + offset
        row[8] = f'=IF(H{sheet_row}=TRUE;"❤️";"")'
        row[10] = f'=IF(J{sheet_row}=TRUE;"✅";"")'
    return rows


def _format_games_sheet(sheet, row_count):
    if row_count <= 0:
        return

    start_row = 9
    end_row = start_row + row_count - 1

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

    sheet.format(f"A{start_row}:E{end_row}", {"horizontalAlignment": "CENTER"})

    requests = []
    for column_index in _GAMES_FLAG_COLUMNS:
        requests.append(
            {
                "setDataValidation": {
                    "range": {
                        "sheetId": sheet.id,
                        "startRowIndex": start_row - 1,
                        "endRowIndex": end_row,
                        "startColumnIndex": column_index,
                        "endColumnIndex": column_index + 1,
                    },
                    "rule": {
                        "condition": {"type": "BOOLEAN"},
                        "showCustomUi": True,
                        "strict": True,
                    },
                }
            }
        )

    sheet.spreadsheet.batch_update({"requests": requests})

    sheet.format(
        f"L{start_row}:L{end_row}",
        {
            "textFormat": {
                "fontFamily": "Montserrat",
                "fontSize": 10,
                "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255},
            }
        },
    )

    sheet.format(
        f"G{start_row}:G{end_row}",
        {
            "hyperlinkDisplayType": "LINKED",
            "textFormat": {
                "fontFamily": "Orbitron",
                "fontSize": 14,
                "bold": True,
                "foregroundColor": {"red": 102 / 255, "green": 192 / 255, "blue": 244 / 255},
            },
            "horizontalAlignment": "CENTER",
            "verticalAlignment": "MIDDLE",
        },
    )


async def sync_games(*, spreadsheet=None) -> None:
    if spreadsheet is None:
        spreadsheet = open_spreadsheet()
    sheet = spreadsheet.worksheet(GAMES_SHEET_NAME)

    async with AsyncSessionLocal() as session:
        streamer_id = await resolve_primary_streamer_id(session)
        dataset_rows = await played_games(session, streamer_id)

    ranked_rows = _build_games_dataset(dataset_rows)
    final_rows = [_build_game_row(data) for data in ranked_rows]
    _finalize_game_row_formulas(final_rows)

    replace_table_rows(
        sheet, final_rows, width=12, formula_columns=(6, 8, 10), hyperlink_columns=(6,),
        format_rows=_format_games_sheet,
    )

    protect_columns(
        sheet,
        _GAMES_FLAG_COLUMNS,
        description=_GAMES_FLAG_PROTECTION,
    )

    print(f"Games synced: {len(final_rows)}")


# Preserve entry points used by existing callers.
sync_games_safe = sync_games

__all__ = ["sync_games", "sync_games_safe"]
