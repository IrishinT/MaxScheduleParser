import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import requests
from bs4 import BeautifulSoup, Tag

from semesters import sort_templates

GROUPS_URL = "https://new.tstu.tver.ru/api/tver_polytech_bot/schedule_groups/"
GROUP_FIELD = "schedule_site_group"
DAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
SLOTS = ("08:30", "10:15", "12:15", "14:00", "15:45", "17:30", "19:05")
LESSON_DURATION = timedelta(minutes=95)
WORKERS = 3


def _page(group_id=None):
    response = requests.get(
        GROUPS_URL, params={GROUP_FIELD: group_id} if group_id is not None else None, timeout=(5, 15),
    )
    response.raise_for_status()
    return BeautifulSoup(response.content, "html.parser", from_encoding="utf-8")


def _catalog(page):
    groups = [
        (option["value"], option.get_text(" ", strip=True))
        for option in page.select(f"select#{GROUP_FIELD} option[value]")
        if option["value"].isdecimal() and option.get_text(strip=True)
    ]
    if not groups:
        raise ValueError("ТвГТУ не вернул список учебных групп.")
    return groups


def _text(node):
    return node.get_text(" ", strip=True) if isinstance(node, Tag) else str(node)


def _lesson_parts(cell):
    title = []
    for node in cell.children:
        if node.name == "small":
            lines = [""]
            for part in node.children:
                if part.name == "br":
                    lines.append("")
                else:
                    lines[-1] += _text(part)
            room, *teacher_lines = (line.strip() for line in lines)
            teachers = tuple(dict.fromkeys(
                name.strip() for line in teacher_lines for name in re.split(r"[;,]", line) if name.strip()
            ))
            yield " ".join(" ".join(title).split()), room, teachers
            title.clear()
        elif node.name != "br":
            title.append(_text(node))
    if subject := " ".join(" ".join(title).split()):
        yield subject, "", ()


def _parse_group(page, group_id):
    selected = page.select_one(f"select#{GROUP_FIELD} option[selected]")
    table = page.select_one(".table-responsive table.table")
    if selected is None or selected.get("value") != group_id or table is None:
        raise ValueError("ТвГТУ не вернул таблицу расписания для запрошенной группы.")
    day = None
    start = ""
    for row in table.select("tr"):
        cells = row.find_all("td", recursive=False)
        if not cells:
            continue
        if len(cells) == 3:
            label = cells.pop(0).get_text(strip=True).casefold()
            if label in DAYS:
                day = DAYS.index(label)
            elif re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", label):
                day = None
            else:
                raise ValueError("ТвГТУ изменил формат дней в расписании.")
            start = ""
        if day is None:
            continue
        if len(cells) == 2:
            start = cells.pop(0).get_text(strip=True)
        if len(cells) != 1 or not start:
            raise ValueError("ТвГТУ изменил формат времени в расписании.")

        time = datetime.strptime(start, "%H:%M")
        span = f"{time:%H:%M} - {time + LESSON_DURATION:%H:%M}"
        slot = SLOTS.index(start) + 1 if start in SLOTS else ""
        cell = cells[0]
        classes = cell.get("class", [])
        offsets = (day,) if "table-danger" in classes else (
            (day + 7,) if "table-primary" in classes else (day, day + 7)
        )
        for title, room, teachers in _lesson_parts(cell):
            if not title:
                continue
            subgroup = re.search(r"\s*(\(подгруппа[^()]*\))$", title, re.IGNORECASE)
            if subgroup:
                title = title[:subgroup.start()]
            subject, separator, lesson_type = title.rpartition(" (")
            if not separator or not lesson_type.endswith(")"):
                subject, lesson_type = title, ""
            if subgroup:
                subject += f" {subgroup[1]}"
            for offset in offsets:
                yield offset, slot, span, subject, lesson_type.removesuffix(")"), teachers, room


def _load_group(group):
    group_id, name = group
    try:
        return name, list(_parse_group(_page(group_id), group_id))
    except ValueError as exc:
        raise ValueError(f"{name}: {exc}") from exc


def collect_templates():
    groups = _catalog(_page())
    group_rows = []
    teacher_groups = defaultdict(set)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for index in range(0, len(groups), WORKERS):
            for group, lessons in pool.map(_load_group, groups[index:index + WORKERS]):
                for offset, slot, span, subject, kind, teachers, room in lessons:
                    group_rows.append((group, offset, slot, span, subject, kind, ", ".join(teachers), room))
                    for teacher in teachers:
                        teacher_groups[teacher, offset, slot, span, subject, kind, room].add(group)
    if not group_rows:
        raise ValueError("ТвГТУ не вернул регулярных занятий.")
    teacher_rows = [
        (teacher, offset, slot, span, subject, kind, ", ".join(sorted(names)), room)
        for (teacher, offset, slot, span, subject, kind, room), names in teacher_groups.items()
    ]
    return sort_templates({"groups": group_rows, "teachers": teacher_rows})
