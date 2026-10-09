"""Data-subject rights (RGPD arts. 15/17/20, LOPDP Ecuador): a copy of one's
own data, and account deletion.

Export: an EXPLICIT registry of "the person's own" relations (OWN), plus their
quiz answers (through their attempts), pseudonymous research statements, and
their files, in a ZIP. Relations where the person acted as a reviewer of
someone else's content (curator, moderator, grader…) are listed in
REVIEWER_SIDE and excluded: an export must not hand over other people's
data. A test asserts every foreign key to the user is in one list or the
other, so a new model can't be silently skipped.

Deletion: what is public and openly licensed stays, detached from the person
(published items/routes/units lose the author; public inquiry content moves to
the "Cuenta eliminada" system account, found by flag). Everything private
goes: drafts and rejected items/routes, unused uploads and their bytes, the
avatar, research participation (withdrawn and erased), notifications, AI
history. Units already used by others (assignments, attempts) are kept,
detached, so third parties' learning records survive. Refused while the
person is the only active lead of a study, or owns learning groups with
other participants (hand them over first). File bytes are removed only after
the database commit.
"""

from __future__ import annotations

import datetime
import decimal
import io
import json
import uuid
import zipfile

from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

SECRET_HINTS = ('password', 'hash', 'salt', 'secret', 'token')

# (model label, user field, fields to leave out: ids of OTHER people)
OWN = [
    ('users.userprofile', 'user', ()),
    ('cities.cityrole', 'user', ('granted_by',)),
    ('heritage.heritageitem', 'contributor', ('curator', 'moderator')),
    ('heritage.mediafile', 'uploaded_by', ()),
    ('heritage.annotation', 'user', ()),
    ('heritage.itemsummary', 'created_by', ('approved_by',)),
    ('routes.heritageroute', 'creator', ('curator',)),
    ('routes.userrouteprogress', 'user', ()),
    ('routes.routerating', 'user', ()),
    ('education.lessonplan', 'author', ()),
    ('education.educationalresource', 'author', ()),
    ('gamification.pointtransaction', 'user', ()),
    ('gamification.userbadge', 'user', ()),
    ('moderation.contributionversion', 'created_by', ()),
    ('moderation.contributionflag', 'flagged_by', ('resolved_by',)),
    ('ai_services.aiusagerecord', 'user', ()),
    ('ai_services.aijob', 'user', ()),
    ('notifications.usernotification', 'recipient', ()),
    ('research.studymember', 'user', ()),
    ('research.consentrecord', 'user', ()),
    ('research.instrumentresponse', 'user', ()),
    ('research.fieldevidence', 'user', ('reviewed_by',)),
    ('research.dataexportlog', 'user', ()),
    ('research.study', 'created_by', ()),
    ('research.lrscredential', 'created_by', ()),
    ('learning.learninggroup', 'owner', ()),
    ('learning.enrollment', 'user', ()),
    ('learning.attempt', 'user', ()),
    ('inquiry.researchquestion', 'author', ()),
    ('inquiry.visualization', 'author', ('publication_approved_by',)),
    ('inquiry.datastory', 'author', ()),
]

# Relations where the person reviewed, graded or administered OTHER people's
# content: never exported (they are other people's data).
REVIEWER_SIDE = {
    ('admin.logentry', 'user'),
    ('cities.cityrole', 'granted_by'),
    ('heritage.heritageitem', 'curator'),
    ('heritage.heritageitem', 'moderator'),
    ('heritage.itemsummary', 'approved_by'),
    ('routes.heritageroute', 'curator'),
    ('moderation.qualityscore', 'scored_by'),
    ('moderation.contributionflag', 'resolved_by'),
    ('moderation.reviewchecklistresponse', 'curator'),
    ('moderation.curatornote', 'curator'),
    ('ai_services.aisuggestion', 'reviewed_by'),
    ('research.fieldevidence', 'reviewed_by'),
    ('learning.questionanswer', 'graded_by'),
    ('inquiry.visualization', 'publication_approved_by'),
}


