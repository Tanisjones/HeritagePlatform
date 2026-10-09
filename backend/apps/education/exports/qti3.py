"""
IMS QTI 3.0 export (V3 Fase 4): items, an assessment test and an IMS CP
manifest, as one ZIP.

Layout::

    imsmanifest.xml           QTI 3 content package (IMS CP 1.2 profile)
    items/item_001.xml …      one qti-assessment-item per question
    test.xml                  qti-assessment-test (one section per activity)
    attribution.html          credits / licence / sources / AI provenance

Mapping:

- ``single_choice``   → ``qti-choice-interaction`` max-choices="1",
  cardinality single.
- ``multiple_choice`` → ``qti-choice-interaction`` max-choices="0",
  cardinality multiple; all-or-nothing (``qti-match`` against the correct
  set), the same rule the platform grades with.
- ``true_false``      → a two-option choice interaction (``true``/``false``).
- ``short_answer``    → inline ``qti-text-entry-interaction`` with a
  case-insensitive ``qti-mapping`` (expected answer → the question's points)
  and ``qti-map-response`` processing. With no expected answer the item uses
  ``qti-extended-text-interaction`` and omits response processing (manual
  scoring).

Response processing is written out explicitly (not by template) so every
item also sets ``FEEDBACK`` and shows the author's feedback as a
``qti-modal-feedback`` after the attempt. Choice ids are made NCName-safe
(they are free text in the database).
"""

from __future__ import annotations

import io
import zipfile
from xml.etree import ElementTree as ET

from ..scorm import _pretty_xml, _slugify_filename
from .common import (
    attribution_html, file_slug, flat_questions, normalise_question, one_line, plain_title, safe_identifier,
    xml_safe,
)

QTI3_NS = 'http://www.imsglobal.org/xsd/imsqtiasi_v3p0'
QTI3_XSD = 'https://purl.imsglobal.org/spec/qti/v3p0/schema/xsd/imsqti_asiv3p0_v1p0.xsd'
QTI3_CP_NS = 'http://www.imsglobal.org/xsd/qti/qtiv3p0/imscp_v1p1'
QTI3_CP_XSD = 'https://purl.imsglobal.org/spec/qti/v3p0/schema/xsd/imsqtiv3p0_imscpv1p2_v1p0.xsd'
_XSI = 'http://www.w3.org/2001/XMLSchema-instance'
_XML_LANG = '{http://www.w3.org/XML/1998/namespace}lang'
ITEM_TYPE = 'imsqti_item_xmlv3p0'
TEST_TYPE = 'imsqti_test_xmlv3p0'


def _q(tag):
    return f'{{{QTI3_NS}}}{tag}'


def _sub(parent, tag, attrs=None, text=None):
    node = ET.SubElement(parent, _q(tag), attrs or {})
    if text is not None:
        node.text = text
    return node


def _set_outcome(parent, identifier, base_type, value):
    node = _sub(parent, 'qti-set-outcome-value', {'identifier': identifier})
    _sub(node, 'qti-base-value', {'base-type': base_type}, str(value))
    return node


