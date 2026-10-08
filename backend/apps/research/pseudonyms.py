"""
Per-study pseudonyms — the only participant identity research data carries.

A pseudonym is an HMAC of a stable identity (a platform user id, or an LMS
actor reported by an exported package) keyed with the study's secret salt:
stable within one study, unlinkable across studies, and not reversible without
the salt, which is never exported.
"""

import hashlib
import hmac


def _digest(salt, identity):
    return hmac.new(salt.encode(), identity.encode(), hashlib.sha256).hexdigest()[:24]


def user_pseudonym(study, user_id):
    return _digest(study.pseudonym_salt, f'user:{user_id}')


def actor_identity(actor):
    """Stable identity string for an xAPI Agent (mbox, mbox_sha1sum, openid or
    account), or None when the actor can't be identified."""
    if not isinstance(actor, dict):
        return None
    for key in ('mbox', 'mbox_sha1sum', 'openid'):
        value = actor.get(key)
        if isinstance(value, str) and value:
            return f'{key}:{value.lower()}'
    account = actor.get('account')
    if isinstance(account, dict) and account.get('name'):
        return f"account:{account.get('homePage', '')}|{account['name']}"
    return None


def actor_pseudonym(study, actor):
    identity = actor_identity(actor)
    return _digest(study.pseudonym_salt, f'actor:{identity}') if identity else None
