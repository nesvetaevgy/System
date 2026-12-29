"""Local catalog writes. All identities and relationships are checked on the server."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils.timezone import localdate, now

from .models import Class, Enrollment, Freeze, Student, Subject
from .snapshot import catalog
from .task_points import pin_history


def require(user, *permissions):
    if not user.is_active or not user.is_staff or not user.has_perms(['data.' + p for p in permissions]):
        raise PermissionDenied


def get(model, pk):
    if type(pk) is int and 0 < pk < 2**63:
        row = model.objects.select_for_update().filter(pk=pk).first()
        if row and not getattr(row, 'archived_at', None):
            return row
    raise ValidationError('Запись не найдена. Обновите журнал.')


def clean(model, field, value):
    if not isinstance(value, str) or any(not c.isprintable() for c in value) or (model is Student and ',' in value):
        raise ValidationError('Проверьте текст поля.')
    return model._meta.get_field(field).clean(' '.join(value.split()), None)


def key(values):
    return tuple(' '.join(v.split()).casefold().replace('ё', 'е') for v in values)


def save_name(model, pk, data, fields):
    row = get(model, pk) if pk is not None else model()
    values = [clean(model, field, data.get(field, '')) for field in fields]
    if any(key(other) == key(values) for other in model.objects.exclude(pk=pk).values_list(*fields)):
        raise ValidationError('Такая запись уже есть. Выберите существующую запись.')
    for field, value in zip(fields, values):
        setattr(row, field, value)
    return row


def pair(data):
    group = get(Class, data.get('group'))
    subject = get(Subject, data.get('subject'))
    if not subject.classes_pk.filter(pk=group.pk).exists():
        raise ValidationError('Класс не связан с этим предметом.')
    return group, subject


@transaction.atomic
def change(user, data):
    if not isinstance(data, dict):
        raise ValidationError('Проверьте данные.')
    action, pk = data.get('action'), data.get('pk')
    tasks = {}
    if action in ('archive_subject', 'archive_class'):
        kind = action.removeprefix('archive_')
        require(user, 'delete_' + kind, 'change_' + kind)
        row = get(Subject if kind == 'subject' else Class, pk)
        if data.get('confirmed') is not True or data.get('title') != row.title:
            raise ValidationError('Проверьте название и подтвердите удаление заново.')
        row.archived_at = now()
        row.save(update_fields=['archived_at'])
    elif action in ('subject', 'class'):
        require(user, ('change_' if pk is not None else 'add_') + action)
        model = Subject if action == 'subject' else Class
        row = save_name(model, pk, data, ['title'])
        row.save()
        if pk is None and action == 'class':
            require(user, 'change_subject')
            get(Subject, data.get('subject')).classes_pk.add(row)
        elif pk is None and data.get('group'):
            require(user, 'view_class')
            row.classes_pk.add(get(Class, data['group']))
    elif action == 'link':
        require(user, 'change_subject', 'view_class')
        row = get(Class, pk)
        get(Subject, data.get('subject')).classes_pk.add(row)
    else:
        group, subject = pair(data)
        roster = Student.roster(group.pk, subject.pk)
        if action == 'student' and pk is None:
            require(user, 'add_student')
            row = save_name(Student, None, data, ['lastname', 'firstname', 'patronymic'])
            row.class_pk, row.contacts = group, []
            row.save()
            row.subjects_pk.add(subject)
        elif action == 'enroll':
            require(user, 'change_student')
            row = get(Student, pk)
            if not roster.filter(pk=pk).exists():
                if row.class_pk_id == group.pk:
                    row.subjects_pk.add(subject)
                else:
                    require(user, 'add_enrollment')
                    Enrollment.objects.get_or_create(student=row, group=group, subject=subject)
        else:
            require(user, 'change_student')
            row = get(Student, pk)
            if not roster.filter(pk=pk).exists():
                raise ValidationError('Ученик не входит в эту группу.')
            if action == 'student':
                tasks = pin_history(row)
                row = save_name(Student, pk, data, ['lastname', 'firstname', 'patronymic'])
                row.save(update_fields=['lastname', 'firstname', 'patronymic'])
            elif action in ('freeze', 'thaw'):
                scope = dict(group=group, student=row, end=None)
                if action == 'freeze':
                    Freeze.objects.get_or_create(**scope, defaults={'start': localdate()})
                else:
                    Freeze.objects.filter(**scope).update(end=localdate())
            else:
                raise ValidationError('Неизвестное действие.')
    return {'pk': row.pk, 'catalog': catalog(), 'tasks': tasks}
