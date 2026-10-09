"""Regression tests for the V3 Fase 4 adversarial review (education side).

One class per finding: unpublished bound content, XML-illegal characters,
NCName ids, PDF robustness, export throttling and plan-size caps, cross-city
duplication, bank QTI visibility, Moodle grade fractions, vCard escaping,
seed_education ownership, curriculum alignment input, e-mail exposure and the
seeded content corrections.
"""

import io
import json
import os
import zipfile
from importlib import import_module
from unittest.mock import patch
from xml.etree import ElementTree as ET

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from apps.cities.testing import make_city
from apps.education.exports.cc import build_common_cartridge, vcard_text
from apps.education.exports.common import safe_identifier, xml_safe, xml_safe_data
from apps.education.exports.gift import build_question as gift_question
from apps.education.exports.moodle import MOODLE_GRADES, multichoice_fractions, split_grades
from apps.education.exports.qti3 import build_item_xml
from apps.education.models import (
    ActivityQuestion, AssessmentQuestion, CurriculumStandard, LessonActivity, LessonPlan, LOMGeneral,
    Rubric, RubricCriterion,
)
from apps.education.pdf import build_lesson_plan_story
from apps.education.player import unit_data
from apps.education.serializers import MAX_ACTIVITIES_PER_PLAN, MAX_QUESTIONS_PER_ACTIVITY
from apps.education.tests_curriculum import CurriculumTest, _Resp
from apps.education.tests_exports import SNAPSHOT, ExportFixture, _body, story_text
from apps.heritage.models import HeritageItem
from apps.routes.models import HeritageRoute
from apps.users.models import UserProfile

User = get_user_model()
SECRET = 'DESCRIPCION-PRIVADA-DEL-BORRADOR'


def _activities_payload(plan):
    return [{'id': str(a.id), 'order': a.order, 'title': a.title, 'kind': a.kind,
             'activity_type': a.activity_type, 'instructions': a.instructions,
             'heritage_item': str(a.heritage_item_id) if a.heritage_item_id else None,
             'route': str(a.route_id) if a.route_id else None,
             'visualization': str(a.visualization_id) if a.visualization_id else None}
            for a in plan.activities.order_by('order')]


def _draft_item(fixture, city=None, status='draft', title='BORRADOR-AJENO'):
    item = fixture.item
    return HeritageItem.objects.create(
        city=city or fixture.city, title=title, description=SECRET,
        heritage_type=item.heritage_type, heritage_category=item.heritage_category, parish=item.parish,
        location='POINT(0 0)', status=status, contributor=fixture.tourist,
    )


# ---- 1 · unpublished bound content ------------------------------------------

