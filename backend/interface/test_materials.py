from io import BytesIO
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from data.models import Class, File, Lesson, Subject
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
                quarter=quarter, theme='<script>', description='Карантин', transfer_reason='Ремонт',
                tasks=[{'text': 'Задача', 'answer': 'Ответ'}], homework='Повторить')
        for relation, name in [(lesson.files_pk, 'memo.docx'), (lesson.homework_files_pk, 'task.pdf')]:
            (media / name).write_bytes(name.encode())
            relation.add(File.objects.create(file=name))
        self.assertEqual(export(start='2026-10-12').status_code, 400)
        self.assertEqual(export(group=group.pk + 1).status_code, 400)
        with ZipFile(BytesIO(b''.join(export().streaming_content))) as archive:
            pages = [p for p in archive.namelist() if p.endswith('.html')]
            self.assertEqual(len(set(pages)), 3)
            self.assertIn('/Тест_А/6А/11.10.2026', pages[-1])
            html = archive.read(pages[-1]).decode()
            for item in ['Отменено', 'Ремонт', '&lt;script&gt;', 'Повторить', 'Задача', 'Ответ', 'memo.docx', 'task.pdf']:
                self.assertIn(item, html)
            self.assertNotIn('<script>', html)
            for name in ['memo.docx', 'task.pdf']:
                self.assertEqual(archive.read(next(p for p in archive.namelist() if p.endswith(name))), name.encode())
        (media / 'task.pdf').unlink()
        self.assertEqual(export().status_code, 400)
