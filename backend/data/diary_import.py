"""Apply the exact set of local cells shown in the confirmation panel."""
from collections import defaultdict

from django.db import transaction
from django.db.models import Count, F

from .models import Graph, Lesson, Score, Student, WorkWeight
from .snapshot import cell_fields
from .services import LESSON_MARKS, applies_to_graph, save_imported_scores


IMPORT_VALUES = LESSON_MARKS | set('12345')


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
    for cell in rows.defer('weight').iterator():
        group = cells[cell.graph_id]
        check(cell.student_pk_id not in group)
        group[cell.student_pk_id] = cell
    return columns, cells


def lesson_rosters(lessons):
    rosters = defaultdict(set)
    rows = Student.objects.filter(
        class_pk_id__in={lesson.class_pk_id for lesson in lessons},
        subjects_pk__in={lesson.subject_pk_id for lesson in lessons},
    ).values_list('class_pk_id', 'subjects_pk', 'pk')
    for group, subject, student in rows.iterator():
        rosters[group, subject].add(student)
    return rosters


def create_columns(columns):
    if not columns:
        return
    # bulk_create bypasses Graph.save(), so set the legacy weight explicitly.
    graphs = Graph.objects.bulk_create([Graph(label=row['label'], weight=1) for row in columns])
    link = Lesson.graphs_pk.through
    links = []
    for row, graph in zip(columns, graphs, strict=True):
        row['graph'] = graph.pk
        links.append(link(lesson_id=row['lesson'], graph_id=graph.pk))
    link.objects.bulk_create(links)


@transaction.atomic
def apply_changes(changes):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 2000:
        raise ValueError
    lesson_ids = {item['lesson'] for item in changes}
    lessons = Lesson.objects.select_for_update().only('date', 'class_pk', 'subject_pk').in_bulk(lesson_ids)
    columns, cells = existing_columns(lessons, changes)
    result, seen, inserts, updates = [], set(), [], []
    rosters = lesson_rosters(lessons.values())
    new_columns = []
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
        existing = columns[lesson.pk, label]
        graph_pk = item['graph']
        changed = {}
        column = {'lesson': lesson.pk, 'graph': graph_pk, 'label': label, 'scores': changed}
        if graph_pk is None:
            check(not existing)
            column['weight'] = float(WorkWeight.for_label(label, defaults))
            new_columns.append(column)
        else:
            check(existing == [graph_pk])
        by_student = cells.get(graph_pk, {})
        for change in item['cells']:
            student, value = change['student'], change['value']
            check(student in rosters[roster_key] and student not in changed)
            check(value in IMPORT_VALUES and applies_to_graph(value, label))
            cell = by_student.get(student)
            check((cell.score if cell else '') == change['before'])
            if cell:
                cell.score = value
                updates.append(cell)
            elif graph_pk is not None:
                inserts.append((graph_pk, student, value))
            changed[student] = cell_fields(value, cell.note if cell else '')
        result.append(column)
    create_columns(new_columns)
    for column in new_columns:
        inserts.extend((column['graph'], pk, cell['score']) for pk, cell in column['scores'].items())
    save_imported_scores(updates, inserts, check)
    return result
