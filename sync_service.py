import hashlib
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
from gspread.exceptions import APIError, SpreadsheetNotFound
from google.auth.exceptions import RefreshError
from apscheduler.schedulers.background import BackgroundScheduler

import sheets
import tstu_import
from calendar_export import publish_radicale
from parser import client, collect_templates
from semesters import store
from settings import INSTITUTION_ID, RADICALE_URL, TZ

log = logging.getLogger(__name__)
import_lock = threading.Lock()
publish_locks = {"Radicale": threading.Lock(), "Google Таблицы": threading.Lock()}
import_state = {"running": False, "message": "", "error": False}
publish_state = {}


def reserve_import():
    if not import_lock.acquire(blocking=False):
        return False
    if tstu_import.status():
        import_lock.release()
        return False
    import_state.update(running=True, message="Загружаем расписание…", error=False)
    return True


def queue_tstu_import(semester_id, start, end):
    if not import_lock.acquire(blocking=False):
        return False
    try:
        if tstu_import.enqueue(semester_id, start, end):
            import_state.update(message="", error=False)
            return True
        return False
    finally:
        import_lock.release()


def continue_tstu_import():
    if not import_lock.acquire(blocking=False):
        return
    try:
        result = tstu_import.step()
        if result:
            message, error = result
            import_state.update(message=message, error=error)
            log.log(logging.WARNING if error else logging.INFO, "%s", message)
    finally:
        import_lock.release()


def import_semester(semester_id, start, end, sample, link):
    saved = False
    log.info("Импорт расписания из Max: %s — %s, выборка с %s", start, end, sample)
    try:
        if link:
            client.auth_by_init_data(link)
        templates = collect_templates(INSTITUTION_ID, start, sample)
        store.save(semester_id, start, end, sample, templates)
        saved = True
        log.info("Импорт из Max завершён")
        import_state.update(message="Семестр сохранён. Расписание доступно для просмотра и скачивания.", error=False)
    except requests.RequestException as exc:
        log.warning("Запрос к Max завершился ошибкой: %s", exc)
        import_state.update(message="Не удалось связаться с Max. Повторите импорт позже.", error=True)
    except ValueError as exc:
        log.warning("Импорт из Max остановлен: %s", exc)
        import_state.update(message=str(exc), error=True)
    except Exception:
        log.exception("Не удалось импортировать семестр")
        import_state.update(message="Не удалось сохранить расписание. Подробности в журнале приложения.", error=True)
    finally:
        import_state["running"] = False
        import_lock.release()
    if saved:
        publish_saved()


def _publish_error(name, exc):
    if isinstance(exc, SpreadsheetNotFound):
        return "Таблица не найдена. Проверьте ссылку и доступ сервисного аккаунта."
    if isinstance(exc, RefreshError):
        return "Google отклонил ключ сервисного аккаунта."
    if name == "Google Таблицы" and isinstance(exc, PermissionError):
        return "Google отказал в доступе. Проверьте право редактирования у сервисного аккаунта."
    if isinstance(exc, APIError):
        code = exc.response.status_code
        if code == 403:
            return "Google отказал в доступе. Проверьте право редактирования и доступ к Sheets API."
        if code == 429:
            return "Google ограничил частоту запросов. Повторим позже."
        return f"Google Sheets API вернул HTTP {code}. Подробности в журнале."
    if isinstance(exc, requests.Timeout) or "timed out" in str(exc).lower():
        return f"{name}: истекло время ожидания ответа. Повторим из локальной базы."
    if isinstance(exc, requests.ConnectionError):
        return f"Не удалось подключиться к {name}. Повторим из локальной базы."
    if isinstance(exc, FileNotFoundError):
        return "Не найден файл учётных данных. Проверьте настройки интеграции."
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return f"{name} вернул HTTP {exc.response.status_code}. Подробности в журнале."
    return "Ошибка выгрузки. Подробности в журнале."


def _publish_target(name, publish, semesters, revision, force):
    lock = publish_locks[name]
    if not lock.acquire(blocking=False):
        return
    try:
        target_revision = revision + (sheets.configuration_revision() if name == "Google Таблицы" else "")
        if not force and name in publish_state and store.published(name, target_revision):
            return
        if not force and name == "Google Таблицы" and store.published(name, target_revision):
            publish_state[name] = "Актуально"
            return
        publish_state[name] = "Обновляется…"
        log.info("Начата выгрузка: %s", name)
        publish(semesters, lambda message: publish_state.update({name: message}))
        store.mark_published(name, target_revision)
        publish_state[name] = "Актуально"
        log.info("Выгрузка завершена: %s", name)
    except Exception as exc:
        store.clear_publication(name)
        publish_state[name] = _publish_error(name, exc)
        log.exception("Не удалось обновить %s", name)
    finally:
        lock.release()


def publish_saved(force: bool = False, target=None):
    semesters = store.list()
    if not semesters or tstu_import.status():
        return
    revision = hashlib.sha256("|".join(semester.revision for semester in semesters).encode()).hexdigest()
    targets = []
    if RADICALE_URL and target in (None, "Radicale"):
        targets.append(("Radicale", publish_radicale))
    if sheets.configured() and target in (None, "Google Таблицы"):
        targets.append(("Google Таблицы", sheets.publish_google))
    if len(targets) == 1:
        name, publish = targets[0]
        _publish_target(name, publish, semesters, revision, force)
    elif targets:
        with ThreadPoolExecutor(max_workers=len(targets)) as pool:
            jobs = [pool.submit(_publish_target, name, publish, semesters, revision, force) for name, publish in targets]
            for job in jobs:
                job.result()


def start_scheduler():
    logging.getLogger("apscheduler.executors.default").setLevel(logging.WARNING)
    scheduler = BackgroundScheduler(timezone=TZ)
    for target in publish_locks:
        scheduler.add_job(publish_saved, "interval", minutes=2, next_run_time=datetime.now(TZ), kwargs={"target": target})
    scheduler.add_job(continue_tstu_import, "interval", seconds=1,
                      next_run_time=datetime.now(TZ), coalesce=True)
    scheduler.start()
    return scheduler
