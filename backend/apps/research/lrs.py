"""
Statement ingestion for the built-in LRS.

Two sources, one rule — nothing is stored without a valid, unrevoked consent:
  * platform: a logged-in user (JWT). The statement is stored once per active
    study the user consented to (optionally narrowed by the statement's study
    / city extension).
  * package: an exported SCORM/cmi5 package reporting with an LRSCredential
    bound to one study. The LMS actor is pseudonymised and must have consented
    through the package's consent screen.

Before storage the actor is replaced by the study pseudonym and
identity-bearing fields (authority, context.instructor/team) are dropped, so
the LRS never holds who the participant is.
"""

import copy
import uuid
from datetime import datetime, timezone as dt_timezone

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import xapi_profile
from .consent import consenting_studies, has_active_consent
from .models import XAPIStatement
from .pseudonyms import actor_pseudonym, user_pseudonym

MAX_STATEMENTS_PER_REQUEST = 200


class StatementError(ValueError):
    pass


def _require_iri(value, where):
    if not isinstance(value, str) or ':' not in value or len(value) > 500:
        raise StatementError(f'{where} must be an IRI')
    return value


def validate_statement(statement):
    """Minimal xAPI 1.0.3 structural validation. Returns the parsed
    (verb, object_id, timestamp, registration, statement_id)."""
    if not isinstance(statement, dict):
        raise StatementError('statement must be an object')
    if not isinstance(statement.get('actor'), dict):
        raise StatementError('actor is required')
    verb = statement.get('verb')
    if not isinstance(verb, dict):
        raise StatementError('verb is required')
    verb_id = _require_iri(verb.get('id'), 'verb.id')
    obj = statement.get('object')
    if not isinstance(obj, dict):
        raise StatementError('object is required')
    if obj.get('objectType') == 'StatementRef':
        object_id = str(obj.get('id', ''))
        try:
            uuid.UUID(object_id)
        except ValueError as exc:
            raise StatementError('StatementRef object.id must be a UUID') from exc
    else:
        object_id = _require_iri(obj.get('id'), 'object.id')

    raw_ts = statement.get('timestamp')
    if raw_ts is None:
        timestamp = timezone.now()
    else:
        timestamp = parse_datetime(raw_ts) if isinstance(raw_ts, str) else None
        if not isinstance(timestamp, datetime):
            raise StatementError('timestamp must be an ISO 8601 date-time')
        if timezone.is_naive(timestamp):
            timestamp = timezone.make_aware(timestamp, dt_timezone.utc)

    registration = None
    context = statement.get('context')
    if isinstance(context, dict) and context.get('registration') is not None:
        try:
            registration = uuid.UUID(str(context['registration']))
        except ValueError as exc:
            raise StatementError('context.registration must be a UUID') from exc

    statement_id = None
    if statement.get('id') is not None:
        try:
            statement_id = uuid.UUID(str(statement['id']))
        except ValueError as exc:
            raise StatementError('id must be a UUID') from exc
    return verb_id, object_id, timestamp, registration, statement_id


def _extension(statement, iri):
    context = statement.get('context')
    extensions = context.get('extensions') if isinstance(context, dict) else None
    return extensions.get(iri) if isinstance(extensions, dict) else None


def _anonymised(statement, pseudonym, stored_id, timestamp):
    clean = copy.deepcopy(statement)
    clean['id'] = str(stored_id)
    clean['timestamp'] = timestamp.isoformat()
    clean['actor'] = {
        'objectType': 'Agent',
        'account': {'homePage': xapi_profile.ACCOUNT_HOMEPAGE, 'name': pseudonym},
    }
    clean.pop('authority', None)
    context = clean.get('context')
    if isinstance(context, dict):
        context.pop('instructor', None)
        context.pop('team', None)
    return clean


def _stored_id(statement_id, study):
    # One copy per study: derive the stored id deterministically so re-sending
    # the same statement is idempotent within each study.
    if statement_id is None:
        return uuid.uuid4()
    return uuid.uuid5(statement_id, str(study.pk))


def _store(statement, parsed, study, pseudonym, source, credential=None):
    verb_id, object_id, timestamp, registration, statement_id = parsed
    stored_id = _stored_id(statement_id, study)
    existing = XAPIStatement.objects.filter(pk=stored_id).first()
    if existing is not None:
        return existing.pk
    if verb_id == xapi_profile.VOIDED:
        target = _stored_id(uuid.UUID(object_id), study)
        XAPIStatement.objects.filter(pk=target, study=study, pseudonym=pseudonym).update(voided=True)
    XAPIStatement.objects.create(
        id=stored_id, study=study, pseudonym=pseudonym, verb=verb_id, object_id=object_id,
        registration=registration, timestamp=timestamp, source=source, credential=credential,
        raw=_anonymised(statement, pseudonym, stored_id, timestamp),
    )
    return stored_id


def ingest_from_user(statements, user, city=None):
    """Store `statements` (already a list) for every study `user` consented to.
    Returns (stored_ids, discarded_count)."""
    parsed = [validate_statement(s) for s in statements]
    studies = consenting_studies(user, city=city)
    stored, discarded = [], 0
    for statement, p in zip(statements, parsed):
        wanted_study = _extension(statement, xapi_profile.STUDY_EXTENSION)
        wanted_city = _extension(statement, xapi_profile.CITY_EXTENSION)
        targets = [
            s for s in studies
            if (not wanted_study or str(s.pk) == str(wanted_study))
            and (not wanted_city or any(c.slug == wanted_city for c in s.cities.all()))
        ]
        if not targets:
            discarded += 1
        for study in targets:
            stored.append(_store(statement, p, study, user_pseudonym(study, user.id), XAPIStatement.SOURCE_PLATFORM))
    return stored, discarded


def ingest_from_package(statements, credential):
    """Store statements reported by an exported package. Actors without an
    active package consent for the credential's study are discarded."""
    study = credential.study
    parsed = [validate_statement(s) for s in statements]
    stored, discarded = [], 0
    if not study.is_collecting:
        return stored, len(statements)
    for statement, p in zip(statements, parsed):
        pseudonym = actor_pseudonym(study, statement.get('actor'))
        if pseudonym is None or not has_active_consent(study, pseudonym):
            discarded += 1
            continue
        stored.append(_store(statement, p, study, pseudonym, XAPIStatement.SOURCE_PACKAGE, credential))
    return stored, discarded
