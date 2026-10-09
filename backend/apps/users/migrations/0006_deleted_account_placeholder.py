"""Create the "Cuenta eliminada" system account (users.privacy) up front:
inactive, unusable password, flagged — so nobody can pre-register it. If its
usual address was already taken by someone, a fresh .invalid address is used
(the account is found by the flag, never by e-mail)."""

import uuid

from django.contrib.auth.hashers import make_password
from django.db import migrations


def create_placeholder(apps, schema_editor):
    User = apps.get_model('users', 'User')
    UserProfile = apps.get_model('users', 'UserProfile')
    if User.objects.filter(is_deleted_placeholder=True).exists():
        return
    email = 'cuenta-eliminada@heritageplatform.invalid'
    if User.objects.filter(email=email).exists():
        email = f'cuenta-eliminada+{uuid.uuid4().hex[:12]}@heritageplatform.invalid'
    user = User.objects.create(email=email, username=None, is_active=False, is_deleted_placeholder=True,
                               password=make_password(None))
    UserProfile.objects.get_or_create(user=user, defaults={'display_name': 'Cuenta eliminada'})


class Migration(migrations.Migration):
    dependencies = [('users', '0005_user_is_deleted_placeholder')]
    operations = [migrations.RunPython(create_placeholder, migrations.RunPython.noop)]
