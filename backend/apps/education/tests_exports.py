"""V3 Fase 4 — export formats: Moodle XML, GIFT, QTI 3.0, Common Cartridge 1.3
and the two PDFs. Every test parses the output and checks structure/content,
including escaping (a ``<script>`` in a prompt, an ``&`` in the title)."""

import html
import io
import shutil
import tempfile
import zipfile
from unittest.mock import patch
from xml.etree import ElementTree as ET

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.cities.testing import make_city
from apps.education.exports import export_context
from apps.education.exports.cc import ASSESSMENT_TYPE, CC_LOM_MANIFEST_NS, CC_NS, CC_QTI_NS
from apps.education.exports.gift import build_question as gift_question, gift_escape
from apps.education.exports.qti3 import QTI3_CP_NS, QTI3_NS, build_item_xml
from apps.education.models import (
    ActivityQuestion, AssessmentQuestion, CurriculumStandard, LessonActivity, LessonPlan, LOMGeneral,
)
from apps.education.pdf import build_lesson_plan_story
from apps.heritage.models import HeritageCategory, HeritageItem, HeritageType, MediaFile, Parish
from apps.users.models import UserProfile, UserRole

User = get_user_model()

TITLE = 'Riobamba & sus iglesias / colonial'
XSS_PROMPT = '<script>alert("x")</script> ¿Cuál es {la} catedral: #1 ~ =?'
SNAPSHOT = {'title': 'Oficios por parroquia', 'description': '', 'chart': 'bar',
            'columns': ['Parroquia', 'count'], 'rows': [['Lizarzaburu', 4], ['Velasco', 2]], 'notes': []}


def _body(resp):
    return b''.join(resp.streaming_content) if getattr(resp, 'streaming', False) else resp.content


def story_text(flowables) -> str:
    """All the text of a reportlab story (Paragraph/Table/List/KeepTogether)."""
    out = []

    def walk(node):
        if node is None:
            return
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, (list, tuple)):
            for child in node:
                walk(child)
        elif hasattr(node, 'getPlainText'):
            out.append(node.getPlainText())
        elif hasattr(node, '_cellvalues'):
            walk(node._cellvalues)
        else:
            for attr in ('_content', '_flowables'):
                if hasattr(node, attr):
                    walk(getattr(node, attr))
    walk(flowables)
    return '\n'.join(out)


