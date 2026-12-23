"""Флаги «Понравилось/Пройдено/Интересует»: источник истины — только БД.

Google Sheets — витрина. Синхронизация не должна считывать эти флаги из листа
и не должна принимать «ручные» колонки из таблицы.
"""
import inspect

from pipeline.delivery import sheets_games, sheets_releases
from pipeline.delivery.sheets_utils import Links, protect_columns, replace_table_rows
from pipeline.transform import sheets_transform


def _game_data(**overrides):
    data = {
        "last_stream": None,
        "streams_count": 0,
        "name": "Game",
        "rank": 1,
        "duration_minutes": 0,
        "hltb_all_styles": None,
        "steam_url": None,
        "liked": False,
        "completed": False,
        "tags": "PC",
    }
    data.update(overrides)
    return data


def test_game_row_uses_boolean_flags_from_database():
    row = sheets_games._build_game_row(_game_data(liked=True, completed=False))
    assert row[7] is True
    assert row[9] is False
    sheets_games._finalize_game_row_formulas([row])
    assert row[8] == '=IF(H9=TRUE;"❤️";"")'
    assert row[10] == '=IF(J9=TRUE;"✅";"")'


def test_rows_do_not_accept_manual_columns():
    assert (
        "manual_columns"
        not in inspect.signature(sheets_games._build_game_row).parameters
    )
    assert (
        "manual_columns"
        not in inspect.signature(sheets_releases._build_release_row).parameters
    )


def test_reverse_sync_helpers_are_gone():
    assert not hasattr(sheets_games, "_sync_game_manual_fields_from_sheet")
    assert not hasattr(sheets_transform, "parse_sheet_bool")


class _FakeSpreadsheet:
    def __init__(self, metadata):
        self.metadata = metadata
        self.batch_updates = []
        self.fail = False

    def fetch_sheet_metadata(self):
        return self.metadata

    def batch_update(self, body):
        if self.fail:
            raise RuntimeError("boom")
        self.batch_updates.append(body)


class _FakeSheet:
    id = 42
    row_count = 1440

    def __init__(self, spreadsheet):
        self.spreadsheet = spreadsheet


def test_protects_each_flag_column():
    spreadsheet = _FakeSpreadsheet({"sheets": [{"properties": {"sheetId": 42}}]})
    protect_columns(_FakeSheet(spreadsheet), (7, 9), description="flags")

    requests = spreadsheet.batch_updates[0]["requests"]
    assert len(requests) == 2
    ranges = [
        request["addProtectedRange"]["protectedRange"] for request in requests
    ]
    assert [item["range"]["startColumnIndex"] for item in ranges] == [7, 9]
    assert [item["range"]["endColumnIndex"] for item in ranges] == [8, 10]
    assert all(item["warningOnly"] is False for item in ranges)


def test_existing_protection_is_not_duplicated():
    spreadsheet = _FakeSpreadsheet(
        {
            "sheets": [
                {
                    "properties": {"sheetId": 42},
                    "protectedRanges": [
                        {
                            "range": {
                                "startRowIndex": 8,
                                "endRowIndex": 1000,
                                "startColumnIndex": 7,
                                "endColumnIndex": 8,
                            }
                        }
                    ],
                }
            ]
        }
    )
    protect_columns(_FakeSheet(spreadsheet), (7,), description="flags")

    assert spreadsheet.batch_updates == []


def test_protection_failure_does_not_break_sync():
    spreadsheet = _FakeSpreadsheet({"sheets": [{"properties": {"sheetId": 42}}]})
    spreadsheet.fail = True

    protect_columns(_FakeSheet(spreadsheet), (5,), description="flags")


def test_snapshot_replaces_stale_rows_in_one_request_and_preserves_text_types():
    spreadsheet = _FakeSpreadsheet({})
    replace_table_rows(
        _FakeSheet(spreadsheet),
        [["=game title", False, '=IF(B9;1;0)', Links((
            ("🎬 Clip", "https://example.com/one"),
            ("Recording", "https://example.com/two"),
        )), ""]],
        width=5, formula_columns=(2,), merge_columns=(3, 5),
    )
    assert len(spreadsheet.batch_updates) == 1
    unmerge, update, merge = spreadsheet.batch_updates[0]["requests"]
    assert unmerge["unmergeCells"]["range"]["endRowIndex"] == 1440
    cells = update["updateCells"]
    assert cells["range"]["startRowIndex"] == 8
    assert cells["range"]["endRowIndex"] == 1440
    first, second, third, links, blank = cells["rows"][0]["values"]
    assert first == {"userEnteredValue": {"stringValue": "=game title"}}
    assert second == {"userEnteredValue": {"boolValue": False}}
    assert third == {"userEnteredValue": {"formulaValue": '=IF(B9;1;0)'}}
    assert links["textFormatRuns"][1]["startIndex"] == 8
    assert blank == {}
    assert merge["mergeCells"]["mergeType"] == "MERGE_ROWS"


def test_empty_snapshot_clears_body_and_large_snapshot_grows_grid():
    spreadsheet = _FakeSpreadsheet({})
    sheet = _FakeSheet(spreadsheet)
    sheet.row_count = 9
    replace_table_rows(sheet, [], width=3)
    assert spreadsheet.batch_updates[0]["requests"][0]["updateCells"]["rows"] == []
    replace_table_rows(sheet, [[1], [2]], width=3)
    append, update = spreadsheet.batch_updates[1]["requests"]
    assert append["appendDimension"]["length"] == 1
    assert update["updateCells"]["range"]["endRowIndex"] == 10


def test_formula_column_keeps_a_text_header_as_text():
    spreadsheet = _FakeSpreadsheet({})
    replace_table_rows(_FakeSheet(spreadsheet), [["Записи"]], width=1, formula_columns=(0,))
    rows = spreadsheet.batch_updates[0]["requests"][0]["updateCells"]["rows"]
    assert rows == [{"values": [{"userEnteredValue": {"stringValue": "Записи"}}]}]


def test_link_format_is_applied_before_hyperlink_formula():
    spreadsheet = _FakeSpreadsheet({})
    replace_table_rows(
        _FakeSheet(spreadsheet), [['=HYPERLINK("https://example.com"; "Steam")']],
        width=1, formula_columns=(0,), hyperlink_columns=(0,),
    )
    style, clear, write = spreadsheet.batch_updates[0]["requests"]
    assert style["repeatCell"]["cell"]["userEnteredFormat"]["hyperlinkDisplayType"] == "LINKED"
    assert clear["updateCells"]["range"] == style["repeatCell"]["range"]
    assert "formulaValue" in write["updateCells"]["rows"][0]["values"][0]["userEnteredValue"]