@patch('apps.education.player.visualization_snapshot', lambda viz: dict(SNAPSHOT))
class UnpublishedBoundContentTest(ExportFixture):
    def _patch(self, payload, user=None):
        self.client.force_authenticate(user=user or self.author)
        return self.client.patch(f'/api/v1/lesson-plans/{self.plan.id}/', payload, format='json')

    def test_binding_a_draft_or_foreign_item_is_rejected(self):
        draft = _draft_item(self)
        acts = _activities_payload(self.plan)
        acts[0]['heritage_item'] = str(draft.id)
        r = self._patch({'activities': acts})
        self.assertEqual(r.status_code, 400, r.data)
        other_city = make_city(slug='otra', name='Otra')
        foreign = _draft_item(self, city=other_city, status='published', title='Ajeno publicado')
        acts[0]['heritage_item'] = str(foreign.id)
        self.assertEqual(self._patch({'activities': acts}).status_code, 400)
        self.assertEqual(LessonActivity.objects.get(pk=self.a_content.pk).heritage_item_id, self.item.id)

    def test_binding_a_draft_route_is_rejected(self):
        route = HeritageRoute.objects.create(city=self.city, title='Ruta borrador', description='x',
                                             creator=self.author, status='draft')
        acts = _activities_payload(self.plan)
        acts[0]['route'] = str(route.id)
        self.assertEqual(self._patch({'activities': acts}).status_code, 400)
        self.assertEqual(self._patch({'related_route': str(route.id)}).status_code, 400)
        route.status = 'published'
        route.save()
        self.assertEqual(self._patch({'activities': acts}).status_code, 200)
        self.assertEqual(self._patch({'related_route': str(route.id)}).status_code, 200)

    def test_an_unchanged_binding_survives_unpublishing(self):
        HeritageItem.objects.filter(pk=self.item.pk).update(status='archived')
        r = self._patch({'title': 'Nuevo título', 'activities': _activities_payload(self.plan)})
        self.assertEqual(r.status_code, 200, r.data)

    def test_unpublished_item_is_skipped_everywhere(self):
        HeritageItem.objects.filter(pk=self.item.pk).update(status='draft', description=SECRET)
        plan = LessonPlan.objects.get(pk=self.plan.pk)
        # Read serializer, for a non-editor (anonymous) — but the editor still sees the binding.
        anon = APIClient().get(f'/api/v1/lesson-plans/{plan.id}/')
        self.assertEqual(anon.status_code, 200)
        self.assertNotIn('Catedral de Riobamba', anon.content.decode())
        first = anon.data['activities'][0]
        self.assertIsNone(first['heritage_item'])
        self.assertIsNone(first['heritage_item_title'])
        mine = self.get_as(self.author, f'/api/v1/lesson-plans/{plan.id}/')
        self.assertEqual(mine.data['activities'][0]['heritage_item_title'], 'Catedral de Riobamba')
        # PDFs.
        for audience in ('participant', 'teacher'):
            text = story_text(build_lesson_plan_story(plan, audience))
            self.assertNotIn(SECRET, text)
            self.assertNotIn('Llega a: Catedral', text)
        # Attribution (all packages) and the hp-player data (SCORM / cmi5 / CC).
        from apps.education.exports import export_context
        _a, _g, attribution = export_context(plan)
        self.assertEqual(attribution['sources'], [])
        data, media = unit_data(plan)
        self.assertTrue(all(a['content'] is None for a in data['activities']))
        self.assertEqual(media, {})
        # Common Cartridge.
        zf = zipfile.ZipFile(io.BytesIO(_body(self.get_as(self.author, self.url('export-cc')))))
        self.assertFalse(any(SECRET.encode() in zf.read(n) or b'Catedral de Riobamba' in zf.read(n)
                             for n in zf.namelist() if n.endswith(('.html', '.xml'))))

    def test_draft_bank_questions_are_not_exported(self):
        lom = LOMGeneral.objects.create(heritage_item=_draft_item(self), title='Banco borrador', language='es')
        AssessmentQuestion.objects.create(lom_general=lom, question_type='true_false', prompt='PREGUNTA-BORRADOR',
                                          correct_response='true')
        LessonActivity.objects.filter(pk=self.a_discussion.pk).update(lom_general=lom)
        from apps.education.exports import export_context
        _a, groups, _attr = export_context(LessonPlan.objects.get(pk=self.plan.pk))
        self.assertNotIn('PREGUNTA-BORRADOR', json.dumps(groups))


# ---- 2 / 3 · XML-illegal characters and NCName ids --------------------------

