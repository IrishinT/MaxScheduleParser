import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from calendar_export import calendar_events
from parser import collect_templates
from semesters import source_week, store
from sheets import publish_google
from sync_service import import_semester, import_state, reserve_import


START = date(2026, 9, 2)
END = date(2026, 10, 6)
SAMPLE = date(2026, 9, 7)


class SemesterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patcher = patch("semesters.DATA_DIR", Path(temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        store.initialize()

    def test_blue_sample_then_red_expands_from_partial_red_week(self):
        def lessons(day, subject):
            return {"date": day, "slots": [{"slot_number": 1, "time": {
                "start": "09:00", "end": "10:30",
            }, "events": [{"name": subject}]}]}

        with patch("parser.client.get_all_entities", return_value=[{"id": 1, "name": "Группа"}]), patch(
            "parser.client.get_schedule",
            return_value=[lessons("2026-09-09", "Синяя пара"), lessons("2026-09-16", "Красная пара")],
        ) as get_schedule, patch("parser.time.sleep"):
            templates = collect_templates(84, START, SAMPLE)
            get_schedule.assert_any_call("group", 1, "2026-09-07", "2026-09-20")
        semester = store.get(store.save(None, START, END, SAMPLE, templates))
        self.assertEqual(
            [(row[2], row[6], row[-1]) for row in semester.rows("groups")],
            [
                ("2026-09-02", "Красная пара", "Красная"),
                ("2026-09-09", "Синяя пара", "Синяя"),
                ("2026-09-16", "Красная пара", "Красная"),
                ("2026-09-23", "Синяя пара", "Синяя"),
                ("2026-09-30", "Красная пара", "Красная"),
            ],
        )
        red, blue = calendar_events([semester], "groups")["Группа"]
        self.assertEqual(red.decoded("dtstart").date(), START)
        self.assertIn(b"COUNT=3", red["rrule"].to_ical())
        self.assertIn(b"COUNT=2", blue["rrule"].to_ical())

    def test_failed_refresh_keeps_saved_semester_and_skips_publication(self):
        semester_id = store.save(None, START, END, SAMPLE, {"groups": [], "teachers": []})
        before = store.get(semester_id)
        self.assertTrue(reserve_import())
        with patch("sync_service.collect_templates", side_effect=ValueError("Ошибка Max")), patch(
            "sync_service.publish_saved",
        ) as publish:
            import_semester(semester_id, START, END, SAMPLE, "")
        publish.assert_not_called()
        self.assertEqual(store.get(semester_id), before)
        self.assertTrue(import_state["error"])

    def test_university_completion_updates_import_status_without_blocking_on_publication(self):
        from sync_service import continue_tstu_import, queue_tstu_import

        self.assertTrue(queue_tstu_import(None, START, END))
        self.assertFalse(reserve_import())
        with patch("sync_service.tstu_import.step", return_value=("Импорт завершён.", False)), patch(
            "sync_service.publish_saved",
        ) as publish:
            continue_tstu_import()
        publish.assert_not_called()
        self.assertEqual(import_state["message"], "Импорт завершён.")

    def test_history_survives_update_and_intersections_are_rejected(self):
        templates = {"groups": [], "teachers": []}
        first = store.save(None, START, END, SAMPLE, templates)
        second_start, second_end = date(2027, 2, 1), date(2027, 6, 1)
        second = store.save(None, second_start, second_end, second_start, templates)
        with self.assertRaisesRegex(ValueError, "пересекаются"):
            store.save(second, START, END, SAMPLE, templates)
        store.save(second, second_start, date(2027, 5, 31), second_start, templates)
        self.assertEqual([term.id for term in store.list()], [second, first])
        self.assertEqual(store.get(first).end, END)
        with patch("semesters.today", return_value=START):
            self.assertEqual(source_week(START, END, None), SAMPLE)

    def test_google_export_preserves_old_rows_and_replaces_managed_history(self):
        semester_id = store.save(None, START, END, SAMPLE, {
            "groups": [["Группа", 2, 1, "09:00 - 10:30", "=Текст", "", "", "101"]],
            "teachers": [],
        })
        group = Mock(id=1, row_count=20, col_count=11)
        teacher = Mock(id=2, row_count=20, col_count=11)
        serial = (START - date(1899, 12, 30)).days
        group.get_all_values.return_value = [
            ["Неделя", "Группа", "Дата"],
            ["", "Группа", serial - 7, "", "Старая пара вне семестра"],
            ["", "Группа", serial, "", "Заменённая пара"],
            ["", "Группа", "2026-10-30", "", "Устаревшая выгрузка", "", "", "", "", "", "Синяя"],
        ]
        teacher.get_all_values.return_value = []
        spreadsheet = Mock()
        spreadsheet.worksheet.side_effect = [group, teacher]
        spreadsheet.batch_update.side_effect = [
            {"replies": [{"addSheet": {"properties": {"sheetId": 71}}}]},
            {"replies": [{"addSheet": {"properties": {"sheetId": 72}}}]},
            {},
        ]
        with patch("sheets._spreadsheet", return_value=spreadsheet), patch("sheets.sleep"):
            publish_google([store.get(semester_id)])
        upload = spreadsheet.values_update.call_args_list[0].kwargs
        self.assertEqual(upload["params"]["valueInputOption"], "RAW")
        rows = upload["body"]["values"]
        self.assertEqual(rows[1][2], "2026-08-26")
        self.assertEqual(rows[2][6], "=Текст")
        self.assertEqual(len(rows), 5)
        updates = spreadsheet.batch_update.call_args.args[0]["requests"]
        self.assertEqual(updates[1]["copyPaste"]["pasteType"], "PASTE_VALUES")
        self.assertEqual(updates[-2:], [{"deleteSheet": {"sheetId": 71}}, {"deleteSheet": {"sheetId": 72}}])
