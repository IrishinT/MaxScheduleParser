import logging
import os
import threading
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv

from calendar_export import export_calendars  # <-- 1. Новый импорт
from parser import collect_schedule_data
from sheets import smart_update_sheet

load_dotenv()

log = logging.getLogger(__name__)

INSTITUTION_ID = int(os.getenv("INSTITUTION_ID", 84))
SYNC_INTERVAL_HOURS = int(os.getenv("SYNC_INTERVAL_HOURS", 4))
SYNC_WEEKS_AHEAD = int(os.getenv("SYNC_WEEKS_AHEAD", 2))

_COMMON = ["Дата", "День недели", "№ пары", "Время", "Предмет", "Тип занятия"]
HEADERS_GROUPS = ["Неделя", "Группа", *_COMMON, "Преподаватель", "Аудитория"]
HEADERS_TEACHERS = ["Неделя", "Преподаватель", *_COMMON, "Группа", "Аудитория"]

sync_state = {
    "is_running": False,
    "last_sync": "Никогда",
    "last_status": "Ожидание",
    "error_message": None,
}

lock = threading.Lock()
scheduler = BackgroundScheduler()


def execute_sync_job():
    if not lock.acquire(blocking=False):
        log.warning("Синхронизация уже выполняется, запуск пропущен")
        return

    sync_state.update(is_running=True, last_status="Выполняется", error_message=None)

    try:
        log.info("Синхронизация запущена")
        grp_rows, tch_rows, dates = collect_schedule_data(INSTITUTION_ID, weeks_count=SYNC_WEEKS_AHEAD)

        export_calendars(grp_rows, tch_rows, dates)

        smart_update_sheet("Расписание групп", HEADERS_GROUPS, grp_rows, dates)
        smart_update_sheet("Расписание преподавателей", HEADERS_TEACHERS, tch_rows, dates)

        sync_state["last_sync"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sync_state["last_status"] = "Успешно"
        log.info("Синхронизация завершена: групп %d, преподавателей %d", len(grp_rows), len(tch_rows))
    except Exception as e:
        sync_state["last_status"] = "Ошибка"
        sync_state["error_message"] = str(e)
        log.exception("Синхронизация завершилась ошибкой")
    finally:
        sync_state["is_running"] = False
        lock.release()


def start_scheduler():
    scheduler.add_job(
        execute_sync_job,
        trigger="interval",
        hours=SYNC_INTERVAL_HOURS,
        id="schedule_sync_job",
        replace_existing=True,
    )
    scheduler.start()
    log.info("Планировщик запущен, интервал: %d ч", SYNC_INTERVAL_HOURS)