class ExportFixture(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # export throttle counters (anonymous = one IP) must not leak between tests
        self.city = make_city()
        self._media_root = tempfile.mkdtemp(prefix='hp-test-exports-')
        self.addCleanup(lambda: shutil.rmtree(self._media_root, ignore_errors=True))
        media_override = override_settings(MEDIA_ROOT=self._media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)

        teacher_role, _ = UserRole.objects.get_or_create(name='Teacher', slug='teacher')
        self.author = User.objects.create_user(email='ana@example.com', password='pw',
                                               first_name='Ana', last_name='Pérez')
        UserProfile.objects.create(user=self.author, role=teacher_role)
        self.other_teacher = User.objects.create_user(email='otro@example.com', password='pw')
        UserProfile.objects.create(user=self.other_teacher, role=teacher_role)
        self.tourist = User.objects.create_user(email='turista@example.com', password='pw')

        htype = HeritageType.objects.create(name='Tangible', slug='tangible-x')
        hcat = HeritageCategory.objects.create(name='Arq', slug='arq-x')
        parish = Parish.objects.create(city=self.city, name='Lizarzaburu')
        image = MediaFile.objects.create(
            file=SimpleUploadedFile('fachada.jpg', b'\xff\xd8fake-jpg', content_type='image/jpeg'),
            file_type='image', uploaded_by=self.author, license='CC-BY-4.0', attribution='Foto: Luis',
            alt_text='Fachada de la catedral',
        )
        self.item = HeritageItem.objects.create(
            city=self.city, title='Catedral de Riobamba', description='Templo de piedra & cal.',
            heritage_type=htype, heritage_category=hcat, parish=parish, location='POINT(0 0)',
            status='published', main_image=image,
        )
        self.plan = LessonPlan.objects.create(
            city=self.city, title=TITLE, summary='Unidad sobre el centro histórico.', author=self.author,
            license='CC-BY-SA-4.0', status=LessonPlan.STATUS_PUBLISHED, visibility=LessonPlan.VISIBILITY_PUBLIC,
            objectives=['Reconocer la arquitectura colonial'], subject='Estudios Sociales',
            estimated_total_minutes=90,
        )
        self.standard = CurriculumStandard.objects.create(code='CS.X.9', description='Patrimonio local')
        self.plan.standards.add(self.standard)
        self.a_content = LessonActivity.objects.create(
            lesson=self.plan, order=0, title='Observar la catedral', kind='content', heritage_item=self.item,
            instructions='<p>Observa <strong>la fachada</strong></p><script>alert(1)</script>',
            duration_minutes=20,
        )
        self.a_quiz = LessonActivity.objects.create(lesson=self.plan, order=1, title='Cuestionario & repaso',
                                                    kind='quiz', duration_minutes=15)
        self.q_single = ActivityQuestion.objects.create(
            activity=self.a_quiz, order=0, question_type='single_choice', prompt=XSS_PROMPT,
            choices=[{'id': 'a', 'text': 'San Pedro', 'correct': True}, {'id': 'b', 'text': 'La Merced'}],
            feedback='Bien & más', points=2,
        )
        self.q_multi = ActivityQuestion.objects.create(
            activity=self.a_quiz, order=1, question_type='multiple_choice', prompt='Materiales de la fachada',
            choices=[{'id': '1 piedra', 'text': 'Piedra', 'correct': True},
                     {'id': 'cal', 'text': 'Cal', 'correct': True}, {'id': 'vidrio', 'text': 'Vidrio'}],
            ai_generated=True,
        )
        self.q_tf = ActivityQuestion.objects.create(
            activity=self.a_quiz, order=2, question_type='true_false', prompt='Se construyó en 1990.',
            correct_response='false',
        )
        self.q_short = ActivityQuestion.objects.create(
            activity=self.a_quiz, order=3, question_type='short_answer', prompt='¿Qué volcán se ve?',
            correct_response='Chimborazo', feedback='RETRO-SECRETA',
        )
        self.q_essay = ActivityQuestion.objects.create(
            activity=self.a_quiz, order=4, question_type='short_answer', prompt='Describe la plaza.',
        )
        self.a_field = LessonActivity.objects.create(
            lesson=self.plan, order=2, title='Salida de campo', kind='field_task',
            instructions='<ul><li>Fotografía la puerta</li><li>Mide el ancho</li></ul>',
            materials='Cinta métrica', heritage_item=self.item,
        )
        from apps.inquiry.models import Visualization
        viz = Visualization.objects.create(city=self.city, author=self.author, title='Oficios por parroquia',
                                           spec={'chart': 'bar'}, visibility='public')
        self.a_discussion = LessonActivity.objects.create(lesson=self.plan, order=3, title='Debate',
                                                          kind='discussion', visualization=viz)
        self.client = APIClient()

    def url(self, action, plan=None, **params):
        query = '&'.join(f'{k}={v}' for k, v in params.items())
        return f'/api/v1/lesson-plans/{(plan or self.plan).id}/{action}/' + (f'?{query}' if query else '')

    def get_as(self, user, url):
        self.client.force_authenticate(user=user)
        return self.client.get(url)

    def assert_answer_key_rule(self, action):
        url = self.url(action)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.get_as(self.tourist, url).status_code, 403)
        self.assertEqual(self.get_as(self.other_teacher, url).status_code, 200)  # education author
        self.assertEqual(self.get_as(self.author, url).status_code, 200)


# ---- Moodle XML -------------------------------------------------------------

