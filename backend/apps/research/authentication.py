"""HTTP Basic `key:secret` authentication for LRS credentials (what xAPI
clients — SCORM/cmi5 runtimes — send). Only used on the xAPI endpoints."""

import base64
import binascii
import secrets

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone
from rest_framework import authentication, exceptions

from .models import LRSCredential


def issue_credential(study, label, created_by, expires_at=None):
    """Create a credential; returns (credential, secret). The secret is shown
    once and stored only as a hash."""
    secret = secrets.token_urlsafe(32)
    credential = LRSCredential.objects.create(
        study=study, label=label, created_by=created_by, expires_at=expires_at,
        key=secrets.token_hex(16), secret_hash=make_password(secret),
    )
    return credential, secret


class LRSBasicAuthentication(authentication.BaseAuthentication):
    def authenticate(self, request):
        header = authentication.get_authorization_header(request).split()
        if not header or header[0].lower() != b'basic':
            return None
        if len(header) != 2:
            raise exceptions.AuthenticationFailed('Invalid basic header.')
        try:
            key, _, secret = base64.b64decode(header[1]).decode('utf-8').partition(':')
        except (binascii.Error, UnicodeDecodeError) as exc:
            raise exceptions.AuthenticationFailed('Invalid basic header.') from exc
        credential = LRSCredential.objects.select_related('study').filter(key=key).first()
        if credential is None or not check_password(secret, credential.secret_hash):
            raise exceptions.AuthenticationFailed('Invalid LRS credentials.')
        if not credential.is_usable():
            raise exceptions.AuthenticationFailed('LRS credential expired or revoked.')
        LRSCredential.objects.filter(pk=credential.pk).update(last_used_at=timezone.now())
        return AnonymousUser(), credential

    def authenticate_header(self, request):
        return 'Basic realm="lrs"'