def build_item_xml(question, identifier: str, *, lang='es') -> str:
    """One ``qti-assessment-item`` for a question (model or dict)."""
    ET.register_namespace('', QTI3_NS)
    ET.register_namespace('xsi', _XSI)
    q = normalise_question(question)  # idempotent on already-normalised dicts
    qtype = q['question_type']
    points = q['points']
    item = ET.Element(_q('qti-assessment-item'), {
        f'{{{_XSI}}}schemaLocation': f'{QTI3_NS} {QTI3_XSD}',
        'identifier': identifier,
        'title': plain_title(q['prompt'], 60) or 'Pregunta',
        'adaptive': 'false', 'time-dependent': 'false', _XML_LANG: lang,
    })

    open_ended = qtype == 'short_answer' and not q['correct_response']
    choice_ids = []
    if qtype in ('single_choice', 'multiple_choice'):
        taken = set()
        choice_ids = [(safe_identifier(c['id'], f'CHOICE_{i}', taken), c) for i, c in enumerate(q['choices'], 1)]
        if not choice_ids:
            choice_ids = [('CHOICE_1', {'id': 'CHOICE_1', 'text': '(sin opciones)', 'correct': False})]
        correct = [cid for cid, c in choice_ids if c['correct']]
        rd = _sub(item, 'qti-response-declaration', {
            'identifier': 'RESPONSE', 'cardinality': 'multiple' if qtype == 'multiple_choice' else 'single',
            'base-type': 'identifier'})
    elif qtype == 'true_false':
        choice_ids = [('true', {'text': 'Verdadero'}), ('false', {'text': 'Falso'})]
        correct = ['true' if q.get('truth') else 'false']
        rd = _sub(item, 'qti-response-declaration', {
            'identifier': 'RESPONSE', 'cardinality': 'single', 'base-type': 'identifier'})
    else:
        correct = [q['correct_response']] if q['correct_response'] else []
        rd = _sub(item, 'qti-response-declaration', {
            'identifier': 'RESPONSE', 'cardinality': 'single', 'base-type': 'string'})
    if correct:
        cr = _sub(rd, 'qti-correct-response')
        for value in correct:
            _sub(cr, 'qti-value', text=value)
    if qtype == 'short_answer' and correct:
        mapping = _sub(rd, 'qti-mapping', {'default-value': '0', 'lower-bound': '0', 'upper-bound': str(points)})
        _sub(mapping, 'qti-map-entry', {'map-key': q['correct_response'], 'mapped-value': str(points),
                                        'case-sensitive': 'false'})

    score = _sub(item, 'qti-outcome-declaration', {'identifier': 'SCORE', 'cardinality': 'single', 'base-type': 'float'})
    _sub(_sub(score, 'qti-default-value'), 'qti-value', text='0')
    maxscore = _sub(item, 'qti-outcome-declaration', {
        'identifier': 'MAXSCORE', 'cardinality': 'single', 'base-type': 'float'})
    _sub(_sub(maxscore, 'qti-default-value'), 'qti-value', text=str(points))
    if q['feedback']:
        _sub(item, 'qti-outcome-declaration', {'identifier': 'FEEDBACK', 'cardinality': 'single',
                                               'base-type': 'identifier'})

    body = _sub(item, 'qti-item-body')
    if choice_ids:
        interaction = _sub(body, 'qti-choice-interaction', {
            'response-identifier': 'RESPONSE', 'shuffle': 'false',
            'max-choices': '0' if qtype == 'multiple_choice' else '1'})
        _sub(interaction, 'qti-prompt', text=q['prompt'])
        for cid, choice in choice_ids:
            _sub(interaction, 'qti-simple-choice', {'identifier': cid}, choice['text'])
    elif open_ended:
        interaction = _sub(body, 'qti-extended-text-interaction', {
            'response-identifier': 'RESPONSE', 'expected-lines': '5'})
        _sub(interaction, 'qti-prompt', text=q['prompt'])
    else:
        _sub(body, 'p', text=q['prompt'])
        para = _sub(body, 'p')
        _sub(para, 'qti-text-entry-interaction', {
            'response-identifier': 'RESPONSE', 'expected-length': str(max(len(q['correct_response']) + 5, 15))})

    if not open_ended:
        rp = _sub(item, 'qti-response-processing')
        if qtype == 'short_answer':
            node = _sub(rp, 'qti-set-outcome-value', {'identifier': 'SCORE'})
            _sub(node, 'qti-map-response', {'identifier': 'RESPONSE'})
        elif correct:
            cond = _sub(rp, 'qti-response-condition')
            if_ = _sub(cond, 'qti-response-if')
            match = _sub(if_, 'qti-match')
            _sub(match, 'qti-variable', {'identifier': 'RESPONSE'})
            _sub(match, 'qti-correct', {'identifier': 'RESPONSE'})
            _set_outcome(if_, 'SCORE', 'float', points)
            _set_outcome(_sub(cond, 'qti-response-else'), 'SCORE', 'float', 0)
        if q['feedback']:
            _set_outcome(rp, 'FEEDBACK', 'identifier', 'FEEDBACK_GENERAL')
    if q['feedback']:
        modal = _sub(item, 'qti-modal-feedback', {
            'outcome-identifier': 'FEEDBACK', 'identifier': 'FEEDBACK_GENERAL', 'show-hide': 'show'})
        _sub(_sub(modal, 'qti-content-body'), 'p', text=q['feedback'])
    return _pretty_xml(item)


def build_test_xml(identifier: str, title: str, sections, *, lang='es') -> str:
    """``sections`` = [(section_id, title, [(item_id, href), …]), …]."""
    ET.register_namespace('', QTI3_NS)
    ET.register_namespace('xsi', _XSI)
    test = ET.Element(_q('qti-assessment-test'), {
        f'{{{_XSI}}}schemaLocation': f'{QTI3_NS} {QTI3_XSD}',
        'identifier': identifier, 'title': one_line(title) or 'Cuestionario', _XML_LANG: lang,
    })
    _sub(test, 'qti-outcome-declaration', {'identifier': 'SCORE', 'cardinality': 'single', 'base-type': 'float'})
    _sub(test, 'qti-outcome-declaration', {'identifier': 'MAXSCORE', 'cardinality': 'single', 'base-type': 'float'})
    part = _sub(test, 'qti-test-part', {'identifier': 'PART-1', 'navigation-mode': 'nonlinear',
                                        'submission-mode': 'individual'})
    for section_id, section_title, refs in sections:
        section = _sub(part, 'qti-assessment-section', {
            'identifier': section_id, 'title': one_line(section_title) or 'Sección', 'visible': 'true'})
        for item_id, href in refs:
            _sub(section, 'qti-assessment-item-ref', {'identifier': item_id, 'href': href})
    op = _sub(test, 'qti-outcome-processing')
    for outcome in ('SCORE', 'MAXSCORE'):
        node = _sub(op, 'qti-set-outcome-value', {'identifier': outcome})
        _sub(_sub(node, 'qti-sum'), 'qti-test-variables', {'variable-identifier': outcome})
    return _pretty_xml(test)