@patch('apps.education.player.visualization_snapshot', lambda viz: dict(SNAPSHOT))
class XmlSafetyTest(ExportFixture):
    def test_xml_safe(self):
        self.assertEqual(xml_safe('a\x0bb\x00c\x1bd￾e￿\ud800f\tg\nh\ri'), 'abcdef\tg\nh\ri')
        self.assertEqual(xml_safe('ñ € 𝄞'), 'ñ € 𝄞')
        self.assertEqual(xml_safe(3), 3)
        self.assertEqual(xml_safe_data({'a': ['x\x0b', {'b': '\x01y'}], 'n': 1}), {'a': ['x', {'b': 'y'}], 'n': 1})

    def test_every_export_is_well_formed_with_control_characters(self):
        LessonPlan.objects.filter(pk=self.plan.pk).update(title='Unidad\x0bcon tab vertical', summary='R\x01')
        ActivityQuestion.objects.filter(pk=self.q_single.pk).update(
            prompt='Pregunta \x1b[31m rara', feedback='F\x0c', choices=[
                {'id': 'a\x02', 'text': 'San\x07 Pedro', 'correct': True}, {'id': 'b', 'text': 'La Merced'}])
        User.objects.filter(pk=self.author.pk).update(first_name='Ana\x0b')
        moodle = self.get_as(self.author, self.url('export-moodle-xml'))
        self.assertEqual(moodle.status_code, 200)
        ET.fromstring(_body(moodle))
        gift = self.get_as(self.author, self.url('export-gift'))
        self.assertEqual(gift.status_code, 200)
        self.assertNotRegex(_body(gift).decode(), '[\x00-\x08\x0b\x0c\x0e-\x1f]')
        for action in ('export-qti3', 'export-cc', 'export-scorm'):
            resp = self.get_as(self.author, self.url(action))
            self.assertEqual(resp.status_code, 200, action)
            zf = zipfile.ZipFile(io.BytesIO(_body(resp)))
            for name in zf.namelist():
                if name.endswith('.xml'):
                    ET.fromstring(zf.read(name))  # raises if ill-formed
                if name.endswith(('.xml', '.html')):
                    self.assertNotRegex(zf.read(name).decode(), '[\x00-\x08\x0b\x0c\x0e-\x1f]', name)
        lom = LOMGeneral.objects.create(heritage_item=self.item, title='Banco\x0b', language='es')
        AssessmentQuestion.objects.create(lom_general=lom, question_type='single_choice', prompt='¿\x0b?',
                                          choices=[{'id': 'a', 'text': 'A\x01', 'correct': True}])
        for version in ('2.1', '3.0'):
            resp = self.get_as(self.author, f'/api/v1/lom-questions/export-qti/?lom_general={lom.id}&version={version}')
            self.assertEqual(resp.status_code, 200)
            zf = zipfile.ZipFile(io.BytesIO(_body(resp)))
            for name in zf.namelist():
                if name.endswith('.xml'):
                    ET.fromstring(zf.read(name))

    def test_illegal_characters_are_stripped_on_write(self):
        self.client.force_authenticate(user=self.author)
        r = self.client.patch(f'/api/v1/lesson-plans/{self.plan.id}/',
                              {'title': 'A\u000bB', 'objectives': ['x\u001by']}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        plan = LessonPlan.objects.get(pk=self.plan.pk)
        self.assertEqual((plan.title, plan.objectives), ('AB', ['xy']))
        r = self.client.put(f'/api/v1/lesson-activities/{self.a_quiz.id}/questions/', [
            {'question_type': 'single_choice', 'prompt': 'P\x0b', 'feedback': 'F\x01',
             'choices': [{'id': 'a', 'text': 'Uno\x1b', 'correct': True}, {'id': 'b', 'text': 'Dos'}]},
        ], format='json')
        self.assertEqual(r.status_code, 200, r.data)
        q = self.a_quiz.questions.get()
        self.assertEqual((q.prompt, q.feedback, q.choices[0]['text']), ('P', 'F', 'Uno'))

    def test_ncname_rejects_trailing_newline(self):
        self.assertEqual(safe_identifier('a\n', 'CHOICE_1', set()), 'CHOICE_1')
        self.assertEqual(safe_identifier('ok_1', 'CHOICE_1', set()), 'ok_1')
        xml = build_item_xml({'question_type': 'single_choice', 'prompt': 'p',
                              'choices': [{'id': 'a\n', 'text': 'A', 'correct': True}, {'id': 'b', 'text': 'B'}]},
                             'ITEM-1')
        root = ET.fromstring(xml)
        ids = [n.get('identifier') for n in root.iter() if n.tag.endswith('qti-simple-choice')]
        self.assertEqual(ids, ['CHOICE_1', 'b'])
        self.assertNotIn('a\n', xml)


# ---- 4 · PDF robustness -----------------------------------------------------

class PdfRobustnessTest(ExportFixture):
    def test_long_materials_participant_pdf_for_anonymous(self):
        LessonActivity.objects.filter(pk=self.a_field.pk).update(materials='cuerda ' * 4000)
        resp = APIClient().get(self.url('export-pdf', audience='participant'))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(_body(resp).startswith(b'%PDF-'))

    def test_long_rubric_levels_teacher_pdf(self):
        rubric = Rubric.objects.create(lesson=self.plan, title='R')
        RubricCriterion.objects.create(rubric=rubric, order=0, label='L' * 200, max_points=4,
                                       levels=[{'level': 'nivel ' * 3000, 'points': 1}])
        resp = self.get_as(self.author, self.url('export-pdf'))
        self.assertEqual(resp.status_code, 200)
        text = story_text(build_lesson_plan_story(LessonPlan.objects.get(pk=self.plan.pk), 'teacher'))
        self.assertIn('…', text)

    def test_layout_error_is_a_400(self):
        from reportlab.platypus.doctemplate import LayoutError
        with patch('apps.education.pdf.SimpleDocTemplate.build', side_effect=LayoutError('too big')):
            resp = self.get_as(self.author, self.url('export-pdf'))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['code'], 'pdf_layout')


