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


GROUPS = {'информатика': ('6', '7-9', '10-11'), 'математика': ('6',)}


def template(subject, band):
    if band not in GROUPS.get(key(subject), ()):
        raise ValueError
    stem = f'{key(subject)} {band}'
    matches = [path for path in PROGRAMS.glob('*.docx')
               if not path.is_symlink() and key(path.stem).replace('–', '-') == stem]
    if len(matches) != 1:
        raise ValueError
    return matches[0]


def text(cell):
    return '\n'.join(p.text for p in cell.p_lst).strip()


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


def class_key(title):
    return key(title).replace(' ', '')


def columns(table):
    rows = table.tr_lst
    if len(rows) < 4:
        return
    labels = [key(text(cell)) for cell in rows[2].tc_lst]
    offset = 0
    for cell in rows[1].tc_lst:
        if labels[offset:offset+3] == ['план', 'факт', 'примечание']:
            yield text(cell), offset
        offset += cell.grid_span


class Program:
    def __init__(self, source):
        self.source = source
        with ZipFile(BytesIO(source)) as archive:
            self.root = parse_xml(archive.read(PART))
        self.tables = []
        self.classes = {}
        for table in self.root.body.tbl_lst:
            groups = list(columns(table))
            if not groups:
                continue
            for name, _ in groups:
                code = class_key(name)
                if not re.fullmatch(r'\d+\D*', code) or code in self.classes:
                    raise ValueError
                self.classes[code] = []
            rows = []
            first, last = groups[0][1], groups[-1][1] + 3
            for row in table.tr_lst[3:]:
                cells = row.tc_lst
                if len(cells) < last or any(c.grid_span != 1 for c in cells[:last]):
                    raise ValueError
                number, topic = map(text, cells[:2])
                values = []
                for name, col in groups:
                    target = tuple(cells[col:col+3])
                    plan, fact, note = map(text, target)
                    self.classes[class_key(name)].append(Line(number, topic, plan, fact, note, target))
                    values.append(dict(plan=plan, fact=fact, note=note))
                rows.append(dict(number=number, topic=topic, hours=list(map(text, cells[2:first])),
                                 values=values, resources=list(map(text, cells[last:]))))
            self.tables.append(dict(groups=[name for name, _ in groups], rows=rows))
        if not self.tables:
            raise ValueError

    def export(self, updates):
        if not updates:
            return self.source
        for code, index, fact, note in updates:
            _, fact_cell, note_cell = self.classes[code][index].cells
            replace(fact_cell, fact)
            replace(note_cell, note)
        result = BytesIO()
        with ZipFile(BytesIO(self.source)) as original, ZipFile(result, 'w') as output:
            for entry in original.infolist():
                data = serialize_part_xml(self.root) if entry.filename == PART else original.read(entry)
                output.writestr(entry, data)
        return result.getvalue()
