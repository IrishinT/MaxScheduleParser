import unittest
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

import requests
from bs4 import BeautifulSoup

import tstu
import tstu_import
from semesters import SemesterStore


def page(content):
    return BeautifulSoup(content, "html.parser")


def group_page(group_id, table):
    return page(f"""
        <select id="schedule_site_group"><option selected value="{group_id}">Группа</option></select>
        <div class="table-responsive"><table class="table">{table}</table></div>
    """)


class TstuTests(unittest.TestCase):
    def test_initial_period_and_configured_override(self):
        with patch.dict("os.environ", {"SEMESTER_START_DATE": "", "SEMESTER_END_DATE": ""}):
            self.assertEqual(tstu_import.initial_period(date(2027, 1, 10)),
                             (date(2026, 9, 1), date(2027, 1, 31)))
            self.assertEqual(tstu_import.initial_period(date(2027, 7, 12)),
                             (date(2027, 2, 1), date(2027, 6, 30)))
        with patch.dict("os.environ", {"SEMESTER_START_DATE": "2026-09-05", "SEMESTER_END_DATE": "2026-12-30"}):
            self.assertEqual(tstu_import.initial_period(date(2026, 11, 27)),
                             (date(2026, 9, 5), date(2026, 12, 30)))

    def test_first_start_queues_once_and_does_not_requeue_after_cancellation(self):
        with tempfile.TemporaryDirectory() as directory, patch("semesters.DATA_DIR", Path(directory)):
            SemesterStore().initialize()
            self.assertTrue(tstu_import.enqueue_initial())
            with patch("tstu_import.store", SemesterStore()):
                self.assertFalse(tstu_import.enqueue_initial())
                self.assertTrue(tstu_import.status())
                self.assertTrue(tstu_import.cancel())
                self.assertFalse(tstu_import.enqueue_initial())
                self.assertIsNone(tstu_import.status())

    def test_first_start_keeps_existing_semester(self):
        with tempfile.TemporaryDirectory() as directory, patch("semesters.DATA_DIR", Path(directory)):
            store = SemesterStore()
            store.initialize()
            store.save(None, date(2026, 9, 1), date(2026, 12, 30), None, {"groups": [], "teachers": []})
            self.assertFalse(tstu_import.enqueue_initial())
            self.assertIsNone(tstu_import.status())

    def test_colored_rows_shared_slots_and_dated_exams(self):
        schedule = group_page("1", """
            <tr><td>18.12.2026</td><td>15:00</td><td>Экзамен<br><small>А-101<br>Петров Пётр</small></td></tr>
            <tr><td rowspan="3">Вторник</td><td rowspan="2">10:15</td>
                <td class="table-danger">Математика (Лекция)<br><small>А-101<br>Иванов Иван</small></td></tr>
            <tr><td class="table-primary">Физика (Лабораторная работа) (подгруппа 1)<br>
                <small>А-101<br>Петров Пётр</small><br>Физика (Лабораторная работа) (подгруппа 2)<br>
                <small><br>Сидоров Семён</small></td></tr>
            <tr><td>12:15</td><td>Информатика (Практическое занятие)<br><small><br></small></td></tr>
        """)
        rows = list(tstu.parse_group(schedule, "1"))
        self.assertEqual([(row[0], row[3]) for row in rows], [
            (1, "Математика"), (8, "Физика (подгруппа 1)"), (8, "Физика (подгруппа 2)"),
            (1, "Информатика"), (8, "Информатика"),
        ])
        self.assertEqual(rows[0][1:3], (2, "10:15 - 11:50"))
        self.assertEqual(rows[2][5:], (("Сидоров Семён",), ""))

    def test_teacher_exports_merge_same_lecture_and_allow_empty_group(self):
        catalog = page("""
            <select id="schedule_site_group">
                <option value="">Выберите один из пунктов</option>
                <option value="1">Группа А</option>
                <option value="2">Группа Б</option>
                <option value="3">Группа В</option>
            </select>
        """)
        lecture = """
            <tr><td>Понедельник</td><td>08:30</td>
                <td>Математика (Лекция)<br><small>А-101<br>Иванов Иван</small></td></tr>
        """
        pages = {None: catalog, "1": group_page("1", lecture), "2": group_page("2", lecture), "3": group_page("3", "")}
        response = requests.Response()
        response.status_code = 503
        response.headers["Retry-After"] = "300"
        failure = requests.HTTPError(response=response)
        with tempfile.TemporaryDirectory() as directory, patch("semesters.DATA_DIR", Path(directory)):
            store = SemesterStore()
            store.initialize()
            self.assertTrue(tstu_import.enqueue(None, date(2026, 9, 1), date(2026, 12, 30)))
            self.assertFalse(tstu_import.enqueue(None, date(2026, 9, 1), date(2026, 12, 30)))
            with patch("tstu.page", side_effect=[catalog, pages["1"], failure, pages["2"], pages["3"]]) as load, patch(
                "tstu_import.time.time", return_value=1000,
            ) as clock:
                tstu_import.step()
                clock.return_value = 1002
                tstu_import.step()
                self.assertEqual(store.list()[0].names("groups"), ["Группа А"])
                clock.return_value = 1004
                tstu_import.step()
                self.assertIn("HTTP 503", tstu_import.status())
                self.assertEqual(store.list()[0].names("groups"), ["Группа А"])
                clock.return_value = 1303
                tstu_import.step()
                self.assertEqual(load.call_count, 3)
                with patch("tstu_import.store", SemesterStore()):
                    clock.return_value = 1304
                    tstu_import.step()
                    self.assertEqual(store.list()[0].names("groups"), ["Группа А", "Группа Б"])
                    clock.return_value = 1306
                    self.assertEqual(tstu_import.step(), ("Импорт ТвГТУ завершён.", False))
                self.assertEqual([args[1] if len(args) == 2 else None for args, _ in load.call_args_list],
                                 [None, "1", "2", "2", "3"])
            self.assertIsNone(tstu_import.status())
            result = store.list()[0].templates
        self.assertEqual(len(result["groups"]), 4)
        self.assertEqual([(row[0], row[1], row[6]) for row in result["teachers"]], [
            ("Иванов Иван", 0, "Группа А, Группа Б"), ("Иванов Иван", 7, "Группа А, Группа Б"),
        ])

    def test_wrong_group_page_is_not_seen_as_empty_schedule(self):
        with self.assertRaisesRegex(ValueError, "для запрошенной группы"):
            list(tstu.parse_group(group_page("2", ""), "1"))

    def test_refresh_preserves_unvisited_group_and_cancel_keeps_completed_work(self):
        catalog = page('<select id="schedule_site_group"><option value="1">А</option><option value="2">Б</option></select>')
        updated = group_page("1", '<tr><td>Понедельник</td><td>08:30</td><td>Новая пара</td></tr>')
        start, end = date(2026, 9, 1), date(2026, 12, 30)
        old_rows = [[name, 0, 1, "08:30 - 10:05", "Старая пара", "", "", ""] for name in ("А", "Б")]
        with tempfile.TemporaryDirectory() as directory, patch("semesters.DATA_DIR", Path(directory)):
            store = SemesterStore()
            store.initialize()
            semester_id = store.save(None, start, end, None, {"groups": old_rows, "teachers": []})
            tstu_import.enqueue(semester_id, start, end)
            with patch("tstu.page", side_effect=[catalog, updated]), patch(
                "tstu_import.time.time", return_value=1000,
            ) as clock:
                tstu_import.step()
                clock.return_value = 1002
                tstu_import.step()
            self.assertTrue(tstu_import.cancel())
            self.assertIsNone(tstu_import.status())
            rows = store.get(semester_id).templates["groups"]
            self.assertIn(old_rows[1], rows)
            self.assertNotIn(old_rows[0], rows)
            self.assertIn("Новая пара", [row[4] for row in rows])
