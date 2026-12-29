"""Quarterly program delivery, one row per subject group."""
from collections import Counter
from datetime import date
from io import BytesIO
from pathlib import Path
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from django.utils.timezone import localdate

from data.models import Graph, Lesson, Student, class_order
from .performance import teacher_name

MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
TEMPLATE = Path(__file__).with_name('xlsx')
HEADERS = ['№', 'Класс', 'Часов по плану', 'Дано', '% выполнения', 'Практическая часть']
# Keep in sync with isCancelledLesson in participation.ts.
CANCELLED = re.compile(
    r'(?:(?:урок|занятие)\s+)?(?:отмена(?:\s+(?:урока|занятия))?|отмен[её]н[оа]?|не состоится|карантин)'
    r'(?:[.!]|\s*[:—–-].*|\s+(?:из-за|по причине|в связи с)\s+.+)?', re.I)


def delivery(group, subject, year, quarter, today, notes):
    lessons = Lesson.objects.filter(
        class_pk=group, subject_pk=subject, quarter=quarter,
        date__gte=date(year, 9, 1), date__lt=date(year + 1, 9, 1),
    ).order_by('date', 'pk').prefetch_related('graphs_pk')
    roster = Student.roster(group.pk, subject.pk)
    graded = set(Graph.objects.filter(
        lesson__in=lessons, scores_pk__student_pk__in=roster, scores_pk__score__in=list('12345'),
    ).values_list('pk', flat=True))
    used, seen = set(), set()
    counts = Counter()
    given = 0
    for lesson in lessons:
        topic = lesson.theme_fact.strip()
        label = f'{group.title}, {lesson.date:%d.%m} №{lesson.pk}: '
        graphs = [g for g in lesson.graphs_pk.all() if g.pk in graded]
        if any(CANCELLED.fullmatch(t.strip()) for t in (topic, lesson.description)):
            if graphs:
                notes.append(label + 'на отменённом занятии есть оценки, они не учтены.')
            continue
        if lesson.date > today:
            if graphs or topic:
                notes.append(label + 'будущее занятие не учтено в проведённых.')
            continue
        if not (topic or graphs):
            notes.append(label + 'нет фактической темы и оценок, учтено только в плане.')
            continue
        if not topic:
            notes.append(label + 'нет фактической темы, учтено по оценкам.')
        if (lesson.transfer_reason or '').strip():
            notes.append(label + 'указана причина переноса, проверьте отмену исходного занятия.')
        key = (lesson.date, topic.casefold())
        if key in seen:
            notes.append(label + 'совпадают дата и тема, проверьте возможный дубль занятия.')
        seen.add(key)
        given += 1
        for graph in sorted(graphs, key=lambda g: g.pk):
            if graph.pk in used:
                notes.append(label + 'повторная ссылка на графу, графа учтена один раз.')
                continue
            used.add(graph.pk)
            name = Graph.display_label(graph.label.strip())
            if not name:
                notes.append(label + 'оценочная графа без названия.')
            counts[name or 'Без названия'] += 1
    if not lessons:
        notes.append(group.title + ': нет занятий в расписании.')
    practical = ';'.join(f'{name} - {count}' for name, count in counts.items())
    plan = len(lessons)
    percent = f'{(200 * given + plan) // (2 * plan)}%' if plan else '—'
    return [group.title, plan, given, percent, practical]


def report(subject, year, period, selected):
    if period not in ('q1', 'q2', 'q3', 'q4'):
        raise ValueError
    groups = subject.classes_pk.filter(archived_at=None).order_by(*class_order())
    if selected:
        groups = groups.filter(pk=selected)
    notes = []
    teacher = teacher_name(notes)
    quarter = int(period[1])
    today = localdate()
    rows = [[i, *delivery(group, subject, year, quarter, today, notes)]
            for i, group in enumerate(groups, 1)]
    if not rows:
        raise ValueError
    lines = [f'Отчет по выполнению программ {year}/{year + 1} учебного года',
             f'Отчетный период: {quarter} четверть', f'Предмет: {subject.title}', f'Педагог: {teacher}']
    return dict(title=' · '.join(lines), lines=lines, rows=rows, notes=notes)


def cell(ref, value, style):
    prefix = f'<c r="{ref}" s="{style}"'
    if isinstance(value, int):
        return f'{prefix}><v>{value}</v></c>'
    text = escape(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', value))
    return f'{prefix} t="inlineStr"><is><t>{text}</t></is></c>'


def xlsx(data):
    rows = [f'<row r="{n}">{cell(f"A{n}", line, 3 if n == 1 else 0)}</row>'
            for n, line in enumerate(data['lines'], 1)]
    headers = ''.join(cell(col + '6', title, style)
                      for col, title, style in zip('ABCDEF', HEADERS, (1, 1, 8, 8, 5, 1)))
    rows.append(f'<row r="6" ht="34" customHeight="1">{headers}</row>')
    for n, values in enumerate(data['rows'], 7):
        _, group, plan, given, _, practical = values
        cells = [cell(f'{col}{n}', value, style)
                 for col, value, style in zip('ABCDEF', values, (2, 2, 9, 9, 6, 2))]
        if plan:
            cells[4] = f'<c r="E{n}" s="6"><f>D{n}/C{n}</f><v>{given / plan}</v></c>'
        height = min(409, 18 * max(1 + len(group) // 15, 1 + len(practical) // 40))
        rows.append(f'<row r="{n}" ht="{height}" customHeight="1">{"".join(cells)}</row>')
    cols = ''.join(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'
                   for i, width in enumerate((5, 20, 12, 9, 15, 50), 1))
    xml = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           f'<cols>{cols}</cols><sheetData>{"".join(rows)}</sheetData>'
           '<pageSetup paperSize="9" orientation="portrait" fitToWidth="1"/></worksheet>')
    out = BytesIO()
    with ZipFile(out, 'w', ZIP_DEFLATED) as archive:
        for path, part in [('[Content_Types].xml', 'types'), ('_rels/.rels', 'root'),
                           ('xl/workbook.xml', 'workbook'), ('xl/_rels/workbook.xml.rels', 'links'),
                           ('xl/styles.xml', 'styles')]:
            archive.writestr(path, (TEMPLATE / f'{part}.xml').read_bytes())
        archive.writestr('xl/worksheets/sheet1.xml', xml)
    return out.getvalue()
