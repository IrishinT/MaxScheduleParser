import os
import gspread
from dotenv import load_dotenv

load_dotenv()

CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "google_credentials.json")
SHEET_ID = os.getenv("GOOGLE_SHEET_ID")


def get_spreadsheet():
    if not os.path.exists(CREDENTIALS_FILE):
        raise FileNotFoundError(f"Файл ключа {CREDENTIALS_FILE} не найден в корне проекта!")
    client = gspread.service_account(filename=CREDENTIALS_FILE)
    return client.open_by_key(SHEET_ID)


def smart_update_sheet(sheet_title: str, headers: list, new_rows: list, updated_dates: set):
    """
    Пакетное обновление листа без дублей и с сохранением истории:
    - Читает текущие строки.
    - Оставляет только те, чьи даты НЕ входили в интервал синхронизации.
    - Добавляет новые строки и отправляет всё в таблицу за 1 запрос.
    """
    wb = get_spreadsheet()
    try:
        ws = wb.worksheet(sheet_title)
    except gspread.exceptions.WorksheetNotFound:
        ws = wb.add_worksheet(title=sheet_title, rows="1000", cols="20")

    existing_values = ws.get_all_values()
    kept_rows = []

    # Если в таблице уже были данные, сохраняем строки вне обновляемого диапазона дат
    if len(existing_values) > 1:
        date_col_idx = headers.index("Дата")
        for row in existing_values[1:]:
            if len(row) > date_col_idx and row[date_col_idx] not in updated_dates:
                kept_rows.append(row)

    combined_rows = kept_rows + new_rows

    # Сортировка: Дата -> Номер пары
    date_idx = headers.index("Дата")
    slot_idx = headers.index("№ пары")

    def sort_key(r):
        return (r[date_idx] if len(r) > date_idx else "", r[slot_idx] if len(r) > slot_idx else "")

    combined_rows.sort(key=sort_key)

    # Очистка и запись единым пакетом (экономит квоту Google API)
    ws.clear()
    ws.update([headers] + combined_rows, value_input_option="USER_ENTERED")
    ws.freeze(rows=1)