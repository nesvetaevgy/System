"""Apply the exact set of local cells shown in the confirmation panel."""
from collections import defaultdict

from django.db import transaction
from django.db.models import Count, F

from .models import Graph, Lesson, Score, Student, WorkWeight
from .snapshot import cell_fields
from .services import LESSON_MARKS, applies_to_graph, create_scores


class Conflict(Exception):
    pass


def check(condition):
    if not condition:
        raise Conflict('Журнал изменился или данные неоднозначны. Обновите страницу и повторно проверьте изменения.')


def existing_columns(lessons, changes):
    # Include every matching label so duplicate columns cannot pass validation.
    columns = defaultdict(list)
    for lesson, label, graph in Lesson.graphs_pk.through.objects.filter(
        lesson_id__in=lessons
    ).values_list('lesson_id', 'graph__label', 'graph_id'):
        columns[lesson, label].append(graph)

    ids = {item['graph'] for item in changes if item['graph'] is not None}
    owners = Graph.objects.filter(pk__in=ids).annotate(total=Count('lesson'))
    check(not owners.exclude(total=1).exists())
    cells = defaultdict(dict)
    rows = Score.objects.select_for_update().filter(graph__in=ids).annotate(graph_id=F('graph__pk'))
    for cell in rows:
        group = cells[cell.graph_id]
        check(cell.student_pk_id not in group)
        group[cell.student_pk_id] = cell
    return columns, cells


@transaction.atomic
def apply_changes(changes):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 2000:
        raise ValueError
    lessons = Lesson.objects.select_for_update().only('date', 'class_pk', 'subject_pk').in_bulk({item['lesson'] for item in changes})
    columns, cells = existing_columns(lessons, changes)
    result, seen, inserts, updates = [], set(), [], []
    rosters = {}
    defaults = WorkWeight.defaults() if any(item['graph'] is None for item in changes) else {}
    for item in changes:
        lesson = lessons.get(item['lesson'])
        label = item['label']
        check(lesson and lesson.date.isoformat() == item['date']
              and lesson.class_pk_id == item['group'] and lesson.subject_pk_id == item['subject'])
        check(isinstance(label, str) and label.strip() == label and 1 <= len(label) <= 8)
        check((lesson.pk, label) not in seen)
        seen.add((lesson.pk, label))
        roster_key = (lesson.class_pk_id, lesson.subject_pk_id)
        if roster_key not in rosters:
            rosters[roster_key] = set(Student.objects.filter(
                class_pk_id=lesson.class_pk_id, subjects_pk=lesson.subject_pk_id
            ).values_list('pk', flat=True))
        existing = columns[lesson.pk, label]
        graph_pk = item['graph']
        extra = {}
        if graph_pk is None:
            check(not existing)
            weight = WorkWeight.for_label(label, defaults)
            graph_pk = lesson.graphs_pk.create(label=label).pk
            extra['weight'] = float(weight)
        else:
            check(existing == [graph_pk])
        by_student = cells[graph_pk]
        changed = {}
        for change in item['cells']:
            student, value = change['student'], change['value']
            check(student in rosters[roster_key] and student not in changed)
            check(value in LESSON_MARKS | set('12345') and applies_to_graph(value, label))
            cell = by_student.get(student)
            check((cell.score if cell else '') == change['before'])
            if cell:
                cell.score = value
                updates.append(cell)
            else:
                inserts.append((graph_pk, student, value))
            changed[student] = cell_fields(value, cell.note if cell else '')
        result.append({'lesson': lesson.pk, 'graph': graph_pk, 'label': label, 'scores': changed, **extra})
    if updates:
        shared = Score.objects.filter(pk__in=[s.pk for s in updates]).annotate(total=Count('graph'))
        check(not shared.exclude(total=1).exists())
        Score.objects.bulk_update(updates, ['score'])
    if inserts:
        create_scores(inserts)
    return result
