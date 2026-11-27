import unittest
from datetime import date
from unittest.mock import patch

from starlette.requests import Request

from semesters import Semester
from web_pages import WEEKDAYS, schedule_page, site_navigation


class SchedulePageTests(unittest.TestCase):
    def test_current_week_uses_cards_and_calendar_for_selected_group(self):
        request = Request({
            "type": "http", "scheme": "http", "path": "/schedule",
            "headers": [(b"host", b"localhost:8000")],
        })
        semester = Semester(1, date(2026, 9, 1), date(2027, 1, 31), None, "2026-11-28", {
            "groups": [["Тестовая группа", 1, 1, "08:30 - 10:05", "Физика", "Лекция", "Иванов И.И.", "101"]],
            "teachers": [],
        })
        with patch("web_pages.today", return_value=date(2026, 11, 28)), patch(
            "web_pages.tstu_import.status", return_value=None,
        ), patch("web_pages.RADICALE_URL", "http://radicale:5232"):
            html = schedule_page(request, [semester], 1, "groups:Тестовая группа", None, False)
            next_week = schedule_page(request, [semester], 1, "groups:Тестовая группа", date(2026, 11, 30), False)
        self.assertNotIn('input type="date"', html)
        self.assertIn('id="entity-query"', html)
        self.assertIn('class="lesson-time">08:30 - 10:05', html)
        self.assertIn('data-kind="lecture">Лекция', html)
        self.assertIn("<dt>Аудитория</dt><dd>101", html)
        positions = [html.index(f"<h2>{day}</h2>") for day in WEEKDAYS]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('datetime="2026-11-23"', html)
        self.assertIn('data-week="red" aria-label="Красная неделя"', html)
        self.assertIn('data-week="blue" aria-label="Синяя неделя"', next_week)
        self.assertNotIn('<span class="chip', html)
        self.assertIn('id="open-calendar"', html)
        self.assertIn('id="schedule-calendar"', html)
        self.assertNotIn('href="/calendars"', site_navigation("schedule", True, "/schedule"))
