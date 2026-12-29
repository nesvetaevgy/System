"""One-off, explicitly confirmed reconciliation of the two sixth-grade rosters."""
from collections import defaultdict
from pathlib import Path
import sqlite3

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from data.models import Class, FinalGrade, Freeze, Graph, Lesson, LessonPenalty, Score, Student, Subject


def backup(path):
    source = Path(connection.settings_dict['NAME']).resolve(strict=True)
    path.touch(exist_ok=False)
    with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as db, sqlite3.connect(path) as copy:
        db.backup(copy)
        if copy.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or copy.execute('PRAGMA foreign_key_check').fetchone():
            raise CommandError('Ошибка проверки копии')
    copy.close()
    db.close()


def identity(person):
    return tuple(' '.join(s.casefold().split()) for s in (
        person.lastname, person.firstname, person.patronymic))


def conflict(group, keep, old, math):
    if (keep.class_pk_id != group.pk or old.class_pk_id != group.pk
            or list(old.subjects_pk.values_list('pk', flat=True)) != [math.pk]):
        return 'links'
    extra = set(old.enrollments.values_list('group_id', 'subject_id'))
    if extra & set(keep.enrollments.values_list('group_id', 'subject_id')):
        return 'links'
    if any(a and b and a != b for a, b in ((old.description, keep.description), (old.contacts, keep.contacts))):
        return 'profile'
    def periods(p):
        return set(Freeze.objects.filter(student=p).values_list('group_id', 'start', 'end'))
    previous, retained = periods(old), periods(keep)
    if previous - retained or any(end is None and g == group.pk for g, _, end in retained - previous):
        return 'freeze'
    if (FinalGrade.objects.filter(student_pk=old).exclude(class_pk=group, subject_pk=math).exists()
            or FinalGrade.objects.filter(student_pk=keep, class_pk=group, subject_pk=math).exists()
            or LessonPenalty.objects.filter(student=old).exclude(lesson__class_pk=group, lesson__subject_pk=math).exists()
            or LessonPenalty.objects.filter(student=keep, lesson__class_pk=group, lesson__subject_pk=math).exists()):
        return 'history'
    rows = Score.objects.filter(student_pk=old).values_list('graph__lesson__class_pk', 'graph__lesson__subject_pk')
    # Detached historic scores must keep their IDs, even without a current lesson.
    allowed = extra | {(None, None), (group.pk, math.pk)}
    if any(pair not in allowed for pair in rows) or Score.objects.filter(
            student_pk=keep, graph__lesson__class_pk=group, graph__lesson__subject_pk=math).exists():
        return 'scores'
    if Graph.objects.filter(scores_pk__student_pk=old).filter(scores_pk__student_pk=keep).exists():
        return 'shared graph'


@transaction.atomic
def reconcile(group, info, math, apply=False):
    if not all(subject.classes_pk.filter(pk=group.pk).exists() for subject in (info, math)):
        raise CommandError('Нет связи класса с предметом')
    rosters = [Student.roster(group, subject).in_bulk() for subject in (info, math)]
    people = defaultdict(list)
    for student in (rosters[0] | rosters[1]).values():
        people[identity(student)].append(student)
    review, mapping = [], {}
    for key, rows in people.items():
        left, right = [[p for p in rows if p.pk in roster] for roster in rosters]
        if len(left) == len(right) == 1 and left[0].pk == right[0].pk:
            continue
        if not all(key[:2]) or len(left) != 1 or len(right) != 1:
            review.append(('identity', sorted(p.pk for p in rows)))
            continue
        keep, old = left[0], right[0]
        issue = conflict(group, keep, old, math)
        if issue:
            review.append((issue, [keep.pk, old.pk]))
            continue
        mapping[old.pk] = keep.pk
    if apply and mapping:
        for lesson in Lesson.objects.exclude(tasks=[]).only('tasks', 'class_pk', 'subject_pk'):
            changed = False
            for task in lesson.tasks:
                ids = task.get('recipient_ids') or {}
                if mapping.keys() & set(ids.values()):
                    if not set(mapping.keys() & set(ids.values())).issubset(
                            Student.roster(lesson.class_pk_id, lesson.subject_pk_id).values_list('pk', flat=True)):
                        raise CommandError('Получатель задания связан с другой группой')
                    task['recipient_ids'] = {name: mapping.get(pk, pk) for name, pk in ids.items()}
                    changed = True
            if changed:
                lesson.save(update_fields=['tasks'])
        for source, target in mapping.items():
            keep, old = rosters[0][target], rosters[1][source]
            for field in ('description', 'contacts', 'his_egely', 'his_lovely', 'his_dumby', 'his_risky'):
                if getattr(old, field):
                    setattr(keep, field, getattr(old, field))
            keep.save()
            keep.subjects_pk.add(math)
            old.enrollments.update(student=keep)
            # Only exact duplicate periods can reach this point.
            Freeze.objects.filter(student=old).delete()
            Score.objects.filter(student_pk=old).update(student_pk=keep)
            FinalGrade.objects.filter(student_pk=old).update(student_pk=keep)
            LessonPenalty.objects.filter(student=old).update(student=keep)
            old.subjects_pk.remove(math)
            if old.delete()[1] != {'data.Student': 1}:
                raise CommandError('Обнаружена дополнительная связь')
        for subject, roster in zip((info, math), rosters):
            expected = {mapping.get(pk, pk) for pk in roster}
            if set(Student.roster(group, subject).values_list('pk', flat=True)) != expected:
                raise CommandError('Состав после объединения не совпал')
    return len(mapping), review


def history():
    return [list(model.objects.order_by('pk').values_list(*fields)) for model, fields in (
        (Score, ('pk', 'score', 'note', 'weight')),
        (LessonPenalty, ('pk', 'lesson_id', 'note', 'cancelled', 'created_at')),
        (FinalGrade, ('pk', 'class_pk_id', 'subject_pk_id', 'year', 'period', 'grade')),
        (Graph.scores_pk.through, ('graph_id', 'score_id')),
    )]


class Command(BaseCommand):
    help = 'Сверка 6А и 6В. Запись только с --apply и новой локальной копией --backup.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--backup', type=Path)

    def handle(self, *args, **options):
        apply = options['apply']
        with transaction.atomic():
            if apply:
                if not options['backup']:
                    raise CommandError('Укажите путь к новой копии')
                # Acquire SQLite's writer reservation before making the backup.
                with connection.cursor() as cursor:
                    cursor.execute('UPDATE data_student SET id=id WHERE 0')
                backup(options['backup'])
                before = history()
            info, math = (Subject.objects.get(title=t, archived_at=None) for t in ('Информатика', 'Математика'))
            for title in ('6А', '6В'):
                count, review = reconcile(Class.objects.get(title=title, archived_at=None), info, math, apply)
                self.stdout.write(f'{title} pairs={count} review={review}')
            if apply and history() != before:
                raise CommandError('История изменилась, объединение отменено')
