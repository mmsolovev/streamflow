from __future__ import annotations

"""
Google Sheets delivery: Recommendations worksheet sync (released games list).
"""


from utils.time_utils import utc_now_naive
from database.db import AsyncSessionLocal
from pipeline.delivery.game_data import recommended_games
from config.settings import RECOMMENDATIONS_SHEET_NAME
from pipeline.delivery.sheets_utils import (
    build_hyperlink_formula,
    build_recommenders_text,
    build_tags_text,
    format_rating_value,
    open_spreadsheet,
    get_or_create_worksheet as _get_or_create_worksheet,
    replace_table_rows,
)


def _format_recommendations_sheet(sheet, row_count):
    if row_count <= 0:
        return

    start_row = 9
    end_row = start_row + row_count - 1

    sheet.format(
        f"A{start_row}:I{end_row}",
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

    sheet.format(
        f"B{start_row}:B{end_row}",
        {
            "numberFormat": {"type": "NUMBER", "pattern": "0"},
            "horizontalAlignment": "CENTER",
            "verticalAlignment": "MIDDLE",
        },
    )

    sheet.format(f"D{start_row}:D{end_row}", {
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

    sheet.format(f"E{start_row}:E{end_row}", {
        "textFormat": {
            "fontFamily": "Montserrat",
            "fontSize": 11,
            "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255}, },
    })

    sheet.format(f"F{start_row}:F{end_row}", {
        "textFormat": {
            "fontFamily": "Montserrat",
            "fontSize": 10,
            "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255}, },
    })

    sheet.format(f"I{start_row}:I{end_row}", {
        "textFormat": {
            "fontFamily": "Montserrat",
            "fontSize": 12,
            "foregroundColor": {"red": 229 / 255, "green": 231 / 255, "blue": 235 / 255}, },
    })


def _build_recommendation_row(data):
    steam = build_hyperlink_formula(data.get("steam_url"))
    platforms_text, genres_text = data.get("platforms_text", ""), data.get("genres_text", "")
    return [
        data["release_date"].strftime("%d.%m.%Y") if data.get("release_date") else "",
        data["votes_count"],
        data["name"],
        steam,
        format_rating_value(data.get("igdb_score")),
        build_tags_text(platforms_text, genres_text),
        "",
        "",
        build_recommenders_text(data.get("recommenders") or []),
    ]


async def sync_recommendations_safe(*, spreadsheet=None) -> None:
    if spreadsheet is None:
        spreadsheet = open_spreadsheet()
    sheet = _get_or_create_worksheet(spreadsheet, RECOMMENDATIONS_SHEET_NAME)

    now = utc_now_naive()

    async with AsyncSessionLocal() as session:
        dataset_rows = await recommended_games(session, now)

    rows = [_build_recommendation_row(data) for data in dataset_rows]

    replace_table_rows(
        sheet, rows, width=9, formula_columns=(3,), hyperlink_columns=(3,),
        format_rows=_format_recommendations_sheet,
    )
    print(f"Recommendations synced: {len(rows)}")


__all__ = ["sync_recommendations_safe"]