class MoodleXmlExportTest(ExportFixture):
    def _quiz(self):
        resp = self.get_as(self.author, self.url('export-moodle-xml'))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp['Content-Type'].startswith('application/xml'))
        self.assertIn('attachment', resp['Content-Disposition'])
        self.assertIn('-moodle.xml', resp['Content-Disposition'])
        return _body(resp), ET.fromstring(_body(resp))

    def test_structure_and_mapping(self):
        raw, quiz = self._quiz()
        self.assertEqual(quiz.tag, 'quiz')
        questions = quiz.findall('question')
        self.assertEqual([q.get('type') for q in questions],
                         ['category', 'multichoice', 'multichoice', 'truefalse', 'shortanswer', 'essay'])
        category = questions[0]
        # "/" in the title is doubled so Moodle doesn't read it as a sub-category.
        self.assertEqual(category.findtext('category/text'), '$course$/Riobamba & sus iglesias // colonial')
        info = category.findtext('info/text')
        for needle in ('Ana Pérez', 'CC BY-SA 4.0', 'Test City', 'Catedral de Riobamba', 'Asistido por IA'):
            self.assertIn(needle, info)
        self.assertNotIn('ana@example.com', raw.decode())

        single, multi, tf, short, essay = questions[1:]
        self.assertEqual(single.findtext('single'), 'true')
        self.assertEqual([a.get('fraction') for a in single.findall('answer')], ['100', '0'])
        self.assertEqual(single.findtext('defaultgrade'), '2')
        self.assertTrue(single.findtext('name/text').startswith('01. '))

        self.assertEqual(multi.findtext('single'), 'false')
        fractions = [float(a.get('fraction')) for a in multi.findall('answer')]
        self.assertEqual(fractions, [50.0, 50.0, -100.0])
        self.assertEqual(sum(f for f in fractions if f > 0), 100)
        self.assertEqual(multi.findtext('tags/tag/text'), 'asistido-por-ia')
        self.assertIsNone(single.find('tags'))

        tf_answers = {a.findtext('text'): a.get('fraction') for a in tf.findall('answer')}
        self.assertEqual(tf_answers, {'true': '0', 'false': '100'})

        self.assertEqual(short.findtext('answer/text'), 'Chimborazo')
        self.assertEqual(short.find('answer').get('fraction'), '100')
        self.assertEqual(short.findtext('generalfeedback/text'), 'RETRO-SECRETA')
        self.assertIsNone(essay.find('answer'))

    def test_text_is_escaped_html(self):
        raw, quiz = self._quiz()
        single = quiz.findall('question')[1]
        qtext = single.find('questiontext')
        self.assertEqual(qtext.get('format'), 'html')
        # After XML parsing the LMS gets escaped HTML: shown, never executed.
        self.assertEqual(qtext.findtext('text'), html.escape(XSS_PROMPT, quote=False))
        self.assertEqual(single.findtext('generalfeedback/text'), 'Bien &amp; más')
        self.assertNotIn(b'<script', raw)

    def test_answer_key_rule_and_empty_plan(self):
        self.assert_answer_key_rule('export-moodle-xml')
        empty = LessonPlan.objects.create(city=self.city, title='Vacío', author=self.author)
        LessonActivity.objects.create(lesson=empty, order=0, title='Sin preguntas')
        self.assertEqual(self.get_as(self.author, self.url('export-moodle-xml', plan=empty)).status_code, 400)


# ---- GIFT ---------------------------------------------------------------------

def _split_unescaped(text, char):
    """Index of the first `char` not preceded by a GIFT backslash escape."""
    i = 0
    while i < len(text):
        if text[i] == '\\':
            i += 2
            continue
        if text[i] == char:
            return i
        i += 1
    return -1


def _gift_unescape(text):
    out, i = [], 0
    while i < len(text):
        if text[i] == '\\' and i + 1 < len(text):
            out.append('\n' if text[i + 1] == 'n' else text[i + 1])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return ''.join(out)


