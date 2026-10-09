"""
Lesson-plan packages built on the shared hp-player runtime (V3 Fase 1B).

A package is: index.html + hp-player.js/.css (the runtime), unit.js (the
lesson's blocks, questions and bound content as data), media/, metadata/lom.xml
and the manifest for the chosen standard (SCORM 1.2, SCORM 2004 4th ed.,
cmi5). In "LMS + study" mode unit.js also carries the study's consent text and
a write-only LRS credential, and the runtime reports to the platform LRS only
for learners who consent.
"""

import io
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from django.utils.text import slugify

from apps.heritage.licensing import license_label

from ..exports.common import published_bank, published_item, published_route, xml_safe
from ..scorm import (
    _build_imsmanifest_2004_xml, _build_imsmanifest_xml, _pretty_xml, _slugify_filename,
    build_ieee_lom_xml,
)

RUNTIME_DIR = Path(__file__).resolve().parent
RUNTIME_FILES = ('hp-player.js', 'hp-player.css')
VARIANTS = ('scorm12', 'scorm2004', 'cmi5')


def _question_data(question):
    return {
        'id': str(question.id), 'question_type': question.question_type, 'prompt': question.prompt,
        'choices': question.choices or [], 'correct_response': question.correct_response or '',
        'feedback': question.feedback or '', 'points': getattr(question, 'points', 1) or 1,
    }


def _media_name(media_file):
    name = Path(getattr(media_file.file, 'name', '') or 'file').name
    return f'media/{str(media_file.id)[:8]}-{_slugify_filename(name)}'


MAX_SNAPSHOT_ROWS = 50


def visualization_snapshot(viz):
    """A visualization frozen into the package as a table (packages run
    offline inside an LMS): rows when the chart has them, else a count.
    Study data only in its published form (and only if approved)."""
    from apps.inquiry import engine
    from apps.research.models import Study

    snapshot = {'title': viz.title, 'description': viz.description or '', 'chart': viz.spec.get('chart')}
    if viz.is_study_data and viz.publication_approved_by_id is None:
        return {**snapshot, 'unavailable': True}
    try:
        data = engine.run(viz.spec, city=viz.city, public=viz.is_study_data,
                          study_access=lambda study_id: Study.objects.get(pk=study_id))
    except Exception:  # noqa: BLE001 — a broken chart must not break the package
        return {**snapshot, 'unavailable': True}
    if data.get('rows') is not None:
        snapshot.update(columns=[d['label'] for d in data.get('dims', [])] + [data.get('measure', 'count')],
                        rows=data['rows'][:MAX_SNAPSHOT_ROWS], notes=data.get('notes', []))
        if data.get('kind') == 'regions':
            snapshot['columns'] = ['Parroquia', data.get('measure', 'count')]
    elif data.get('kind') == 'points':
        snapshot['count'] = len(data['points'])
    elif data.get('kind') == 'network':
        snapshot['count'] = len(data['nodes'])
        snapshot['edges'] = len(data['edges'])
    return snapshot


def unit_data(plan, *, platform_base_url=''):
    """The lesson as the runtime consumes it, plus the media files to bundle
    as (zip path, MediaFile)."""
    media = {}
    city = plan.city
    activities = []
    for activity in plan.activities.order_by('order').select_related(
        'heritage_item__main_image', 'route', 'educational_resource', 'lom_general__heritage_item', 'campaign',
        'visualization__city',
    ).prefetch_related('questions'):
        content = None
        # Only content that is still published travels in a package: a bound
        # item/route that went back to draft (or was withdrawn) is skipped.
        item = published_item(activity)
        route = published_route(activity)
        if item is not None:
            image = item.main_image or item.images.first()
            content = {'title': item.title, 'description': item.description}
            if image is not None and getattr(image, 'file', None):
                path = _media_name(image)
                media[path] = image
                content.update(image=path, image_alt=image.alt_text or item.title)
        elif route is not None:
            content = {'title': route.title, 'description': route.description}
        elif activity.educational_resource is not None:
            content = {'title': activity.educational_resource.title,
                       'description': activity.educational_resource.description}
        questions = list(activity.questions.all())
        if not questions:
            bank = published_bank(activity)  # legacy bank binding
            if bank is not None:
                questions = list(bank.questions.all())
        entry = {
            'id': str(activity.id), 'title': activity.title, 'kind': activity.kind,
            'activity_type': activity.activity_type, 'duration_minutes': activity.duration_minutes,
            'instructions': activity.instructions or '', 'content': content,
            'questions': [_question_data(q) for q in questions],
        }
        if activity.visualization_id and activity.visualization.visibility == 'public':
            entry['visualization'] = visualization_snapshot(activity.visualization)
            if platform_base_url:
                entry['visualization']['platform_url'] = (
                    f'{platform_base_url.rstrip("/")}/embed/viz/{activity.visualization_id}')
        if activity.campaign_id and platform_base_url:
            entry['platform_url'] = f'{platform_base_url.rstrip("/")}/{activity.campaign.city.slug}/campaigns/{activity.campaign_id}'
        activities.append(entry)
    data = {
        'id': str(plan.id), 'title': plan.title, 'summary': plan.summary or '',
        'language': (getattr(city, 'default_language', None) or 'es')[:2],
        'city': getattr(city, 'slug', ''), 'license': plan.license or '',
        'license_label': license_label(plan.license or ''), 'activities': activities,
    }
    return data, media


