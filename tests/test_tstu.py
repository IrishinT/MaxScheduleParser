import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup

import tstu


def page(content):
    return BeautifulSoup(content, "html.parser")


def group_page(group_id, table):
    return page(f"""
        <select id="schedule_site_group"><option selected value="{group_id}">Группа</option></select>
        <div class="table-responsive"><table class="table">{table}</table></div>
    """)


class TstuTests(unittest.TestCase):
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
        rows = list(tstu._parse_group(schedule, "1"))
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
        with patch("tstu._page", side_effect=lambda group_id=None: pages[group_id]):
            result = tstu.collect_templates()
        self.assertEqual(len(result["groups"]), 4)
        self.assertEqual([(row[0], row[1], row[6]) for row in result["teachers"]], [
            ("Иванов Иван", 0, "Группа А, Группа Б"), ("Иванов Иван", 7, "Группа А, Группа Б"),
        ])

    def test_wrong_group_page_is_not_seen_as_empty_schedule(self):
        with self.assertRaisesRegex(ValueError, "для запрошенной группы"):
            list(tstu._parse_group(group_page("2", ""), "1"))
