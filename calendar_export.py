import hashlib
import logging
import re
from collections import defaultdict, deque
from datetime import datetime, time, timezone
from time import monotonic
from xml.etree import ElementTree

import requests
from icalendar import Calendar, Event

from semesters import CYCLE, DAY, KINDS, monday
from settings import RADICALE_PASSWORD_FILE, RADICALE_URL, TZ

log = logging.getLogger(__name__)
CALDAV_USER = "schedule"
MANAGED = r"(?:groups|teachers)-[0-9a-f]{24}"


def calendar_id(kind: str, name: str) -> str:
    return f"{kind}-{hashlib.sha256(name.encode()).hexdigest()[:24]}"


def _event(semester, kind, row, series_index):
    name, offset, slot, span, subject, lesson_type, other, room = row
    first = monday(semester.start) + offset * DAY
    if first < semester.start:
        first += CYCLE
    if first > semester.end:
        return None

    start_text, _, end_text = span.partition(" - ")
    try:
        start, end = [time.fromisoformat(part.strip().zfill(5)) for part in (start_text, end_text)]
    except ValueError:
        return None

    count = (semester.end - first).days // CYCLE.days + 1
    key = repr((semester.id, kind, name, offset, slot, span, subject, lesson_type, other, series_index))
    uid = hashlib.sha256(key.encode()).hexdigest()
    other_label = "Преподаватель" if kind == "groups" else "Группа"
    description = [f"{slot} пара"] if slot else []
    if other:
        description.append(f"{other_label}: {other}")

    event = Event()
    event.add("uid", f"{uid}@schedule-sync")
    event.add("dtstamp", datetime.combine(first, time.min, timezone.utc))
    event.add("dtstart", datetime.combine(first, start, TZ).astimezone(timezone.utc))
    last_day = first + DAY if end <= start else first
    event.add("dtend", datetime.combine(last_day, end, TZ).astimezone(timezone.utc))
    event.add("summary", f"{subject} ({lesson_type})" if lesson_type else subject or "Занятие")
    if room:
        event.add("location", room)
    if description:
        event.add("description", "\n".join(description))
    if count > 1:
        event.add("rrule", {"freq": "weekly", "interval": 2, "count": count})
    event.add("x-schedule-revision", hashlib.sha256(event.to_ical()).hexdigest())
    return event


def _add_events(calendars, semester, kind, rows):
    counts = defaultdict(int)
    for row in sorted(rows, key=lambda row: (*row[:2], str(row[2]), *row[3:])):
        key = tuple(row[:-1])
        event = _event(semester, kind, row, counts[key])
        counts[key] += 1
        if event is not None:
            calendars[row[0]].append(event)


def calendar_events(semesters, kind):
    calendars = defaultdict(list)
    for semester in semesters:
        _add_events(calendars, semester, kind, semester.templates[kind])
    return calendars


def as_ical(title: str, events) -> bytes:
    calendar = Calendar()
    calendar.add("prodid", "-//Max Schedule Sync//RU")
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", title)
    for event in events:
        calendar.add_component(event)
    return calendar.to_ical()


def _request(session, method, path, **kwargs):
    response = session.request(method, f"{RADICALE_URL}{path}", timeout=20, **kwargs)
    if not response.ok and response.status_code != 404:
        response.raise_for_status()
    return response


def _update_calendar(session, path, title, events, exists):
    current = {}
    if exists:
        response = _request(session, "GET", path)
        exists = response.status_code != 404
        if exists:
            current = {
                str(event["uid"]): str(event.get("x-schedule-revision", ""))
                for event in Calendar.from_ical(response.content).walk("VEVENT")
                if re.fullmatch(r"[0-9a-f]{64}@schedule-sync", str(event.get("uid")))
            }
    if not exists:
        if not events:
            return
        root = ElementTree.Element("{urn:ietf:params:xml:ns:caldav}mkcalendar")
        props = ElementTree.SubElement(ElementTree.SubElement(root, "{DAV:}set"), "{DAV:}prop")
        ElementTree.SubElement(props, "{DAV:}displayname").text = title
        _request(session, "MKCALENDAR", path, data=ElementTree.tostring(root, encoding="utf-8"),
                 headers={"Content-Type": "application/xml"}).raise_for_status()
    for event in events:
        uid = str(event["uid"])
        if current.pop(uid, None) == str(event["x-schedule-revision"]):
            continue
        _request(session, "PUT", f"{path}{uid.split('@')[0]}.ics", data=as_ical(title, [event]),
                 headers={"Content-Type": "text/calendar; charset=utf-8"}).raise_for_status()
    for uid in current:
        _request(session, "DELETE", f"{path}{uid.split('@')[0]}.ics")


def publish_radicale(semesters, report=lambda message: None):
    principal = f"/{CALDAV_USER}/"
    with requests.Session() as session:
        session.auth = (CALDAV_USER, RADICALE_PASSWORD_FILE.read_text(encoding="ascii").strip())
        # Request only the property needed for discovery so listing doesn't read every event.
        response = _request(
            session, "PROPFIND", principal,
            data='<propfind xmlns="DAV:"><prop><resourcetype/></prop></propfind>',
            headers={"Depth": "1", "Content-Type": "application/xml"},
        )
        response.raise_for_status()
        existing = {
            href.text.rstrip("/").rsplit("/", 1)[-1]
            for href in ElementTree.fromstring(response.content).iter("{DAV:}href")
            if href.text and re.fullmatch(MANAGED, href.text.rstrip("/").rsplit("/", 1)[-1])
        }
        calendars = []
        for kind in KINDS:
            for name, events in sorted(calendar_events(semesters, kind).items()):
                collection = calendar_id(kind, name)
                title = f"{'Группа' if kind == 'groups' else 'Преподаватель'} {name}"
                calendars.append((collection, title, events, collection in existing))
                existing.discard(collection)
        # Keep empty collections so previously configured subscriptions still work.
        for collection in sorted(existing):
            calendars.append((collection, "", [], True))
        total = len(calendars)
        durations = deque(maxlen=10)
        for index, (collection, title, events, already_exists) in enumerate(calendars):
            estimate = ""
            if len(durations) >= 5:
                remaining = sum(durations) * (total - index) / len(durations)
                estimate = f" Около {round(remaining / 60)} мин." if remaining >= 60 else " Меньше минуты."
            report(f"Календари: {index} из {total}.{estimate}")
            started = monotonic()
            _update_calendar(session, f"{principal}{collection}/", title, events, already_exists)
            durations.append(monotonic() - started)