def user_foreign_keys():
    """Every (model label, field) pointing at the user model, including the
    `related_name='+'` ones that `_meta.related_objects` hides."""
    from django.apps import apps
    User = get_user_model()
    found = set()
    for model in apps.get_models():
        for field in model._meta.get_fields():
            if isinstance(field, (models.ForeignKey, models.OneToOneField)) and field.related_model is User:
                found.add((model._meta.label_lower, field.name))
    return found


def _value(value):
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if isinstance(value, (uuid.UUID, decimal.Decimal)):
        return str(value)
    if isinstance(value, datetime.timedelta):
        return value.total_seconds()
    if hasattr(value, 'geojson'):
        return value.geojson
    if hasattr(value, 'name') and hasattr(value, 'storage'):
        return value.name or None
    return value


def _row(obj, skip=()):
    out = {}
    for field in obj._meta.concrete_fields:
        if field.name in skip or any(hint in field.name for hint in SECRET_HINTS):
            continue
        out[field.name] = _value(getattr(obj, field.attname))
    return out


def export_user_data(user) -> dict:
    from django.apps import apps

    User = get_user_model()
    data = {
        'generated_at': timezone.now().isoformat(),
        'account': {f.name: _value(getattr(user, f.attname)) for f in User._meta.concrete_fields
                    if not any(h in f.name for h in SECRET_HINTS)
                    and f.name not in ('is_superuser', 'is_deleted_placeholder')},
        'records': {},
    }
    for label, field, skip in OWN:
        model = apps.get_model(label)
        rows = [_row(obj, skip) for obj in model.objects.filter(**{field: user}).iterator()]
        if rows:
            data['records'][f'{label}.{field}'] = rows
    from apps.learning.models import QuestionAnswer
    answers = [_row(a, ('graded_by',)) for a in QuestionAnswer.objects.filter(attempt__user=user).iterator()]
    if answers:
        data['records']['learning.questionanswer.attempt__user'] = answers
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
                    'statements': [s.raw for s in statements.iterator()]})
    return out


def _own_files(user):
    """(archive path, FieldFile) of the person's own files."""
    from apps.heritage.models import MediaFile
    from apps.research.models import EvidenceFile

    for media in MediaFile.objects.filter(uploaded_by=user):
        if media.file:
            yield f'files/media/{media.pk}-{media.file.name.rsplit("/", 1)[-1]}', media.file
    profile = getattr(user, 'profile', None)
    if profile is not None and profile.avatar:
        yield f'files/avatar/{profile.avatar.name.rsplit("/", 1)[-1]}', profile.avatar
    for evidence_file in EvidenceFile.objects.filter(evidence__user=user):
        if evidence_file.file:
            yield f'files/evidence/{evidence_file.pk}-{evidence_file.file.name.rsplit("/", 1)[-1]}', evidence_file.file


def export_user_archive(user) -> bytes:
    """ZIP with data.json and the person's files (missing files are listed)."""
    data = export_user_data(user)
    missing = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, field_file in _own_files(user):
            try:
                with field_file.open('rb') as fh:
                    archive.writestr(path, fh.read())
            except (OSError, ValueError):
                missing.append(path)
        data['missing_files'] = missing
        archive.writestr('data.json', json.dumps(data, ensure_ascii=False, indent=2, default=str))
    return buffer.getvalue()


class DeletionBlocked(Exception):
    def __init__(self, code, titles):
        super().__init__(', '.join(titles))
        self.code, self.titles = code, titles