# ---- 5 · throttling and plan-size caps --------------------------------------

class ExportThrottleAndCapsTest(ExportFixture):
    def test_every_export_action_uses_the_export_scope(self):
        from django.conf import settings
        from apps.education.views import AssessmentQuestionViewSet, LessonPlanViewSet

        self.assertIn('export', settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'])
        actions = [name for name in dir(LessonPlanViewSet) if name.startswith('export_')]
        self.assertEqual(sorted(actions), ['export_cc', 'export_gift', 'export_moodle_xml', 'export_pdf',
                                           'export_qti3', 'export_scorm'])
        for name in actions:
            self.assertEqual(getattr(LessonPlanViewSet, name).kwargs.get('throttle_scope'), 'export', name)
        self.assertEqual(AssessmentQuestionViewSet.export_qti.kwargs.get('throttle_scope'), 'export')

    def test_exports_are_rate_limited(self):
        cache.clear()
        rates = {**ScopedRateThrottle.THROTTLE_RATES, 'export': '3/min'}
        with patch.object(ScopedRateThrottle, 'THROTTLE_RATES', rates):
            codes = [self.get_as(self.author, self.url(a)).status_code
                     for a in ('export-gift', 'export-moodle-xml', 'export-pdf', 'export-qti3')]
            self.assertEqual(codes, [200, 200, 200, 429])
            anon = APIClient()
            codes = [anon.get(self.url('export-pdf', audience='participant')).status_code for _ in range(4)]
            self.assertEqual(codes, [200, 200, 200, 429])
            # Other actions are not throttled by the export scope.
            self.assertEqual(self.get_as(self.author, f'/api/v1/lesson-plans/{self.plan.id}/').status_code, 200)

    def test_activity_cap(self):
        self.client.force_authenticate(user=self.author)
        acts = [{'order': i, 'title': f'A{i}', 'kind': 'content', 'activity_type': 'explore'}
                for i in range(MAX_ACTIVITIES_PER_PLAN + 1)]
        r = self.client.patch(f'/api/v1/lesson-plans/{self.plan.id}/', {'activities': acts}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/v1/lesson-plans/', {'title': 'Grande', 'activities': acts}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(f'/api/v1/lesson-plans/{self.plan.id}/',
                              {'activities': acts[:MAX_ACTIVITIES_PER_PLAN]}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_question_cap(self):
        self.client.force_authenticate(user=self.author)
        q = {'question_type': 'true_false', 'prompt': 'P', 'correct_response': 'true'}
        url = f'/api/v1/lesson-activities/{self.a_quiz.id}/questions/'
        self.assertEqual(self.client.put(url, [q] * (MAX_QUESTIONS_PER_ACTIVITY + 1), format='json').status_code, 400)
        self.assertEqual(self.client.put(url, [q] * MAX_QUESTIONS_PER_ACTIVITY, format='json').status_code, 200)
        lom = LOMGeneral.objects.create(heritage_item=self.item, title='Banco', language='es')
        AssessmentQuestion.objects.create(lom_general=lom, question_type='true_false', prompt='B',
                                          correct_response='true')
        LessonActivity.objects.filter(pk=self.a_quiz.pk).update(lom_general=lom)
        r = self.client.post(f'/api/v1/lesson-activities/{self.a_quiz.id}/import-bank/')
        self.assertEqual(r.status_code, 400)

    @patch('apps.education.player.visualization_snapshot', lambda viz: dict(SNAPSHOT))
    def test_cc_streams_media_into_the_zip(self):
        from apps.education.exports import export_context
        plan = LessonPlan.objects.get(pk=self.plan.pk)
        _a, groups, attribution = export_context(plan)
        with patch('apps.education.exports.cc.shutil.copyfileobj', wraps=__import__('shutil').copyfileobj) as copy:
            out, _name = build_common_cartridge(plan, groups, attribution)
        self.assertTrue(copy.called)
        zf = zipfile.ZipFile(out)
        images = [n for n in zf.namelist() if n.startswith('web_resources/media/')]
        self.assertEqual(len(images), 1)
        self.assertEqual(zf.read(images[0]), b'\xff\xd8fake-jpg')


# ---- 6 · duplicate into another country --------------------------------------

class DuplicateAcrossCountriesTest(ExportFixture):
    def test_standards_of_another_country_are_dropped_and_reported(self):
        make_city(slug='tarragona', name='Tarragona', country='ES', country_name='España')
        ec = CurriculumStandard.objects.create(code='CS.EC.1', country='EC', framework='MINEDUC', description='EC')
        self.plan.standards.set([ec])
        self.client.force_authenticate(user=self.other_teacher)
        r = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/duplicate/', {'city': 'tarragona'},
                             format='json')
        self.assertEqual(r.status_code, 201, r.data)
        clone = LessonPlan.objects.get(pk=r.data['id'])
        self.assertEqual(clone.city.country, 'ES')
        self.assertFalse(clone.standards.exists())
        dropped = [d for d in r.data['adaptation']['details'] if d['field'] == 'standard']
        self.assertEqual(dropped, [{'field': 'standard', 'source_title': 'CS.EC.1 (MINEDUC)', 'matched_title': None}])
        # A same-city duplicate keeps them.
        r = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/duplicate/', {}, format='json')
        self.assertEqual(list(LessonPlan.objects.get(pk=r.data['id']).standards.all()), [ec])

    def test_adaptation_never_binds_a_draft(self):
        tgn = make_city(slug='tarragona', name='Tarragona', country='ES', country_name='España')
        _draft_item(self, city=tgn, title='Catedral de Riobamba')  # same title, draft, other city
        self.client.force_authenticate(user=self.other_teacher)
        r = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/duplicate/', {'city': 'tarragona'},
                             format='json')
        clone = LessonPlan.objects.get(pk=r.data['id'])
        self.assertFalse(clone.activities.filter(heritage_item__isnull=False).exists())


