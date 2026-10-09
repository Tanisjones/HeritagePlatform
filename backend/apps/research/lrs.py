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
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import xapi_profile
from .consent import consenting_studies, has_active_consent
from .models import ConsentRecord, XAPIStatement
from .pseudonyms import actor_pseudonym, user_pseudonym

MAX_STATEMENTS_PER_REQUEST = 200
# One statement serialised; anything bigger is not a learning event.
MAX_STATEMENT_BYTES = 16 * 1024
# Clock skew tolerated between a device and the consent moment.
CONSENT_SKEW = timedelta(minutes=5)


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
    if len(json.dumps(statement, ensure_ascii=False, default=str)) > MAX_STATEMENT_BYTES:
        raise StatementError(f'statement larger than {MAX_STATEMENT_BYTES} bytes')
    if not isinstance(statement.get('actor'), dict):
        raise StatementError('actor is required')
    verb = statement.get('verb')
    if not isinstance(verb, dict):
        raise StatementError('verb is required')
    verb_id = _require_iri(verb.get('id'), 'verb.id')
    obj = statement.get('object')
    if not isinstance(obj, dict):
        raise StatementError('object is required')
    if verb_id == xapi_profile.VOIDED and obj.get('objectType') != 'StatementRef':
        raise StatementError('a voiding statement must target a StatementRef')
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


def study_registration(study, registration):
    """An LMS registration identifies one learner in one course to the LMS:
    store a per-study keyed derivative instead, still grouping a session."""
    if registration is None:
        return None
    digest = hmac.new(study.pseudonym_salt.encode(), str(registration).encode(), hashlib.sha256).digest()
    return uuid.UUID(bytes=digest[:16], version=4)


# Verbs whose free-text result.response is never stored (it can hold anything
# a person typed — names, phone numbers — and isn't needed for the analysis).
_DROP_RESPONSE_VERBS = frozenset({xapi_profile.VERBS['searched'][0]})


def _anonymised(statement, study, pseudonym, stored_id, timestamp, registration):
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
        if registration is not None:
            context['registration'] = str(registration)
        extensions = context.get('extensions')
        if isinstance(extensions, dict):
            extensions.pop(xapi_profile.PARTICIPANT_TOKEN_EXTENSION, None)
    verb = (clean.get('verb') or {}).get('id')
    result = clean.get('result')
    if verb in _DROP_RESPONSE_VERBS and isinstance(result, dict):
        result.pop('response', None)
    return clean


def _stored_id(statement_id, study):
    # One copy per study: derive the stored id deterministically so re-sending
    # the same statement is idempotent within each study.
    if statement_id is None:
        return uuid.uuid4()
    return uuid.uuid5(statement_id, str(study.pk))


class StatementConflict(StatementError):
    """Same statement id, different content (xAPI: 409)."""


def _consented_at(study, pseudonym):
    record = ConsentRecord.objects.filter(
        study=study, pseudonym=pseudonym, revoked_at__isnull=True,
    ).order_by('accepted_at').first()
    return record.accepted_at if record else None


def _store(statement, parsed, study, pseudonym, source, credential=None):
    """Store one statement for one study. Returns the stored id, or None when
    it is discarded (another participant's id, or before the consent)."""
    verb_id, object_id, timestamp, registration, statement_id = parsed
    consented_at = _consented_at(study, pseudonym)
    if consented_at is None or timestamp < consented_at - CONSENT_SKEW:
        return None  # nothing from before the person agreed
    stored_id = _stored_id(statement_id, study)
    registration = study_registration(study, registration)
    raw = _anonymised(statement, study, pseudonym, stored_id, timestamp, registration)
    existing = XAPIStatement.objects.filter(pk=stored_id).first()
    if existing is not None:
        if existing.pseudonym != pseudonym:
            return None  # an id another participant already used: not theirs to touch
        if existing.raw != raw:
            raise StatementConflict(f'statement {statement_id} already exists with different content')
        return existing.pk
    if verb_id == xapi_profile.VOIDED:
        target = _stored_id(uuid.UUID(object_id), study)
        XAPIStatement.objects.filter(pk=target, study=study, pseudonym=pseudonym).update(voided=True)
    XAPIStatement.objects.create(
        id=stored_id, study=study, pseudonym=pseudonym, verb=verb_id, object_id=object_id,
        registration=registration, timestamp=timestamp, source=source, credential=credential,
        raw=raw,
    )
    return stored_id


def ingest_from_user(statements, user, city=None):
    """Store `statements` (already a list) for the studies `user` consented to
    that cover the statement's city. A statement with no city (neither its
    city extension nor the request's) is discarded: copying it into every
    study would carry browsing across studies and cities.
    Returns (stored_ids, discarded_count)."""
    parsed = [validate_statement(s) for s in statements]
    studies = consenting_studies(user)
    stored, discarded = [], 0
    for statement, p in zip(statements, parsed):
        wanted_study = _extension(statement, xapi_profile.STUDY_EXTENSION)
        city_slug = _extension(statement, xapi_profile.CITY_EXTENSION) or getattr(city, 'slug', None)
        targets = [] if not city_slug else [
            s for s in studies
            if (not wanted_study or str(s.pk) == str(wanted_study))
            and any(c.slug == city_slug for c in s.cities.all())
        ]
        kept = [
            _store(statement, p, study, user_pseudonym(study, user.id), XAPIStatement.SOURCE_PLATFORM)
            for study in targets
        ]
        kept = [k for k in kept if k is not None]
        if not kept:
            discarded += 1
        stored.extend(kept)
    return stored, discarded


def token_hash(token):
    return hashlib.sha256(str(token).encode()).hexdigest()


def package_consent(study, pseudonym, token):
    """The active package consent of `pseudonym` whose participant token is
    `token` — the proof that a report really comes from that learner's
    session (the credential alone is public to everyone holding the package)."""
    if not token:
        return None
    return ConsentRecord.objects.filter(
        study=study, pseudonym=pseudonym, revoked_at__isnull=True,
        source=ConsentRecord.SOURCE_PACKAGE, participant_token_hash=token_hash(token),
    ).first()


def ingest_from_package(statements, credential, participant_token):
    """Store statements reported by an exported package: only for actors with
    an active package consent proven by their participant token."""
    study = credential.study
    parsed = [validate_statement(s) for s in statements]
    stored, discarded = [], 0
    if not study.is_collecting:
        return stored, len(statements)
    for statement, p in zip(statements, parsed):
        pseudonym = actor_pseudonym(study, statement.get('actor'))
        if pseudonym is None or package_consent(study, pseudonym, participant_token) is None:
            discarded += 1
            continue
        kept = _store(statement, p, study, pseudonym, XAPIStatement.SOURCE_PACKAGE, credential)
        if kept is None:
            discarded += 1
        else:
            stored.append(kept)
    return stored, discarded
