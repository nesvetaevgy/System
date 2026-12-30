from io import BytesIO
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from data.models import Class, File, Lesson, LessonPenalty, Student, Subject
from .test_support import SignedInJournal


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                      'LOCATION': 'materials-tests'}})
class MaterialsTests(SignedInJournal, TestCase):
    def test_range_and_files(self):
        media = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(MEDIA_ROOT=media))
        subject = Subject.objects.create(title='Тест/А')
        group = Class.objects.create(title='6А')
        params = dict(year=2026, quarter=1, group=group.pk, subject=subject.pk,
                      start='2026-10-10', end='2026-10-11')

        def export(**changes):
            return self.client.post('/interface/materials', {**params, **changes})

        self.assertEqual(export().status_code, 403)
        password = secrets.token_urlsafe(24)
        get_user_model().objects.create_superuser('admin', password=password)
        self.client.post('/interface/catalog_access', {'username': 'admin', 'password': password})
        for day, quarter in [(9, 1), (10, 1), (10, 1), (11, 2), (11, 1)]:
            lesson = Lesson.objects.create(subject_pk=subject, class_pk=group, date=f'2026-10-{day:02}',
                quarter=quarter)
        lesson.theme_fact = 'Дроби'
        lesson.theme = 'Доли & проценты'
        lesson.description = 'Строка 1\r\nСтрока 2'
        lesson.transfer_reason = 'Карантин'
        lesson.homework = '№ 2\n№ 3'
        lesson.save()
        for name, note, cancelled in [('Анна', 'Причина 1', False), ('Иван', 'Причина 2', False),
                                      ('Олег', 'Отменённая запись', True)]:
            pupil = Student.objects.create(class_pk=group, lastname='Пример', firstname=name, contacts=[])
            pupil.subjects_pk.add(subject)
            LessonPenalty.objects.create(student=pupil, lesson=lesson, note=note, cancelled=cancelled)
        outside = Student.objects.create(class_pk=group, lastname='Другой', firstname='Предмет', contacts=[])
        LessonPenalty.objects.create(student=outside, lesson=lesson, note='Нет в списке редактора')
        memo = 'Докладная_11.10.2026_abC1234.docx'
        for relation, name in [(lesson.files_pk, memo), (lesson.files_pk, 'пример.txt'),
                               (lesson.homework_files_pk, 'задача.pdf')]:
            (media / name).write_bytes(name.encode())
            relation.add(File.objects.create(file=name))
        self.assertEqual(export(start='2026-10-12').status_code, 400)
        self.assertEqual(export(group=group.pk + 1).status_code, 400)
        with ZipFile(BytesIO(b''.join(export().streaming_content))) as archive:
            self.assertFalse(any(p.endswith('.html') for p in archive.namelist()))
            pages = [p for p in archive.namelist() if p.endswith('/Занятие.txt')]
            self.assertEqual(len(set(pages)), 3)
            self.assertIn('/Тест_А/6А/11.10.2026', pages[-1])
            empty = archive.read(pages[0]).decode('utf-8')
            self.assertEqual(empty.count(':\n—'), 6)
            for label in ('Файлы занятия', 'Файлы ДЗ'):
                self.assertIn(f'{label}:\n\n', empty)
            self.assertIn('Докладная: нет файла', empty)
            folder = pages[-1].rsplit('/', 1)[0]
            doc = next(p.split('/')[-1] for p in archive.namelist() if p.endswith(memo))
            self.assertEqual(archive.read(pages[-1]).decode('utf-8'), (
                'Фактическая тема:\nДроби\n\nТема по программе:\nДоли & проценты\n\n'
                'Причина переноса:\nКарантин\n\nОписание занятия:\nСтрока 1\nСтрока 2\n\n'
                'Файлы занятия:\n\nДомашнее задание:\n№ 2\n№ 3\n\nФайлы ДЗ:\n\n'
                'Плохая работа на уроке:\nПример Анна — Причина 1\nПример Иван — Причина 2\n'
                f'Докладная: сформирована\n{doc}\n'))
            for name in [memo, 'пример.txt', 'задача.pdf']:
                path = next(p for p in archive.namelist() if p.startswith(folder + '/') and p.endswith(name))
                self.assertEqual(archive.read(path), name.encode())
        (media / 'задача.pdf').unlink()
        self.assertEqual(export().status_code, 400)
        senior = Class.objects.create(title='10А')
        for q in (1, 2, 3, 4):
            Lesson.objects.create(subject_pk=subject, class_pk=senior, date='2026-10-10', quarter=q,
                                  theme=f'Часть {q}')
        for period, expected in [('s1', [1, 2]), ('s2', [3, 4])]:
            result = export(group=senior.pk, period=period)
            with ZipFile(BytesIO(b''.join(result.streaming_content))) as archive:
                texts = [archive.read(p).decode() for p in archive.namelist()]
                self.assertEqual(len(texts), 2)
                for q in expected:
                    self.assertIn(f'Часть {q}', ''.join(texts))
        self.assertEqual(export(group=senior.pk, period='q1').status_code, 400)
        self.assertEqual(export(period='s1').status_code, 400)
