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


def active_consents(study):
    """Consent records that count: unrevoked, and not given through a
    quarantined package credential."""
    return ConsentRecord.objects.filter(study=study, revoked_at__isnull=True).exclude(credential__quarantined=True)


def included_pseudonyms(study):
    """Participants whose data the team may read or export."""
    return set(active_consents(study).values_list('pseudonym', flat=True))


def participations(user):
    """Active or closed studies where `user` still has an active consent:
    what "my studies" lists, so a participant can always withdraw/erase."""
    if not user or not user.is_authenticated:
        return []
    studies = Study.objects.filter(status__in=(Study.STATUS_ACTIVE, Study.STATUS_CLOSED)).prefetch_related('cities')
    return [s for s in studies if has_active_consent(s, user_pseudonym(s, user.id))]
