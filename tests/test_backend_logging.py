import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend_logging import backend_log_file


class BackendLoggingTests(unittest.TestCase):
    def test_file_keeps_errors_and_access_logs_but_excludes_setup_link(self):
        app_log = logging.getLogger("test.backend")
        access_log = logging.getLogger("uvicorn.access")
        with tempfile.TemporaryDirectory() as directory, patch.object(app_log, "level", logging.INFO), patch.object(
            access_log, "propagate", False,
        ), patch.object(access_log, "level", logging.INFO):
            data_dir = Path(directory)
            with backend_log_file(data_dir):
                app_log.info("setup#temporary-key", extra={"console_only": True})
                access_log.info("GET /schedule 200")
                access_format = '%s - "%s %s HTTP/%s" %d'
                access_log.info(access_format, "test", "GET", "/admin/import-status", "1.1", 200)
                access_log.info(access_format, "test", "GET", "/admin/import-status", "1.1", 401)
                try:
                    raise RuntimeError("ошибка импорта")
                except RuntimeError:
                    app_log.exception("Импорт завершился ошибкой")
            contents = (data_dir / "logs" / "backend.log").read_text(encoding="utf-8")
        self.assertIn("GET /schedule 200", contents)
        self.assertIn("RuntimeError: ошибка импорта", contents)
        self.assertNotIn("temporary-key", contents)
        self.assertNotIn("GET /admin/import-status HTTP/1.1\" 200", contents)
        self.assertIn("GET /admin/import-status HTTP/1.1\" 401", contents)
