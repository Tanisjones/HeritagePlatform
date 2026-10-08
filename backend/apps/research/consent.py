"""Consent rules — the gate in front of every research write."""

from .models import ConsentRecord, Study
from .pseudonyms import user_pseudonym


def has_active_consent(study, pseudonym):
    return ConsentRecord.objects.filter(
        study=study, pseudonym=pseudonym, revoked_at__isnull=True,
    ).exists()


def user_has_active_consent(study, user):
    return bool(user and user.is_authenticated) and has_active_consent(study, user_pseudonym(study, user.id))


def consenting_studies(user, city=None):
    """Active studies `user` currently participates in (optionally only those
    covering `city`)."""
    if not user or not user.is_authenticated:
        return []
    studies = Study.objects.filter(status=Study.STATUS_ACTIVE).prefetch_related('cities')
    if city is not None:
        studies = studies.filter(cities=city)
    return [s for s in studies.distinct() if has_active_consent(s, user_pseudonym(s, user.id))]
