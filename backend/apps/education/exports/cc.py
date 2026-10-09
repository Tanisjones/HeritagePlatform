"""
IMS Common Cartridge 1.3 export of a whole unit (V3 Fase 4).

Layout of the ``.imscc`` (a ZIP)::

    imsmanifest.xml                      CC 1.3 manifest (+ inline LOM)
    web_resources/actividad-01.html …    one webcontent page per activity
    web_resources/creditos.html          attribution page
    web_resources/media/…                bundled heritage images (shared resource)
    web_resources/metadata/lom.xml       full IEEE LOM of the unit
    assessments/quiz-01/assessment.xml … one CC assessment per activity with questions

The organization is a rooted hierarchy: under the root, ONE item per activity
(→ its page), immediately followed by that activity's quiz item when it has
questions, and finally the credits page.

Pages are built from ``player.unit_data`` (the same content the hp-player
bundles: bound heritage item text + image, visualization snapshot as a table,
campaign link). Activity instructions are stored sanitized, but they are run
through :func:`apps.education.sanitize.sanitize_html` again here — a package
leaves the platform and is rendered by someone else's LMS. Every other text
is HTML-escaped.

Quizzes use the QTI 1.2 CC profile (``imsqti_xmlv1p2/imscc_xmlv1p3/assessment``):
single_choice → ``cc.multiple_choice.v0p1``, multiple_choice →
``cc.multiple_response.v0p1`` (all-or-nothing, like the platform), true_false
→ ``cc.true_false.v0p1``, short_answer → ``cc.fib.v0p1`` (case-insensitive
match on the expected answer); a short answer with NO expected answer becomes
``cc.essay.v0p1`` (manual grading) since a fill-in-the-blank needs a key.
"""

from __future__ import annotations

import html
import shutil
import tempfile
import zipfile
from xml.etree import ElementTree as ET

from ..player import _lom_for_plan, unit_data
from ..sanitize import sanitize_html
from ..scorm import _pretty_xml, build_ieee_lom_xml
from .common import attribution_html, file_slug, one_line, plain_title, text_to_html, xml_safe

CC_NS = 'http://www.imsglobal.org/xsd/imsccv1p3/imscp_v1p1'
CC_LOM_MANIFEST_NS = 'http://ltsc.ieee.org/xsd/imsccv1p3/LOM/manifest'
CC_LOM_RESOURCE_NS = 'http://ltsc.ieee.org/xsd/imsccv1p3/LOM/resource'
CC_QTI_NS = 'http://www.imsglobal.org/xsd/ims_qtiasiv1p2'
_XSI = 'http://www.w3.org/2001/XMLSchema-instance'
_LOM_NS = 'http://ltsc.ieee.org/xsd/LOM'
ASSESSMENT_TYPE = 'imsqti_xmlv1p2/imscc_xmlv1p3/assessment'
SCHEMA_LOCATION = ' '.join([
    CC_NS, 'http://www.imsglobal.org/profile/cc/ccv1p3/ccv1p3_imscp_v1p2_v1p0.xsd',
    CC_LOM_MANIFEST_NS, 'http://www.imsglobal.org/profile/cc/ccv1p3/LOM/ccv1p3_lommanifest_v1p0.xsd',
])
CC_PROFILES = {
    'single_choice': 'cc.multiple_choice.v0p1',
    'multiple_choice': 'cc.multiple_response.v0p1',
    'true_false': 'cc.true_false.v0p1',
    'short_answer': 'cc.fib.v0p1',
}

_KIND_LABELS = {'content': 'Contenido', 'quiz': 'Cuestionario', 'field_task': 'Tarea de campo',
                'discussion': 'Debate / reflexión'}
_PAGE_CSS = (
    'body{font-family:system-ui,sans-serif;line-height:1.5;max-width:46rem;margin:1.5rem auto;padding:0 1rem;'
    'color:#1f2937}h1{color:#b55a3a}img{max-width:100%;height:auto}table{border-collapse:collapse}'
    'th,td{border:1px solid #ddd;padding:.25rem .5rem;text-align:left}.meta,footer{color:#6b7280;'
    'font-size:.9rem}footer{margin-top:2rem;border-top:1px solid #eee;padding-top:.5rem}'
)


