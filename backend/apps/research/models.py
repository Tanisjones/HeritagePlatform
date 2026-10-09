"""
Research & data collection (V3 Fase 1A).

A Study is the unit of governance: it has a team, a versioned consent form,
instruments (surveys, pre/post tests), observation campaigns and an LRS store.
Participant identity never leaves the platform: every row that ends up in an
export carries a per-study pseudonym (see pseudonyms.py), and nothing is stored
for a participant without a valid, unrevoked consent.
"""

import secrets
import uuid

from django.conf import settings
from django.contrib.gis.db import models
from django.core.files.storage import FileSystemStorage
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def private_storage():
    """Research files live outside MEDIA_ROOT, which nginx serves publicly:
    they are only reachable through signed, expiring URLs (views.EvidenceFileView)."""
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT, base_url=None)


def _new_salt():
    return secrets.token_hex(32)


def _new_join_code():
    # Unambiguous alphabet (no 0/O, 1/I) — it is read aloud and typed on phones.
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(8))


class Study(models.Model):
    STATUS_DRAFT = 'draft'
    STATUS_ACTIVE = 'active'
    STATUS_CLOSED = 'closed'
    STATUS_CHOICES = [
        (STATUS_DRAFT, _('Draft')),
        (STATUS_ACTIVE, _('Active')),
        (STATUS_CLOSED, _('Closed')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(_('title'), max_length=200)
    research_question = models.TextField(_('research question'))
    description = models.TextField(_('description'), blank=True)
    # Studies may compare cities (e.g. Riobamba vs Tarragona).
    cities = models.ManyToManyField('cities.City', related_name='studies', verbose_name=_('cities'))
    status = models.CharField(_('status'), max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    ethics_reference = models.CharField(
        _('ethics approval reference'), max_length=200, blank=True,
        help_text=_('Ethics committee approval reference, if any'),
    )
    starts_at = models.DateField(_('starts'), null=True, blank=True)
    ends_at = models.DateField(_('ends'), null=True, blank=True)
    join_code = models.CharField(_('join code'), max_length=12, unique=True, default=_new_join_code)
    # Secret key of the study's pseudonyms. Never serialized, never exported.
    pseudonym_salt = models.CharField(max_length=64, default=_new_salt, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('study')
        verbose_name_plural = _('studies')
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    @property
    def is_collecting(self):
        return self.status == self.STATUS_ACTIVE

    def current_consent_form(self):
        return self.consent_forms.order_by('-version').first()


class StudyMember(models.Model):
    ROLE_LEAD = 'lead'
    ROLE_RESEARCHER = 'researcher'
    ROLE_ASSISTANT = 'assistant'
    ROLE_CHOICES = [
        (ROLE_LEAD, _('Lead researcher')),
        (ROLE_RESEARCHER, _('Researcher')),
        # Assistants run sessions and review evidence but cannot export data.
        (ROLE_ASSISTANT, _('Assistant')),
    ]

    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='study_memberships')
    role = models.CharField(_('role'), max_length=20, choices=ROLE_CHOICES, default=ROLE_RESEARCHER)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('study', 'user')]

    def __str__(self):
        return f'{self.user} · {self.study} ({self.role})'


class StudyCondition(models.Model):
    """A comparison arm of a study (e.g. "field" vs "classroom", "with AI" vs
    "without AI"). Learning groups of the study are assigned to one; the
    analysis panel compares conditions."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='conditions')
    code = models.SlugField(_('code'), max_length=40)
    label = models.CharField(_('label'), max_length=120)
    description = models.TextField(_('description'), blank=True)
    # The unit this arm works with; assigning it creates an Assignment for
    # every group in the condition (variants of a unit = one lesson per arm).
    lesson = models.ForeignKey('education.LessonPlan', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('study', 'code')]
        ordering = ['study', 'created_at']

    def __str__(self):
        return f'{self.study} · {self.label}'


class ConsentForm(models.Model):
    """One version of a study's informed-consent text. Versions are immutable
    once anyone has accepted them: changes create a new version."""

    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='consent_forms')
    version = models.PositiveIntegerField(_('version'))
    title = models.CharField(_('title'), max_length=200)
    body = models.TextField(_('text'), help_text=_('Plain text / Markdown shown to participants'))
    # What the data will be used for, as a checklist participants see.
    data_uses = models.JSONField(_('data uses'), default=list, blank=True)
    # Whether participants' open answers may be sent (unidentified) to the AI
    # provider, e.g. for formative feedback. Declared here so consent covers it.
    allows_ai_processing = models.BooleanField(_('allows AI processing'), default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('study', 'version')]
        ordering = ['study', '-version']

    def __str__(self):
        return f'{self.study} · consent v{self.version}'

    @property
    def is_locked(self):
        return self.records.exists()


class ConsentRecord(models.Model):
    """A participant's decision on one consent version. Platform users have a
    `user`; participants reached through an exported package (an LMS actor)
    only have their pseudonym."""

    SOURCE_PLATFORM = 'platform'
    SOURCE_PACKAGE = 'package'
    SOURCE_CHOICES = [(SOURCE_PLATFORM, _('Platform')), (SOURCE_PACKAGE, _('Exported package'))]

    consent_form = models.ForeignKey(ConsentForm, on_delete=models.PROTECT, related_name='records')
    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='consent_records')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name='consent_records',
    )
    pseudonym = models.CharField(max_length=32, db_index=True)
    adult_confirmed = models.BooleanField(_('confirmed being an adult'), default=False)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_PLATFORM)
    # Package participants: the consent was given through this credential,
    # and only the holder of the per-participant token issued at that moment
    # (kept in the learner's LMS state) can revoke it or report as them.
    credential = models.ForeignKey(
        'LRSCredential', on_delete=models.SET_NULL, null=True, blank=True, related_name='consents',
    )
    participant_token_hash = models.CharField(max_length=64, blank=True)
    accepted_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [('consent_form', 'pseudonym')]
        ordering = ['-accepted_at']

    def __str__(self):
        return f'{self.pseudonym} · v{self.consent_form.version}'

    @property
    def is_active(self):
        return self.revoked_at is None


class Instrument(models.Model):
    """A data-collection instrument: a survey, a pre/post knowledge test…"""

    KIND_SURVEY = 'survey'
    KIND_PRETEST = 'pretest'
    KIND_POSTTEST = 'posttest'
    KIND_CHOICES = [
        (KIND_SURVEY, _('Survey')),
        (KIND_PRETEST, _('Pre-test')),
        (KIND_POSTTEST, _('Post-test')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='instruments')
    code = models.SlugField(_('code'), max_length=60, help_text=_('Short id used in exported file names'))
    title = models.CharField(_('title'), max_length=200)
    instructions = models.TextField(_('instructions'), blank=True)
    kind = models.CharField(_('kind'), max_length=20, choices=KIND_CHOICES, default=KIND_SURVEY)
    is_open = models.BooleanField(_('open for responses'), default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('study', 'code')]
        ordering = ['study', 'created_at']

    def __str__(self):
        return f'{self.study} · {self.code}'

    @property
    def is_locked(self):
        """Items can't change once answers exist — a changed item would make
        earlier and later answers incomparable."""
        return self.responses.exists()


class InstrumentItem(models.Model):
    TYPE_LIKERT = 'likert'
    TYPE_SINGLE = 'single_choice'
    TYPE_MULTIPLE = 'multiple_choice'
    TYPE_TEXT = 'text'
    TYPE_NUMBER = 'number'
    TYPE_CHOICES = [
        (TYPE_LIKERT, _('Likert scale')),
        (TYPE_SINGLE, _('Single choice')),
        (TYPE_MULTIPLE, _('Multiple choice')),
        (TYPE_TEXT, _('Open text')),
        (TYPE_NUMBER, _('Number')),
    ]

    instrument = models.ForeignKey(Instrument, on_delete=models.CASCADE, related_name='items')
    order = models.PositiveIntegerField(_('order'), default=0)
    code = models.SlugField(_('variable code'), max_length=60, help_text=_('Column name in the export'))
    item_type = models.CharField(_('type'), max_length=20, choices=TYPE_CHOICES)
    prompt = models.TextField(_('prompt'))
    # Choice items: [{"value": "a", "label": "…"}]. Likert: {"min":1,"max":5,"labels":{"1":"…","5":"…"}}.
    options = models.JSONField(_('options'), default=list, blank=True)
    scale = models.JSONField(_('scale'), default=dict, blank=True)
    required = models.BooleanField(_('required'), default=True)
    # Knowledge tests: the correct value(s), scored in the export. Never sent
    # to participants.
    correct = models.JSONField(_('correct answer'), null=True, blank=True)

    class Meta:
        unique_together = [('instrument', 'code')]
        ordering = ['instrument', 'order']

    def __str__(self):
        return f'{self.instrument.code}.{self.code}'


class InstrumentResponse(models.Model):
    instrument = models.ForeignKey(Instrument, on_delete=models.CASCADE, related_name='responses')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='instrument_responses')
    pseudonym = models.CharField(max_length=32, db_index=True)
    answers = models.JSONField(_('answers'), default=dict)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('instrument', 'user')]
        ordering = ['-submitted_at']


class Campaign(models.Model):
    """A field observation campaign: participants record evidence (photo,
    audio, location, a short observation form) about a question."""

    STATUS_DRAFT = 'draft'
    STATUS_OPEN = 'open'
    STATUS_CLOSED = 'closed'
    STATUS_CHOICES = [(STATUS_DRAFT, _('Draft')), (STATUS_OPEN, _('Open')), (STATUS_CLOSED, _('Closed'))]

    FIELD_TYPES = ('text', 'number', 'single_choice', 'multiple_choice', 'boolean')

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='campaigns')
    city = models.ForeignKey('cities.City', on_delete=models.PROTECT, related_name='campaigns')
    title = models.CharField(_('title'), max_length=200)
    question = models.TextField(_('guiding question'))
    instructions = models.TextField(_('instructions'), blank=True)
    parishes = models.ManyToManyField('heritage.Parish', blank=True, related_name='campaigns')
    # [{"code","label","type","options"?,"required"?}] — validated on save.
    observation_form = models.JSONField(_('observation form'), default=list, blank=True)
    status = models.CharField(_('status'), max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    def is_accepting(self, now=None):
        now = now or timezone.now()
        if self.status != self.STATUS_OPEN or not self.study.is_collecting:
            return False
        if self.starts_at and now < self.starts_at:
            return False
        if self.ends_at and now > self.ends_at:
            return False
        return True


class FieldEvidence(models.Model):
    REVIEW_PENDING = 'pending'
    REVIEW_ACCEPTED = 'accepted'
    REVIEW_REJECTED = 'rejected'
    REVIEW_CHOICES = [
        (REVIEW_PENDING, _('Pending')),
        (REVIEW_ACCEPTED, _('Accepted')),
        (REVIEW_REJECTED, _('Rejected')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name='evidence')
    city = models.ForeignKey('cities.City', on_delete=models.PROTECT, related_name='field_evidence')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='field_evidence')
    pseudonym = models.CharField(max_length=32, db_index=True)
    location = models.PointField(_('location'), null=True, blank=True)
    location_accuracy_m = models.FloatField(null=True, blank=True)
    note = models.TextField(_('note'), blank=True)
    observations = models.JSONField(_('observations'), default=dict, blank=True)
    media = models.ManyToManyField('heritage.MediaFile', blank=True, related_name='field_evidence')
    review_status = models.CharField(max_length=20, choices=REVIEW_CHOICES, default=REVIEW_PENDING)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class EvidenceFile(models.Model):
    """A file attached to field evidence, in private storage, metadata-free.
    Created from the participant's upload, which is then removed from the
    public media library."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    evidence = models.ForeignKey(FieldEvidence, on_delete=models.CASCADE, related_name='files')
    file = models.FileField(storage=private_storage, upload_to='evidence/%Y/%m/')
    file_type = models.CharField(max_length=20)
    mime_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class LRSCredential(models.Model):
    """Write-only credential for an exported package's xAPI reports (HTTP Basic
    key:secret, as xAPI clients expect). Scoped to one study; revocable."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='lrs_credentials')
    label = models.CharField(_('label'), max_length=200)
    key = models.CharField(max_length=40, unique=True)
    secret_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    # The secret ships inside packages anyone in the course can read. If a
    # package's data looks forged, the team quarantines its credential: its
    # consents and statements are kept but excluded from every read/export.
    quarantined = models.BooleanField(default=False)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.study} · {self.label}'

    def is_usable(self, now=None):
        now = now or timezone.now()
        return self.revoked_at is None and (self.expires_at is None or now < self.expires_at)


class XAPIStatement(models.Model):
    """A stored xAPI statement. The actor is ALWAYS replaced by the study
    pseudonym before storage (privacy by design: the LRS never holds identity),
    so `raw` is the statement as stored, not as received."""

    SOURCE_PLATFORM = 'platform'
    SOURCE_PACKAGE = 'package'
    SOURCE_CHOICES = [(SOURCE_PLATFORM, _('Platform')), (SOURCE_PACKAGE, _('Exported package'))]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='statements')
    pseudonym = models.CharField(max_length=32, db_index=True)
    verb = models.CharField(max_length=300, db_index=True)
    object_id = models.CharField(max_length=500, db_index=True)
    registration = models.UUIDField(null=True, blank=True, db_index=True)
    timestamp = models.DateTimeField(db_index=True)
    stored = models.DateTimeField(auto_now_add=True, db_index=True)
    raw = models.JSONField()
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    credential = models.ForeignKey(LRSCredential, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    voided = models.BooleanField(default=False)

    class Meta:
        ordering = ['-stored']
        indexes = [models.Index(fields=['study', 'timestamp'])]


class DataExportLog(models.Model):
    """Every research data download — who, when, what."""

    study = models.ForeignKey(Study, on_delete=models.CASCADE, related_name='export_logs')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    contents = models.JSONField(default=dict)

    class Meta:
        ordering = ['-created_at']
