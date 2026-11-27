import hashlib
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

import gspread
from google.oauth2 import service_account
from gspread.utils import DateTimeOption, ValueRenderOption

from semesters import COLORS, KINDS, SHEETS, Semester
from settings import DATA_DIR, write_private_file

CONFIG = DATA_DIR / "google-sheets.json"
SHEET_ID = os.getenv("GOOGLE_SHEET_ID") or ""
CREDENTIALS_FILE = Path(os.getenv("GOOGLE_CREDENTIALS_FILE") or "google_credentials.json")
ID_PATTERN = r"[A-Za-z0-9_-]{10,}"


def configured() -> bool:
    if CONFIG.is_file():
        try:
            return not json.loads(CONFIG.read_text(encoding="utf-8")).get("disabled", False)
        except (OSError, ValueError, AttributeError):
            return True
    return bool(re.fullmatch(ID_PATTERN, SHEET_ID) and SHEET_ID != "your_google_sheet_id_here")


def disable():
    write_private_file(CONFIG, '{"disabled":true}')


def save_config(sheet: str, contents: bytes):
    match = re.fullmatch(r"https://docs\.google\.com/spreadsheets/d/(" + ID_PATTERN + r")(?:[/?#].*)?", sheet.strip())
    sheet_id = match[1] if match else sheet.strip()
    if not re.fullmatch(ID_PATTERN, sheet_id):
        raise ValueError("Укажите ссылку на Google Таблицу или её ID.")
    try:
        credentials = json.loads(contents)
        if not isinstance(credentials, dict) or credentials.get("type") != "service_account":
            raise ValueError()
        service_account.Credentials.from_service_account_info(credentials)
    except (ValueError, TypeError, UnicodeError) as exc:
        raise ValueError("Загрузите JSON-ключ сервисного аккаунта Google.") from exc
    write_private_file(CONFIG, json.dumps({"sheet_id": sheet_id, "credentials": credentials}))


def configuration_revision() -> str:
    data = CONFIG.read_bytes() if CONFIG.is_file() else SHEET_ID.encode() + CREDENTIALS_FILE.read_bytes()
    return hashlib.sha256(data).hexdigest()


def _spreadsheet():
    if CONFIG.is_file():
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        client = gspread.service_account_from_dict(config["credentials"])
        sheet_id = config["sheet_id"]
    else:
        client = gspread.service_account(filename=str(CREDENTIALS_FILE))
        sheet_id = SHEET_ID
    client.set_timeout((10, 185))
    return client.open_by_key(sheet_id)


def _cell(value):
    if isinstance(value, bool):
        return {"userEnteredValue": {"boolValue": value}}
    if isinstance(value, (int, float)):
        return {"userEnteredValue": {"numberValue": value}}
    return {"userEnteredValue": {"stringValue": str(value or "")}}


def _date_text(value):
    if isinstance(value, (int, float)) and 1 <= value < 2958466:
        return (date(1899, 12, 30) + timedelta(days=int(value))).isoformat()
    return str(value)


def publish_google(semesters: list[Semester]):
    spreadsheet = _spreadsheet()
    periods = [(semester.start.isoformat(), semester.end.isoformat()) for semester in semesters]
    requests = []
    for kind in KINDS:
        title, headers = SHEETS[kind]
        try:
            sheet = spreadsheet.worksheet(title)
        except gspread.exceptions.WorksheetNotFound:
            sheet = spreadsheet.add_worksheet(title=title, rows=1000, cols=len(headers))
        previous = sheet.get_all_values(value_render_option=ValueRenderOption.unformatted,
                                        date_time_render_option=DateTimeOption.serial_number)
        rows = []
        width = len(headers)
        for row in previous[1:]:
            if len(row) < 3 or not row[2] or (len(row) >= width and row[width - 1] in COLORS):
                continue
            when = _date_text(row[2])
            if not any(start <= when <= end for start, end in periods):
                rows.append([*row[:2], when, *row[3:width]])
        for semester in semesters:
            rows.extend(semester.rows(kind))
        rows.sort(key=lambda row: (row[2], row[1], str(row[4]) if len(row) > 4 else ""))
        rows.insert(0, headers)
        height = max(len(previous), len(rows))
        requests.extend([
            {"updateSheetProperties": {
                "properties": {"sheetId": sheet.id, "gridProperties": {
                    "rowCount": max(sheet.row_count, height), "columnCount": max(sheet.col_count, width),
                    "frozenRowCount": 1,
                }},
                "fields": "gridProperties.rowCount,gridProperties.columnCount,gridProperties.frozenRowCount",
            }},
            {"updateCells": {
                "range": {"sheetId": sheet.id, "startRowIndex": 0, "endRowIndex": height,
                          "startColumnIndex": 0, "endColumnIndex": width},
                "rows": [{"values": [_cell(value) for value in row]} for row in rows],
                "fields": "userEnteredValue",
            }},
        ])
    spreadsheet.batch_update({"requests": requests})