# ---- 7 · bank QTI export visibility -------------------------------------------

class BankQtiVisibilityTest(ExportFixture):
    def test_a_draft_items_bank_is_not_exportable_by_other_teachers(self):
        draft = _draft_item(self)
        lom = LOMGeneral.objects.create(heritage_item=draft, title='Banco borrador', language='es')
        AssessmentQuestion.objects.create(lom_general=lom, question_type='true_false', prompt='P',
                                          correct_response='true')
        url = f'/api/v1/lom-questions/export-qti/?lom_general={lom.id}'
        self.assertEqual(self.get_as(self.other_teacher, url).status_code, 404)
        self.assertEqual(self.get_as(self.other_teacher, url + '&version=3.0').status_code, 404)
        HeritageItem.objects.filter(pk=draft.pk).update(status='published')
        self.assertEqual(self.get_as(self.other_teacher, url).status_code, 200)
        self.assertEqual(self.get_as(self.other_teacher, '/api/v1/lom-questions/export-qti/?lom_general=nope')
                         .status_code, 400)


# ---- 8 · Moodle grade fractions ---------------------------------------------

class MoodleFractionsTest(SimpleTestCase):
    ALLOWED = {f'{g:.5f}' for g in MOODLE_GRADES}

    def test_split_grades_1_to_12(self):
        for n in range(1, 13):
            with self.subTest(n=n):
                grades = split_grades(n)
                self.assertEqual(len(grades), n)
                for g in grades:
                    self.assertIn(f'{g:.5f}', self.ALLOWED)
                self.assertLessEqual(sum(grades), 100 + 1e-6)
                self.assertGreaterEqual(sum(grades), 99.99)

    def test_choices_with_1_to_12_correct_and_wrong(self):
        for n_correct in range(1, 13):
            for n_wrong in range(0, 13):
                choices = ([{'correct': True}] * n_correct) + ([{'correct': False}] * n_wrong)
                with self.subTest(correct=n_correct, wrong=n_wrong):
                    weights = multichoice_fractions(choices)
                    positive = [w for w in weights if w > 0]
                    negative = [w for w in weights if w < 0]
                    self.assertEqual((len(positive), len(negative)), (n_correct, n_wrong))
                    self.assertLessEqual(sum(positive), 100 + 1e-6)
                    self.assertGreaterEqual(sum(negative), -100 - 1e-6)
                    for w in weights:
                        self.assertIn(f'{abs(w):.5f}', self.ALLOWED)

    def test_eleven_correct_in_gift(self):
        q = {'question_type': 'multiple_choice', 'prompt': 'P', 'feedback': '', 'ai_generated': False,
             'choices': [{'id': str(i), 'text': f'C{i}', 'correct': i < 11} for i in range(12)]}
        text = gift_question(1, q)
        self.assertEqual(text.count('~%10%'), 9)
        self.assertEqual(text.count('~%5%'), 2)
        self.assertEqual(text.count('~%-100%'), 1)