# ---- HTML pages -------------------------------------------------------------

def _page(title, body, lang='es') -> str:
    e = html.escape
    return xml_safe(
        f'<!DOCTYPE html>\n<html lang="{e(lang)}">\n<head>\n<meta charset="utf-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{e(title)}</title>\n<style>{_PAGE_CSS}</style>\n</head>\n<body>\n{body}\n</body>\n</html>\n'
    )


def _viz_html(viz: dict) -> str:
    e = html.escape
    parts = [f'<section class="hp-viz"><h2>{e(viz.get("title") or "Visualización")}</h2>']
    if viz.get('description'):
        parts.append(f'<p>{text_to_html(viz["description"])}</p>')
    if viz.get('unavailable'):
        parts.append('<p class="meta">Esta visualización no está disponible fuera de la plataforma.</p>')
    elif viz.get('rows'):
        head = ''.join(f'<th scope="col">{e(str(c))}</th>' for c in viz.get('columns') or [])
        body = ''.join('<tr>' + ''.join(f'<td>{e(str(c))}</td>' for c in row) + '</tr>' for row in viz['rows'])
        parts.append(f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>')
    elif viz.get('count') is not None:
        parts.append(f'<p>{e(str(viz["count"]))} elementos</p>')
    for note in viz.get('notes') or []:
        parts.append(f'<p class="meta">{e(str(note))}</p>')
    if viz.get('platform_url'):
        parts.append(f'<p><a href="{e(viz["platform_url"])}">Abrir la visualización interactiva</a></p>')
    parts.append('</section>')
    return ''.join(parts)


def activity_page(index, activity, *, image_href=None, n_questions=0, footer='', lang='es') -> str:
    e = html.escape
    meta = [_KIND_LABELS.get(activity.get('kind'), '')]
    if activity.get('duration_minutes'):
        meta.append(f'{activity["duration_minutes"]} min')
    body = [f'<h1>{index}. {e(activity["title"])}</h1>']
    meta = [m for m in meta if m]
    if meta:
        body.append(f'<p class="meta">{e(" · ".join(meta))}</p>')
    instructions = sanitize_html(activity.get('instructions') or '')
    if instructions:
        body.append(f'<section class="hp-instructions">{instructions}</section>')
    content = activity.get('content')
    if content:
        body.append(f'<section class="hp-content"><h2>{e(content.get("title") or "")}</h2>')
        if image_href:
            body.append(f'<figure><img src="{e(image_href)}" alt="{e(content.get("image_alt") or "")}"></figure>')
        if content.get('description'):
            body.append(f'<p>{text_to_html(content["description"])}</p>')
        body.append('</section>')
    if activity.get('visualization'):
        body.append(_viz_html(activity['visualization']))
    if activity.get('platform_url'):
        body.append(f'<p><a href="{e(activity["platform_url"])}">Registrar evidencias en la plataforma</a></p>')
    if n_questions:
        body.append(f'<p class="meta">Esta actividad tiene un cuestionario de {n_questions} pregunta(s), '
                    'a continuación en el curso.</p>')
    body.append(f'<footer>{footer}</footer>')
    return _page(f'{index}. {activity["title"]}', '\n'.join(body), lang)


# ---- QTI 1.2 (CC profile) ---------------------------------------------------

def _qti(tag):
    return f'{{{CC_QTI_NS}}}{tag}'


def _qsub(parent, tag, attrs=None, text=None):
    node = ET.SubElement(parent, _qti(tag), attrs or {})
    if text is not None:
        node.text = text
    return node


def _meta_fields(parent, fields):
    md = _qsub(parent, 'qtimetadata')
    for label, entry in fields:
        f = _qsub(md, 'qtimetadatafield')
        _qsub(f, 'fieldlabel', text=label)
        _qsub(f, 'fieldentry', text=entry)


def _material(parent, text, html_text=True):
    mat = _qsub(parent, 'material')
    _qsub(mat, 'mattext', {'texttype': 'text/html' if html_text else 'text/plain'},
          text_to_html(text) if html_text else text)
    return mat


def _cc_item(section, ident, q):
    qtype = q['question_type']
    essay = qtype == 'short_answer' and not q['correct_response']
    profile = 'cc.essay.v0p1' if essay else CC_PROFILES[qtype]
    item = _qsub(section, 'item', {'ident': ident, 'title': plain_title(q['prompt'], 60) or 'Pregunta'})
    _meta_fields(_qsub(item, 'itemmetadata'), [('cc_profile', profile), ('cc_weighting', str(q['points'] or 1))])
    pres = _qsub(item, 'presentation')
    _material(pres, q['prompt'])

    if qtype in ('single_choice', 'multiple_choice', 'true_false'):
        if qtype == 'true_false':
            labels = [('true', 'Verdadero', bool(q.get('truth'))), ('false', 'Falso', not q.get('truth'))]
        else:
            labels = [(f'{ident}_C{n}', c['text'], c['correct']) for n, c in enumerate(q['choices'], 1)]
        lid = _qsub(pres, 'response_lid', {'ident': 'response1',
                                           'rcardinality': 'Multiple' if qtype == 'multiple_choice' else 'Single'})
        render = _qsub(lid, 'render_choice')
        for label_id, text, _ok in labels:
            _material(_qsub(render, 'response_label', {'ident': label_id}), text)
    elif essay:
        resp = _qsub(pres, 'response_str', {'ident': 'response1', 'rcardinality': 'Single'})
        _qsub(_qsub(resp, 'render_fib', {'rows': '5'}), 'response_label', {'ident': 'answer1', 'rshuffle': 'No'})
    else:
        resp = _qsub(pres, 'response_str', {'ident': 'response1', 'rcardinality': 'Single'})
        _qsub(_qsub(resp, 'render_fib'), 'response_label', {'ident': 'answer1', 'rshuffle': 'No'})

    rp = _qsub(item, 'resprocessing')
    _qsub(_qsub(rp, 'outcomes'), 'decvar', {'varname': 'SCORE', 'vartype': 'Decimal',
                                            'minvalue': '0', 'maxvalue': '100'})
    if q['feedback']:
        cond = _qsub(rp, 'respcondition', {'continue': 'Yes'})
        _qsub(_qsub(cond, 'conditionvar'), 'other')
        _qsub(cond, 'displayfeedback', {'feedbacktype': 'Response', 'linkrefid': 'general_fb'})
    if not essay:
        cond = _qsub(rp, 'respcondition', {'continue': 'No'})
        var = _qsub(cond, 'conditionvar')
        if qtype == 'multiple_choice':
            both = _qsub(var, 'and')
            for label_id, _text, ok in labels:
                target = both if ok else _qsub(both, 'not')
                _qsub(target, 'varequal', {'respident': 'response1'}, label_id)
        elif qtype in ('single_choice', 'true_false'):
            correct = [label_id for label_id, _t, ok in labels if ok]
            if correct:
                _qsub(var, 'varequal', {'respident': 'response1'}, correct[0])
        else:
            _qsub(var, 'varequal', {'respident': 'response1', 'case': 'No'}, q['correct_response'])
        _qsub(cond, 'setvar', {'action': 'Set', 'varname': 'SCORE'}, '100')
    if q['feedback']:
        fb = _qsub(item, 'itemfeedback', {'ident': 'general_fb'})
        _material(_qsub(fb, 'flow_mat'), q['feedback'])
    return item


def build_cc_assessment_xml(ident, title, questions) -> str:
    ET.register_namespace('', CC_QTI_NS)
    ET.register_namespace('xsi', _XSI)
    root = ET.Element(_qti('questestinterop'), {
        f'{{{_XSI}}}schemaLocation': (f'{CC_QTI_NS} '
                                     'http://www.imsglobal.org/profile/cc/ccv1p3/ccv1p3_qtiasiv1p2p1_v1p0.xsd'),
    })
    assessment = _qsub(root, 'assessment', {'ident': ident, 'title': one_line(title) or 'Cuestionario'})
    _meta_fields(assessment, [('cc_profile', 'cc.exam.v0p1'), ('qmd_assessmenttype', 'Examination'),
                              ('qmd_scoretype', 'Percentage'), ('cc_maxattempts', 'unlimited')])
    section = _qsub(assessment, 'section', {'ident': 'root_section'})
    for n, q in enumerate(questions, start=1):
        _cc_item(section, f'{ident}_Q{n}', q)
    return _pretty_xml(root)


# ---- manifest ---------------------------------------------------------------

def _cc_lom(lom_xml: str) -> ET.Element:
    """Reuse the platform's IEEE LOM builder, re-homed into the CC manifest
    LOM namespace (the platform extension block is not part of the CC
    profile and is dropped)."""
    source = ET.fromstring(xml_safe(lom_xml).encode('utf-8'))

    def convert(node):
        if not node.tag.startswith(f'{{{_LOM_NS}}}'):
            return None
        out = ET.Element(f'{{{CC_LOM_MANIFEST_NS}}}{node.tag.split("}", 1)[1]}',
                         {k: v for k, v in node.attrib.items() if not k.startswith(f'{{{_XSI}}}')})
        out.text = node.text
        for child in node:
            converted = convert(child)
            if converted is not None:
                out.append(converted)
        return out

    return convert(source)


def build_manifest_xml(package_id, title, *, lom_xml, org_items, resources) -> str:
    """``org_items`` = [(item_id, title, resource_id)]; ``resources`` =
    [{id, type, href|None, files: [...], deps: [...]}]."""
    ET.register_namespace('', CC_NS)
    ET.register_namespace('lomimscc', CC_LOM_MANIFEST_NS)
    ET.register_namespace('lom', CC_LOM_RESOURCE_NS)
    ET.register_namespace('xsi', _XSI)

    def c(tag):
        return f'{{{CC_NS}}}{tag}'

    manifest = ET.Element(c('manifest'), {'identifier': package_id, f'{{{_XSI}}}schemaLocation': SCHEMA_LOCATION})
    metadata = ET.SubElement(manifest, c('metadata'))
    ET.SubElement(metadata, c('schema')).text = 'IMS Common Cartridge'
    ET.SubElement(metadata, c('schemaversion')).text = '1.3.0'
    metadata.append(_cc_lom(lom_xml))

    orgs = ET.SubElement(manifest, c('organizations'))
    org = ET.SubElement(orgs, c('organization'), {'identifier': 'ORG-1', 'structure': 'rooted-hierarchy'})
    root = ET.SubElement(org, c('item'), {'identifier': 'ROOT'})
    ET.SubElement(root, c('title')).text = one_line(title)
    for item_id, item_title, res_id in org_items:
        node = ET.SubElement(root, c('item'), {'identifier': item_id, 'identifierref': res_id})
        ET.SubElement(node, c('title')).text = one_line(item_title)

    res_root = ET.SubElement(manifest, c('resources'))
    for res in resources:
        attrs = {'identifier': res['id'], 'type': res['type']}
        if res.get('href'):
            attrs['href'] = res['href']
        node = ET.SubElement(res_root, c('resource'), attrs)
        for href in res['files']:
            ET.SubElement(node, c('file'), {'href': href})
        for dep in res.get('deps') or []:
            ET.SubElement(node, c('dependency'), {'identifierref': dep})
    return _pretty_xml(manifest)


def vcard_text(value) -> str:
    """A vCard 3.0 text value (RFC 2426 §4): one line (CR/LF dropped — a
    newline would let a name inject vCard properties), with ``\\``, ``,`` and
    ``;`` backslash-escaped."""
    text = ' '.join(str(value or '').replace('\r', ' ').replace('\n', ' ').split())
    return text.replace('\\', '\\\\').replace(',', '\\,').replace(';', '\\;')


def _lom_data(plan, data, attribution):
    lom = _lom_for_plan(plan, data)
    lom['id'] = attribution.get('plan_url') or f'urn:heritage-platform:lesson-plan:{plan.pk}'
    lom['rights'] = {**lom['rights'], 'attribution': attribution['authors_text'],
                     'description': attribution['ai_statement']}
    if attribution['authors']:
        lom['lifecycle'] = {'contributors': [
            {'role': 'author', 'entity': f'BEGIN:VCARD\nVERSION:3.0\nFN:{vcard_text(name)}\nEND:VCARD'}
            for name in attribution['authors']
        ]}
    return lom


def _copy_media(zf, href, media_file) -> bool:
    """Stream one bundled image into the zip (chunked: images are never all
    held in memory). False when the file can't be read — a missing file must
    not break the export."""
    try:
        media_file.file.open('rb')
    except (FileNotFoundError, OSError, ValueError):
        return False
    try:
        with zf.open(href, 'w') as dst:
            shutil.copyfileobj(media_file.file, dst, 1024 * 1024)
        return True
    except (OSError, ValueError):
        return False
    finally:
        try:
            media_file.file.close()
        except Exception:  # noqa: BLE001
            pass


def build_common_cartridge(plan, groups, attribution, *, platform_base_url=''):
    """Return (file object positioned at 0 — spooled to disk when large, .imscc filename)."""
    data, media = unit_data(plan, platform_base_url=platform_base_url)
    lang = data['language']
    questions_by_activity = {g['activity_id']: g['questions'] for g in groups}
    out = tempfile.SpooledTemporaryFile(max_size=50 * 1024 * 1024, mode='w+b')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        # Media first, streamed: only images that could actually be read are referenced.
        media_hrefs = {}
        for path, media_file in media.items():
            href = f'web_resources/{path}'
            if _copy_media(zf, href, media_file):
                media_hrefs[path] = href

        e = html.escape
        footer = (f'{e(attribution["license_label"])} · {e(attribution["authors_text"])} · {e(attribution["city"])}'
                  + (f' · <strong>{e("Asistido por IA")}</strong>' if attribution['ai_used'] else '')
                  + ' · <a href="creditos.html">Créditos</a>')

        resources, org_items = [], []
        for n, activity in enumerate(data['activities'], start=1):
            content = activity.get('content') or {}
            image = media_hrefs.get(content.get('image')) if content else None
            questions = questions_by_activity.get(activity['id'], [])
            page_href = f'web_resources/actividad-{n:02d}.html'
            zf.writestr(page_href, activity_page(
                n, activity, image_href=image[len('web_resources/'):] if image else None,
                n_questions=len(questions), footer=footer, lang=lang,
            ).encode('utf-8'))
            res_id = f'RES-ACT-{n:02d}'
            resources.append({'id': res_id, 'type': 'webcontent', 'href': page_href, 'files': [page_href],
                              'deps': ['RES-MEDIA'] if image else []})
            org_items.append((f'ITEM-ACT-{n:02d}', f'{n}. {activity["title"]}', res_id))
            if questions:
                quiz_href = f'assessments/quiz-{n:02d}/assessment.xml'
                zf.writestr(quiz_href, build_cc_assessment_xml(
                    f'QUIZ_{n:02d}', f'Cuestionario · {activity["title"]}', questions).encode('utf-8'))
                quiz_id = f'RES-QUIZ-{n:02d}'
                resources.append({'id': quiz_id, 'type': ASSESSMENT_TYPE, 'href': None, 'files': [quiz_href]})
                org_items.append((f'ITEM-QUIZ-{n:02d}', f'Cuestionario · {activity["title"]}', quiz_id))

        lom_xml = build_ieee_lom_xml(_lom_data(plan, data, attribution))
        zf.writestr('web_resources/metadata/lom.xml', lom_xml.encode('utf-8'))
        credits_body = (f'<h1>Créditos</h1>\n{attribution_html(attribution)}\n'
                        '<p><a href="metadata/lom.xml">Metadatos LOM</a></p>')
        zf.writestr('web_resources/creditos.html',
                    _page(f'Créditos · {plan.title}', credits_body, lang).encode('utf-8'))
        resources.append({'id': 'RES-CREDITS', 'type': 'webcontent', 'href': 'web_resources/creditos.html',
                          'files': ['web_resources/creditos.html', 'web_resources/metadata/lom.xml']})
        org_items.append(('ITEM-CREDITS', 'Créditos y licencia', 'RES-CREDITS'))
        if media_hrefs:
            resources.append({'id': 'RES-MEDIA', 'type': 'webcontent', 'href': None,
                              'files': sorted(set(media_hrefs.values()))})

        package_id = f'HP-CC-{str(plan.pk)[:8].upper()}'
        zf.writestr('imsmanifest.xml', build_manifest_xml(
            package_id, plan.title, lom_xml=lom_xml, org_items=org_items, resources=resources))
    out.seek(0)
    return out, f'{file_slug(plan.title)}-cc13.imscc'


__all__ = ['build_common_cartridge', 'build_cc_assessment_xml', 'activity_page', 'vcard_text']
