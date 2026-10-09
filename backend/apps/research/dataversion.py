"""A per-study data version for caches of derived study data (published
inquiry visualizations). Anything that changes WHO or WHAT a study's
aggregates include — a consent given or withdrawn, a quarantined package
credential, evidence reviewed, a response, a group moved between arms —
bumps it, so a withdrawn participant disappears from public charts at once
instead of after the cache TTL.

The version is a timestamp, not a counter: if the cache evicts it, the next
read starts a NEW version, so a stale entry can never be served again.
"""

import time

from django.core.cache import cache
from django.db.models.signals import post_delete, post_save


def _key(study_id):
    return f'research:data-version:{study_id}'


def version(study_id) -> int:
    value = cache.get(_key(study_id))
    if value is None:
        value = time.time_ns()
        cache.set(_key(study_id), value, None)
    return value


def bump(study_id) -> None:
    if study_id:
        cache.set(_key(study_id), time.time_ns(), None)


def _study_ids(instance):
    from apps.learning.models import Enrollment, LearningGroup

    from .models import (
        Campaign, ConsentRecord, FieldEvidence, Instrument, InstrumentResponse, LRSCredential, StudyCondition,
    )
    if isinstance(instance, (ConsentRecord, LRSCredential, Instrument, Campaign, StudyCondition)):
        return [instance.study_id]
    if isinstance(instance, FieldEvidence):
        return [instance.campaign.study_id]
    if isinstance(instance, InstrumentResponse):
        return [instance.instrument.study_id]
    if isinstance(instance, LearningGroup):
        return [instance.study_id]
    if isinstance(instance, Enrollment):
        return [instance.group.study_id]
    return []


def _changed(sender, instance, **kwargs):
    try:
        ids = _study_ids(instance)
    except Exception:  # noqa: BLE001 — a cascade delete may have removed the parent already
        return
    for study_id in ids:
        bump(study_id)


def connect():
    from apps.learning.models import Enrollment, LearningGroup

    from .models import (
        Campaign, ConsentRecord, FieldEvidence, Instrument, InstrumentResponse, LRSCredential, StudyCondition,
    )
    for model in (ConsentRecord, LRSCredential, FieldEvidence, InstrumentResponse, Instrument, Campaign,
                  StudyCondition, LearningGroup, Enrollment):
        post_save.connect(_changed, sender=model, dispatch_uid=f'dataversion-save-{model.__name__}')
        post_delete.connect(_changed, sender=model, dispatch_uid=f'dataversion-delete-{model.__name__}')