# ---- 9 · vCard injection ----------------------------------------------------

@patch('apps.education.player.visualization_snapshot', lambda viz: dict(SNAPSHOT))
class VCardTest(ExportFixture):
    def test_vcard_text(self):
        self.assertEqual(vcard_text('Ana\r\nEMAIL:x@y.z'), 'Ana EMAIL:x@y.z')
        self.assertEqual(vcard_text('Pérez; Ana, Dra\\'), 'Pérez\\; Ana\\, Dra\\\\')

    def test_author_name_cannot_inject_vcard_properties(self):
        User.objects.filter(pk=self.author.pk).update(first_name='Ana\nEMAIL:evil@example.com', last_name='P;é,rez')
        zf = zipfile.ZipFile(io.BytesIO(_body(self.get_as(self.author, self.url('export-cc')))))
        lom = zf.read('web_resources/metadata/lom.xml').decode()
        self.assertIn('FN:Ana EMAIL:evil@example.com P\\;é\\,rez', lom)
        self.assertNotIn('\nEMAIL:', lom)


# ---- 10 · seed_education ownership -------------------------------------------

class SeedOwnershipTest(TestCase):
    TITLE = 'Nuestro centro histórico: leer la ciudad de Riobamba'

    def setUp(self):
        self.city = make_city(slug='riobamba', name='Riobamba')
        self.seeder = User.objects.create_user(email='seed@example.com', password='pw')

    def seed(self, **options):
        call_command('seed_education', 'riobamba', stdout=io.StringIO(), **options)

    def test_author_must_be_explicit_outside_development(self):
        User.objects.create_superuser(email='root@example.com', password='pw')
        with self.assertRaises(CommandError):
            self.seed()
        self.assertFalse(LessonPlan.objects.exists())

    def test_dev_author_is_the_first_superuser_never_b_at_b(self):
        User.objects.create_user(email='b@b.com', password='pw')  # anyone can register this address
        root = User.objects.create_superuser(email='root@example.com', password='pw')
        self.seed(dev_author=True)
        self.assertEqual(set(LessonPlan.objects.values_list('author', flat=True)), {root.pk})
        with override_settings(DEBUG=True):
            self.seed()  # DEBUG implies the development fallback
        self.assertEqual(LessonPlan.objects.count(), 5)

    def test_a_teachers_plan_with_the_same_title_is_never_touched(self):
        teacher = User.objects.create_user(email='t@example.com', password='pw')
        mine = LessonPlan.objects.create(city=self.city, title=self.TITLE, author=teacher, status='draft',
                                         visibility='private', summary='MI RESUMEN PRIVADO')
        act = LessonActivity.objects.create(lesson=mine, order=1, title='Mi actividad', kind='quiz')
        ActivityQuestion.objects.create(activity=act, order=7, question_type='short_answer', prompt='MI PREGUNTA')
        twin = LessonPlan.objects.create(city=self.city, title=self.TITLE, author=teacher)
        self.seed(author_email='seed@example.com')
        mine.refresh_from_db()
        self.assertEqual((mine.author, mine.status, mine.visibility, mine.summary, mine.seed_key),
                         (teacher, 'draft', 'private', 'MI RESUMEN PRIVADO', ''))
        self.assertTrue(ActivityQuestion.objects.filter(prompt='MI PREGUNTA').exists())
        self.assertTrue(LessonPlan.objects.filter(pk=twin.pk, author=teacher).exists())
        seeded = LessonPlan.objects.get(city=self.city, title=self.TITLE, author=self.seeder)
        self.assertEqual(seeded.seed_key, 'riobamba:centro-historico')

    def test_rerun_is_idempotent_with_stable_question_ids(self):
        self.seed(author_email='seed@example.com')
        ids = set(ActivityQuestion.objects.values_list('id', flat=True))
        plans = set(LessonPlan.objects.values_list('id', flat=True))
        self.seed(author_email='seed@example.com')
        self.assertEqual(set(ActivityQuestion.objects.values_list('id', flat=True)), ids)
        self.assertEqual(set(LessonPlan.objects.values_list('id', flat=True)), plans)

    def test_duplicated_question_positions_do_not_crash(self):
        self.seed(author_email='seed@example.com')
        quiz = LessonActivity.objects.filter(lesson__author=self.seeder, kind='quiz').first()
        first = quiz.questions.order_by('order').first()
        ActivityQuestion.objects.create(activity=quiz, order=first.order, question_type='short_answer', prompt='X')
        self.seed(author_email='seed@example.com')
        self.assertTrue(ActivityQuestion.objects.filter(pk=first.pk).exists())
        self.assertFalse(ActivityQuestion.objects.filter(prompt='X').exists())

    def test_a_plan_seeded_before_seed_keys_is_adopted(self):
        legacy = LessonPlan.objects.create(city=self.city, title=self.TITLE, author=self.seeder)
        self.seed(author_email='seed@example.com')
        legacy.refresh_from_db()
        self.assertEqual(legacy.seed_key, 'riobamba:centro-historico')
        self.assertEqual(LessonPlan.objects.filter(title=self.TITLE).count(), 1)


