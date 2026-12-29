from collections import Counter
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Freeze, Lesson, Student


def roster(group, subject):
    return {pk: f'{last} {first}'.strip() for pk, last, first in
            Student.roster(group, subject).values_list('pk', 'lastname', 'firstname')}


def recipients(task, names):
    text = task.get('student_fullname', '')
    ids = task.get('recipient_ids', {})
    if not isinstance(text, str) or not isinstance(ids, dict):
        raise ValidationError('Проверьте получателей задания.')
    result = {}
    for part in text.split(','):
        name = part.strip()
        if not name:
            continue
        if name in ids:
            pk = ids[name]
            if type(pk) is not int or pk not in names:
                raise ValidationError('Проверьте группу ученика.')
            result[name] = pk
        else:
            matches = [pk for pk, full in names.items() if full == name]
            if not matches:
                matches = [pk for pk, full in names.items() if name in full]
            if len(matches) == 1:
                result[name] = matches[0]
    return result


def pin_history(student):
    """Keep earlier awards attached to the original ID when editing names."""
    pairs = {(student.class_pk_id, pk) for pk in student.subjects_pk.values_list('pk', flat=True)}
    pairs.update(student.enrollments.values_list('group_id', 'subject_id'))
    updates = {}
    for group, subject in pairs:
        names = roster(group, subject)
        for lesson in Lesson.objects.select_for_update().filter(
            class_pk_id=group, subject_pk_id=subject
        ).exclude(tasks=[]).only('tasks'):
            for task in lesson.tasks:
                ids = recipients(task, names)
                if student.pk in ids.values() and ids != task.get('recipient_ids'):
                    task['recipient_ids'] = ids
                    updates[lesson.pk] = lesson.tasks
            if lesson.pk in updates:
                lesson.save(update_fields=['tasks'])
    return updates


@transaction.atomic
def update_tasks(lesson_pk, tasks):
    if not isinstance(tasks, list) or not all(isinstance(item, dict) for item in tasks):
        raise ValidationError('Проверьте задания.')
    lesson = Lesson.objects.select_for_update().get(pk=lesson_pk)
    names = roster(lesson.class_pk_id, lesson.subject_pk_id)
    blocked = set(Freeze.blocked(lesson.class_pk_id, lesson.date))

    def protected(rows):
        totals = Counter()
        for task in rows:
            ids = recipients(task, names)
            points = task.get('yokes') or {}
            if not isinstance(points, dict) or not all(isinstance(v, str) for v in points.values()):
                raise ValidationError('Проверьте баллы.')
            for pk in blocked.intersection(ids.values()):
                totals[pk, tuple(sorted(points.items()))] += 1
        return totals

    if protected(lesson.tasks) != protected(tasks):
        raise ValidationError('Начисления замороженного ученика нельзя менять.')
    for task in tasks:
        ids = recipients(task, names)
        if ids:
            task['recipient_ids'] = ids
    lesson.tasks = tasks
    lesson.save(update_fields=['tasks'])
