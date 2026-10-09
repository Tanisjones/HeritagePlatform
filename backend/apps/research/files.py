"""Private research files: conversion from the public upload, signed URLs.

Participants upload through the normal media endpoint (so the capture UI and
the offline outbox stay the same). On submission the file is copied —
metadata-free — into private storage and the public MediaFile is deleted, so
evidence never stays in the public library. Reading goes through a signed,
expiring URL issued only to people allowed to see that evidence.
"""

from pathlib import Path

from django.core import signing
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse

from apps.heritage.imaging import strip_image_metadata

from .models import EvidenceFile

URL_MAX_AGE_SECONDS = 15 * 60
_SIGNER = signing.TimestampSigner(salt='research.evidence-file')


def attach_uploads(evidence, media_files):
    """Move `media_files` (the participant's own MediaFiles) into private
    EvidenceFiles of `evidence`, then delete the public copies."""
    for media in media_files:
        with media.file.open('rb') as fh:
            content = ContentFile(fh.read(), name=Path(media.file.name).name)
        if media.file_type == 'image':
            content = strip_image_metadata(content) or content
        EvidenceFile.objects.create(
            evidence=evidence, file=content, file_type=media.file_type,
            mime_type=media.mime_type or '', size=content.size,
        )
        media.file.delete(save=False)
        media.delete()


def signed_url(request, evidence_file):
    token = _SIGNER.sign(str(evidence_file.pk))
    path = reverse('research-evidence-file', kwargs={'pk': evidence_file.pk})
    url = f'{path}?t={token}'
    return request.build_absolute_uri(url) if request is not None else url


def verify(pk, token):
    try:
        return _SIGNER.unsign(token or '', max_age=URL_MAX_AGE_SECONDS) == str(pk)
    except signing.BadSignature:
        return False


@receiver(post_delete, sender=EvidenceFile)
def _delete_stored_file(sender, instance, **kwargs):
    # Erasure must remove the bytes, not just the row — once the deletion is
    # committed (a rolled-back erasure must not leave rows without files).
    if instance.file:
        storage, name = instance.file.storage, instance.file.name
        transaction.on_commit(lambda: storage.delete(name))
