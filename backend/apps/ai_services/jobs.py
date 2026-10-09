"""Background AI work, executed by `manage.py run_ai_worker` (V3 Fase 2).

Transcription runs LOCALLY (faster-whisper, when installed in the image):
audio never goes to the external provider. Only the transcript text is sent
to GLM to summarise it and pull out people, places and dates.
"""

from __future__ import annotations

import json
import logging
import re
import tempfile
import threading

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.heritage.models import MediaFile

from .assist_views import _render_prompt
from .availability import AIServiceUnavailable, CodedAPIException, require_ai_available
from .budget import AIBudgetExceeded, enforce_budget
from .governance import AICall
from .llm import LLMClient
from .models import AIJob

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 2


class TranscriptionUnavailable(Exception):
    pass


_model = None
_model_lock = threading.Lock()


def _whisper_model():
    """Loaded once per worker process (loading takes seconds and ~500 MB)."""
    global _model
    with _model_lock:
        if _model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:  # optional dependency (requirements/ai-worker.txt)
                raise TranscriptionUnavailable(
                    'Local transcription is not installed (build the image with WITH_TRANSCRIPTION=true).'
                ) from exc
            _model = WhisperModel(getattr(settings, 'TRANSCRIPTION_MODEL', 'small'), device='cpu',
                                  compute_type='int8')
        return _model


# Identifiers that must never leave the server in an oral-history transcript:
# e-mails, national ids (EC cédula/RUC, ES DNI/NIE) and phone numbers.
_REDACTIONS = (
    (re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+'), '[email]'),
    (re.compile(r'\b[XYZxyz][\s.-]?\d{7}[\s.-]?[A-Za-z]\b'), '[id]'),
    (re.compile(r'\b\d{8}[\s.-]?[A-Za-z]\b'), '[id]'),
    (re.compile(r'\b\d{9}-?\d(?:001)?\b'), '[id]'),
)
# Phone-like runs; only redacted with 9+ digits so dates ("12-05-1950") and
# years survive — they are the substance of an oral history.
_PHONE = re.compile(r'(?<![\w])\+?\d[\d\s().-]{7,}\d\b')


def _phone(match):
    return '[phone]' if sum(ch.isdigit() for ch in match.group()) >= 9 else match.group()


def redact(text: str) -> str:
    for pattern, label in _REDACTIONS:
        text = pattern.sub(label, text)
    return _PHONE.sub(_phone, text)


def transcribe_file(path: str, language: str | None) -> str:
    model = _whisper_model()
    segments, _info = model.transcribe(path, language=language or None, vad_filter=True)
    return ' '.join(segment.text.strip() for segment in segments).strip()


def summarise_transcript(job: AIJob, text: str) -> dict:
    config = require_ai_available().for_operation('transcript_summary')
    enforce_budget(user_id=job.user_id, config=config)  # the budget may have run out while queued
    call = AICall(user_id=job.user_id, city=job.city, operation='transcript_summary', config=config)
    city = job.city
    system = _render_prompt(config.prompts['transcript_summary'], variables={
        'city': getattr(city, 'name', ''), 'country': getattr(city, 'country_name', ''),
        'language': job.params.get('language') or getattr(city, 'default_language', 'es') or 'es',
    })
    try:
        completion = LLMClient(config).complete([
            {'role': 'system', 'content': system + '\n\nReturn ONLY valid JSON.'},
            {'role': 'user', 'content': redact(text)[:60000]},
        ], json_mode=True)
        call.add(completion.usage)
        data = json.loads(completion.content)
    except (CodedAPIException, ValueError) as exc:
        call.failed(exc)
        raise
    call.ok()
    return data if isinstance(data, dict) else {}


def process(job: AIJob) -> None:
    if job.kind != AIJob.KIND_TRANSCRIBE:
        raise ValueError(f'unknown job kind {job.kind}')
    media = MediaFile.objects.get(pk=job.params['media'])
    with media.file.open('rb') as fh, tempfile.NamedTemporaryFile(suffix='.' + media.file.name.rsplit('.', 1)[-1]) as tmp:
        tmp.write(fh.read())
        tmp.flush()
        text = transcribe_file(tmp.name, job.params.get('language') or None)
    # The transcript stays private to the job (its requester) until a curator
    # of the item's city publishes it onto the media (AIJobViewSet.publish).
    result = {'transcript': text}
    if text:
        try:
            result['summary'] = summarise_transcript(job, text)
        except (CodedAPIException, ValueError, AIBudgetExceeded) as exc:
            # The transcript is the valuable part; a failed summary is noted.
            result['summary_error'] = str(exc)
    job.result = result


def claim_next() -> AIJob | None:
    with transaction.atomic():
        job = (AIJob.objects.select_for_update(skip_locked=True)
               .filter(status=AIJob.STATUS_QUEUED).order_by('created_at').first())
        if job is None:
            return None
        job.status, job.started_at, job.attempts = AIJob.STATUS_RUNNING, timezone.now(), job.attempts + 1
        job.save(update_fields=['status', 'started_at', 'attempts'])
        return job


def run_one() -> bool:
    job = claim_next()
    if job is None:
        return False
    try:
        process(job)
        job.status, job.error = AIJob.STATUS_DONE, ''
    except TranscriptionUnavailable as exc:
        job.status, job.error = AIJob.STATUS_FAILED, str(exc)
    except Exception as exc:  # noqa: BLE001 — one bad job must not stop the worker
        logger.exception('AI job %s failed', job.pk)
        retry = job.attempts < MAX_ATTEMPTS and not isinstance(exc, (MediaFile.DoesNotExist, AIServiceUnavailable))
        job.status = AIJob.STATUS_QUEUED if retry else AIJob.STATUS_FAILED
        job.error = str(exc)[:2000]
    job.finished_at = timezone.now() if job.status != AIJob.STATUS_QUEUED else None
    job.save(update_fields=['status', 'error', 'result', 'finished_at'])
    return True


def requeue_stale(minutes: int = 30) -> int:
    """Jobs left 'running' by a crashed worker go back to the queue."""
    cutoff = timezone.now() - timezone.timedelta(minutes=minutes)
    stale = AIJob.objects.filter(status=AIJob.STATUS_RUNNING, started_at__lt=cutoff)
    # A job that crashes the worker every time must not loop forever.
    stale.filter(attempts__gte=MAX_ATTEMPTS).update(
        status=AIJob.STATUS_FAILED, error='Worker stopped while processing (gave up).', finished_at=timezone.now())
    return stale.filter(attempts__lt=MAX_ATTEMPTS).update(status=AIJob.STATUS_QUEUED)
