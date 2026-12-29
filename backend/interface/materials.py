from datetime import date
from html import escape
from pathlib import Path
import re
from shutil import copyfileobj
from tempfile import TemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from data.models import Lesson
from .catalog import grant_key


CANCELLED = re.compile(
    r'(?:(?:урок|занятие)\s+)?(?:отмена(?:\s+(?:урока|занятия))?|отмен[её]н[оа]?|не состоится|карантин)'
    r'(?:[.!]|\s*[:—–-].*|\s+(?:из-за|по причине|в связи с)\s+.+)?', re.I)


def safe(value):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', str(value)).strip(' .') or '_'
    if re.match(r'^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', name, re.I):
        return '_' + name
    return name


def page(lesson, archive, folder):
    title = escape(str(lesson))
    parts = ['<!doctype html><html lang="ru"><meta charset="utf-8">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<style>body{font:16px/1.5 Arial;margin:2em auto;padding:0 1em;max-width:48em;overflow-wrap:anywhere}'
             'h1,h2{color:navy}p{white-space:pre-wrap;border-bottom:1px solid #ccc;padding-bottom:.5em}</style>',
             f'<title>{title}</title><h1>{title}</h1>']

    def row(label, value):
        if isinstance(value, bool):
            value = 'Да' if value else 'Нет'
        parts.append(f'<p><b>{escape(label)}</b><br>{escape(str(value or "—"))}</p>')

    def files(label, relation):
        names = []
        for obj in relation.all():
            path = Path(obj.file.path)
            if not path.resolve().is_relative_to(Path(settings.MEDIA_ROOT).resolve()) or not path.is_file():
                raise OSError
            name = f'{label} {obj.pk} — {safe(path.name)}'
            with path.open('rb') as src, archive.open(folder + name, 'w') as dst:
                copyfileobj(src, dst)
            names.append(name)
        row(label, '\n'.join(names))

    cancelled = any(CANCELLED.fullmatch(text.strip()) for text in (lesson.theme_fact, lesson.description))
    row('Четверть', lesson.quarter)
    row('Статус', 'Отменено' if cancelled else 'Без отметки об отмене')
    row('Фактическая тема', lesson.theme_fact)
    row('Тема по программе', lesson.theme)
    row('Причина переноса', lesson.transfer_reason)
    row('Описание занятия', lesson.description)
    files('Файлы занятия', lesson.files_pk)
    row('Домашнее задание', lesson.homework)
    files('Файлы ДЗ', lesson.homework_files_pk)
    for label, field in [('Сдаем тетради', lesson.pick_notebooks), ('Меняемся тетрадями', lesson.change_notebooks),
                         ('Первое занятие', lesson.first_lesson), ('Последнее занятие', lesson.last_lesson)]:
        row(label, field)
    for item in lesson.puncts:
        row(item['title'], item['checked'])
    for i, task in enumerate(lesson.tasks, 1):
        parts.append(f'<h2>Задание {i}</h2>')
        for key, label in [('text', 'Текст'), ('answer', 'Ответ'), ('student_fullname', 'Ученик')]:
            row(label, task.get(key))
        for name, points in task.get('yokes', {}).items():
            row(name, points)
    parts.append('<h2>Плохая работа на уроке</h2>')
    for entry in lesson.lessonpenalty_set.filter(cancelled=False).select_related('student'):
        row(f'{entry.student.lastname} {entry.student.firstname}', entry.note)
    for graph in lesson.graphs_pk.all():
        parts.append(f'<h2>Графа {escape(graph.display_label(graph.label))}</h2>')
        row('Примечание', graph.note)
        files(f'Графа {graph.pk}', graph.files_pk)
    return ''.join(parts) + '</html>'


@never_cache
@require_POST
def materials(request):
    if request.public_journal or not request.journal_token:
        raise PermissionDenied
    grant = cache.get(grant_key(request))
    user = get_user_model().objects.filter(pk=grant[0], is_active=True, is_staff=True,
                                           is_superuser=True).first() if grant else None
    if not user or not constant_time_compare(user.get_session_auth_hash(), grant[1]):
        return JsonResponse({'login': True, 'error': 'Войдите как администратор Django.'}, status=403)
    data = request.POST
    try:
        year, quarter, subject, group = (int(data[key]) for key in ('year', 'quarter', 'subject', 'group'))
        start, end = (date.fromisoformat(data[key]) for key in ('start', 'end'))
        if not (1 <= quarter <= 4 and date(year, 9, 1) <= start <= end < date(year + 1, 9, 1)
                and 0 < subject < 2**63 and 0 < group < 2**63):
            raise ValueError
    except (ValueError, KeyError, OverflowError):
        return JsonResponse({'error': 'Проверьте период и даты.'}, status=400)
    lessons = Lesson.objects.filter(subject_pk_id=subject, class_pk_id=group, quarter=quarter,
        subject_pk__archived_at=None, class_pk__archived_at=None, date__range=(start, end)
    ).select_related('subject_pk', 'class_pk').order_by('date', 'pk')
    if not lessons:
        return JsonResponse({'error': 'Нет занятий за выбранные даты.'}, status=400)
    root = timezone.localtime().strftime('Выгрузка на %d.%m.%Y %H-%M-%S')
    out = TemporaryFile()
    try:
        with ZipFile(out, 'w', ZIP_DEFLATED) as archive:
            for lesson in lessons:
                folder = (f'{root}/{safe(lesson.subject_pk)}/{safe(lesson.class_pk)}/'
                          f'{lesson.date:%d.%m.%Y} №{lesson.pk}/')
                archive.writestr(folder + 'Занятие.html', page(lesson, archive, folder))
                if out.tell() > 512 * 1024**2:
                    raise OSError
        out.seek(0)
        return FileResponse(out, as_attachment=True, filename=root + '.zip', content_type='application/zip')
    except (OSError, ValueError, KeyError, TypeError):
        out.close()
        return JsonResponse({'error': 'Проверьте вложения и размер выгрузки (до 512 МБ).'}, status=400)
