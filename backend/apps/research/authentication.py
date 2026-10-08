"""HTTP Basic `key:secret` authentication for LRS credentials (what xAPI
clients — SCORM/cmi5 runtimes — send). Only used on the xAPI endpoints."""

import base64
import binascii
import hashlib
import hmac
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone
from rest_framework import authentication, exceptions

from .models import LRSCredential


def _secret_hash(secret):
    # The secret is 256 random bits: a keyed fast hash is as safe as PBKDF2
    # here and doesn't cost ~0.2s of CPU per LRS request (a DoS lever, since
    # packages publish the key). Constant-time comparison below.
    return 'hmac$' + hmac.new(settings.SECRET_KEY.encode(), secret.encode(), hashlib.sha256).hexdigest()


def _secret_matches(secret, stored):
    if stored.startswith('hmac$'):
        return hmac.compare_digest(_secret_hash(secret), stored)
    return check_password(secret, stored)  # credentials issued before the switch


_DUMMY_HASH = 'hmac$' + '0' * 64


def issue_credential(study, label, created_by, expires_at=None):
    """Create a credential; returns (credential, secret). The secret is shown
    once and stored only as a hash."""
    secret = secrets.token_urlsafe(32)
    credential = LRSCredential.objects.create(
        study=study, label=label, created_by=created_by, expires_at=expires_at,
        key=secrets.token_hex(16), secret_hash=_secret_hash(secret),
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
        # Same work whether or not the key exists (no key-validity timing oracle).
        matches = _secret_matches(secret, credential.secret_hash if credential else _DUMMY_HASH)
        if credential is None or not matches:
            raise exceptions.AuthenticationFailed('Invalid LRS credentials.')
        if not credential.is_usable():
            raise exceptions.AuthenticationFailed('LRS credential expired or revoked.')
        LRSCredential.objects.filter(pk=credential.pk).update(last_used_at=timezone.now())
        return AnonymousUser(), credential

    def authenticate_header(self, request):
        return 'Basic realm="lrs"'