def placeholder_account():
    """The migration-created "Cuenta eliminada" account, found by flag and
    checked to be unusable (inactive, no usable password)."""
    User = get_user_model()
    user = User.objects.filter(is_deleted_placeholder=True).first()
    if user is None:
        from django.contrib.auth.hashers import make_password
        user = User.objects.create(email=f'cuenta-eliminada+{uuid.uuid4().hex[:12]}@heritageplatform.invalid',
                                   username=None, is_active=False, is_deleted_placeholder=True,
                                   password=make_password(None))
        from .models import UserProfile
        UserProfile.objects.get_or_create(user=user, defaults={'display_name': 'Cuenta eliminada'})
    if user.is_active or user.has_usable_password():
        raise RuntimeError('The deleted-account placeholder must be inactive with no usable password.')
    return user


def _blockers(user):
    from apps.learning.models import Enrollment, LearningGroup
    from apps.research.models import Study, StudyMember

    leads = (StudyMember.objects.select_for_update().filter(user=user, role=StudyMember.ROLE_LEAD)
             .values_list('study_id', flat=True))
    sole = [s.title for s in Study.objects.filter(pk__in=list(leads))
            if not s.members.filter(role=StudyMember.ROLE_LEAD, user__is_active=True).exclude(user=user).exists()]
    if sole:
        raise DeletionBlocked('sole_study_lead', sole)
    groups = [g.title for g in LearningGroup.objects.filter(owner=user)
              if Enrollment.objects.filter(group=g).exclude(user=user).exists()]
    if groups:
        raise DeletionBlocked('owns_groups', groups)


@transaction.atomic
def delete_account(user) -> dict:
    """Delete `user` (see module docstring). Raises DeletionBlocked."""
    from apps.education.models import LessonPlan
    from apps.heritage.models import HeritageItem, MediaFile
    from apps.inquiry.models import VISIBILITY_PUBLIC, DataStory, ResearchQuestion, Visualization
    from apps.research import dataversion
    from apps.research.erasure import delete_file_on_commit, erase_participant
    from apps.research.models import ConsentRecord, Study
    from apps.research.pseudonyms import user_pseudonym
    from apps.routes.models import HeritageRoute

    get_user_model().objects.select_for_update().filter(pk=user.pk).first()
    _blockers(user)
    summary = {'studies_withdrawn': 0}

    for study in Study.objects.filter(consent_records__user=user).distinct():
        pseudonym = user_pseudonym(study, user.id)
        ConsentRecord.objects.filter(study=study, pseudonym=pseudonym, revoked_at__isnull=True).update(
            revoked_at=timezone.now())
        erase_participant(study, pseudonym)
        dataversion.bump(study.pk)
        summary['studies_withdrawn'] += 1

    # Units: unpublished and unused → deleted; published or used by others
    # (assignments/attempts) → kept, detached (author SET_NULL on delete).
    LessonPlan.objects.filter(author=user).exclude(status='published').filter(
        assignments__isnull=True, attempts__isnull=True).delete()

    # Heritage content: anything not published is private → deleted.
    HeritageItem.objects.filter(contributor=user).exclude(status='published').delete()
    HeritageRoute.objects.filter(creator=user).exclude(status='published').delete()
    published = Q(heritage_items_main__status='published') | Q(heritage_items_as_image__status='published') | \
        Q(heritage_items_as_audio__status='published') | Q(heritage_items_as_video__status='published') | \
        Q(heritage_items_as_document__status='published')
    used = MediaFile.objects.filter(published).values('pk')
    for media in MediaFile.objects.filter(uploaded_by=user).exclude(pk__in=used):
        delete_file_on_commit(media.file)
        media.delete()

    profile = getattr(user, 'profile', None)
    if profile is not None and profile.avatar:
        delete_file_on_commit(profile.avatar)

    placeholder = None

    def keep(queryset):
        nonlocal placeholder
        if queryset.exists():
            placeholder = placeholder or placeholder_account()
            queryset.update(author=placeholder)

    keep(DataStory.objects.filter(author=user, status=DataStory.STATUS_PUBLISHED))
    keep(Visualization.objects.filter(author=user, visibility=VISIBILITY_PUBLIC))
    keep(ResearchQuestion.objects.filter(author=user, visibility=VISIBILITY_PUBLIC))
    user.delete()
    return summary