def build_manifest_xml(package_id: str, title: str, items, test=None, extra_files=()) -> str:
    """QTI 3 content package manifest. ``items`` = [(id, href)], ``test`` =
    (id, href) or None, ``extra_files`` = [(id, href)] webcontent."""
    ET.register_namespace('', QTI3_CP_NS)
    ET.register_namespace('xsi', _XSI)

    def cp(tag):
        return f'{{{QTI3_CP_NS}}}{tag}'

    manifest = ET.Element(cp('manifest'), {
        'identifier': package_id,
        f'{{{_XSI}}}schemaLocation': f'{QTI3_CP_NS} {QTI3_CP_XSD}',
    })
    metadata = ET.SubElement(manifest, cp('metadata'))
    ET.SubElement(metadata, cp('schema')).text = 'QTI Package'
    ET.SubElement(metadata, cp('schemaversion')).text = '3.0.0'
    ET.SubElement(manifest, cp('organizations'))
    resources = ET.SubElement(manifest, cp('resources'))
    for res_id, href in items:
        res = ET.SubElement(resources, cp('resource'), {'identifier': res_id, 'type': ITEM_TYPE, 'href': href})
        ET.SubElement(res, cp('file'), {'href': href})
    if test is not None:
        test_id, test_href = test
        res = ET.SubElement(resources, cp('resource'), {'identifier': test_id, 'type': TEST_TYPE, 'href': test_href})
        ET.SubElement(res, cp('file'), {'href': test_href})
        for res_id, _href in items:
            ET.SubElement(res, cp('dependency'), {'identifierref': res_id})
    for res_id, href in extra_files:
        res = ET.SubElement(resources, cp('resource'), {'identifier': res_id, 'type': 'webcontent', 'href': href})
        ET.SubElement(res, cp('file'), {'href': href})
    return _pretty_xml(manifest)


def _attribution_page(title, attribution) -> str:
    import html as _html
    body = attribution_html(attribution) if attribution else ''
    return xml_safe(
        '<!DOCTYPE html>\n<html lang="es"><head><meta charset="utf-8">'
        f'<title>Créditos · {_html.escape(title)}</title></head><body>'
        f'<h1>Créditos</h1>{body}</body></html>'
    )


def build_qti3_zip(*, title: str, groups, identifier: str, attribution=None, lang='es'):
    """Build the QTI 3.0 package. ``groups`` = [{activity_title, questions}]
    (questions as dicts from ``plan_questions`` or raw models/dicts).
    Returns (BytesIO, filename)."""
    safe_title = title or 'Cuestionario'
    base = _slugify_filename(safe_title, fallback='assessment')
    package_id = f'QTI3-{_slugify_filename(str(identifier), fallback=base)}'
    out = io.BytesIO()
    items, sections, n = [], [], 0
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        for s_idx, group in enumerate(groups, start=1):
            refs = []
            for question in group['questions']:
                n += 1
                item_id, href = f'ITEM-{n:03d}', f'items/item_{n:03d}.xml'
                zf.writestr(href, build_item_xml(question, item_id, lang=lang))
                items.append((item_id, href))
                refs.append((item_id, href))
            sections.append((f'SECTION-{s_idx}', group.get('activity_title') or safe_title, refs))
        zf.writestr('test.xml', build_test_xml(f'TEST-{package_id}', safe_title, sections, lang=lang))
        extra = []
        if attribution is not None:
            zf.writestr('attribution.html', _attribution_page(safe_title, attribution))
            extra.append(('RES-ATTRIBUTION', 'attribution.html'))
        zf.writestr('imsmanifest.xml', build_manifest_xml(package_id, safe_title, items,
                                                          test=('TEST', 'test.xml'), extra_files=extra))
    out.seek(0)
    return out, f'{file_slug(safe_title, "cuestionario")}-qti30.zip'


__all__ = ['build_item_xml', 'build_test_xml', 'build_manifest_xml', 'build_qti3_zip', 'flat_questions']
