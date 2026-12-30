"""Apply the exact set of local cells shown in the confirmation panel."""
from collections import defaultdict
from datetime import date
from hashlib import sha256
import re

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, F

from .models import Enrollment, File, Freeze, Graph, Lesson, Score, Student, Subject, WorkWeight
from .snapshot import cell_fields
from .services import LESSON_MARKS, applies_to_graph, created_record, save_imported_scores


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
        columns[lesson, Graph.display_label(label)].append(graph)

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
    extra = Enrollment.objects.filter(group_id__in={lesson.class_pk_id for lesson in lessons}).values_list(
        'group_id', 'subject_id', 'student_id')
    for group, subject, student in rows.union(extra).iterator():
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


def validated_theme(value):
    check(isinstance(value, str) and value == value.strip() and 0 < len(value) <= 128 and '\0' not in value)
    return value


def remove_columns(rows, group, subject, saved):
    """Recheck the preview under the same transaction as the imported marks."""
    ids = {row['graph'] for row in rows}
    check(len(ids) == len(rows) and all(type(pk) is int and pk > 0 for pk in ids))
    check(not ids.intersection(item['graph'] for item in saved))
    graphs = Graph.objects.select_for_update().in_bulk(ids)
    check(len(graphs) == len(rows))
    owners = defaultdict(list)
    for pk, lesson in Lesson.graphs_pk.through.objects.filter(graph_id__in=ids).values_list('graph_id', 'lesson_id'):
        owners[pk].append(lesson)
    lessons = Lesson.objects.select_for_update().filter(class_pk_id=group, subject_pk_id=subject).in_bulk(
        {row['lesson'] for row in rows})
    check(not Graph.files_pk.through.objects.filter(graph_id__in=ids).exists())
    marks, score_ids = defaultdict(dict), set()
    scores = Score.objects.select_for_update().filter(graph__in=ids).values_list(
        'graph__pk', 'pk', 'student_pk_id', 'score', 'note')
    for graph, pk, student, value, note in scores:
        check(not note and (not value or value.upper() in LESSON_MARKS))
        check(str(student) not in marks[graph])
        marks[graph][str(student)] = value
        score_ids.add(pk)
    remaining = set(Lesson.graphs_pk.through.objects.filter(lesson_id__in=lessons)
                    .exclude(graph_id__in=ids).values_list('lesson_id', flat=True))
    for row in rows:
        graph, lesson = graphs[row['graph']], lessons.get(row['lesson'])
        check(row['group'] == group and row['subject'] == subject)
        check(lesson and lesson.pk in remaining and owners[graph.pk] == [lesson.pk])
        check(lesson.date.isoformat() == row['date'] and Graph.display_label(graph.label) == row['label'])
        check(not graph.in_analysis and not graph.problem_topics)
        check(not graph.note and not graph.critics and marks[graph.pk] == row['before'])
        if marks[graph.pk]:
            check(not Freeze.blocked(group, lesson.date).filter(student_id__in=marks[graph.pk]).exists())
    Graph.objects.filter(pk__in=ids).delete()
    Score.objects.filter(pk__in=score_ids, graph__isnull=True).delete()
    return sorted(ids)


def import_lessons(proposals, changes, themes=None, removals=None, tasks=None):
    written = []
    try:
        with transaction.atomic():
            return _import_lessons(proposals, changes, themes, removals, tasks or [], written)
    except Exception:
        for field in written:
            field.storage.delete(field.name)
        raise


def repairable_homework(current, incoming):
    plain = re.sub(r'[\u061c\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]', '', current)
    cleaned, count = re.subn(r'\+\s*ДЗ\s+к\s+след(?:\.|ующему)\s*уроку', '', plain, flags=re.I)
    # A teacher's own additions must never be replaced by the remote text.
    return count > 0 and cleaned.strip() in ('', incoming)


