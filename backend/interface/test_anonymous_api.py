"""Check the access boundary for every registered journal API method."""
from unittest.mock import patch

from django.test import Client, SimpleTestCase

from .test_journal_access import HOST, LOCAL, PUBLIC
from .urls import urlpatterns


class AnonymousApiTests(SimpleTestCase):
    @patch("web.access.password_hash", return_value="")
    def test_gateway_denies_anonymous_api_before_database_access(self, _password):
        for headers in (LOCAL, PUBLIC):
            public = headers == PUBLIC
            client = Client(enforce_csrf_checks=True, **headers)
            origin = "https://" + HOST if public else "http://127.0.0.1"
            for route in urlpatterns:
                name = str(route.pattern)
                path = "/interface/" + name
                hidden = public and name in {"dnevnik", "yandex_export", "catalog_access", "change_catalog",
                                             "backup", "materials", "performance", "programs", "analysis", "graph_analysis",
                                             "ktp"}
                with self.subTest(path=path, public=public):
                    if name.startswith("get_") or name == "memo_profile":
                        response = client.get(path)
                    else:
                        response = client.post(path, {}, content_type="application/json", HTTP_ORIGIN=origin)
                    self.assertEqual(response.status_code, 404 if hidden else 401)
                    if not hidden:
                        self.assertIn("no-store", response["Cache-Control"])
                        self.assertIs(response.json()["ok"], False)
                        self.assertNotIn("result", response.json())
