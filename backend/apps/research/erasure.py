"""Erasing a participant's research data (withdrawal with deletion, account
deletion). Statements, questionnaire answers and field evidence of that
pseudonym in that study; evidence files' bytes go with them."""

from django.db import transaction

from .models import FieldEvidence, InstrumentResponse, XAPIStatement


def delete_file_on_commit(field_file):
    """Remove a file's bytes once the surrounding transaction commits."""
    if field_file:
        storage, name = field_file.storage, field_file.name
        transaction.on_commit(lambda: storage.delete(name))


def erase_participant(study, pseudonym) -> dict:
    deleted = {
        'statements': XAPIStatement.objects.filter(study=study, pseudonym=pseudonym).delete()[0],
        'responses': InstrumentResponse.objects.filter(instrument__study=study, pseudonym=pseudonym).delete()[0],
    }
    evidence = FieldEvidence.objects.filter(campaign__study=study, pseudonym=pseudonym)
    # Legacy evidence may still reference public MediaFiles: erase them too
    # (bytes included) — never leave them orphaned/public.
    for item in evidence.prefetch_related('media'):
        for media in item.media.all():
            delete_file_on_commit(media.file)
            media.delete()
    deleted['evidence'] = evidence.count()
    evidence.delete()  # cascades to EvidenceFile, whose signal removes the bytes
    return deleted