def save_tasks(tasks, pending, group, subject, written):
    updates = {}
    failed = 0
    for row in tasks:
        check(row['group'] == group and row['subject'] == subject)
        pk = row['lesson']
        check(type(pk) is int)
        lesson = pending.get(pk) or Lesson.objects.select_for_update().filter(
            pk=pk, class_pk_id=group, subject_pk_id=subject).first()
        check(lesson and lesson.date.isoformat() == row['date'])
        if (('before' not in row and row['text'] and not lesson.homework.strip()) or
                (row.get('before') == lesson.homework and repairable_homework(lesson.homework, row['text']))):
            lesson.homework = row['text']
            lesson.save(update_fields=['homework'])
        existing = {}
        # Older imports used the general lesson field. Reuse matching content without
        # removing a teacher's original link or copying the bytes a second time.
        attachments = [*lesson.files_pk.all(), *lesson.homework_files_pk.all()] if row['files'] else []
        for item in attachments:
            try:
                with item.file.open('rb') as stream:
                    digest = sha256()
                    for chunk in stream.chunks():
                        digest.update(chunk)
                existing[digest.digest()] = item
            except OSError:
                continue
        for name, data in row['files']:
            key = sha256(data).digest()
            if key in existing:
                lesson.homework_files_pk.add(existing[key])
                continue
            item = File()
            try:
                item.file.save(name, ContentFile(data), save=False)
            except OSError:
                failed += 1
                continue
            written.append(item.file)
            item.save()
            lesson.homework_files_pk.add(item)
            existing[key] = item
        updates[lesson.pk] = {'homework': lesson.homework,
                              'files': dict(lesson.homework_files_pk.values_list('pk', 'file'))}
    return updates, failed


def _import_lessons(proposals, changes, themes, removals, tasks, written):
    """Resolve temporary IDs and commit the selected dates and marks together."""
    if themes is None:
        themes = []
    if removals is None:
        removals = []
    if (not isinstance(proposals, list) or not isinstance(themes, list) or not isinstance(removals, list)
            or not 1 <= len(proposals) + len(themes) + len(removals) + len(tasks) <= 2000 or len(proposals) > 366
            or not isinstance(changes, list)):
        raise ValueError
    first = (proposals or themes or removals or tasks)[0]
    group, subject = first['group'], first['subject']
    check(type(group) is int and type(subject) is int)
    check(Subject.objects.select_for_update().filter(pk=subject, classes_pk=group).exists())
    dates, pending = set(), {}
    for row in proposals:
        key, quarter = row['lesson'], row['quarter']
        check(type(key) is int and key < 0 and key not in pending)
        check(type(quarter) is int and 1 <= quarter <= 4)
        check(row['group'] == group and row['subject'] == subject)
        day = date.fromisoformat(row['date'])
        check(day.isoformat() == row['date'] and day not in dates)
        dates.add(day)
        pending[key] = Lesson(class_pk_id=group, subject_pk_id=subject, date=day, quarter=quarter,
                              theme=validated_theme(row['theme']) if 'theme' in row else '')
    seen = set()
    for row in themes:
        check(row['group'] == group and row['subject'] == subject)
        check(type(row['lesson']) is int and row['lesson'] > 0 and row['lesson'] not in seen)
        seen.add(row['lesson'])
        before = row.get('before', '')
        check(isinstance(before, str))
        updated = Lesson.objects.filter(
            pk=row['lesson'], class_pk_id=group, subject_pk_id=subject,
            date=date.fromisoformat(row['date']), theme=before,
        ).update(theme=validated_theme(row['theme']))
        check(updated == 1)
    check(not Lesson.objects.filter(class_pk_id=group, subject_pk_id=subject, date__in=dates).exists())
    Lesson.objects.bulk_create(list(pending.values()))
    resolved = []
    for item in changes:
        check(item['group'] == group and item['subject'] == subject)
        if item['lesson'] in pending:
            check(item['graph'] is None)
            item = dict(item, lesson=pending[item['lesson']].pk)
        resolved.append(item)
    saved = apply_changes(resolved) if resolved else []
    removed = remove_columns(removals, group, subject, saved) if removals else []
    result = {'lessons': [created_record(lesson, graphs_pk=[], files_pk=[], homework_files_pk=[]) for lesson in pending.values()],
              'changes': saved, 'removed': removed}
    if tasks:
        result['tasks'], result['failed'] = save_tasks(tasks, pending, group, subject, written)
    return result


@transaction.atomic
def apply_changes(changes):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 2000:
        raise ValueError
    lesson_ids = {item['lesson'] for item in changes}
    lessons = Lesson.objects.select_for_update().only('date', 'class_pk', 'subject_pk').in_bulk(lesson_ids)
    columns, cells = existing_columns(lessons, changes)
    result, seen, inserts, updates = [], set(), [], []
    rosters = lesson_rosters(lessons.values())
    periods = defaultdict(list)
    for group, pk, start, end in Freeze.objects.filter(
        group_id__in={item.class_pk_id for item in lessons.values()}
    ).values_list('group_id', 'student_id', 'start', 'end'):
        periods[group, pk].append((start, end))
    new_columns = []
    defaults = WorkWeight.defaults() if any(item['graph'] is None for item in changes) else {}
    for item in changes:
        lesson = lessons.get(item['lesson'])
        label = Graph.display_label(item['label'])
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
            check(not any(end is None or start <= lesson.date < end
                          for start, end in periods[lesson.class_pk_id, student]))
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
