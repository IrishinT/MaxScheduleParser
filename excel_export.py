from io import BytesIO

import xlsxwriter

from semesters import KINDS, SHEETS


def build_workbook(semester) -> BytesIO:
    output = BytesIO()
    with xlsxwriter.Workbook(output, {
        "constant_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
    }) as workbook:
        header = workbook.add_format({"bold": True, "bg_color": "#E4ECF5"})
        colors = {
            "Красная": workbook.add_format({"font_color": "#9B1C31", "bg_color": "#FCE8EC"}),
            "Синяя": workbook.add_format({"font_color": "#18478D", "bg_color": "#E6EFFC"}),
        }
        for kind in KINDS:
            title, headers = SHEETS[kind]
            sheet = workbook.add_worksheet(title)
            sheet.write_row(0, 0, headers, header)
            sheet.set_column(0, 4, 15)
            sheet.set_column(5, 5, 17)
            sheet.set_column(6, 9, 29)
            sheet.set_column(10, 10, 15)
            sheet.freeze_panes(1, 0)
            last_row = 0
            for last_row, row in enumerate(semester.rows(kind), start=1):
                sheet.write_row(last_row, 0, row[:-1])
                sheet.write(last_row, len(headers) - 1, row[-1], colors[row[-1]])
            sheet.autofilter(0, 0, last_row, len(headers) - 1)
    output.seek(0)
    return output
