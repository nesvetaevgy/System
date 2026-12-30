"""Read the class-specific columns and replace only the main Word XML part."""
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

from docx.oxml import parse_xml
from docx.opc.oxml import serialize_part_xml


PROGRAMS = Path('/programs')
PART = 'word/document.xml'


def key(text):
    return ' '.join(text.casefold().replace('ё', 'е').split()).rstrip('.')


def template(subject, group):
    grade = re.match(r'\d+', group.strip())
    matches = []
    for path in PROGRAMS.glob('*.docx'):
        match = re.fullmatch(r'(.+) (\d+)(?:[-–](\d+))?', key(path.stem))
        if (grade and match and key(subject) == match[1] and not path.is_symlink()
                and int(match[2]) <= int(grade[0]) <= int(match[3] or match[2])):
            matches.append(path)
    if len(matches) != 1:
        raise ValueError('Нужна одна рабочая программа DOCX для выбранного предмета и параллели.')
    return matches[0]


def text(cell):
    return ' '.join(p.text for p in cell.p_lst).strip()


def replace(cell, value):
    if text(cell) == value:
        return
    paragraph = cell.p_lst[0]
    runs = [r for p in cell.p_lst for r in p.r_lst]
    for run in runs:
        run.text = ''
    if not value:
        return
    if runs:
        runs[0].text = value
    else:
        run = paragraph.add_r()
        style = paragraph.find('w:pPr/w:rPr', paragraph.nsmap)
        if style is not None:
            run.append(deepcopy(style))
        run.text = value


@dataclass
class Line:
    number: str
    topic: str
    plan: str
    fact: str
    note: str
    cells: tuple


def columns(table, group):
    rows = table.tr_lst
    if len(rows) < 4:
        return
    labels = [key(text(cell)) for cell in rows[2].tc_lst]
    offset = 0
    for cell in rows[1].tc_lst:
        if (key(text(cell)).replace(' ', '') == key(group).replace(' ', '')
                and labels[offset:offset+3] == ['план', 'факт', 'примечание']):
            yield offset
        offset += cell.grid_span


class Program:
    def __init__(self, source, group):
        self.source = source
        with ZipFile(BytesIO(source)) as archive:
            self.root = parse_xml(archive.read(PART))
        matches = [(table, col) for table in self.root.body.tbl_lst for col in columns(table, group)]
        if len(matches) != 1:
            raise ValueError('Не найдена однозначная таблица План / Факт / Примечание для этого класса.')
        table, col = matches[0]
        self.lines = []
        for row in table.tr_lst[3:]:
            cells = row.tc_lst
            if not cells or not re.match(r'\d', text(cells[0])):
                continue
            if len(cells) <= col + 2 or any(c.grid_span != 1 for c in cells[:col+3]):
                raise ValueError('Проверьте объединённые ячейки плана.')
            target = tuple(cells[col:col+3])
            self.lines.append(Line(text(cells[0]), text(cells[1]), *map(text, target), target))

    def export(self, updates):
        for index, fact, note in updates:
            _, fact_cell, note_cell = self.lines[index].cells
            replace(fact_cell, fact)
            replace(note_cell, note)
        result = BytesIO()
        with ZipFile(BytesIO(self.source)) as original, ZipFile(result, 'w') as output:
            for entry in original.infolist():
                data = serialize_part_xml(self.root) if entry.filename == PART else original.read(entry)
                output.writestr(entry, data)
        return result.getvalue()
