from django.templatetags.static import static
from django.test import SimpleTestCase, override_settings
from django.urls import path

from web import settings as defaults

from .test_support import SignedInJournal


def failing_view(request):
    raise RuntimeError('synthetic-internal-detail')


urlpatterns = [path('failure/', failing_view)]


class LocalServerTests(SignedInJournal, SimpleTestCase):
    def test_project_defaults_limit_hosts_without_debug(self):
        # The test runner changes django.conf.settings.DEBUG independently.
        self.assertIs(defaults.DEBUG, False)
        self.assertEqual(set(defaults.ALLOWED_HOSTS),
                         {'127.0.0.1', 'localhost', '.ngrok-free.dev', '.ngrok-free.app'})

    @override_settings(DEBUG=False, ROOT_URLCONF=__name__)
    def test_error_page_hides_internal_details(self):
        client = self.client
        client.raise_request_exception = False
        response = client.get('/failure/')
        self.assertEqual(response.status_code, 500)
        for marker in (b'synthetic-internal-detail', b'Traceback', b'RuntimeError', b'DATABASES'):
            self.assertNotIn(marker, response.content)

    @override_settings(DEBUG=False)
    def test_admin_assets_are_served_on_local_django_origin(self):
        for host in ('127.0.0.1:8000', 'localhost:8000'):
            with self.subTest(host=host):
                page = self.client.get('/admin/login/', HTTP_HOST=host)
                self.assertContains(page, static('admin/css/base.css'))
                for asset, kind in [('admin/css/base.css', 'text/css'), ('admin/js/core.js', 'javascript')]:
                    response = self.client.get(static(asset), HTTP_HOST=host)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(kind, response['Content-Type'])
                    body = b''.join(response.streaming_content) if response.streaming else response.content
                    self.assertTrue(body.strip())
