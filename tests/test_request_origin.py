import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request

from app import _login_target, same_origin


def request(**headers):
    headers.setdefault("host", "schedule-sync:8000")
    return Request({
        "type": "http", "method": "POST", "path": "/trigger-sync", "scheme": "http",
        "headers": [(name.replace("_", "-").encode(), value.encode()) for name, value in headers.items()],
    })


class RequestOriginTests(unittest.TestCase):
    def test_login_only_redirects_to_site_pages(self):
        self.assertEqual(_login_target("/admin?section=integrations"), "/admin?section=integrations")
        for target in ("//example.org/admin", "https://example.org/admin", "/logout"):
            self.assertEqual(_login_target(target), "/schedule")

    def test_same_origin_browser_survives_host_rewrite(self):
        same_origin(request(origin="https://schedule.example.org", sec_fetch_site="same-origin"))
        same_origin(request(origin="null", sec_fetch_site="same-origin"))

    def test_configured_public_origin_for_clients_without_fetch_metadata(self):
        with patch.dict(os.environ, {"SETUP_URL": "https://schedule.example.org"}):
            same_origin(request(origin="https://schedule.example.org"))
            with self.assertRaises(HTTPException) as failure:
                same_origin(request(origin="http://schedule.example.org"))
            self.assertEqual(failure.exception.status_code, 403)

    def test_original_host_and_authenticated_clients_without_origin_are_accepted(self):
        same_origin(request(origin="http://localhost:8000", host="localhost:8000"))
        same_origin(request())

    def test_cross_site_and_opaque_origins_are_rejected(self):
        with patch.dict(os.environ, {"SETUP_URL": "https://schedule.example.org"}):
            for headers in (
                {"origin": "https://schedule.example.org", "sec_fetch_site": "cross-site"},
                {"origin": "https://other.example.org", "sec_fetch_site": "same-site"},
                {"origin": "null"},
                {"origin": "https://other.example.org", "x_forwarded_host": "other.example.org"},
            ):
                with self.subTest(headers=headers):
                    with self.assertRaises(HTTPException) as failure:
                        same_origin(request(**headers))
                    self.assertEqual(failure.exception.status_code, 403)