def _cmi5_xml(course_id, title, description, mastery_score):
    ns = 'https://w3id.org/xapi/profiles/cmi5/v1/CourseStructure.xsd'
    ET.register_namespace('', ns)
    root = ET.Element(f'{{{ns}}}courseStructure')
    course = ET.SubElement(root, f'{{{ns}}}course', {'id': course_id})
    for tag, text in (('title', title), ('description', description or title)):
        node = ET.SubElement(course, f'{{{ns}}}{tag}')
        ET.SubElement(node, f'{{{ns}}}langstring', {'lang': 'es'}).text = text
    # With a pass mark the AU is satisfied only by completing AND passing —
    # otherwise the teacher's mark would have no effect on moveOn.
    au_attrs = {'id': f'{course_id}/au/1', 'moveOn': 'CompletedAndPassed' if mastery_score is not None else 'Completed'}
    if mastery_score is not None:
        au_attrs['masteryScore'] = str(mastery_score)
    au = ET.SubElement(root, f'{{{ns}}}au', au_attrs)
    for tag, text in (('title', title), ('description', description or title)):
        node = ET.SubElement(au, f'{{{ns}}}{tag}')
        ET.SubElement(node, f'{{{ns}}}langstring', {'lang': 'es'}).text = text
    ET.SubElement(au, f'{{{ns}}}url').text = 'index.html'
    return _pretty_xml(root)


def _lom_for_plan(plan, data):
    """Plan-level IEEE LOM (general + educational + rights) for the manifest."""
    return {
        'title': plan.title, 'description': plan.summary or plan.title, 'language': data['language'],
        'keywords': plan.subject or '', 'coverage': getattr(plan.city, 'name', ''),
        'structure': 'linear', 'aggregation_level': 2,
        'educational': [{
            'interactivity_type': 'mixed', 'learning_resource_type': 'exercise',
            'typical_learning_time': (f'PT{plan.estimated_total_minutes}M' if plan.estimated_total_minutes else None),
            'description': plan.summary or '', 'learning_objectives': list(plan.objectives or []),
        }],
        'rights': {'cost': False, 'copyright_and_other_restrictions': plan.license not in ('CC0-1.0', 'public-domain'),
                   'license': plan.license or '', 'description': ''},
    }


def build_unit_package(plan, *, variant='scorm2004', study_config=None, mastery_score=None,
                       platform_base_url=''):
    """Return (BytesIO zip, filename)."""
    if variant not in VARIANTS:
        raise ValueError(f'Unknown variant {variant!r}')
    data, media = unit_data(plan, platform_base_url=platform_base_url)
    config = {'mastery_score': mastery_score}
    if study_config:
        config.update(study_config)
    unit_js = (
        '/* Generated by Heritage Platform. */\n'
        f'window.HP_UNIT = {json.dumps(data, ensure_ascii=False)};\n'
        f'window.HP_CONFIG = {json.dumps(config, ensure_ascii=False)};\n'
    )
    html = (RUNTIME_DIR / 'index.html').read_text(encoding='utf-8')
    html = html.replace('{{lang}}', data['language']).replace('{{title}}', _escape(plan.title))

    files = {'index.html': html.encode('utf-8'), 'unit.js': unit_js.encode('utf-8'),
             'metadata/lom.xml': build_ieee_lom_xml(_lom_for_plan(plan, data)).encode('utf-8')}
    for name in RUNTIME_FILES:
        files[name] = (RUNTIME_DIR / name).read_bytes()

    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        hrefs = list(files)
        for path, media_file in media.items():
            try:
                with media_file.file.open('rb') as fh:
                    zf.writestr(path, fh.read())
                hrefs.append(path)
            except (FileNotFoundError, OSError, ValueError):
                continue  # a missing file must not break the export
        package_id = f'HP-UNIT-{str(plan.id)[:8].upper()}'
        if variant == 'scorm12':
            zf.writestr('imsmanifest.xml', _build_imsmanifest_xml(package_id, plan.title, hrefs))
        elif variant == 'scorm2004':
            zf.writestr('imsmanifest.xml', _build_imsmanifest_2004_xml(package_id, plan.title, hrefs))
        else:
            base = (platform_base_url or 'https://heritageplatform.ddns.net').rstrip('/')
            course_id = f'{base}/xapi/activities/unit/{plan.id}'
            zf.writestr('cmi5.xml', _cmi5_xml(course_id, plan.title, plan.summary, mastery_score))
        for name, content in files.items():
            zf.writestr(name, content)
    out.seek(0)
    suffix = {'scorm12': 'scorm12', 'scorm2004': 'scorm2004', 'cmi5': 'cmi5'}[variant]
    mode = '-estudio' if study_config else ''
    return out, f'{slugify(plan.title)[:60] or "unidad"}-{suffix}{mode}.zip'


def _escape(text):
    return xml_safe(text or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


__all__ = ['build_unit_package', 'unit_data', 'VARIANTS']
