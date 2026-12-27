"""Authenticate synthetic API clients without reading the local password file."""
import secrets
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.test import override_settings


class SignedInJournal:
    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher']))
        password = secrets.token_urlsafe(24)
        self.enterContext(patch('web.access.password_hash', return_value=make_password(password)))
        self.assertEqual(self.client.post('/login/', {'password': password}).status_code, 302)
