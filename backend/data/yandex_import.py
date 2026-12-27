"""Apply one confirmed set of local cell changes. CSV data stays in the browser."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count

from .models import Graph, Lesson, Score, Student
from .services import LESSON_MARKS, create_scores
from .snapshot import cell_fields


def check(ok):
    if not ok:
        raise ValidationError('Данные изменились или неоднозначны. Обновите журнал и проверьте импорт.')


def valid_id(value):
    return type(value) is int and 0 < value < 2**63


@transaction.atomic
def apply_grades(params):
    check(isinstance(params, dict) and all(valid_id(params.get(k)) for k in
                                           ('lesson_pk', 'graph', 'group', 'subject')))
    lesson = Lesson.objects.select_for_update().filter(
        pk=params['lesson_pk'], class_pk_id=params['group'], subject_pk_id=params['subject']
    ).first()
    check(lesson and lesson.date.isoformat() == params.get('date'))
    label = params.get('label')
    graph = params['graph']
    check(label in ('Д/Р', 'П/Р') and list(lesson.graphs_pk.filter(label=label)
                                           .values_list('pk', flat=True)) == [graph])
    check(Graph.objects.filter(pk=graph).annotate(owners=Count('lesson')).filter(owners=1).exists())
    changes = params.get('cells')
    check(isinstance(changes, list) and 0 < len(changes) <= 2000)
    roster = set(Student.objects.filter(class_pk_id=params['group'], subjects_pk=params['subject'])
                 .values_list('pk', flat=True))
    cells = {}
    for cell in Score.objects.select_for_update().filter(graph=graph):
        check(cell.student_pk_id not in cells)
        cells[cell.student_pk_id] = cell
    absent = set(Score.objects.filter(graph__in=lesson.graphs_pk.all(),
                                      score__in=LESSON_MARKS | {s.lower() for s in LESSON_MARKS})
                 .values_list('student_pk_id', flat=True))
    result, inserts, updates = {}, [], []
    for change in changes:
        check(isinstance(change, dict))
        student, value = change.get('student'), change.get('value')
        check(valid_id(student) and student in roster and student not in result and student not in absent)
        check(value in ('2', '3', '4', '5'))
        cell = cells.get(student)
        previous = cell.score if cell else ''
        result[student] = cell_fields(value, cell.note if cell else '')
        if previous == value:
            continue
        check(previous == change.get('before') and (not previous or change.get('replace') is True))
        if cell:
            cell.score = value
            updates.append(cell)
        else:
            inserts.append((graph, student, value))
    if updates:
        owners = Score.objects.filter(pk__in=[cell.pk for cell in updates]).annotate(total=Count('graph'))
        check(not owners.exclude(total=1).exists())
        Score.objects.bulk_update(updates, ['score'])
    if inserts:
        create_scores(inserts)
    return result
