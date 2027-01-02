from contextlib import closing
from io import BytesIO
from pathlib import Path
import secrets
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase

from data import backups
from data.models import Class, File, Lesson, LessonEvent, Subject
from .test_support import SignedInJournal


class BackupTests(SignedInJournal, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.state = Path(self.enterContext(TemporaryDirectory()))
        self.media = self.state / 'mediafiles'
        self.media.mkdir()
        (self.media / 'task.txt').write_bytes(b'original')
        self.base = self.state / '.journal-backups'
        self.base.mkdir()
        password = secrets.token_urlsafe(24)
        self.user = get_user_model().objects.create_superuser('admin', password=password)
        self.client.post('/interface/catalog_access', {'username': 'admin', 'password': password})
        lesson = Lesson.objects.create(subject_pk=Subject.objects.create(title='Test'),
                                       class_pk=Class.objects.create(title='7A'), date='2026-10-10',
                                       quarter=1, homework='exercise')
        lesson.homework_files_pk.add(File.objects.create(file='task.txt'))
        LessonEvent.objects.create(lesson=lesson, step='start', kind='cancel')
        self.archive = BytesIO()
        backups.create(connection.connection, self.media, self.archive)

    def test_remote_export_requires_superuser_and_never_restores(self):
        from .test_journal_access import PUBLIC, HOST
        from django.test import Client
        from django.core.cache import cache
        cache.clear()
        password = secrets.token_urlsafe(24)
        self.user.set_password(password)
        self.user.save()
        client = Client(enforce_csrf_checks=True, **PUBLIC)
        client.get('/login/')
        def post(path, **data):
            return client.post(path, data, HTTP_ORIGIN='https://' + HOST,
                               HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        with patch('web.access.password_hash', return_value=self.user.password):
            self.assertEqual(post('/login/', password=password).status_code, 302)
            endpoint = '/interface/backup'
            self.assertEqual(client.post(endpoint, {'action': 'save'}, HTTP_ORIGIN='https://' + HOST).status_code, 403)
            self.assertEqual(post(endpoint, action='save').status_code, 403)
            self.assertEqual(post('/interface/materials').status_code, 403)
            self.assertEqual(post('/interface/export_access', username='admin', password=password).status_code, 200)
            with self.settings(MEDIA_ROOT=self.media, STATE_DIR=self.state):
                with closing(post(endpoint, action='save')) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertTrue(b''.join(response.streaming_content).startswith(b'PK'))
            for action in ('preview', 'restore'):
                self.assertEqual(post(endpoint, action=action).status_code, 403)
            self.user.is_superuser = False
            self.user.save()
            self.assertEqual(post(endpoint, action='save').status_code, 403)
            self.assertEqual(post('/interface/export_access', username='admin', password=password).status_code, 403)

    def test_access_and_preview(self):
        with self.settings(MEDIA_ROOT=self.media, STATE_DIR=self.state):
            response = self.client.post('/interface/backup', {'action': 'save'})
            self.assertEqual(response.status_code, 200)
            blob = b''.join(response.streaming_content)
            self.assertNotIn(self.user.password.encode(), blob)
            with ZipFile(BytesIO(blob)) as archive:
                self.assertEqual(set(archive.namelist()), {'media/task.txt', backups.META, backups.DB})
            def send(action):
                return self.client.post('/interface/backup', {'action': action, 'archive': BytesIO(blob)})
            self.assertIn('date', send('preview').json())
            self.assertEqual(send('restore').status_code, 409)
            blob = blob.replace(b'original', b'modified')
            self.assertEqual(send('preview').status_code, 400)
            self.user.is_superuser = False
            self.user.save()
            self.assertEqual(send('save').status_code, 403)

    def test_swap_and_rollback(self):
        path = self.state / 'db.sqlite3'
        LessonEvent.objects.all().delete()
        Lesson.objects.update(homework='later')
        (self.media / 'task.txt').write_bytes(b'later')
        (self.media / 'other.txt').touch()
        with closing(sqlite3.connect(path)) as db:
            connection.connection.backup(db)
        def swap():
            with closing(sqlite3.connect(path)) as db, TemporaryDirectory(dir=self.base) as tmp:
                root = Path(tmp)
                backups.unpack(db, self.archive, root)
                backups.restore(db, self.state, root, db.close)
        with patch.object(Path, 'replace', side_effect=OSError), self.assertRaises(OSError):
            swap()
        self.assertEqual((self.media / 'task.txt').read_bytes(), b'later')
        self.assertTrue((self.media / 'other.txt').exists())
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute('SELECT homework FROM data_lesson').fetchone(), ('later',))
        swap()
        self.assertEqual((self.media / 'task.txt').read_bytes(), b'original')
        self.assertFalse((self.media / 'other.txt').exists())
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute('SELECT homework FROM data_lesson').fetchone(), ('exercise',))
            self.assertEqual(db.execute('SELECT count(*) FROM data_lesson_homework_files_pk').fetchone(), (1,))
            self.assertEqual(db.execute('SELECT kind FROM data_lessonevent').fetchall(), [('cancel',)])
            self.assertEqual(db.execute('SELECT password FROM auth_user').fetchone(), (self.user.password,))
        with ZipFile(next(self.base.glob('before-*.zip'))) as archive:
            self.assertEqual(archive.read('media/task.txt'), b'later')

    def test_previous_schema_without_events(self):
        # Historical databases include unrelated migrations with higher numbers.
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO django_migrations(app,name,applied) VALUES('data','0028_legacy',CURRENT_TIMESTAMP)")
        with closing(sqlite3.connect(':memory:')) as old:
            connection.connection.backup(old)
            old.execute('DROP TABLE data_lessonevent')
            old.execute("DELETE FROM django_migrations WHERE app='data' AND name='0023_lessonevent'")
            old.commit()
            archive = BytesIO()
            backups.create(old, self.media, archive)
        backups.unpack(connection.connection, archive, self.base)
        backups.prepare(connection.connection, self.base)
        with closing(sqlite3.connect(self.base / 'next.sqlite3')) as restored:
            self.assertEqual(restored.execute('SELECT count(*) FROM data_lessonevent').fetchone(), (0,))
            self.assertEqual(restored.execute('SELECT homework FROM data_lesson').fetchone(), ('exercise',))
