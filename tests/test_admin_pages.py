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
