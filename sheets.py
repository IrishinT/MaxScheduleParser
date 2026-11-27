import hashlib
import json
import logging
import os
import re
from datetime import date, timedelta
from pathlib import Path
from time import sleep
from uuid import uuid4

import gspread
from google.oauth2 import service_account
from gspread.utils import DateTimeOption, ValueRenderOption

from semesters import COLORS, KINDS, SHEETS, Semester
from settings import DATA_DIR, write_private_file

CONFIG = DATA_DIR / "google-sheets.json"
SHEET_ID = os.getenv("GOOGLE_SHEET_ID") or ""
CREDENTIALS_FILE = Path(os.getenv("GOOGLE_CREDENTIALS_FILE") or "google_credentials.json")
ID_PATTERN = r"[A-Za-z0-9_-]{10,}"
log = logging.getLogger(__name__)


def configured() -> bool:
    if CONFIG.is_file():
        try:
            return not json.loads(CONFIG.read_text(encoding="utf-8")).get("disabled", False)
        except (OSError, ValueError, AttributeError):
            return True
    return bool(re.fullmatch(ID_PATTERN, SHEET_ID) and SHEET_ID != "your_google_sheet_id_here")


def disable():
    write_private_file(CONFIG, '{"disabled":true}')


def saved_sheet_id() -> str:
    if CONFIG.is_file():
        try:
            return json.loads(CONFIG.read_text(encoding="utf-8")).get("sheet_id", "")
        except (OSError, ValueError, AttributeError):
            return ""
    return SHEET_ID if configured() else ""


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


def _date_text(value):
    if isinstance(value, (int, float)) and 1 <= value < 2958466:
        return (date(1899, 12, 30) + timedelta(days=int(value))).isoformat()
    return str(value)


def _value_batches(rows):
    batch = []
    size = 0
    for row in rows:
        row_size = len(json.dumps(row, ensure_ascii=True)) + 2
        if batch and (len(batch) == 2000 or size + row_size > 1_500_000):
            yield batch
            batch, size = [], 0
        batch.append(row)
        size += row_size
    if batch:
        yield batch


def publish_google(semesters: list[Semester], report=lambda message: None):
    spreadsheet = _spreadsheet()
    # Only publish to the visible worksheets after all chunks have been uploaded.
    staging_ids = []
    try:
        _publish_to_spreadsheet(spreadsheet, semesters, report, staging_ids)
    except Exception:
        if staging_ids:
            try:
                spreadsheet.batch_update({"requests": [{"deleteSheet": {"sheetId": sid}} for sid in staging_ids]})
            except Exception:
                log.warning("Не удалось удалить временные листы Google после ошибки", exc_info=True)
        raise


def _publish_to_spreadsheet(spreadsheet, semesters, report, staging_ids):
    periods = [(semester.start.isoformat(), semester.end.isoformat()) for semester in semesters]
    requests = []
    for kind in KINDS:
        title, headers = SHEETS[kind]
        try:
            sheet = spreadsheet.worksheet(title)
        except gspread.exceptions.WorksheetNotFound:
            sheet = spreadsheet.add_worksheet(title=title, rows=1000, cols=len(headers))
        width = len(headers)
        last_column = chr(64 + min(width, sheet.col_count))
        previous = sheet.get_all_values(range_name=f"A:{last_column}", value_render_option=ValueRenderOption.unformatted,
                                        date_time_render_option=DateTimeOption.serial_number)
        rows = []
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
        stage_title = f"_schedule_sync_{uuid4().hex}"
        stage = spreadsheet.batch_update({"requests": [{"addSheet": {"properties": {
            "title": stage_title, "hidden": True, "gridProperties": {"rowCount": len(rows), "columnCount": width},
        }}}]})
        stage_id = stage["replies"][0]["addSheet"]["properties"]["sheetId"]
        staging_ids.append(stage_id)
        # Compact RAW values keep formula-looking lesson titles literal and each payload small.
        index = 0
        for batch in _value_batches(rows):
            report(f"{title}: подготовлено строк {index} из {len(rows)}.")
            sleep(1)
            spreadsheet.values_update(
                f"'{stage_title}'!A{index + 1}", params={"valueInputOption": "RAW"},
                body={"values": batch},
            )
            index += len(batch)
        target_range = {"sheetId": sheet.id, "startRowIndex": 0, "endRowIndex": len(rows),
                        "startColumnIndex": 0, "endColumnIndex": width}
        requests.extend([
            {"updateSheetProperties": {
                "properties": {"sheetId": sheet.id, "gridProperties": {
                    "rowCount": max(sheet.row_count, height), "columnCount": max(sheet.col_count, width),
                    "frozenRowCount": 1,
                }},
                "fields": "gridProperties.rowCount,gridProperties.columnCount,gridProperties.frozenRowCount",
            }},
            {"copyPaste": {"source": {**target_range, "sheetId": stage_id},
                           "destination": target_range, "pasteType": "PASTE_VALUES"}},
        ])
        if height > len(rows):
            requests.append({"updateCells": {
                "range": {**target_range, "startRowIndex": len(rows), "endRowIndex": height},
                "fields": "userEnteredValue",
            }})
    report("Строки подготовлены. Обновляем листы таблицы.")
    requests.extend({"deleteSheet": {"sheetId": sid}} for sid in staging_ids)
    spreadsheet.batch_update({"requests": requests})
