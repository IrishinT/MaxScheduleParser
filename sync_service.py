import os
import threading
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv

from parser import collect_schedule_data
from sheets import smart_update_sheet

load_dotenv()

INSTITUTION_ID = int(os.getenv("INSTITUTION_ID", 84))
SYNC_INTERVAL_HOURS = int(os.getenv("SYNC_INTERVAL_HOURS", 4))
SYNC_WEEKS_AHEAD = int(os.getenv("SYNC_WEEKS_AHEAD", 2))

HEADERS_GROUPS = ["Неделя", "Группа", "Дата", "День недели", "№ пары", "Время", "Предмет", "Тип занятия",
                  "Преподаватель", "Аудитория"]
HEADERS_TEACHERS = ["Неделя", "Преподаватель", "Дата", "День недели", "№ пары", "Время", "Предмет", "Тип занятия",
                    "Группа", "Аудитория"]

# Состояние фоновой работы для отображения в админке
sync_state = {
    "is_running": False,
    "last_sync": "Никогда",
    "last_status": "Ожидание",
    "error_message": None
}

lock = threading.Lock()
scheduler = BackgroundScheduler()


def execute_sync_job():
    """Основная логика джобы синхронизации."""
    if not lock.acquire(blocking=False):
        print("⚠️ Синхронизация уже выполняется. Пропуск повторного запуска.")
        return

    sync_state["is_running"] = True
    sync_state["last_status"] = "Выполняется..."
    sync_state["error_message"] = None
    start_time = datetime.now()

    try:
        print(f"[{start_time.strftime('%H:%M:%S')}] 🚀 Запуск фоновой синхронизации с Google Sheets...")

        grp_rows, tch_rows, dates = collect_schedule_data(INSTITUTION_ID, weeks_count=SYNC_WEEKS_AHEAD)

        smart_update_sheet("Расписание групп", HEADERS_GROUPS, grp_rows, dates)
        smart_update_sheet("Расписание преподавателей", HEADERS_TEACHERS, tch_rows, dates)

        sync_state["last_sync"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        sync_state["last_status"] = f"Успешно (групп: {len(grp_rows)}, преп: {len(tch_rows)})"
        print(f"✅ Фоновая синхронизация завершена успешно!")
    except Exception as e:
        sync_state["last_status"] = "Ошибка"
        sync_state["error_message"] = str(e)
        print(f"❌ Ошибка в джобе синхронизации: {e}")
    finally:
        sync_state["is_running"] = False
        lock.release()


def start_scheduler():
    """Запуск периодического выполнения по интервалу из .env."""
    scheduler.add_job(
        execute_sync_job,
        trigger="interval",
        hours=SYNC_INTERVAL_HOURS,
        id="schedule_sync_job",
        replace_existing=True
    )
    scheduler.start()
    print(f"⏰ Фоновый планировщик запущен (интервал: каждые {SYNC_INTERVAL_HOURS} ч.)")