"""Erasing a participant's research data (withdrawal with deletion, account
deletion). Statements, questionnaire answers and field evidence of that
pseudonym in that study; evidence files' bytes go with them."""

from .models import FieldEvidence, InstrumentResponse, XAPIStatement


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
            media.file.delete(save=False)
            media.delete()
    deleted['evidence'] = evidence.count()
    evidence.delete()  # cascades to EvidenceFile, whose signal removes the bytes
    return deleted
