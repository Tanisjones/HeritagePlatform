"""Data-subject rights (RGPD arts. 15/17/20, LOPDP Ecuador): a copy of one's
own data, and account deletion.

Export is generic on purpose: every model with a foreign key to the user is
included, so a new app can't be silently left out of the copy. Research data
stored under a pseudonym (xAPI statements) is added per study the person
consented to. Secrets (password, hashes, salts, tokens) are never exported.

Deletion keeps what is public and openly licensed (published heritage items,
routes, units; public visualizations and published stories) but detaches it
from the person: items/routes/units lose their author (the FKs are SET_NULL),
inquiry content moves to a placeholder "Cuenta eliminada" account. Everything
private goes: drafts, groups owned, attempts, notifications, AI history, and
research participation (withdrawn and erased, exactly like a withdrawal with
deletion).
"""

from __future__ import annotations

import datetime
import decimal
import uuid

from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.utils import timezone

SECRET_HINTS = ('password', 'hash', 'salt', 'secret', 'token')
SKIP_MODELS = {'admin.logentry'}
DELETED_ACCOUNT_EMAIL = 'cuenta-eliminada@heritageplatform.invalid'


def _value(value):
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, (uuid.UUID, decimal.Decimal)):
        return str(value)
    if isinstance(value, datetime.timedelta):
        return value.total_seconds()
    if hasattr(value, 'geojson'):  # GEOS geometry
        return value.geojson
    if hasattr(value, 'name') and hasattr(value, 'storage'):  # FieldFile
        return value.name or None
    return value


def _row(obj):
    out = {}
    for field in obj._meta.concrete_fields:
        if any(hint in field.name for hint in SECRET_HINTS):
            continue
        if isinstance(field, models.ForeignKey):
            out[field.name] = _value(getattr(obj, field.attname))
        else:
            out[field.name] = _value(getattr(obj, field.attname))
    return out


def export_user_data(user) -> dict:
    User = get_user_model()
    data = {
        'generated_at': timezone.now().isoformat(),
        'account': {f.name: _value(getattr(user, f.attname)) for f in User._meta.concrete_fields
                    if not any(h in f.name for h in SECRET_HINTS) and f.name not in ('is_superuser',)},
        'records': {},
    }
    for relation in User._meta.related_objects:
        model = relation.related_model
        label = model._meta.label_lower
        if label in SKIP_MODELS or not isinstance(relation.field, models.ForeignKey):
            continue
        rows = [_row(obj) for obj in model.objects.filter(**{relation.field.name: user})[:5000]]
        if rows:
            key = f'{label}.{relation.field.name}'
            data['records'][key] = rows
    data['research_statements'] = _research_statements(user)
    return data


def _research_statements(user) -> list:
    from apps.research.models import ConsentRecord, XAPIStatement
    from apps.research.pseudonyms import user_pseudonym

    out = []
    for record in ConsentRecord.objects.filter(user=user).select_related('study'):
        pseudonym = user_pseudonym(record.study, user.id)
        statements = XAPIStatement.objects.filter(study=record.study, pseudonym=pseudonym).order_by('timestamp')
        out.append({'study': record.study.title, 'pseudonym': pseudonym,
                    'statements': [s.raw for s in statements[:5000]]})
    return out


class SoleStudyLead(Exception):
    def __init__(self, titles):
        super().__init__(', '.join(titles))
        self.titles = titles


def placeholder_account():
    User = get_user_model()
    user, created = User.objects.get_or_create(email=DELETED_ACCOUNT_EMAIL, defaults={'is_active': False})
    if created:
        user.set_unusable_password()
        user.save()
    from .models import UserProfile
    UserProfile.objects.get_or_create(user=user, defaults={'display_name': 'Cuenta eliminada'})
    return user


@transaction.atomic
def delete_account(user) -> dict:
    """Delete `user` (see module docstring). Raises SoleStudyLead if they are
    the only lead of a study (the study would be left ungoverned)."""
    from apps.education.models import LessonPlan
    from apps.inquiry.models import VISIBILITY_PUBLIC, DataStory, ResearchQuestion, Visualization
    from apps.research.erasure import erase_participant
    from apps.research.models import ConsentRecord, Study, StudyMember
    from apps.research.pseudonyms import user_pseudonym
    from apps.research import dataversion

    sole = [s.title for s in Study.objects.filter(members__user=user, members__role=StudyMember.ROLE_LEAD)
            if not s.members.filter(role=StudyMember.ROLE_LEAD).exclude(user=user).exists()]
    if sole:
        raise SoleStudyLead(sole)

    summary = {'studies_withdrawn': 0}
    # Research: withdraw everywhere and erase (also consents given through a
    # package are keyed by pseudonym, not user: handled per study).
    studies = Study.objects.filter(consent_records__user=user).distinct()
    for study in studies:
        pseudonym = user_pseudonym(study, user.id)
        ConsentRecord.objects.filter(study=study, pseudonym=pseudonym, revoked_at__isnull=True).update(
            revoked_at=timezone.now())
        erase_participant(study, pseudonym)
        dataversion.bump(study.pk)
        summary['studies_withdrawn'] += 1

    # Private authored content goes; public content stays, detached.
    # (Educational resources have no draft state: they stay, author SET_NULL.)
    LessonPlan.objects.filter(author=user).exclude(status='published').delete()
    placeholder = None

    def keep(queryset):
        nonlocal placeholder
        if queryset.exists():
            placeholder = placeholder or placeholder_account()
            queryset.update(author=placeholder)

    keep(DataStory.objects.filter(author=user, status=DataStory.STATUS_PUBLISHED))
    keep(Visualization.objects.filter(author=user, visibility=VISIBILITY_PUBLIC))
    keep(ResearchQuestion.objects.filter(author=user, visibility=VISIBILITY_PUBLIC))
    # The rest (drafts, private/group items, groups owned, attempts,
    # enrollments, notifications, AI jobs, profile, roles…) cascades.
    user.delete()
    return summary
