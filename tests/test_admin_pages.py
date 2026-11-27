import unittest
from unittest.mock import patch

from starlette.requests import Request

import web_pages


def admin_page(section):
    request = Request({
        "type": "http", "scheme": "http", "path": "/admin", "method": "GET",
        "headers": [(b"host", b"localhost:8000")], "query_string": f"section={section}".encode(),
    })
    return web_pages.admin_page(request, [], None, "", False)


class AdminPageTests(unittest.TestCase):
    def test_navigation_hides_admin_links_from_guests(self):
        with patch("web_pages.PUBLIC_SCHEDULE", True):
            guest = web_pages.site_navigation("schedule", False, "/schedule?semester=1")
            admin = web_pages.site_navigation("schedule", True, "/schedule")
        self.assertIn('href="/schedule" aria-current=page', guest)
        self.assertIn("/login?next=%2Fschedule%3Fsemester%3D1", guest)
        self.assertNotIn("/admin?section=", guest)
        for section in ("import", "semesters", "integrations"):
            self.assertIn(f"/admin?section={section}", admin)
        self.assertIn('action="/logout"', admin)

    def test_disabled_public_schedule_hides_guest_navigation(self):
        with patch("web_pages.PUBLIC_SCHEDULE", False):
            guest = web_pages.site_navigation("login", False, "/schedule")
        self.assertNotIn('href="/schedule"', guest)
        self.assertNotIn('href="/calendars"', guest)

    def test_import_progress_is_rendered_with_live_updates(self):
        progress = {"completed": 75, "total": 100, "waiting": True, "message": "Обработано групп ТвГТУ",
                    "retry_at": "27.11 в 12:00", "reason": "ТвГТУ ответил HTTP 503."}
        with patch("web_pages.tstu_import.progress", return_value=progress), patch("web_pages.sync_api_key", return_value="test"):
            html = admin_page("import")
        self.assertIn('max="100" value="75"', html)
        self.assertIn("75%", html)
        self.assertIn("Пауза перед повтором", html)
        self.assertIn('id="import-status" data-state="waiting"', html)
        self.assertIn('<span id="import-groups">75</span>', html)
        self.assertIn('<dd id="retry-time">27.11 в 12:00</dd>', html)
        self.assertNotIn("Обработано групп ТвГТУ", html)
        self.assertIn("/admin/import-status", html)
        self.assertNotIn('http-equiv="refresh"', html)
        self.assertNotIn('action="/admin/google"', html)
        self.assertNotIn("<details", html)
        self.assertIn('name="source" value="tstu"', html)
        self.assertIn('name="source" value="max"', html)
        self.assertIn('id="tampermonkey-key" type="password"', html)

    def test_history_and_integrations_have_separate_actions(self):
        with patch("web_pages.tstu_import.progress", return_value=None):
            history = admin_page("semesters")
            integrations = admin_page("integrations")
        self.assertIn("Добавить семестр", history)
        self.assertNotIn('action="/trigger-sync"', history)
        self.assertIn('action="/admin/google"', integrations)
        self.assertNotIn('action="/trigger-sync"', integrations)
        self.assertNotIn("<details", integrations)

    def test_caldav_copy_fields_use_default_or_configured_address(self):
        with patch("web_pages.tstu_import.progress", return_value=None), patch(
            "web_pages.RADICALE_URL", "http://radicale:5232",
        ), patch("web_pages.RADICALE_PORT", "5232"), patch("web_pages.RADICALE_PASSWORD_FILE") as password:
            password.read_text.return_value = "test-secret"
            with patch("web_pages.RADICALE_PUBLIC_URL", ""):
                local = admin_page("integrations")
            with patch("web_pages.RADICALE_PUBLIC_URL", "https://caldav.example.org/dav"):
                public = admin_page("integrations")
        self.assertIn('value="http://localhost:5232/"', local)
        self.assertIn('value="https://caldav.example.org/dav/"', public)
        self.assertIn('id="caldav-password" type="password"', local)
        for field in ("server", "login", "password"):
            self.assertIn(f'data-copy="caldav-{field}"', local)
