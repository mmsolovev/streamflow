"""Publish public catalogs using the shared banner from the recommendations tab."""

from itertools import accumulate

from gspread.exceptions import WorksheetNotFound

from config.settings import RECOMMENDATIONS_SHEET_NAME
from pipeline.delivery.sheets_utils import open_spreadsheet, replace_table_rows


def _rgb(hex_color: str) -> dict:
    return {name: int(hex_color[i:i + 2], 16) / 255
            for name, i in (("red", 1), ("green", 3), ("blue", 5))}


def _catalog_sheet(spreadsheet, title: str):
    try:
        return spreadsheet.worksheet(title)
    except WorksheetNotFound:
        template = spreadsheet.worksheet(RECOMMENDATIONS_SHEET_NAME)
        return spreadsheet.duplicate_sheet(template.id, new_sheet_name=title)


def publish_catalog(
    title: str,
    headers: tuple[str, ...],
    rows: list[list],
    *,
    spreadsheet=None,
    colors: tuple[str, str, str],
    column_spans: tuple[int, ...],
    date_column: bool = False,
    centered_columns: tuple[int, ...] = (),
    column_widths: tuple[tuple[int, int], ...] = (),
    banner_link_font_size: int | None = None,
    link_column: int | None = None,
) -> None:
    if spreadsheet is None:
        spreadsheet = open_spreadsheet()
    sheet = _catalog_sheet(spreadsheet, title)
    accent, background, surface = map(_rgb, colors)
    edges = (0, *accumulate(column_spans))
    width = edges[-1]
    height = max(sheet.row_count, 8 + len(rows))
    end = max(9, 8 + len(rows))

    def grid(first: int, last: int, first_col: int = 0, last_col: int = width) -> dict:
        return {"sheetId": sheet.id, "startRowIndex": first, "endRowIndex": last,
                "startColumnIndex": first_col, "endColumnIndex": last_col}

    def style(cell_range: dict, formatting: dict, fields: str = "userEnteredFormat") -> dict:
        return {"repeatCell": {
            "range": cell_range, "cell": {"userEnteredFormat": formatting}, "fields": fields,
        }}

    text_color = _rgb("#e5e7eb")
    base = {
        "textFormat": {"fontFamily": "Montserrat", "fontSize": 14, "foregroundColor": text_color},
        "verticalAlignment": "MIDDLE",
        "wrapStrategy": "WRAP",
        "padding": {"left": 6, "right": 6, "top": 2, "bottom": 2},
    }
    border = {"style": "SOLID", "colorStyle": {"rgbColor": accent}}
    layout = [
        {"updateSheetProperties": {
            "properties": {"sheetId": sheet.id, "tabColorStyle": {"rgbColor": accent},
                           "gridProperties": {"frozenRowCount": 8, "hideGridlines": True}},
            "fields": "tabColorStyle,gridProperties.frozenRowCount,gridProperties.hideGridlines",
        }},
        {"updateCells": {
            "start": {"sheetId": sheet.id, "rowIndex": 6, "columnIndex": 0},
            "rows": [{"values": [{"userEnteredValue": {"stringValue": title}}]}],
            "fields": "userEnteredValue",
        }},
        style(grid(8, height), base),
        style(grid(7, 8), {
            **base,
            "backgroundColor": surface,
            "horizontalAlignment": "CENTER",
            "textFormat": {**base["textFormat"], "bold": True, "fontSize": 13},
            "padding": {"left": 3, "right": 3, "top": 2, "bottom": 2},
        }),
        {"updateBorders": {
            "range": grid(7, 8),
            "bottom": {"style": "SOLID_THICK", "colorStyle": {"rgbColor": accent}},
        }},
    ]

    for first_col, last_col in zip(edges[:-1], edges[1:], strict=True):
        if last_col - first_col > 1:
            layout.append({"mergeCells": {
                "range": grid(7, end, first_col, last_col), "mergeType": "MERGE_ROWS",
            }})
        layout.append({"updateBorders": {
            "range": grid(7, height, first_col, last_col), "right": border,
        }})

    metadata = sheet.spreadsheet.fetch_sheet_metadata()
    current = next(item for item in metadata["sheets"] if item["properties"]["sheetId"] == sheet.id)
    if current.get("basicFilter"):
        layout.append({"clearBasicFilter": {"sheetId": sheet.id}})

    banding = {
        "range": grid(8, height),
        "rowProperties": {
            "firstBandColorStyle": {"rgbColor": background},
            "secondBandColorStyle": {"rgbColor": surface},
        },
    }
    existing_bands = current.get("bandedRanges", [])
    if existing_bands:
        banding["bandedRangeId"] = existing_bands[0]["bandedRangeId"]
        layout.append({"updateBanding": {"bandedRange": banding, "fields": "range,rowProperties"}})
    else:
        layout.append({"addBanding": {"bandedRange": banding}})

    if date_column:
        layout.append(style(grid(8, end, 0, 1), {
            "horizontalAlignment": "CENTER",
            "numberFormat": {"type": "DATE", "pattern": "dd.mm.yyyy"},
        }, "userEnteredFormat.horizontalAlignment,userEnteredFormat.numberFormat"))

    for index, pixels in column_widths:
        layout.append({"updateDimensionProperties": {
            "range": {"sheetId": sheet.id, "dimension": "COLUMNS",
                      "startIndex": index, "endIndex": index + 1},
            "properties": {"pixelSize": pixels}, "fields": "pixelSize",
        }})

    if banner_link_font_size is not None:
        layout.append(style(grid(6, 7, 8, 10), {"textFormat": {"fontSize": banner_link_font_size}},
                            "userEnteredFormat.textFormat.fontSize"))

    for column in centered_columns:
        first, last = edges[column:column + 2]
        layout.append(style(grid(8, end, first, last), {"horizontalAlignment": "CENTER"},
                            "userEnteredFormat.horizontalAlignment"))

    formula_columns = ()
    if link_column is not None:
        first, last = edges[link_column:link_column + 2]
        formula_columns = (first,)
        layout.append(style(grid(8, end, first, last), {
            "horizontalAlignment": "CENTER",
            "hyperlinkDisplayType": "LINKED",
            "textFormat": {"fontFamily": "Orbitron", "fontSize": 14, "bold": True,
                           "foregroundColor": accent},
        }, "userEnteredFormat.horizontalAlignment,userEnteredFormat.hyperlinkDisplayType,userEnteredFormat.textFormat"))

    padded = [[cell for value, span in zip(row, column_spans, strict=True)
               for cell in (value, *("" for _ in range(span - 1)))]
              for row in (headers, *rows)]
    replace_table_rows(
        sheet, padded, width=width, start_row=8, formula_columns=formula_columns,
        hyperlink_columns=formula_columns, unmerge_body=True, layout=tuple(layout),
    )
    print(f"{title}: {len(rows)} rows synced")

