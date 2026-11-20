import hashlib
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from icalendar import Calendar, Event

load_dotenv()

log = logging.getLogger(__name__)

ICS_DIR = Path(os.getenv("ICS_DIR", "ics"))
TZ = ZoneInfo("Europe/Moscow")


def _safe(name: str) -> str:
    """Имя файла из имени группы/преподавателя. Слэши вырезаются, обход каталогов невозможен."""
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("._") or "_"


def path_for(kind: str, name: str) -> Path:
    return ICS_DIR / kind / f"{_safe(name)}.ics"


def list_names(kind: str) -> list[str]:
    return sorted(p.stem for p in (ICS_DIR / kind).glob("*.ics"))


def _event(row: list, other_label: str) -> Event | None:
    _, name, date, _, slot, span, subject, kind, other, room = row
    start_s, _, end_s = span.partition(" - ")
    if not end_s:
        return None

    day = datetime.strptime(date, "%Y-%m-%d").date()

    def at(hhmm: str) -> datetime:
        t = datetime.strptime(hhmm.strip(), "%H:%M").time()
        return datetime.combine(day, t, TZ).astimezone(timezone.utc)

    key = "|".join(str(x) for x in (name, date, slot, subject, kind, other))
    description = [f"{slot} пара"] if slot else []
    if other:
        description.append(f"{other_label}: {other}")

    ev = Event()
    ev.add("uid", f"{hashlib.sha1(key.encode()).hexdigest()}@schedule-sync")
    ev.add("dtstamp", datetime.now(timezone.utc))
    ev.add("dtstart", at(start_s))
    ev.add("dtend", at(end_s))
    ev.add("summary", f"{subject} ({kind})" if kind else subject)
    if room:
        ev.add("location", room)
    if description:
        ev.add("description", "\n".join(description))
    return ev


def _load(path: Path) -> Calendar | None:
    if not path.exists():
        return None
    try:
        return Calendar.from_ical(path.read_bytes())
    except ValueError:
        log.warning("Файл %s повреждён, будет перезаписан", path)
        return None


def _day(ev: Event) -> str:
    return ev.decoded("dtstart").astimezone(TZ).date().isoformat()


def _export(kind: str, rows: list, dates: set, other_label: str) -> None:
    folder = ICS_DIR / kind
    folder.mkdir(parents=True, exist_ok=True)

    names: dict[str, str] = {}
    fresh: dict[str, dict[str, Event]] = {}
    for row in rows:
        ev = _event(row, other_label)
        if ev:
            key = _safe(row[1])
            names[key] = row[1]
            fresh.setdefault(key, {})[str(ev["uid"])] = ev

    # сущности без занятий в окне тоже надо обработать, чтобы убрать отменённые пары
    for path in folder.glob("*.ics"):
        fresh.setdefault(path.stem, {})

    for key, events in fresh.items():
        path = folder / f"{key}.ics"
        old = _load(path)

        title = names.get(key) or (old.get("X-WR-CALNAME") if old is not None else None) or key
        cal = Calendar()
        cal.add("prodid", "-//schedule-sync//RU")
        cal.add("version", "2.0")
        cal.add("X-WR-CALNAME", str(title))

        if old is not None:
            for ev in old.walk("VEVENT"):
                if _day(ev) not in dates:
                    cal.add_component(ev)
        for ev in events.values():
            cal.add_component(ev)

        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(cal.to_ical())
        tmp.replace(path)

    log.info("ICS %s: обновлено %d файлов", kind, len(fresh))


def export_calendars(grp_rows: list, tch_rows: list, dates: set) -> None:
    _export("groups", grp_rows, dates, "Преподаватель")
    _export("teachers", tch_rows, dates, "Группа")