"""
Pseudonymised research data export (one ZIP per study).

Only participants with an active (unrevoked) consent are included. Rows carry
the study pseudonym, never user ids, names or e-mails. A codebook documents
every column, and the xAPI profile documents the statement vocabulary.
"""

import csv
import io
import json
import zipfile

from django.utils import timezone

from . import xapi_profile
from .consent import active_consents
from .models import FieldEvidence, InstrumentItem, XAPIStatement


def _csv_bytes(header, rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    # BOM so spreadsheet apps open UTF-8 (accents) correctly.
    return ('﻿' + buf.getvalue()).encode('utf-8')


def _cell(value):
    if isinstance(value, list):
        return ';'.join(str(v) for v in value)
    return '' if value is None else value


def _is_correct(item, value):
    expected = item.correct
    if item.item_type == InstrumentItem.TYPE_MULTIPLE:
        return sorted(str(v) for v in (value or [])) == sorted(str(v) for v in (expected or []))
    return str(value) == str(expected)


# Decimal places kept for evidence coordinates by default (~110 m): exact
# points per pseudonym (e.g. near a home) are re-identifying.
DEFAULT_COORDINATE_DECIMALS = 3


def _coord(value, decimals):
    return '' if value is None else round(value, decimals) if decimals is not None else value


def build_study_export(study, *, coordinate_decimals=DEFAULT_COORDINATE_DECIMALS):
    """Return (zip BytesIO, filename, contents summary). `coordinate_decimals`
    None keeps exact evidence coordinates (lead's explicit choice)."""
    active = active_consents(study).select_related('consent_form')
    consent_by_pseudonym = {}
    for record in active.order_by('accepted_at'):
        consent_by_pseudonym[record.pseudonym] = record  # latest version wins
    included = set(consent_by_pseudonym)

    files, summary, codebook = {}, {}, {'study': study.title, 'variables': {}}

    files['participants.csv'] = _csv_bytes(
        ['pseudonym', 'consent_version', 'accepted_at', 'source', 'adult_confirmed'],
        [[p, r.consent_form.version, r.accepted_at.isoformat(), r.source, r.adult_confirmed]
         for p, r in sorted(consent_by_pseudonym.items())],
    )
    summary['participants'] = len(included)
    codebook['variables']['participants.csv'] = {
        'pseudonym': 'Per-study pseudonym (HMAC); stable within this study only',
        'consent_version': 'Consent form version accepted',
        'accepted_at': 'When consent was given (UTC)',
        'source': 'platform = signed in on the platform; package = exported SCORM/cmi5 package',
        'adult_confirmed': 'Participant confirmed being an adult',
    }

    for instrument in study.instruments.prefetch_related('items'):
        items = list(instrument.items.all())
        scored = [i for i in items if i.correct is not None]
        header = ['pseudonym', 'submitted_at'] + [i.code for i in items]
        if scored:
            header += [f'{i.code}__correct' for i in scored] + ['score', 'max_score']
        rows = []
        for response in instrument.responses.filter(pseudonym__in=included).order_by('submitted_at'):
            answers = response.answers or {}
            row = [response.pseudonym, response.submitted_at.isoformat()] + [_cell(answers.get(i.code)) for i in items]
            if scored:
                marks = [int(i.code in answers and _is_correct(i, answers[i.code])) for i in scored]
                row += marks + [sum(marks), len(scored)]
            rows.append(row)
        name = f'instrument_{instrument.code}.csv'
        files[name] = _csv_bytes(header, rows)
        summary[name] = len(rows)
        codebook['variables'][name] = {
            'instrument': {'title': instrument.title, 'kind': instrument.kind},
            **{
                i.code: {
                    'prompt': i.prompt, 'type': i.item_type, 'options': i.options or None,
                    'scale': i.scale or None, 'correct': i.correct,
                }
                for i in items
            },
        }

    evidence = (
        FieldEvidence.objects.filter(campaign__study=study, pseudonym__in=included)
        .select_related('campaign').prefetch_related('files').order_by('created_at')
    )
    form_codes = sorted({f['code'] for c in study.campaigns.all() for f in (c.observation_form or [])})
    files['evidence.csv'] = _csv_bytes(
        ['id', 'campaign', 'pseudonym', 'created_at', 'lat', 'lng', 'accuracy_m', 'review_status',
         'note', 'media_count'] + [f'obs_{code}' for code in form_codes],
        [[e.id, e.campaign.title, e.pseudonym, e.created_at.isoformat(),
          _coord(e.location.y if e.location else None, coordinate_decimals),
          _coord(e.location.x if e.location else None, coordinate_decimals),
          _cell(e.location_accuracy_m), e.review_status, e.note, e.files.count()]
         + [_cell((e.observations or {}).get(code)) for code in form_codes]
         for e in evidence],
    )
    summary['evidence.csv'] = evidence.count()
    codebook['variables']['evidence.csv'] = {
        f'obs_{f["code"]}': {'campaign': c.title, 'label': f['label'], 'type': f['type'],
                             'options': f.get('options')}
        for c in study.campaigns.all() for f in (c.observation_form or [])
    }

    statements = (
        XAPIStatement.objects.filter(study=study, voided=False, pseudonym__in=included)
        .exclude(credential__quarantined=True).order_by('timestamp')
    )
    files['statements.jsonl'] = ''.join(
        json.dumps(s.raw, ensure_ascii=False) + '\n' for s in statements.iterator()
    ).encode('utf-8')
    summary['statements.jsonl'] = statements.count()
    codebook['xapi_profile'] = {
        'verbs': {k: {'iri': iri, 'meaning': meaning} for k, (iri, meaning) in xapi_profile.VERBS.items()},
        'activity_types': xapi_profile.ACTIVITY_TYPES,
        'extensions': {k: {'iri': iri, 'meaning': m} for k, (iri, m) in xapi_profile.EXTENSIONS.items()},
    }

    files['codebook.json'] = json.dumps(codebook, ensure_ascii=False, indent=2, default=str).encode('utf-8')
    exported_at = timezone.now()
    files['README.txt'] = (
        f'{study.title}\n'
        f'Research question: {study.research_question}\n'
        f'Exported: {exported_at.isoformat()}\n\n'
        'Only participants with an active consent are included; revoked consents\n'
        'are excluded. Participants are identified by a per-study pseudonym that\n'
        'cannot be reversed without the study key, which is never exported.\n'
        'See codebook.json for every column and the xAPI vocabulary.\n'
        + (f'Evidence coordinates are rounded to {coordinate_decimals} decimals.\n'
           if coordinate_decimals is not None else 'Evidence coordinates are exact (requested by the lead).\n')
    ).encode('utf-8')

    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    out.seek(0)
    filename = f'study-{str(study.pk)[:8]}-{exported_at:%Y%m%d-%H%M}.zip'
    return out, filename, summary
