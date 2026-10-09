"""The seeders never leave guessable logins outside development."""

import os
import tempfile
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

User = get_user_model()


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix='hp-seed-media-'))
class SeedDemoAccountsTest(TestCase):
    def _seed(self, **env):
        clean = {k: v for k, v in os.environ.items() if k not in ('SEED_DEMO_ACCOUNTS', 'DJANGO_SUPERUSER_PASSWORD')}
        with patch.dict(os.environ, {**clean, **env}, clear=True):
            call_command('seed_city', 'riobamba', '--skip-media-downloads', stdout=StringIO())

    def test_demo_accounts_have_no_usable_password_by_default(self):
        self._seed()
        for email in ('a@a.com', 'b@b.com'):
            user = User.objects.get(email=email)
            self.assertFalse(user.has_usable_password(), email)
            self.assertFalse(user.is_staff, email)
        admin = User.objects.get(is_superuser=True)
        self.assertFalse(admin.check_password('admin1234'))

    def test_development_keeps_the_demo_logins(self):
        self._seed(SEED_DEMO_ACCOUNTS='true')
        self.assertTrue(User.objects.get(email='b@b.com').check_password('b'))
        self.assertTrue(User.objects.get(email='b@b.com').is_staff)
