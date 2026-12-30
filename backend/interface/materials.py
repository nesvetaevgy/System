from datetime import date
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

from data.models import Class, FinalGrade, Lesson, Student
from .catalog import grant_key


# Django replaces spaces with underscores and adds a suffix on filename collisions.
MEMO = re.compile(r'Докладная[ _]\d{2}\.\d{2}\.\d{4}(?:_\w+)?\.docx', re.I)


def safe(value):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', str(value)).strip(' .') or '_'
    if re.match(r'^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', name, re.I):
        return '_' + name
    return name


def lesson_text(lesson, archive, folder):
    memos = []

    def copy_files(label, relation, *, check_memos=False):
        for obj in relation.order_by('pk'):
            path = Path(obj.file.path)
            if not path.resolve().is_relative_to(Path(settings.MEDIA_ROOT).resolve()) or not path.is_file():
                raise OSError
            name = f'{label} {obj.pk} — {safe(path.name)}'
            with path.open('rb') as src, archive.open(folder + name, 'w') as dst:
                copyfileobj(src, dst)
            if check_memos and MEMO.fullmatch(path.name):
                memos.append(name)

    copy_files('Файлы занятия', lesson.files_pk, check_memos=True)
    for graph in lesson.graphs_pk.order_by('pk'):
        copy_files(f'Графа {graph.pk}', graph.files_pk)
    copy_files('Файлы ДЗ', lesson.homework_files_pk)
    # Match LessonWork's draft selection, including additional group memberships.
    roster = Student.roster(lesson.class_pk_id, lesson.subject_pk_id)
    entries = lesson.lessonpenalty_set.filter(cancelled=False, student__in=roster).select_related('student').order_by('pk')
    reasons = {}
    for entry in entries:
        notes = reasons.setdefault(entry.student, [])
        if entry.note.strip():
            notes.append(entry.note.strip())
    observations = [
        f'{student.lastname} {student.firstname} — ' + ('\n'.join(notes) or 'причина не указана')
        for student, notes in reasons.items()
    ]
    memo = 'сформирована\n' + '\n'.join(memos) if memos else 'нет файла'

    def field(label, value):
        return f'{label}:\n{value or "—"}'

    text = '\n\n'.join([
        field('Фактическая тема', lesson.theme_fact),
        field('Тема по программе', lesson.theme),
        field('Причина переноса', lesson.transfer_reason),
        field('Описание занятия', lesson.description),
        'Файлы занятия:',
        field('Домашнее задание', lesson.homework),
        'Файлы ДЗ:',
        field('Плохая работа на уроке', '\n'.join(observations or ['—']) + '\nДокладная: ' + memo),
    ])
    return (text.replace('\r\n', '\n').replace('\r', '\n') + '\n').encode('utf-8')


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
        year, subject, group = (int(data[key]) for key in ('year', 'subject', 'group'))
        period = data.get('period', 'q' + data.get('quarter', ''))
        start, end = (date.fromisoformat(data[key]) for key in ('start', 'end'))
        if not (period in dict(FinalGrade.PERIODS) and date(year, 9, 1) <= start <= end < date(year + 1, 9, 1)
                and 0 < subject < 2**63 and 0 < group < 2**63):
            raise ValueError
        senior = FinalGrade.uses_semesters(Class.objects.get(pk=group, archived_at=None).title)
        if senior != period.startswith('s'):
            raise ValueError
        number = int(period[1])
        quarters = (2 * number - 1, 2 * number) if senior else (number,)
    except (Class.DoesNotExist, ValueError, KeyError, OverflowError):
        return JsonResponse({'error': 'Проверьте период и даты.'}, status=400)
    lessons = Lesson.objects.filter(subject_pk_id=subject, class_pk_id=group, quarter__in=quarters,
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
                archive.writestr(folder + 'Занятие.txt', lesson_text(lesson, archive, folder))
                if out.tell() > 512 * 1024**2:
                    raise OSError
        out.seek(0)
        return FileResponse(out, as_attachment=True, filename=root + '.zip', content_type='application/zip')
    except (OSError, ValueError, KeyError, TypeError):
        out.close()
        return JsonResponse({'error': 'Проверьте вложения и размер выгрузки (до 512 МБ).'}, status=400)