class GiftExportTest(ExportFixture):
    def _gift(self):
        resp = self.get_as(self.author, self.url('export-gift'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'text/plain; charset=utf-8')
        self.assertIn('-gift.txt', resp['Content-Disposition'])
        return _body(resp).decode('utf-8')

    def test_escape_function(self):
        self.assertEqual(gift_escape('a~b=c#d{e}f:g\\h'), 'a\\~b\\=c\\#d\\{e\\}f\\:g\\\\h')
        self.assertEqual(gift_escape('uno\ndos'), 'uno\\ndos')

    def test_structure_and_escaping(self):
        text = self._gift()
        self.assertIn('$CATEGORY: $course$/Riobamba & sus iglesias // colonial', text)
        comments = [line for line in text.splitlines() if line.startswith('//')]
        self.assertTrue(any('Ana Pérez' in c for c in comments))
        self.assertTrue(any('CC-BY-SA-4.0' in c for c in comments))
        blocks = [b for b in text.split('\n\n') if b.strip().startswith('::') or '\n::' in b]
        questions = [b[b.index('::'):].strip() for b in blocks]
        self.assertEqual(len(questions), 5)

        first = questions[0]
        # ::name:: — the name's own colon is escaped.
        end_name = _split_unescaped(first[2:], ':')
        name = first[2:2 + end_name]
        self.assertTrue(_gift_unescape(name).startswith('01. ‹script›'))
        rest = first[2 + end_name + 2:]
        self.assertTrue(rest.startswith('[html]'))
        brace = _split_unescaped(rest, '{')
        prompt = rest[len('[html]'):brace]
        for raw_special in ('{la}', ': #1', '~ =?'):
            self.assertNotIn(raw_special, prompt)
        self.assertEqual(_gift_unescape(prompt), html.escape(XSS_PROMPT, quote=False))
        self.assertNotIn('<script', prompt)
        answers = rest[brace:]
        self.assertIn('=San Pedro', answers)
        self.assertIn('~La Merced', answers)
        self.assertIn('####Bien &amp; más', answers)

        self.assertIn('~%50%Piedra', questions[1])
        self.assertIn('~%-100%Vidrio', questions[1])
        self.assertTrue(questions[2].endswith('{FALSE}'))
        self.assertTrue(questions[3].endswith('{=Chimborazo####RETRO-SECRETA}'))
        self.assertTrue(questions[4].endswith('{}'))
        self.assertIn('// Asistido por IA\n::02.', text)

    def test_answer_text_with_specials(self):
        q = {'question_type': 'short_answer', 'prompt': 'p', 'correct_response': 'a=b {c}', 'feedback': '',
             'choices': [], 'points': 1, 'ai_generated': False, 'id': 'x'}
        self.assertTrue(gift_question(1, q).endswith('{=a\\=b \\{c\\}}'))

    def test_answer_key_rule(self):
        self.assert_answer_key_rule('export-gift')


# ---- QTI 3.0 ------------------------------------------------------------------

def _qti(tag):
    return f'{{{QTI3_NS}}}{tag}'


def _cp(tag):
    return f'{{{QTI3_CP_NS}}}{tag}'


class Qti3ExportTest(ExportFixture):
    def _zip(self, url=None):
        resp = self.get_as(self.author, url or self.url('export-qti3'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/zip')
        return zipfile.ZipFile(io.BytesIO(_body(resp)))

    def assert_manifest_matches_zip(self, zf, manifest):
        hrefs = {f.get('href') for f in manifest.iter(_cp('file'))}
        self.assertEqual(hrefs, set(zf.namelist()) - {'imsmanifest.xml'})
        ids = {r.get('identifier') for r in manifest.iter(_cp('resource'))}
        for dep in manifest.iter(_cp('dependency')):
            self.assertIn(dep.get('identifierref'), ids)

    def test_package_structure(self):
        zf = self._zip()
        names = set(zf.namelist())
        self.assertTrue({'imsmanifest.xml', 'test.xml', 'attribution.html'} <= names)
        manifest = ET.fromstring(zf.read('imsmanifest.xml'))
        self.assertEqual(manifest.tag, _cp('manifest'))
        self.assertEqual(manifest.findtext(f'{_cp("metadata")}/{_cp("schemaversion")}'), '3.0.0')
        resources = list(manifest.iter(_cp('resource')))
        self.assertEqual(sum(r.get('type') == 'imsqti_item_xmlv3p0' for r in resources), 5)
        tests = [r for r in resources if r.get('type') == 'imsqti_test_xmlv3p0']
        self.assertEqual(len(tests), 1)
        self.assertEqual(len(tests[0].findall(_cp('dependency'))), 5)
        self.assert_manifest_matches_zip(zf, manifest)

        test = ET.fromstring(zf.read('test.xml'))
        self.assertEqual(test.tag, _qti('qti-assessment-test'))
        sections = list(test.iter(_qti('qti-assessment-section')))
        self.assertEqual([s.get('title') for s in sections], ['Cuestionario & repaso'])
        refs = [r.get('href') for r in test.iter(_qti('qti-assessment-item-ref'))]
        self.assertEqual(len(refs), 5)
        self.assertTrue(set(refs) <= names)
        self.assertIn('Ana Pérez', zf.read('attribution.html').decode())

    def _items(self, zf):
        return [ET.fromstring(zf.read(f'items/item_{n:03d}.xml')) for n in range(1, 6)]

    def test_item_mapping(self):
        zf = self._zip()
        single, multi, tf, short, essay = self._items(zf)
        for item in (single, multi, tf, short, essay):
            self.assertEqual(item.tag, _qti('qti-assessment-item'))

        ci = single.find(f'.//{_qti("qti-choice-interaction")}')
        self.assertEqual(ci.get('max-choices'), '1')
        self.assertEqual(single.find(_qti('qti-response-declaration')).get('cardinality'), 'single')
        self.assertEqual([v.text for v in single.iter(_qti('qti-value'))][0], 'a')
        self.assertEqual(single.findtext(f'.//{_qti("qti-prompt")}'), XSS_PROMPT)  # text, not markup
        self.assertIsNotNone(single.find(_qti('qti-modal-feedback')))
        self.assertIsNotNone(single.find(f'.//{_qti("qti-match")}'))

        rd = multi.find(_qti('qti-response-declaration'))
        self.assertEqual(rd.get('cardinality'), 'multiple')
        self.assertEqual(multi.find(f'.//{_qti("qti-choice-interaction")}').get('max-choices'), '0')
        correct = [v.text for v in rd.iter(_qti('qti-value'))]
        self.assertEqual(correct, ['CHOICE_1', 'cal'])  # "1 piedra" is not a valid identifier
        choice_ids = [c.get('identifier') for c in multi.iter(_qti('qti-simple-choice'))]
        self.assertEqual(choice_ids, ['CHOICE_1', 'cal', 'vidrio'])

        self.assertEqual([c.get('identifier') for c in tf.iter(_qti('qti-simple-choice'))], ['true', 'false'])
        self.assertEqual(tf.find(f'.//{_qti("qti-correct-response")}/{_qti("qti-value")}').text, 'false')

        rd = short.find(_qti('qti-response-declaration'))
        self.assertEqual(rd.get('base-type'), 'string')
        entry = rd.find(f'{_qti("qti-mapping")}/{_qti("qti-map-entry")}')
        self.assertEqual((entry.get('map-key'), entry.get('case-sensitive')), ('Chimborazo', 'false'))
        self.assertIsNotNone(short.find(f'.//{_qti("qti-text-entry-interaction")}'))
        self.assertIsNotNone(short.find(f'.//{_qti("qti-map-response")}'))

        self.assertIsNotNone(essay.find(f'.//{_qti("qti-extended-text-interaction")}'))
        self.assertIsNone(essay.find(_qti('qti-response-processing')))

    def test_escaping(self):
        zf = self._zip()
        raw = zf.read('items/item_001.xml')
        self.assertNotIn(b'<script', raw)
        self.assertIn(b'&lt;script&gt;', raw)
        test = ET.fromstring(zf.read('test.xml'))
        self.assertEqual(test.get('title'), TITLE)

    def test_item_builder_accepts_models(self):
        root = ET.fromstring(build_item_xml(self.q_tf, 'ITEM-X'))
        self.assertEqual(root.get('identifier'), 'ITEM-X')

    def test_answer_key_rule(self):
        self.assert_answer_key_rule('export-qti3')

    def test_bank_export_version_param(self):
        lom = LOMGeneral.objects.create(heritage_item=self.item, title='Banco & co', language='es')
        AssessmentQuestion.objects.create(lom_general=lom, question_type='single_choice', prompt='¿?',
                                          choices=[{'id': 'a', 'text': 'A', 'correct': True}])
        base = f'/api/v1/lom-questions/export-qti/?lom_general={lom.id}'
        legacy = self._zip(base)
        self.assertIn('imsqti_item_xmlv2p1', legacy.read('imsmanifest.xml').decode())
        v3 = self._zip(base + '&version=3.0')
        manifest = ET.fromstring(v3.read('imsmanifest.xml'))
        self.assertEqual(manifest.tag, _cp('manifest'))
        self.assert_manifest_matches_zip(v3, manifest)
        self.assertEqual(ET.fromstring(v3.read('items/item_001.xml')).tag, _qti('qti-assessment-item'))
        self.assertIn('Catedral de Riobamba', v3.read('attribution.html').decode())
        self.assertEqual(self.get_as(self.author, base + '&version=9').status_code, 400)
        self.assertEqual(self.get_as(self.tourist, base + '&version=3.0').status_code, 403)


# ---- Common Cartridge 1.3 -----------------------------------------------------

def _cc(tag):
    return f'{{{CC_NS}}}{tag}'


@patch('apps.education.player.visualization_snapshot', lambda viz: dict(SNAPSHOT))
class CommonCartridgeExportTest(ExportFixture):
    def _cartridge(self):
        resp = self.get_as(self.author, self.url('export-cc'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/vnd.ims.imscc+zip')
        self.assertIn('.imscc', resp['Content-Disposition'])
        zf = zipfile.ZipFile(io.BytesIO(_body(resp)))
        return zf, ET.fromstring(zf.read('imsmanifest.xml'))

    def test_manifest_and_zip_match(self):
        zf, manifest = self._cartridge()
        self.assertEqual(manifest.tag, _cc('manifest'))
        self.assertEqual(manifest.findtext(f'{_cc("metadata")}/{_cc("schemaversion")}'), '1.3.0')
        file_hrefs = {f.get('href') for f in manifest.iter(_cc('file'))}
        self.assertEqual(file_hrefs, set(zf.namelist()) - {'imsmanifest.xml'})
        resources = {r.get('identifier'): r for r in manifest.iter(_cc('resource'))}
        for ref in manifest.iter(_cc('item')):
            if ref.get('identifierref'):
                self.assertIn(ref.get('identifierref'), resources)
        for dep in manifest.iter(_cc('dependency')):
            self.assertIn(dep.get('identifierref'), resources)
        for res in resources.values():
            if res.get('href'):
                self.assertIn(res.get('href'), file_hrefs)

    def test_lom_metadata(self):
        _zf, manifest = self._cartridge()
        lom = manifest.find(f'{_cc("metadata")}/{{{CC_LOM_MANIFEST_NS}}}lom')
        self.assertIsNotNone(lom)
        title = lom.find(f'{{{CC_LOM_MANIFEST_NS}}}general/{{{CC_LOM_MANIFEST_NS}}}title/'
                         f'{{{CC_LOM_MANIFEST_NS}}}string')
        self.assertEqual(title.text, TITLE)
        text = ET.tostring(lom, encoding='unicode')
        self.assertIn('Ana Pérez', text)
        self.assertIn('CC BY-SA 4.0', text)

    def test_organization_one_item_per_activity(self):
        zf, manifest = self._cartridge()
        resources = {r.get('identifier'): r for r in manifest.iter(_cc('resource'))}
        org = manifest.find(f'{_cc("organizations")}/{_cc("organization")}')
        self.assertEqual(org.get('structure'), 'rooted-hierarchy')
        root = org.find(_cc('item'))
        children = root.findall(_cc('item'))
        pages = [c for c in children if resources[c.get('identifierref')].get('type') == 'webcontent'
                 and 'actividad-' in resources[c.get('identifierref')].get('href', '')]
        self.assertEqual([c.findtext(_cc('title')) for c in pages],
                         ['1. Observar la catedral', '2. Cuestionario & repaso', '3. Salida de campo', '4. Debate'])
        quizzes = [c for c in children if resources[c.get('identifierref')].get('type') == ASSESSMENT_TYPE]
        self.assertEqual(len(quizzes), 1)
        # The quiz follows its activity's page.
        self.assertEqual(children.index(quizzes[0]), children.index(pages[1]) + 1)
        self.assertEqual(children[-1].findtext(_cc('title')), 'Créditos y licencia')

    def test_pages_are_sanitized_and_bundle_the_image(self):
        zf, _manifest = self._cartridge()
        page = zf.read('web_resources/actividad-01.html').decode()
        self.assertIn('<strong>la fachada</strong>', page)
        self.assertNotIn('<script', page)
        self.assertIn('<title>1. Observar la catedral</title>', page)
        self.assertIn('Templo de piedra &amp; cal.', page)
        src = page.split('<img src="', 1)[1].split('"', 1)[0]
        self.assertTrue(src.startswith('media/'))
        self.assertEqual(zf.read(f'web_resources/{src}'), b'\xff\xd8fake-jpg')
        viz_page = zf.read('web_resources/actividad-04.html').decode()
        self.assertIn('<th scope="col">Parroquia</th>', viz_page)
        self.assertIn('<td>Lizarzaburu</td><td>4</td>', viz_page)
        credits = zf.read('web_resources/creditos.html').decode()
        for needle in ('Ana Pérez', 'CC BY-SA 4.0', 'Foto: Luis', 'Asistido por IA', 'Test City',
                       'Riobamba &amp; sus iglesias'):
            self.assertIn(needle, credits)

    def test_cc_qti_profiles(self):
        zf, _manifest = self._cartridge()
        raw = zf.read('assessments/quiz-02/assessment.xml')
        self.assertNotIn(b'<script', raw)
        root = ET.fromstring(raw)
        self.assertEqual(root.tag, f'{{{CC_QTI_NS}}}questestinterop')
        profiles = []
        for item in root.iter(f'{{{CC_QTI_NS}}}item'):
            for field in item.iter(f'{{{CC_QTI_NS}}}qtimetadatafield'):
                if field.findtext(f'{{{CC_QTI_NS}}}fieldlabel') == 'cc_profile':
                    profiles.append(field.findtext(f'{{{CC_QTI_NS}}}fieldentry'))
        self.assertEqual(profiles, ['cc.multiple_choice.v0p1', 'cc.multiple_response.v0p1',
                                    'cc.true_false.v0p1', 'cc.fib.v0p1', 'cc.essay.v0p1'])
        first = next(root.iter(f'{{{CC_QTI_NS}}}item'))
        self.assertEqual(first.findtext(f'.//{{{CC_QTI_NS}}}mattext'), html.escape(XSS_PROMPT, quote=False))

    def test_answer_key_rule(self):
        self.assert_answer_key_rule('export-cc')


# ---- PDFs ---------------------------------------------------------------------

class LessonPlanPdfTest(ExportFixture):
    def test_teacher_guide_story(self):
        text = story_text(build_lesson_plan_story(self.plan, 'teacher'))
        self.assertIn(TITLE, text)  # "&" survives the markup
        for needle in ('Guía docente', 'Objetivos de aprendizaje', 'Temporización', 'Materiales', 'Cinta métrica',
                       'CS.X.9', 'Clave de respuestas', 'Respuesta correcta', 'Chimborazo', 'RETRO-SECRETA',
                       'Bien & más', '[correcta] San Pedro', 'Falso', 'Créditos y licencias', 'Ana Pérez',
                       'CC-BY-SA-4.0', 'Catedral de Riobamba', 'Foto: Luis', 'Asistido por IA'):
            self.assertIn(needle, text)
        self.assertIn(XSS_PROMPT, text)  # printed literally
        self.assertNotIn('alert(1)', text)  # the instructions' script is sanitized away

    def test_participant_sheet_has_no_answer_key(self):
        text = story_text(build_lesson_plan_story(self.plan, 'participant'))
        for needle in ('Hoja del participante', 'Nombre:', XSS_PROMPT, 'San Pedro', 'La Merced', 'Verdadero',
                       'Lista de comprobación', 'Fotografía la puerta', 'Mide el ancho', 'Llega a: Catedral',
                       'Lleva: Cinta métrica', 'Templo de piedra & cal.', 'Créditos', 'Ana Pérez'):
            self.assertIn(needle, text)
        for secret in ('Chimborazo', 'RETRO-SECRETA', 'Bien & más', 'Respuesta correcta', '[correcta]',
                       'Clave de respuestas'):
            self.assertNotIn(secret, text)

    def test_unknown_audience(self):
        with self.assertRaises(ValueError):
            build_lesson_plan_story(self.plan, 'student')
        self.assertEqual(self.get_as(self.author, self.url('export-pdf', audience='student')).status_code, 400)

    def _pdf(self, user, **params):
        if user is None:
            self.client.force_authenticate(user=None)
            resp = self.client.get(self.url('export-pdf', **params))
        else:
            resp = self.get_as(user, self.url('export-pdf', **params))
        return resp

    def test_endpoint_permissions(self):
        # Teacher guide (default): answer-key rule.
        self.assertEqual(self._pdf(None).status_code, 401)
        self.assertEqual(self._pdf(self.tourist).status_code, 403)
        resp = self._pdf(self.author)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/pdf')
        self.assertTrue(_body(resp).startswith(b'%PDF-'))
        self.assertIn('guia-docente.pdf', resp['Content-Disposition'])
        # Participant sheet: anyone who can see the plan.
        for user in (None, self.tourist):
            resp = self._pdf(user, audience='participant')
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(_body(resp).startswith(b'%PDF-'))
            self.assertIn('hoja-participante.pdf', resp['Content-Disposition'])
        private = LessonPlan.objects.create(city=self.city, title='Privado', author=self.author)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(self.url('export-pdf', plan=private, audience='participant')).status_code, 404)


class ExportContextTest(ExportFixture):
    def test_attribution_and_ai_provenance(self):
        _activities, groups, attribution = export_context(self.plan, platform_base_url='https://hp.example')
        self.assertEqual([len(g['questions']) for g in groups], [5])
        self.assertEqual(attribution['authors'], ['Ana Pérez'])
        self.assertEqual(attribution['license'], 'CC-BY-SA-4.0')
        self.assertTrue(attribution['ai_used'])
        self.assertEqual(attribution['ai_questions'], 1)
        self.assertEqual(len(attribution['sources']), 1)  # the item is bound twice, credited once
        self.assertEqual(attribution['sources'][0]['url'], f'https://hp.example/test-city/heritage/{self.item.id}')
        self.assertIn('Foto: Luis', attribution['sources'][0]['image_rights'])

    def test_plan_level_ai_flag(self):
        ActivityQuestion.objects.filter(ai_generated=True).update(ai_generated=False)
        _a, _g, attribution = export_context(self.plan)
        self.assertFalse(attribution['ai_used'])
        LessonPlan.objects.filter(pk=self.plan.pk).update(ai_assisted=True)
        self.plan.refresh_from_db()
        _a, _g, attribution = export_context(self.plan)
        self.assertTrue(attribution['ai_used'])
        self.assertIn('Asistido por IA', attribution['ai_statement'])