# ---- 11 · curriculum alignment input ---------------------------------------

class CurriculumAlignInputTest(CurriculumTest):
    def _call(self, body, content='{"suggestions": []}'):
        env = {'AI_PROVIDER': '', 'AI_MODEL': '', 'AI_BASE_URL': '', 'AI_API_KEY_ENV': '', 'ZAI_API_KEY': 'k'}
        from apps.ai_services.ai_config import reload_ai_config
        with patch.dict(os.environ, env):
            reload_ai_config()
            try:
                with patch('apps.ai_services.llm.httpx.post', return_value=_Resp({
                        'choices': [{'message': {'content': content}, 'finish_reason': 'stop'}],
                        'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2}})) as post:
                    r = self.client.post('/api/v1/ai/assist/curriculum-align/', body, format='json')
            finally:
                reload_ai_config()
        return r, post

    def test_non_object_body_is_a_400(self):
        for body in ([1, 2], 'texto', 3):
            r, post = self._call(body)
            self.assertEqual(r.status_code, 400, body)
            self.assertFalse(post.called)

    def test_unit_text_sent_to_the_provider_is_bounded(self):
        plan = LessonPlan.objects.create(city=self.tgn, author=self.teacher, title='T',
                                         objectives=['x' * 200000, 'z' * 50], summary='y' * 200000)
        for i in range(30):
            LessonActivity.objects.create(lesson=plan, order=i, title=f'a{i}', kind='content',
                                          instructions='<p>' + 'w' * 5000 + '</p>')
        r, post = self._call({'lesson': str(plan.id)})
        self.assertEqual(r.status_code, 200, r.data)
        unit = json.loads(post.call_args.kwargs['json']['messages'][1]['content'])['unit']
        self.assertLessEqual(len(unit['summary']) + sum(len(o) for o in unit['objectives']), 4000)
        self.assertLessEqual(len(unit['activities']), 20)
        self.assertLessEqual(sum(len(a['instructions']) for a in unit['activities']), 6000)

    def test_codes_repeated_across_frameworks_do_not_collide(self):
        lomloe = CurriculumStandard.objects.get(country='ES', framework='LOMLOE', code='GH.CE.7')
        other = CurriculumStandard.objects.create(country='ES', framework='OTRO', code='GH.CE.7',
                                                  description='Otro marco')
        plan = LessonPlan.objects.create(city=self.tgn, author=self.teacher, title='T')
        content = json.dumps({'suggestions': [{'code': 'OTRO:GH.CE.7', 'reason': 'a'},
                                              {'code': 'GH.CE.7', 'framework': 'LOMLOE', 'reason': 'b'},
                                              {'code': 'GH.CE.7', 'reason': 'ambiguo'}]})
        r, post = self._call({'lesson': str(plan.id)}, content)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([s['id'] for s in r.data['suggestions']], [str(other.id), str(lomloe.id)])
        catalogue = json.loads(post.call_args.kwargs['json']['messages'][1]['content'])['catalogue']
        self.assertTrue(any(line.startswith('LOMLOE:GH.CE.7 | LOMLOE') for line in catalogue))
        self.assertTrue(any(line.startswith('OTRO:GH.CE.7 | OTRO') for line in catalogue))


# ---- 12 · e-mail exposure ----------------------------------------------------

class AuthorNameTest(ExportFixture):
    def test_author_name_never_falls_back_to_the_email(self):
        plan = LessonPlan.objects.create(city=self.city, title='P', author=self.other_teacher,
                                         status='published', visibility='public')
        url = f'/api/v1/lesson-plans/{plan.id}/'
        r = APIClient().get(url)
        self.assertEqual(r.data['author_name'], 'Docente')
        self.assertNotIn('otro@example.com', r.content.decode())
        UserProfile.objects.filter(user=self.other_teacher).update(display_name='Profe Otro')
        self.assertEqual(APIClient().get(url).data['author_name'], 'Profe Otro')
        User.objects.filter(pk=self.other_teacher.pk).update(first_name='Olga', last_name='Ruiz')
        self.assertEqual(APIClient().get(url).data['author_name'], 'Olga Ruiz')


# ---- 13 · seeded content corrections ------------------------------------------

class SeededContentCorrectionsTest(SimpleTestCase):
    def _item(self, slug, title):
        return next(i for i in import_module(f'data.cities.{slug}').ITEMS if i['title'] == title)

    def test_balbanera_earthquake_is_1797(self):
        text = self._item('riobamba', 'Iglesia de Balbanera')['description']
        self.assertIn('terremoto de 1797', text)
        edu = json.dumps(import_module('data.education.riobamba').LESSON_PLANS, ensure_ascii=False)
        self.assertNotIn('1977', edu)
        self.assertNotIn('1977', text)

    def test_pretorio_is_castell_del_rei(self):
        text = self._item('tarragona', 'Pretorio Romano (Torre del Pretorio)')['description']
        self.assertIn('Castell del Rei', text)
        edu = import_module('data.education.tarragona').LESSON_PLANS
        dump = json.dumps(edu, ensure_ascii=False)
        self.assertNotIn('Casa del Rei', dump)
        answers = [q['correct_response'] for p in edu for a in p['activities'] for q in a.get('questions', [])
                   if 'Pretorio' in q['prompt'] and q['question_type'] == 'short_answer']
        self.assertEqual(answers, ['Castell del Rei'])


class OversizePlanExportTest(TestCase):
    def test_plans_written_before_the_caps_are_not_exported(self):
        from django.contrib.auth import get_user_model

        from apps.cities.testing import make_city
        from apps.education.models import LessonActivity, LessonPlan
        from rest_framework.test import APIClient

        city = make_city(slug='riobamba', name='Riobamba')
        author = get_user_model().objects.create_user(email='big@example.com', password='pw', is_staff=True)
        plan = LessonPlan.objects.create(city=city, author=author, title='Enorme', status='published')
        LessonActivity.objects.bulk_create([LessonActivity(lesson=plan, title=f'A{i}', order=i) for i in range(61)])
        client = APIClient()
        client.force_authenticate(user=author)
        r = client.get(f'/api/v1/lesson-plans/{plan.id}/export-pdf/?audience=participant')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(str(r.data['code']), 'plan_too_large')
