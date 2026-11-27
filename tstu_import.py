import json
import logging
import os
import time
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from uuid import uuid4

import requests

import tstu
from semesters import sort_templates, store, today, validate_period
from settings import TZ

log = logging.getLogger(__name__)
REQUEST_INTERVAL = 2


def _job(db):
    row = db.execute("SELECT job FROM tstu_import WHERE slot=1").fetchone()
    return json.loads(row["job"]) if row else None


def _write(db, job):
    db.execute("INSERT OR REPLACE INTO tstu_import VALUES (1, ?)", (json.dumps(job, ensure_ascii=False),))


def initial_period(day):
    configured_start = os.getenv("SEMESTER_START_DATE")
    configured_end = os.getenv("SEMESTER_END_DATE")
    if configured_start or configured_end:
        try:
            start = date.fromisoformat(configured_start or "")
            end = date.fromisoformat(configured_end or "")
            validate_period(start, end)
            return start, end
        except ValueError:
            log.warning("Некорректные SEMESTER_START_DATE и SEMESTER_END_DATE. Используем стандартные даты.")
    if day.month >= 9:
        return date(day.year, 9, 1), date(day.year + 1, 1, 31)
    if day.month == 1:
        return date(day.year - 1, 9, 1), date(day.year, 1, 31)
    return date(day.year, 2, 1), date(day.year, 6, 30)


def enqueue_initial():
    start, end = initial_period(today())
    return enqueue(None, start, end, first_run=True)


def enqueue(semester_id, start, end, *, first_run=False):
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if first_run:
            marker = db.execute("INSERT OR IGNORE INTO app_state VALUES ('initial_tstu_import')")
            if not marker.rowcount or db.execute("SELECT 1 FROM semesters LIMIT 1").fetchone():
                return False
        if _job(db):
            return False
        log.info("Импорт ТвГТУ поставлен в очередь: %s — %s", start, end)
        previous = db.execute("SELECT templates FROM semesters WHERE id=?", (semester_id,)).fetchone()
        _write(db, {
            "id": uuid4().hex, "semester_id": semester_id, "start": str(start), "end": str(end),
            "catalog": [], "position": 0, "loaded": {}, "failures": 0, "next_at": 0, "reason": "",
            "previous": json.loads(previous["templates"]) if previous else {"groups": [], "teachers": []},
        })
        return True


def progress(semester_id=None):
    with closing(store.connect()) as db:
        row = db.execute("""
            SELECT json_extract(job, '$.position') AS position,
                   json_array_length(job, '$.catalog') AS total,
                   json_extract(job, '$.reason') AS reason,
                   json_extract(job, '$.next_at') AS next_at
            FROM tstu_import WHERE slot=1 AND (? IS NULL OR json_extract(job, '$.semester_id') = ?)
        """, (semester_id, semester_id)).fetchone()
    if row is None:
        return None
    message = f"Обработано групп ТвГТУ: {row['position']} из {row['total']}." if row["total"] else "Загружаем каталог групп ТвГТУ."
    retry_at = ""
    if row["reason"]:
        retry_at = datetime.fromtimestamp(row["next_at"], TZ).strftime("%d.%m в %H:%M:%S")
        message += f" {row['reason']} Следующая попытка {retry_at}."
    return {"completed": row["position"], "total": row["total"], "waiting": bool(row["reason"]),
            "message": message, "reason": row["reason"], "retry_at": retry_at}


def status(semester_id=None):
    state = progress(semester_id)
    return state["message"] if state else None


def cancel():
    with closing(store.connect()) as db, db:
        canceled = bool(db.execute("DELETE FROM tstu_import WHERE slot=1").rowcount)
    if canceled:
        log.info("Импорт ТвГТУ остановлен вручную. Сохранённые группы доступны.")
    return canceled


def _templates(job, complete):
    groups = []
    teacher_groups = defaultdict(set)
    for group, lessons in job["loaded"].items():
        for offset, slot, span, subject, kind, teachers, room in lessons:
            groups.append((group, offset, slot, span, subject, kind, ", ".join(teachers), room))
            for teacher in teachers:
                teacher_groups[teacher, offset, slot, span, subject, kind, room].add(group)
    if not groups:
        return None
    if not complete:
        groups.extend(row for row in job["previous"]["groups"] if row[0] not in job["loaded"])
        for teacher, offset, slot, span, subject, kind, names, room in job["previous"]["teachers"]:
            remaining = set(names.split(", ")) - job["loaded"].keys()
            if remaining:
                teacher_groups[teacher, offset, slot, span, subject, kind, room].update(remaining)
    teachers = [
        (teacher, offset, slot, span, subject, kind, ", ".join(sorted(names)), room)
        for (teacher, offset, slot, span, subject, kind, room), names in teacher_groups.items()
    ]
    return sort_templates({"groups": groups, "teachers": teachers})


def step():
    with closing(store.connect()) as db:
        job = _job(db)
    if not job or job["next_at"] > time.time():
        return None

    error = ""
    finished = False
    templates = None
    try:
        with requests.Session() as session:
            if not job["catalog"]:
                job["catalog"] = tstu.catalog(tstu.page(session))
            else:
                group_id, name = job["catalog"][job["position"]]
                job["loaded"][name] = list(tstu.parse_group(tstu.page(session, group_id), group_id))
                job["position"] += 1
                finished = job["position"] == len(job["catalog"])
                templates = _templates(job, finished)
                if finished and templates is None:
                    error = "ТвГТУ не вернул регулярных занятий."
        job.update(next_at=time.time() + REQUEST_INTERVAL, failures=0, reason="")
    except requests.RequestException as exc:
        code = exc.response.status_code if exc.response is not None else None
        reason = f"ТвГТУ ответил HTTP {code}." if code else "Нет связи с сайтом ТвГТУ."
        if code in {429, 503}:
            reason = f"ТвГТУ временно ограничил загрузку (HTTP {code})."
        if code is not None and code < 500 and code not in {408, 429}:
            error = reason
        else:
            delay = min(1800, 45 * 2 ** min(job["failures"], 6))
            job.update(next_at=time.time() + tstu.retry_delay(exc.response, delay),
                       failures=job["failures"] + 1, reason=reason)
            log.warning("Импорт ТвГТУ приостановлен после %s из %s групп. Повтор в %s. %s",
                        job["position"], len(job["catalog"]), datetime.fromtimestamp(job["next_at"], TZ), exc)
    except ValueError as exc:
        error = f"Импорт ТвГТУ остановлен. {exc}"

    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = _job(db)
        if not current or current["id"] != job["id"]:
            return None
        if templates is not None:
            job["semester_id"] = store.save_snapshot(
                db, job["semester_id"], date.fromisoformat(job["start"]), date.fromisoformat(job["end"]),
                None, templates,
            )
        if finished or error:
            db.execute("DELETE FROM tstu_import WHERE slot=1")
            return error or "Импорт ТвГТУ завершён.", bool(error)
        _write(db, job)
    if not job["reason"] and (job["position"] in {0, 1} or job["position"] % 25 == 0):
        log.info("Импорт ТвГТУ: обработано групп %s из %s", job["position"], len(job["catalog"]))
    return None
