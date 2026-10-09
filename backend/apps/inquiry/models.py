"""
Inquiry (V3 Fase 3, E1): research questions, saved visualizations and data
stories. A question frames the inquiry; visualizations are declarative specs
over the catalogue (see engine.py) — never stored data, always recomputed —
and a data story narrates them and can become a learning unit.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

VISIBILITY_PRIVATE = 'private'
VISIBILITY_GROUP = 'group'
VISIBILITY_PUBLIC = 'public'
VISIBILITY_CHOICES = [
    (VISIBILITY_PRIVATE, _('Only me')),
    (VISIBILITY_GROUP, _('My group')),
    (VISIBILITY_PUBLIC, _('Public')),
]


class ResearchQuestion(models.Model):
    STATUS_OPEN = 'open'
    STATUS_ANSWERED = 'answered'
    STATUS_ARCHIVED = 'archived'
    STATUS_CHOICES = [(STATUS_OPEN, _('Open')), (STATUS_ANSWERED, _('Answered')), (STATUS_ARCHIVED, _('Archived'))]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    city = models.ForeignKey('cities.City', on_delete=models.PROTECT, related_name='research_questions')
    # Comparative questions span cities (Riobamba vs Tarragona).
    compare_cities = models.ManyToManyField('cities.City', blank=True, related_name='+')
    title = models.CharField(_('question'), max_length=300)
    description = models.TextField(_('description'), blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='research_questions')
    group = models.ForeignKey('learning.LearningGroup', on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='research_questions')
    status = models.CharField(_('status'), max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    visibility = models.CharField(_('visibility'), max_length=20, choices=VISIBILITY_CHOICES,
                                  default=VISIBILITY_PRIVATE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return self.title


class Visualization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    city = models.ForeignKey('cities.City', on_delete=models.PROTECT, related_name='visualizations')
    question = models.ForeignKey(ResearchQuestion, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='visualizations')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='visualizations')
    title = models.CharField(_('title'), max_length=200)
    description = models.TextField(_('reading / interpretation'), blank=True)
    spec = models.JSONField(_('specification'))
    visibility = models.CharField(_('visibility'), max_length=20, choices=VISIBILITY_CHOICES,
                                  default=VISIBILITY_PRIVATE)
    # Study-sourced: who (a study lead) cleared it for publication. Without
    # it a study visualization never leaves the team.
    publication_approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                                blank=True, related_name='+')
    ai_assisted = models.BooleanField(_('AI-assisted'), default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return self.title

    @property
    def is_study_data(self):
        return bool((self.spec or {}).get('study'))


class DataStory(models.Model):
    STATUS_DRAFT = 'draft'
    STATUS_PUBLISHED = 'published'
    STATUS_CHOICES = [(STATUS_DRAFT, _('Draft')), (STATUS_PUBLISHED, _('Published'))]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    city = models.ForeignKey('cities.City', on_delete=models.PROTECT, related_name='data_stories')
    question = models.ForeignKey(ResearchQuestion, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='stories')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='data_stories')
    title = models.CharField(_('title'), max_length=200)
    summary = models.TextField(_('summary'), blank=True)
    # [{"type": "text", "html": "…"} | {"type": "viz", "visualization": "<uuid>", "caption": "…"}]
    blocks = models.JSONField(_('blocks'), default=list)
    status = models.CharField(_('status'), max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    license = models.CharField(_('license'), max_length=50, default='CC-BY-4.0')
    published_at = models.DateTimeField(null=True, blank=True)
    lesson = models.ForeignKey('education.LessonPlan', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='+', help_text=_('Learning unit generated from this story'))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name_plural = 'data stories'

    def __str__(self):
        return self.title

    def publish(self):
        self.status, self.published_at = self.STATUS_PUBLISHED, self.published_at or timezone.now()
