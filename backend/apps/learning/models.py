"""
Learners on the platform (V3 Fase 1B): groups of ADULT learners joined with a
code, lesson assignments, and attempts graded on the server.

Decision D-4: no minors for now — joining requires an adult confirmation and a
regular account. Group membership is teaching data (the teacher sees names);
research use of the same activity goes through apps.research consent instead.
"""

import secrets
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def _join_code():
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(6))


class LearningGroup(models.Model):
    KIND_COURSE = 'course'
    KIND_TEACHER_TRAINING = 'teacher_training'
    KIND_WORKSHOP = 'workshop'
    KIND_VISITORS = 'visitors'
    KIND_CHOICES = [
        (KIND_COURSE, _('University course')),
        (KIND_TEACHER_TRAINING, _('Teacher training')),
        (KIND_WORKSHOP, _('Workshop')),
        (KIND_VISITORS, _('Visitor group')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(_('title'), max_length=200)
    kind = models.CharField(_('kind'), max_length=30, choices=KIND_CHOICES, default=KIND_COURSE)
    city = models.ForeignKey('cities.City', on_delete=models.PROTECT, related_name='learning_groups')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='owned_groups')
    join_code = models.CharField(_('join code'), max_length=12, unique=True, default=_join_code)
    is_open = models.BooleanField(_('accepting new members'), default=True)
    expires_at = models.DateTimeField(_('join code expires'), null=True, blank=True)
    # A group can run inside a study: members are invited to its consent.
    study = models.ForeignKey(
        'research.Study', on_delete=models.SET_NULL, null=True, blank=True, related_name='learning_groups',
    )
    # The study arm this group belongs to (must be one of `study`'s).
    condition = models.ForeignKey(
        'research.StudyCondition', on_delete=models.SET_NULL, null=True, blank=True, related_name='groups',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

    def accepts_members(self, now=None):
        return self.is_open and (self.expires_at is None or (now or timezone.now()) < self.expires_at)


class Enrollment(models.Model):
    group = models.ForeignKey(LearningGroup, on_delete=models.CASCADE, related_name='enrollments')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='enrollments')
    adult_confirmed = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('group', 'user')]
        ordering = ['joined_at']


class Assignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.ForeignKey(LearningGroup, on_delete=models.CASCADE, related_name='assignments')
    lesson = models.ForeignKey('education.LessonPlan', on_delete=models.CASCADE, related_name='assignments')
    opens_at = models.DateTimeField(_('opens'), default=timezone.now)
    due_at = models.DateTimeField(_('due'), null=True, blank=True)
    # 0 = unlimited.
    max_attempts = models.PositiveIntegerField(_('max attempts'), default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-opens_at']

    def is_open(self, now=None):
        now = now or timezone.now()
        return now >= self.opens_at and (self.due_at is None or now <= self.due_at)


class Attempt(models.Model):
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_COMPLETED = 'completed'
    STATUS_CHOICES = [(STATUS_IN_PROGRESS, _('In progress')), (STATUS_COMPLETED, _('Completed'))]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lesson = models.ForeignKey('education.LessonPlan', on_delete=models.CASCADE, related_name='attempts')
    assignment = models.ForeignKey(
        Assignment, on_delete=models.CASCADE, null=True, blank=True, related_name='attempts',
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='attempts')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_IN_PROGRESS)
    completed_activities = models.JSONField(default=list, blank=True)
    score = models.FloatField(null=True, blank=True)
    max_score = models.FloatField(null=True, blank=True)
    # Answers still waiting for the teacher (ungraded short answers).
    pending_review = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']


class QuestionAnswer(models.Model):
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey('education.ActivityQuestion', on_delete=models.CASCADE, related_name='answers')
    response = models.JSONField(null=True)
    # None = waiting for the teacher.
    is_correct = models.BooleanField(null=True)
    points_awarded = models.FloatField(null=True, blank=True)
    teacher_feedback = models.TextField(blank=True)
    graded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    answered_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('attempt', 'question')]
