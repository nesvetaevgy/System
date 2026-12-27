"""Exercise the actual password and CSRF flow using synthetic local files."""
from io import StringIO
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, SimpleTestCase, override_settings

from web.access import MAX_ATTEMPTS


HOST = 'example-test.ngrok-free.dev'
PUBLIC = {
    'HTTP_HOST': '127.0.0.1',
    'HTTP_X_JOURNAL_GATEWAY': 'public',
    'HTTP_X_JOURNAL_HOST': HOST,
    'HTTP_X_JOURNAL_SCHEME': 'https',
}
LOCAL = {'HTTP_HOST': '127.0.0.1', 'HTTP_X_JOURNAL_GATEWAY': 'local'}


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AccessTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        root = Path(self.enterContext(TemporaryDirectory()))
        self.file = root / 'password'
        self.password = secrets.token_urlsafe(18)
        self.file.write_text(make_password(self.password), encoding='ascii')
        build, media = root / 'build', root / 'media'
        (build / 'static/js').mkdir(parents=True)
        media.mkdir()
        (build / 'index.html').write_text('app')
        (build / 'favicon.png').write_bytes(b'icon')
        (build / 'static/js/app.js').write_text('bundle')
        (build / 'static/js/app.js.map').write_text('source')
        (media / 'test.html').write_text('upload')
        self.enterContext(override_settings(JOURNAL_PASSWORD_FILE=self.file, JOURNAL_BUILD=build, MEDIA_ROOT=media))

    def sign_in(self, headers=PUBLIC, origin='https://' + HOST):
        client = Client(enforce_csrf_checks=True, **headers)
        self.assertRedirects(client.get('/'), '/login/', fetch_redirect_response=False)
        self.assertContains(client.get('/login/'), 'Вход в журнал')
        response = client.post('/login/', {'password': self.password,
                                           'csrfmiddlewaretoken': client.cookies['csrftoken'].value},
                               HTTP_ORIGIN=origin)
        self.assertRedirects(response, '/', fetch_redirect_response=False)
        return client

    def test_local_origins_and_direct_server(self):
        for origin in ('http://127.0.0.1', 'http://localhost'):
            with self.subTest(origin=origin):
                client = self.sign_in(LOCAL, origin)
                self.assertFalse(client.cookies['journal']['secure'])
                response = client.get('/')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(b''.join(response.streaming_content), b'app')
                self.assertEqual(client.get('/admin/').status_code, 404)
        direct = Client(HTTP_HOST='127.0.0.1:8000')
        self.assertEqual(direct.get('/interface/get_journal').status_code, 401)
        self.assertEqual(direct.get('/admin/').status_code, 302)
        self.assertEqual(direct.get('/health/').content, b'journal-ready')

    def test_anonymous_access_and_missing_configuration(self):
        client = Client(**PUBLIC)
        self.assertEqual(client.get('/health/').content, b'journal-ready')
        for path in ('/interface/get_journal', '/interface/get_all_students', '/mediafiles/test.html',
                     '/static/js/app.js', '/favicon.png'):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 401)
                self.assertIn('no-store', response['Cache-Control'])
        self.file.unlink()
        self.assertEqual(client.post('/login/', {'password': self.password},
                                     HTTP_ORIGIN='https://' + HOST).status_code, 401)

    @override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.PBKDF2PasswordHasher'])
    def test_invalid_password_file_fails_closed(self):
        for encoded in (b'pbkdf2_sha256$broken', b'pbkdf2_sha256$999999999$salt$invalid', bytes([255])):
            self.file.write_bytes(encoded)
            self.assertEqual(self.client.post('/login/', {'password': self.password}).status_code, 401)

    def test_public_gateway_and_protected_assets(self):
        client = self.sign_in()
        cookie = client.cookies['__Host-journal']
        self.assertTrue(cookie['secure'] and cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Strict')
        self.assertTrue(client.cookies['csrftoken']['secure'])
        self.assertEqual(b''.join(client.get('/').streaming_content), b'app')
        self.assertEqual(b''.join(client.get('/favicon.png').streaming_content), b'icon')
        self.assertEqual(b''.join(client.get('/static/js/app.js').streaming_content), b'bundle')
        response = client.get('/mediafiles/test.html')
        self.assertEqual(response['Content-Type'], 'application/octet-stream')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content), b'upload')
        for path in ('/admin/', '/admin/login/', '/static/admin/css/base.css', '/interface/dnevnik',
                     '/interface/yandex_export', '/static/js/app.js.map', '/mediafiles/../password'):
            with self.subTest(path=path):
                self.assertEqual(client.get(path).status_code, 404)

    def test_only_public_https_and_expected_origin(self):
        client = Client(**PUBLIC)
        self.assertEqual(client.get('/health/', HTTP_X_JOURNAL_HOST='demo.ngrok-free.app').status_code, 200)
        for host in ('', 'invalid.example', 'a.b.ngrok-free.dev', 'localhost'):
            self.assertEqual(client.get('/health/', HTTP_X_JOURNAL_HOST=host).status_code, 404)
        self.assertEqual(client.get('/health/', HTTP_X_JOURNAL_SCHEME='http').status_code, 404)
        self.assertEqual(client.post('/login/', HTTP_ORIGIN='http://localhost').status_code, 403)
        self.assertEqual(client.post('/login/', HTTP_ORIGIN='https://other.ngrok-free.dev').status_code, 403)
        self.assertEqual(Client(HTTP_HOST=HOST).get('/health/').status_code, 400)

    def test_post_requires_csrf_and_logout_revokes_cookie(self):
        origin = 'https://' + HOST
        self.assertEqual(Client(enforce_csrf_checks=True, **PUBLIC).post('/login/', HTTP_ORIGIN=origin).status_code, 403)
        client = self.sign_in()
        for path in ('/interface/update_score_score', '/interface/upload_graph_files', '/logout/'):
            self.assertEqual(client.post(path, HTTP_ORIGIN=origin).status_code, 403)
        self.assertEqual(client.get('/logout/').status_code, 405)
        old = client.cookies['__Host-journal'].value
        response = client.post('/logout/', HTTP_ORIGIN=origin, HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        self.assertRedirects(response, '/login/', fetch_redirect_response=False)
        client.cookies['__Host-journal'] = old
        self.assertEqual(client.get('/interface/get_journal').status_code, 401)

    def test_rate_limit_is_separate_from_local_login(self):
        client = Client(**PUBLIC)
        for _ in range(MAX_ATTEMPTS):
            self.assertEqual(client.post('/login/', {'password': 'wrong'}, HTTP_ORIGIN='https://' + HOST).status_code, 401)
        self.assertEqual(client.post('/login/', {'password': self.password}, HTTP_ORIGIN='https://' + HOST).status_code, 429)
        self.sign_in(LOCAL, 'http://localhost')

    def test_password_change_invalidates_active_sessions(self):
        client = self.sign_in()
        new = secrets.token_urlsafe(18)
        with patch('data.management.commands.set_journal_password.getpass', return_value=new):
            call_command('set_journal_password', stdout=StringIO())
        encoded = self.file.read_text(encoding='ascii')
        self.assertNotIn(new, encoded)
        self.assertTrue(check_password(new, encoded))
        self.assertEqual(client.get('/interface/get_journal').status_code, 401)
