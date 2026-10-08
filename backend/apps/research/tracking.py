"""
Server-side learning statements: events the server itself is authoritative
for (attempts, graded answers) are emitted here rather than trusted from the
browser. Same consent rule as everything else — ingest_from_user stores a
statement only for studies the user consented to, and is a no-op otherwise.
"""

import logging
import uuid

from django.utils import timezone

from . import xapi_profile
from .lrs import ingest_from_user

logger = logging.getLogger(__name__)


def activity_iri(kind, pk):
    return f'{xapi_profile.BASE}/activities/{kind}/{pk}'


def emit(user, verb, object_kind, object_pk, *, name=None, result=None, extensions=None, city=None):
    """Best effort: research tracking must never break the learning flow."""
    if not user or not user.is_authenticated:
        return
    statement = {
        'id': str(uuid.uuid4()),
        'actor': {'objectType': 'Agent', 'account': {'homePage': xapi_profile.ACCOUNT_HOMEPAGE,
                                                       'name': str(user.pk)}},
        'verb': {'id': xapi_profile.VERBS[verb][0], 'display': {'es': verb}},
        'object': {
            'objectType': 'Activity',
            'id': activity_iri(object_kind, object_pk),
            'definition': {
                'type': xapi_profile.ACTIVITY_TYPES.get(object_kind, xapi_profile.ACTIVITY_TYPES['unit']),
                **({'name': {'es': name}} if name else {}),
            },
        },
        'timestamp': timezone.now().isoformat(),
    }
    ext = dict(extensions or {})
    if city is not None:
        ext[xapi_profile.CITY_EXTENSION] = city.slug
    if ext:
        statement['context'] = {'extensions': ext}
    if result is not None:
        statement['result'] = result
    try:
        ingest_from_user([statement], user, city=city)
    except Exception:  # noqa: BLE001
        logger.exception('Could not record learning statement %s', verb)
