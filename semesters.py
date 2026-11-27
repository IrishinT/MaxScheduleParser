import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from settings import DATA_DIR, TZ

Kind = Literal["groups", "teachers"]
KINDS = ("groups", "teachers")
COLORS = ("Красная", "Синяя")
DAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
WEEK = timedelta(days=7)
CYCLE = timedelta(days=14)
DAY = timedelta(days=1)
COMMON = ["Дата", "День недели", "№ пары", "Время", "Предмет", "Тип занятия"]
SHEETS = {
    "groups": ("Расписание групп", ["Неделя", "Группа", *COMMON, "Преподаватель", "Аудитория", "Цвет недели"]),
    "teachers": ("Расписание преподавателей", ["Неделя", "Преподаватель", *COMMON, "Группа", "Аудитория", "Цвет недели"]),
}


def monday(day: date) -> date:
    return day - day.weekday() * DAY


def today() -> date:
    return datetime.now(TZ).date()


def week_color(start: date, week: date) -> str:
    return COLORS[((week - monday(start)).days // 7) % 2]


def validate_period(start: date, end: date):
    if not (1900 <= start.year <= end.year <= 9998) or end < start or (end - start).days > 366:
        raise ValueError("Укажите корректные даты семестра продолжительностью до года.")


def source_week(start: date, end: date, sample: date | None) -> date:
    validate_period(start, end)
    if sample is None:
        first = start if start.weekday() == 0 else monday(start) + WEEK
        last = monday(end - 13 * DAY)
        sample = max(first, min(monday(today()), last))
    if sample.weekday() or sample < start or sample + 13 * DAY > end:
        raise ValueError("Выберите понедельник первой из двух полных учебных недель внутри семестра.")
    return sample


def sort_templates(templates):
    return {
        kind: sorted(dict.fromkeys(tuple(row) for row in rows),
                     key=lambda row: (row[1], row[0].casefold(), row[3], str(row[2])))
        for kind, rows in templates.items()
    }


@dataclass
class Semester:
    id: int
    start: date
    end: date
    sample: date | None
    updated_at: str
    templates: dict

    @property
    def label(self) -> str:
        return f"{self.start:%d.%m.%Y} – {self.end:%d.%m.%Y}"

    @property
    def revision(self) -> str:
        return f"{self.id}:{self.updated_at}"

    def names(self, kind: Kind) -> list[str]:
        return sorted({row[0] for row in self.templates[kind]}, key=str.casefold)

    def rows(self, kind: Kind, start: date | None = None, end: date | None = None, name: str | None = None):
        start = max(self.start, start or self.start)
        end = min(self.end, end or self.end)
        anchor = monday(self.start)
        by_offset = [[] for _ in range(14)]
        for row in self.templates[kind]:
            if name is None or row[0] == name:
                by_offset[row[1]].append(row)
        for delta in range((end - start).days + 1):
            day = start + delta * DAY
            week = monday(day)
            label = f"{week:%d.%m} — {week + 6 * DAY:%d.%m}"
            for entity, _, *details in by_offset[(day - anchor).days % 14]:
                yield [label, entity, day.isoformat(), DAYS[day.weekday()], *details, week_color(self.start, week)]


class SemesterStore:
    def connect(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(DATA_DIR / "schedule.sqlite3", timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def initialize(self):
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS semesters (
                    id INTEGER PRIMARY KEY,
                    start TEXT NOT NULL,
                    end TEXT NOT NULL,
                    sample TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    templates TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS publications (
                    target TEXT PRIMARY KEY,
                    revision TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tstu_import (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    job TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY
                );
            """)

    @staticmethod
    def _semester(row):
        return Semester(
            row["id"], date.fromisoformat(row["start"]), date.fromisoformat(row["end"]),
            date.fromisoformat(row["sample"]) if row["sample"] else None,
            row["updated_at"], json.loads(row["templates"]),
        )

    def list(self) -> list[Semester]:
        with closing(self.connect()) as db:
            return [self._semester(row) for row in db.execute("SELECT * FROM semesters ORDER BY start DESC")]

    def get(self, semester_id: int) -> Semester | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM semesters WHERE id = ?", (semester_id,)).fetchone()
            return self._semester(row) if row else None

    @staticmethod
    def _check_period(db, semester_id: int | None, start: date, end: date):
        if semester_id is not None and db.execute(
            "SELECT 1 FROM semesters WHERE id = ?", (semester_id,)
        ).fetchone() is None:
            raise ValueError("Семестр не найден.")
        if db.execute(
            "SELECT 1 FROM semesters WHERE start <= ? AND end >= ? AND id != ?",
            (end.isoformat(), start.isoformat(), semester_id or 0),
        ).fetchone():
            raise ValueError("Даты пересекаются с сохранённым семестром. Выберите его для обновления.")

    def check_period(self, semester_id: int | None, start: date, end: date):
        with closing(self.connect()) as db:
            self._check_period(db, semester_id, start, end)

    def save(self, semester_id: int | None, start: date, end: date, sample: date | None, templates: dict) -> int:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            return self.save_snapshot(db, semester_id, start, end, sample, templates)

    def save_snapshot(self, db, semester_id, start, end, sample, templates):
        values = (
            start.isoformat(), end.isoformat(), sample.isoformat() if sample else "",
            datetime.now(TZ).isoformat(timespec="microseconds"), json.dumps(templates, ensure_ascii=False),
        )
        self._check_period(db, semester_id, start, end)
        if semester_id is not None:
            db.execute(
                "UPDATE semesters SET start=?, end=?, sample=?, updated_at=?, templates=? WHERE id=?",
                (*values, semester_id),
            )
            return semester_id
        return db.execute(
            "INSERT INTO semesters (start, end, sample, updated_at, templates) VALUES (?, ?, ?, ?, ?)",
            values,
        ).lastrowid

    def published(self, target: str, revision: str) -> bool:
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT 1 FROM publications WHERE target=? AND revision=?", (target, revision)
            ).fetchone() is not None

    def mark_published(self, target: str, revision: str):
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO publications VALUES (?, ?) ON CONFLICT(target) DO UPDATE SET revision=excluded.revision",
                (target, revision),
            )

    def clear_publication(self, target: str):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM publications WHERE target=?", (target,))


store = SemesterStore()


def default_semester(semesters: list[Semester]) -> Semester | None:
    current = today()
    return next(
        (semester for semester in semesters if semester.start <= current <= semester.end),
        next((semester for semester in semesters if semester.start <= current), semesters[-1] if semesters else None),
    )
