import hashlib
import logging
import threading
from datetime import datetime

import requests
from apscheduler.schedulers.background import BackgroundScheduler

import sheets
import tstu
from calendar_export import publish_radicale
from parser import client, collect_templates
from semesters import store
from settings import INSTITUTION_ID, RADICALE_URL, TZ

log = logging.getLogger(__name__)
import_lock = threading.Lock()
publish_lock = threading.Lock()
import_state = {"running": False, "message": "", "error": False}
publish_state = {}


def reserve_import():
    if not import_lock.acquire(blocking=False):
        return False
    import_state.update(running=True, message="Загружаем расписание…", error=False)
    return True


def import_semester(semester_id, start, end, sample, link, allow_empty_week):
    saved = False
    try:
        if sample is None:
            templates = tstu.collect_templates()
        else:
            if link:
                client.auth_by_init_data(link)
            templates = collect_templates(INSTITUTION_ID, start, sample, allow_empty_week)
        store.save(semester_id, start, end, sample, templates)
        saved = True
        import_state.update(message="Семестр сохранён. Расписание доступно для просмотра и скачивания.", error=False)
    except requests.RequestException:
        message = (
            "Сайт ТвГТУ недоступен. Повторите импорт позже или воспользуйтесь резервной загрузкой через Max."
            if sample is None else "Не удалось связаться с Max. Повторите импорт позже."
        )
        import_state.update(message=message, error=True)
    except ValueError as exc:
        fallback = " Можно воспользоваться резервной загрузкой через Max." if sample is None else ""
        import_state.update(message=str(exc) + fallback, error=True)
    except Exception:
        log.exception("Не удалось импортировать семестр")
        import_state.update(message="Не удалось сохранить расписание. Подробности в журнале приложения.", error=True)
    finally:
        import_state["running"] = False
        import_lock.release()
    if saved:
        publish_saved()


def publish_saved(force: bool = False):
    if not publish_lock.acquire(blocking=False):
        return
    try:
        semesters = store.list()
        if not semesters:
            return
        revision = hashlib.sha256("|".join(semester.revision for semester in semesters).encode()).hexdigest()
        targets = []
        if RADICALE_URL:
            targets.append(("Radicale", publish_radicale))
        if sheets.configured():
            targets.append(("Google Таблицы", sheets.publish_google))
        for name, publish in targets:
            try:
                target_revision = revision
                if name == "Google Таблицы":
                    target_revision += sheets.configuration_revision()
                first_calendar_check = name == "Radicale" and name not in publish_state
                if not (force or first_calendar_check) and store.published(name, target_revision):
                    publish_state[name] = "Актуально"
                    continue
                publish_state[name] = "Обновляется…"
                publish(semesters)
                store.mark_published(name, target_revision)
                publish_state[name] = "Актуально"
            except Exception:
                store.clear_publication(name)
                publish_state[name] = "Ошибка выгрузки. Повторим из локальной базы."
                log.exception("Не удалось обновить %s", name)
    finally:
        publish_lock.release()


def start_scheduler():
    scheduler = BackgroundScheduler(timezone=TZ)
    scheduler.add_job(publish_saved, "interval", minutes=2, next_run_time=datetime.now(TZ))
    scheduler.start()
    return scheduler
