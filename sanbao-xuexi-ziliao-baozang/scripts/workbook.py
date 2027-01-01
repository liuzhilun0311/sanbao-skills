"""Portable XLSX adapter using openpyxl; JSON requests and responses over stdio."""

import html
import json
from pathlib import Path
import re
import sys

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter


def values(sheet):
    result = []
    for cells in sheet.iter_rows():
        row = []
        for cell in cells:
            value = cell.value
            if cell.data_type == "f":
                match = re.fullmatch(r'=HYPERLINK\("(?:[^"]|"")*","((?:[^"]|"")*)"\)', value or "", re.I)
                if not match:
                    raise ValueError("Existing workbook contains an unsupported formula")
                value = match[1].replace('""', '"')
            row.append("" if value is None else value)
        result.append(row)
    return result


def inspect(path):
    book = load_workbook(path)
    try:
        sheet = book["下载清单"]
        return {"values": values(sheet), "hyperlinks": [
            [sheet.cell(row, col).hyperlink.target if sheet.cell(row, col).hyperlink else None
             for col in range(6, 10)] for row in range(2, sheet.max_row + 1)]}
    finally:
        book.close()


def write(request):
    book = Workbook()
    book.remove(book.active)
    previews = []
    for spec in request["sheets"]:
        sheet = book.create_sheet(spec["name"])
        for row in spec["values"]:
            sheet.append(row)
        for cells in sheet:
            for cell in cells:
                # All collected fields are literal text, never spreadsheet formulas.
                cell.data_type = "s"
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                cell.font = Font(name="Arial", size=11)
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor="355744")
            cell.font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
        sheet.row_dimensions[1].height = 38
        for row in range(2, sheet.max_row + 1):
            sheet.row_dimensions[row].height = 82
        for col, width in enumerate(spec["widths"], 1):
            sheet.column_dimensions[get_column_letter(col)].width = width
        for link in spec["links"]:
            cell = sheet.cell(link["row"], link["col"])
            cell.hyperlink = link["target"]
            cell.font = Font(name="Arial", size=11, color="0563C1", underline="single")
        table = Table(displayName=spec["table"], ref=sheet.dimensions)
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium4", showRowStripes=True)
        sheet.add_table(table)
        sheet.freeze_panes = "A2"
        sheet.sheet_view.showGridLines = False
        if request.get("preview_dir"):
            directory = Path(request["preview_dir"])
            directory.mkdir(parents=True, exist_ok=True)
            rows = []
            for cells in sheet.iter_rows(max_row=min(sheet.max_row, 8)):
                content = []
                for cell in cells:
                    label = html.escape(str(cell.value or ""))
                    if cell.hyperlink:
                        label = '<a href="' + html.escape(cell.hyperlink.target, quote=True) + '">' + label + '</a>'
                    content.append('<td>' + label + '</td>')
                rows.append('<tr>' + ''.join(content) + '</tr>')
            preview = directory / (spec["name"] + '.html')
            preview.write_text('<!doctype html><meta charset="utf-8"><title>表格数据预览</title>'
                               '<style>td{border:1px solid #ccc;padding:8px;max-width:28em;overflow-wrap:anywhere}'
                               'table{border-collapse:collapse}tr:first-child{background:#355744;color:white}</style>'
                               '<p>数据预览；实际 Excel 排版请在电子表格应用中查看。</p><table>'
                               + ''.join(rows) + '</table>', encoding='utf-8')
            previews.append(str(preview))
    book.save(request["output"])
    saved = load_workbook(request["output"])
    try:
        for spec in request["sheets"]:
            sheet = saved[spec["name"]]
            if values(sheet) != spec["values"]:
                raise ValueError("Saved values mismatch")
            for link in spec["links"]:
                cell = sheet.cell(link["row"], link["col"])
                if not cell.hyperlink or cell.hyperlink.target != link["target"]:
                    raise ValueError("Saved hyperlink mismatch")
    finally:
        saved.close()
    return {"verified": True, "previews": previews}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    action = request["action"]
    if action == "read":
        result = inspect(request["path"])
    elif action == "write":
        result = write(request)
    else:
        raise ValueError("Unknown workbook action")
    print(json.dumps(result, ensure_ascii=False))
