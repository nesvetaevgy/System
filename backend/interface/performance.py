"""Aggregate the journal's projected grades without reading or writing manual finals."""
from collections import Counter
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from data.models import FinalGrade, Freeze, Lesson, Student, Subject, class_order
from data.snapshot import grades_for_columns, graph_records


TEMPLATE = Path(__file__).with_name('ods')
MIME = 'application/vnd.oasis.opendocument.spreadsheet'
WEIGHTS = {5: 100, 4: 64, 3: 36, 2: 16, 1: 4}


def indicators(grades):
    if not grades:
        return ['—'] * 4

    def ratio(total):
        value = (Decimal(total) / len(grades)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return int(value) if value == int(value) else float(value)

    return [ratio(sum(grades)), ratio(100 * sum(g >= 3 for g in grades)),
            ratio(100 * sum(g >= 4 for g in grades)), ratio(sum(WEIGHTS[g] for g in grades))]


def projected_grades(subject, year, period, rosters):
    number = int(period[1])
    semester = period.startswith('s')
    quarters = (2 * number - 1, 2 * number) if semester else (number,)
    links = Lesson.objects.filter(
        class_pk_id__in=rosters, subject_pk_id=subject, quarter__in=quarters,
        date__gte=date(year, 9, 1), date__lt=date(year + 1, 9, 1), graphs_pk__isnull=False,
    ).values_list('class_pk_id', 'graphs_pk')
    columns = [(group, rosters[group], graph) for group, graph in links]
    return grades_for_columns(columns, graph_records({graph for _, _, graph in columns}))


def report(subject, year, period, selected):
    groups = [g for g in subject.classes_pk.filter(archived_at=None).order_by(*class_order())
              if FinalGrade.uses_semesters(g.title) == period.startswith('s')]
    rosters = {}
    for group in groups:
        # Match the journal's active count, including when viewing a past period.
        frozen = Freeze.objects.filter(group=group, end=None).values('student_id')
        active = Student.roster(group.pk, subject.pk).exclude(pk__in=frozen)
        rosters[group.pk] = set(active.values_list('pk', flat=True))
    memberships = Counter(pk for roster in rosters.values() for pk in roster)
    projected = projected_grades(subject.pk, year, period,
                                 {k: v for k, v in rosters.items() if not selected or k == selected})
    rows, notes = [], []
    label = period[1] + ('-й семестр' if period.startswith('s') else '-я четверть')
    for group in groups:
        if selected and selected != group.pk:
            continue
        roster = rosters[group.pk]
        grades = list(projected.get(group.pk, {}).values())
        counts = Counter(grades)
        missing = len(roster) - len(grades)
        rows.append([group.title, label, len(roster), counts[5], counts[4], counts[3], counts[2] + counts[1],
                     0, 0, 0, 0, missing, *indicators(grades)])
        checks = [('без среднего балла', missing),
                  ('также в других группах', sum(memberships[pk] > 1 for pk in roster))]
        messages = [f'{name} — {n}' for name, n in checks if n]
        if not roster:
            messages.append('нет активных учеников')
        if messages:
            notes.append(group.title + ': ' + ', '.join(messages))
    if not rows:
        raise ValueError
    teacher = teacher_name(notes)
    title = f'{year}/{year + 1} учебный год, {subject.title}, {dict(FinalGrade.PERIODS)[period]}'
    return {'title': (teacher + ', ' if teacher else '') + title, 'rows': rows, 'notes': notes}


def teacher_name(notes):
    profile = settings.JOURNAL_PASSWORD_FILE.with_name('.memo.json')
    teacher = ''
    if profile.is_file():
        teacher = json.loads(profile.read_text(encoding='utf-8-sig')).get('teacher', '').strip()
    if not teacher:
        notes.append('В локальном профиле не указано ФИО учителя.')
    return teacher


def ods(data):
    def cell(index, value):
        style = 'ce5' if index else 'ce6'
        kind = 'office:value-type="string"'
        if isinstance(value, (float, int)):
            kind = f'office:value-type="float" office:value="{value}"'
            value = str(value).replace('.', ',')
        return (f'<table:table-cell {kind} table:number-rows-spanned="2" table:style-name="{style}">'
                f'<text:p>{escape(value)}</text:p></table:table-cell>')

    def row(values):
        cells = ''.join(cell(i, value) for i, value in enumerate(values))
        return ('<table:table-row table:style-name="ro1">' + cells + '</table:table-row>'
                '<table:table-row table:style-name="ro1">' + '<table:covered-table-cell/>' * 16 +
                '</table:table-row>')

    xml = (TEMPLATE / 'content.xml').read_text(encoding='utf8').format(
        title=escape(data['title']), rows=''.join(map(row, data['rows'])))
    out = BytesIO()
    with ZipFile(out, 'w') as archive:
        archive.writestr('mimetype', MIME)
        archive.writestr('content.xml', xml, ZIP_DEFLATED)
        for name in ['styles.xml', 'META-INF/manifest.xml']:
            archive.writestr(name, (TEMPLATE / Path(name).name).read_bytes(), ZIP_DEFLATED)
    return out.getvalue()


@never_cache
@require_POST
def performance(request, *, build=report, export=ods, mime=MIME, filename="performance.ods"):
    if request.public_journal or not request.journal_token:
        raise PermissionDenied
    params = request.POST
    try:
        year, subject, group = (int(params[k]) for k in ('year', 'subject', 'group'))
        period = params['period']
        if not (1 <= year < 9999 and 0 < subject < 2**63 and 0 <= group < 2**63
                and period in dict(FinalGrade.PERIODS)):
            raise ValueError
        with transaction.atomic():
            data = build(Subject.objects.get(pk=subject, archived_at=None), year, period, group)
    except (ValueError, KeyError, Subject.DoesNotExist):
        return JsonResponse({'error': 'Проверьте предмет, период и состав классов.'}, status=400)
    version = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    if 'version' not in params:
        return JsonResponse({**data, 'version': version})
    if params['version'] != version:
        return JsonResponse({'error': 'Данные изменились. Обновите предпросмотр.'}, status=409)
    return HttpResponse(export(data), content_type=mime,
                        headers={'Content-Disposition': f'attachment; filename="{filename}"'})
