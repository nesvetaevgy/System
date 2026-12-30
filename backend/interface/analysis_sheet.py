"""Only the layout and styles from Анализ_КР.xlsx, never its example rows."""
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from .programs import TEMPLATE, cell

HEADERS = ['Класс', 'Кол-во в классе', 'Кол-во писавших', 'На «5»', 'На «4»', 'На «3»',
           'Количество, фамилия и имя', 'Успеваемость', 'Качество обучения', '', 'Самый низкий результат Ф. И.']
WIDTHS = (11, 12, 14, 8, 8, 8, 34, 20, 18, 54, 34)


def xlsx(data):
    teacher = 'Учитель: ' + data['teacher']
    headers = ''.join(cell(c + '3', text, 5) for c, text in zip('ABCDEFGHIJK', HEADERS) if text)
    rows = [f'<row r="1" ht="26" customHeight="1">{cell("A1", data["title"], 3)}</row>',
            '<row r="2" ht="48" customHeight="1">' + cell('A2', teacher, 4)
            + cell('D2', 'Работу выполнили на «2»!', 5) + cell('J2', 'Допустили ошибки на:', 7) + '</row>',
            f'<row r="3" ht="46" customHeight="1">{headers}</row>']
    for n, row in enumerate(data['rows'], 4):
        _, total, written, five, four = row[:5]
        cells = [cell(col + str(n), value, style) for col, value, style in
                 zip('ABCDEFGHIJK', row, (13, 14, 14, 14, 14, 14, 15, 16, 17, 18, 15))]
        if total:
            cells[7] = f'<c r="H{n}" s="16"><f>C{n}/B{n}</f><v>{written / total}</v></c>'
        if written:
            cells[8] = (f'<c r="I{n}" s="17"><f>(D{n}+E{n})/C{n}</f>'
                        f'<v>{(five + four) / written}</v></c>')
        lines = max(sum(1 + len(line) // (width - 7) for line in str(value).splitlines())
                    for value, width in zip(row, WIDTHS))
        height = min(409, 20 * (lines + 1))
        rows.append(f'<row r="{n}" ht="{height}" customHeight="1">{"".join(cells)}</row>')
    cols = ''.join(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'
                   for i, width in enumerate(WIDTHS, 1))
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
             f'<cols>{cols}</cols><sheetData>{"".join(rows)}</sheetData>'
             '<mergeCells count="4"><mergeCell ref="A1:K1"/><mergeCell ref="A2:C2"/>'
             '<mergeCell ref="D2:G2"/><mergeCell ref="J2:J3"/></mergeCells>'
             '<pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>')
    out = BytesIO()
    with ZipFile(out, 'w', ZIP_DEFLATED) as archive:
        for path, part in [('[Content_Types].xml', 'types'), ('_rels/.rels', 'root'),
                           ('xl/_rels/workbook.xml.rels', 'links'), ('xl/styles.xml', 'analysis')]:
            archive.writestr(path, (TEMPLATE / f'{part}.xml').read_bytes())
        archive.writestr('xl/workbook.xml',
                         '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                         'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                         '<sheets><sheet name="Анализ КР" sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr('xl/worksheets/sheet1.xml', sheet)
    return out.getvalue()
