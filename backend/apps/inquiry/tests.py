"""V3 Fase 3: inquiry engine, visibility, study-data rules, stories → units,
the study analysis panel and the inquiry AI assistants."""

import json
import os
from contextlib import contextmanager
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.cities.testing import make_city
from apps.education.models import LessonActivity, LessonPlan
from apps.heritage.models import HeritageCategory, HeritageItem, HeritageRelation, HeritageType, Parish, Tag
from apps.learning.models import Enrollment, LearningGroup
from apps.research.models import (
    Campaign, ConsentForm, ConsentRecord, FieldEvidence, Instrument, InstrumentItem, InstrumentResponse, Study,
    StudyCondition, StudyMember,
)
from apps.research.pseudonyms import user_pseudonym
from apps.users.models import UserProfile, UserRole

from . import engine
from .models import DataStory, ResearchQuestion, Visualization

User = get_user_model()
_POST = 'apps.ai_services.llm.httpx.post'
_STREAM = 'apps.ai_services.llm.httpx.stream'


def _square(x, y, size=1.0):
    return MultiPolygon(Polygon(((x, y), (x + size, y), (x + size, y + size), (x, y + size), (x, y))))


class InquiryBase(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.client = APIClient()
        self.city = make_city(slug='riobamba', name='Riobamba')
        self.other = make_city(slug='tarragona', name='Tarragona', country_name='España')
        self.client.credentials(HTTP_X_CITY='riobamba')
        teacher_role, _ = UserRole.objects.get_or_create(slug='teacher', defaults={'name': 'Teacher'})
        researcher_role, _ = UserRole.objects.get_or_create(slug='researcher', defaults={'name': 'Researcher'})
        self.teacher = User.objects.create_user(email='prof@example.com', password='pw')
        UserProfile.objects.create(user=self.teacher, role=teacher_role, display_name='Profe')
        self.researcher = User.objects.create_user(email='inv@example.com', password='pw')
        UserProfile.objects.create(user=self.researcher, role=researcher_role)
        self.citizen = User.objects.create_user(email='ciud@example.com', password='pw')
        self.stranger = User.objects.create_user(email='otro@example.com', password='pw')

        self.tangible = HeritageType.objects.create(name='Tangible', slug='tangible')
        self.intangible = HeritageType.objects.create(name='Inmaterial', slug='inmaterial')
        self.arq = HeritageCategory.objects.create(name='Arquitectura', slug='arquitectura')
        self.fiesta = HeritageCategory.objects.create(name='Fiestas', slug='fiestas')
        self.centro = Parish.objects.create(city=self.city, name='Centro', population=2000,
                                            boundary=_square(0, 0))
        self.lizarzaburu = Parish.objects.create(city=self.city, name='Lizarzaburu', population=500,
                                                 boundary=_square(1, 0))
        t_parish = Parish.objects.create(city=self.other, name='Part Alta', population=1000)

        def item(title, *, cat=None, htype=None, parish=None, year=None, status='published', city=None, at=(0.5, 0.5),
                 description='Templo de piedra reconstruido'):
            return HeritageItem.objects.create(
                title=title, description=description, status=status, city=city or self.city,
                heritage_type=htype or self.tangible, heritage_category=cat or self.arq,
                parish=parish or self.centro, location=Point(*at), date_start=year,
            )
        self.catedral = item('Catedral', year=1797)
        self.basilica = item('Basílica', year=1883)
        self.estacion = item('Estación', year=1905, parish=self.lizarzaburu, at=(1.5, 0.5))
        self.carnaval = item('Carnaval', cat=self.fiesta, htype=self.intangible, year=None,
                             description='Fiesta con coplas y agua')
        self.draft = item('Borrador oculto', status='pending', year=1500)
        self.anfiteatro = item('Anfiteatro', city=self.other, parish=t_parish, year=-100)
        tag = Tag.objects.create(name='Terremoto', slug='terremoto')
        self.catedral.tags.add(tag)
        HeritageRelation.objects.create(from_item=self.catedral, to_item=self.basilica, relation_type='same_period')
        HeritageRelation.objects.create(from_item=self.catedral, to_item=self.draft, relation_type='related_to')

    def run_spec(self, **spec):
        return engine.run(engine.validate_spec(spec), city=self.city)


class EngineValidationTest(InquiryBase):
    def test_specs_are_checked_against_the_catalogue(self):
        bad = [
            {'source': 'users'},
            {'source': 'heritage_items', 'group_by': ['email']},
            {'source': 'heritage_items', 'chart': 'bar'},  # bar needs a dimension
            {'source': 'heritage_items', 'chart': 'stacked_bar', 'group_by': ['city']},
            {'source': 'heritage_items', 'chart': 'map_points', 'group_by': ['city']},
            {'source': 'heritage_items', 'group_by': ['city'], 'measure': 'per_1000'},
            {'source': 'heritage_items', 'group_by': ['city'], 'filters': {'contributor': ['x']}},
            {'source': 'heritage_items', 'group_by': ['city'], 'cities': ['a'] * 7},
            {'source': 'field_evidence', 'group_by': ['campaign']},  # study required
            {'source': 'routes', 'chart': 'network'},
            'SELECT * FROM users_user',
        ]
        for spec in bad:
            with self.assertRaises(ValidationError, msg=spec):
                engine.validate_spec(spec)
        clean = engine.validate_spec({'source': 'heritage_items', 'group_by': ['heritage_category'],
                                      'options': {'limit': 9999}})
        self.assertEqual((clean['chart'], clean['measure'], clean['options']['limit']), ('bar', 'count', 200))


class EngineDataTest(InquiryBase):
    def test_counts_cover_published_items_of_the_city_only(self):
        data = self.run_spec(source='heritage_items', group_by=['heritage_category'])
        self.assertEqual(dict((r[0], r[1]) for r in data['rows']), {'Arquitectura': 3, 'Fiestas': 1})

    def test_share_and_comparison_between_cities(self):
        data = self.run_spec(source='heritage_items', group_by=['city'], measure='share',
                             cities=['riobamba', 'tarragona'])
        self.assertEqual(dict((r[0], r[1]) for r in data['rows']), {'Riobamba': 80.0, 'Tarragona': 20.0})

    def test_time_dimensions(self):
        data = self.run_spec(source='heritage_items', group_by=['century'], chart='timeline',
                             cities=['riobamba', 'tarragona'])
        self.assertEqual([r[0] for r in data['rows']], ['I a. C.', 's. XVIII', 's. XIX', 's. XX'])
        decades = self.run_spec(source='heritage_items', group_by=['decade'], chart='line')
        self.assertEqual([r[0] for r in decades['rows']], ['1790s', '1880s', '1900s'])
        ranged = self.run_spec(source='heritage_items', group_by=['decade'], chart='line',
                               filters={'year_from': 1800, 'year_to': 1900})
        self.assertEqual([r[0] for r in ranged['rows']], ['1880s'])

    def test_per_inhabitant_and_choropleth(self):
        data = self.run_spec(source='heritage_items', group_by=['parish'], measure='per_1000')
        self.assertEqual(dict((r[0], r[1]) for r in data['rows']), {'Centro': 1.5, 'Lizarzaburu': 2.0})
        regions = self.run_spec(source='heritage_items', chart='choropleth')
        self.assertEqual(regions['kind'], 'regions')
        values = {f['properties']['name']: f['properties']['value'] for f in regions['regions']['features']}
        self.assertEqual(values, {'Centro': 3, 'Lizarzaburu': 1})

    def test_points_terms_and_network(self):
        points = self.run_spec(source='heritage_items', chart='map_points')
        self.assertEqual(len(points['points']), 4)
        terms = dict(map(tuple, self.run_spec(source='heritage_items', chart='terms')['rows']))
        self.assertEqual(terms['piedra'], 3)
        self.assertNotIn('con', terms)
        network = self.run_spec(source='relations')
        self.assertEqual(len(network['edges']), 1)  # the edge to the unpublished draft is not shown
        self.assertNotIn(str(self.draft.id), {n['id'] for n in network['nodes']})

    def test_filters(self):
        data = self.run_spec(source='heritage_items', group_by=['heritage_type'], chart='pie',
                             filters={'tag': ['terremoto']})
        self.assertEqual(data['rows'], [['Tangible', 1]])


class StudyFixture(InquiryBase):
    def setUp(self):
        super().setUp()
        self.study = Study.objects.create(title='Campo vs aula', research_question='¿?',
                                          status=Study.STATUS_ACTIVE, created_by=self.researcher)
        self.study.cities.add(self.city)
        StudyMember.objects.create(study=self.study, user=self.researcher, role=StudyMember.ROLE_LEAD)
        self.form = ConsentForm.objects.create(study=self.study, version=1, title='C', body='B',
                                               allows_ai_processing=False)
        self.campaign = Campaign.objects.create(
            study=self.study, city=self.city, title='Oficios', question='¿Qué oficios?', status='open',
            observation_form=[{'code': 'oficio', 'label': 'Oficio', 'type': 'single_choice',
                               'options': ['herrero', 'sastre']},
                              {'code': 'nota', 'label': 'Nota', 'type': 'text'}])
        self.people = []
        for i in range(7):
            user = User.objects.create_user(email=f'p{i}@example.com', password='pw')
            pseudonym = user_pseudonym(self.study, user.id)
            ConsentRecord.objects.create(consent_form=self.form, study=self.study, user=user, pseudonym=pseudonym,
                                         adult_confirmed=True)
            self.people.append((user, pseudonym))
        # 6 accepted in Centro, 1 in Lizarzaburu; one revoked participant's evidence never counts.
        for i, (user, pseudonym) in enumerate(self.people):
            FieldEvidence.objects.create(campaign=self.campaign, city=self.city, user=user, pseudonym=pseudonym,
                                         location=Point(1.5, 0.5) if i == 6 else Point(0.2 + i / 20, 0.5),
                                         observations={'oficio': 'sastre' if i % 2 else 'herrero'},
                                         review_status='accepted')
        revoked = User.objects.create_user(email='rev@example.com', password='pw')
        rp = user_pseudonym(self.study, revoked.id)
        from django.utils import timezone
        ConsentRecord.objects.create(consent_form=self.form, study=self.study, user=revoked, pseudonym=rp,
                                     adult_confirmed=True, revoked_at=timezone.now())
        FieldEvidence.objects.create(campaign=self.campaign, city=self.city, user=revoked, pseudonym=rp,
                                     location=Point(0.5, 0.5), review_status='accepted')

    def study_spec(self, **kw):
        return {'source': 'field_evidence', 'study': str(self.study.id), **kw}


class StudyDataRulesTest(StudyFixture):
    def test_only_the_data_team_uses_study_sources(self):
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post('/api/v1/inquiry/preview/', {'spec': self.study_spec(group_by=['parish'])},
                             format='json')
        self.assertEqual(r.status_code, 403)
        self.client.force_authenticate(user=self.researcher)
        r = self.client.post('/api/v1/inquiry/preview/', {'spec': self.study_spec(group_by=['parish'])},
                             format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(dict((row[0], row[1]) for row in r.data['data']['rows']), {'Centro': 6, 'Lizarzaburu': 1})
        r = self.client.post('/api/v1/inquiry/preview/', {'spec': self.study_spec(chart='map_points')},
                             format='json')
        self.assertEqual(len(r.data['data']['points']), 7)
        self.assertEqual(r.data['data']['points'][0]['lat'], 0.5)  # rounded

    def test_publication_needs_the_lead_and_suppresses_small_cells(self):
        self.client.force_authenticate(user=self.researcher)
        r = self.client.post('/api/v1/inquiry/visualizations/', {
            'title': 'Evidencias por parroquia', 'spec': self.study_spec(group_by=['parish']),
            'visibility': 'public'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        viz_id = r.data['id']
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(f'/api/v1/inquiry/visualizations/{viz_id}/data/').status_code, 404)
        self.client.force_authenticate(user=self.researcher)
        self.assertTrue(self.client.get(f'/api/v1/inquiry/visualizations/{viz_id}/').data['can_approve'])
        self.assertEqual(self.client.post(f'/api/v1/inquiry/visualizations/{viz_id}/approve-publication/')
                         .status_code, 200)
        team = self.client.get(f'/api/v1/inquiry/visualizations/{viz_id}/data/').data['data']
        self.assertEqual(len(team['rows']), 2)
        self.client.force_authenticate(user=None)
        public = self.client.get(f'/api/v1/inquiry/visualizations/{viz_id}/data/').data['data']
        # Lizarzaburu (1 person) is hidden, and Centro with it: otherwise
        # "total − Centro" would give Lizarzaburu away.
        self.assertEqual(public['rows'], [])
        self.assertEqual(public['notes'], [engine.PUBLIC_STUDY_NOTE])

    def test_point_maps_of_participants_are_never_published(self):
        self.client.force_authenticate(user=self.researcher)
        r = self.client.post('/api/v1/inquiry/visualizations/', {
            'title': 'Mapa', 'spec': self.study_spec(chart='map_points'), 'visibility': 'public'}, format='json')
        r = self.client.post(f"/api/v1/inquiry/visualizations/{r.data['id']}/approve-publication/")
        self.assertEqual(r.status_code, 400)

    def test_a_changed_spec_loses_its_approval(self):
        viz = Visualization.objects.create(city=self.city, author=self.researcher, title='V', visibility='public',
                                           spec=engine.validate_spec(self.study_spec(group_by=['parish'])),
                                           publication_approved_by=self.researcher)
        self.client.force_authenticate(user=self.researcher)
        self.client.patch(f'/api/v1/inquiry/visualizations/{viz.id}/',
                          {'spec': self.study_spec(group_by=['obs:oficio'])}, format='json')
        viz.refresh_from_db()
        self.assertIsNone(viz.publication_approved_by)


class StudyPublicationRulesTest(StudyFixture):
    """Fase 3 review: differencing, means, free text, consent for AI,
    approvals, caching and withdrawals."""

    def setUp(self):
        super().setUp()
        self.veloz = Parish.objects.create(city=self.city, name='Veloz', population=900, boundary=_square(2, 0))
        for i in range(7):
            user = User.objects.create_user(email=f'v{i}@example.com', password='pw')
            pseudonym = user_pseudonym(self.study, user.id)
            ConsentRecord.objects.create(consent_form=self.form, study=self.study, user=user, pseudonym=pseudonym,
                                         adult_confirmed=True)
            FieldEvidence.objects.create(campaign=self.campaign, city=self.city, user=user, pseudonym=pseudonym,
                                         location=Point(2.5, 0.5), observations={'oficio': 'herrero', 'nota': f'Soy {i}'},
                                         review_status='accepted')
            self.people.append((user, pseudonym))

    def public(self, **spec):
        return engine.run(engine.validate_spec(self.study_spec(**spec)), city=self.city, public=True,
                          study_access=lambda _id: self.study)

    def test_complementary_suppression_and_shares_over_published_cells(self):
        team = engine.run(engine.validate_spec(self.study_spec(group_by=['parish'])), city=self.city,
                          study_access=lambda _id: self.study)
        self.assertEqual(dict((r[0], r[1]) for r in team['rows']), {'Centro': 6, 'Lizarzaburu': 1, 'Veloz': 7})
        public = self.public(group_by=['parish'])
        self.assertEqual(public['rows'], [['Veloz', 7]])  # Lizarzaburu (1) + the next smallest (Centro)
        share = self.public(group_by=['parish'], measure='share')
        self.assertEqual(share['rows'], [['Veloz', 100.0]])  # over published cells only
        regions = self.public(chart='choropleth')
        props = {f['properties']['name']: f['properties'] for f in regions['regions']['features']}
        self.assertTrue(props['Lizarzaburu']['hidden'])
        self.assertIsNone(props['Centro']['value'])
        self.assertEqual(props['Veloz']['value'], 7)
        with self.assertRaises(ValidationError):  # a published total is refused
            self.public(chart='table')

    def test_free_text_answers_are_never_dimensions(self):
        with self.assertRaises(ValidationError):
            self.public(group_by=['obs:nota'])
        team = engine.run(engine.validate_spec(self.study_spec(group_by=['obs:oficio'])), city=self.city,
                          study_access=lambda _id: self.study)
        self.assertEqual(dict((r[0], r[1]) for r in team['rows']), {'herrero': 11, 'sastre': 3})
        # Public: sastre (3) is hidden, and so is herrero (it would equal total − sastre).
        self.assertEqual(self.public(group_by=['obs:oficio'])['rows'], [])

    def test_mean_cells_count_only_people_who_gave_a_number(self):
        instrument = Instrument.objects.create(study=self.study, code='perfil', title='Perfil')
        InstrumentItem.objects.create(instrument=instrument, code='cat', item_type='single_choice', prompt='?',
                                      options=[{'value': 'a', 'label': 'A'}, {'value': 'b', 'label': 'B'}])
        InstrumentItem.objects.create(instrument=instrument, code='edad', item_type='number', prompt='?')
        InstrumentItem.objects.create(instrument=instrument, code='libre', item_type='text', prompt='?')
        for i, (user, pseudonym) in enumerate(self.people[:12]):
            answers = {'cat': 'a' if i < 7 else 'b', 'libre': 'Me llamo Ana'}
            if i == 0 or i >= 7:
                answers['edad'] = 73 if i == 0 else 30 + i
            InstrumentResponse.objects.create(instrument=instrument, user=user, pseudonym=pseudonym, answers=answers)
        spec = {'source': 'instrument_responses', 'study': str(self.study.id), 'instrument': str(instrument.id),
                'group_by': ['item:cat'], 'measure': 'mean', 'options': {'value_item': 'edad'}}
        public = engine.run(engine.validate_spec(spec), city=self.city, public=True,
                            study_access=lambda _id: self.study)
        # "A" has 7 respondents but ONE age (73): hidden, and B with it.
        self.assertEqual(public['rows'], [])
        with self.assertRaises(ValidationError):
            engine.run(engine.validate_spec({**spec, 'group_by': ['item:libre'], 'measure': 'count'}),
                       city=self.city, study_access=lambda _id: self.study)

    def test_ai_interpretation_counts_only_people_whose_consent_allows_it(self):
        from apps.ai_services.ai_config import reload_ai_config
        env = _env()
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(reload_ai_config)
        reload_ai_config()
        ConsentForm.objects.create(study=self.study, version=2, title='C2', body='B2', allows_ai_processing=True)
        viz = Visualization.objects.create(city=self.city, author=self.researcher, title='Oficios',
                                           spec=engine.validate_spec(self.study_spec(group_by=['obs:oficio'])))
        self.client.force_authenticate(user=self.researcher)
        with patch(_POST) as post:
            r = self.client.post('/api/v1/ai/assist/interpret-visualization/', {'visualization': str(viz.id)},
                                 format='json')
        self.assertEqual(r.status_code, 403)  # v2 allows AI, but nobody accepted it
        post.assert_not_called()

    def test_any_lead_approves_and_edits_reset_approval(self):
        colleague = User.objects.create_user(email='col@example.com', password='pw')
        StudyMember.objects.create(study=self.study, user=colleague, role=StudyMember.ROLE_RESEARCHER)
        self.client.force_authenticate(user=colleague)
        spec = self.study_spec(group_by=['parish'])
        spec['study'] = spec['study'].upper()  # stored canonical
        r = self.client.post('/api/v1/inquiry/visualizations/', {'title': 'Por parroquia', 'spec': spec,
                                                                 'visibility': 'public'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['spec']['study'], str(self.study.id))
        self.assertFalse(r.data['can_approve'])
        viz_id = r.data['id']
        self.client.force_authenticate(user=self.researcher)  # the lead
        self.assertTrue(self.client.get(f'/api/v1/inquiry/visualizations/{viz_id}/').data['can_approve'])
        self.assertEqual(self.client.post(f'/api/v1/inquiry/visualizations/{viz_id}/approve-publication/')
                         .status_code, 200)
        self.client.force_authenticate(user=colleague)
        self.client.patch(f'/api/v1/inquiry/visualizations/{viz_id}/', {'description': 'Lizarzaburu: Ana'},
                          format='json')
        self.assertIsNone(Visualization.objects.get(pk=viz_id).publication_approved_by)

    def test_an_ex_member_author_loses_unapproved_data(self):
        colleague = User.objects.create_user(email='ex@example.com', password='pw')
        member = StudyMember.objects.create(study=self.study, user=colleague, role=StudyMember.ROLE_RESEARCHER)
        viz = Visualization.objects.create(city=self.city, author=colleague, title='Privada',
                                           spec=engine.validate_spec(self.study_spec(group_by=['parish'])))
        member.delete()
        self.client.force_authenticate(user=colleague)
        self.assertEqual(self.client.get(f'/api/v1/inquiry/visualizations/{viz.id}/data/').status_code, 404)

    def test_a_withdrawal_reaches_public_charts_at_once(self):
        viz = Visualization.objects.create(city=self.city, author=self.researcher, title='Por parroquia',
                                           visibility='public', publication_approved_by=self.researcher,
                                           spec=engine.validate_spec(self.study_spec(group_by=['parish'])))
        url = f'/api/v1/inquiry/visualizations/{viz.id}/data/'
        self.assertEqual(self.client.get(url).data['data']['rows'], [['Veloz', 7]])
        for user, _pseudonym in self.people[-3:]:  # three Veloz participants withdraw
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.post(f'/api/v1/research/participation/{self.study.id}/revoke/', {},
                                              format='json').status_code, 200)
        self.client.force_authenticate(user=None)
        # Veloz falls to 4 people: hidden at once (no stale cache). With two
        # cells hidden, Centro alone no longer reveals either of them.
        self.assertEqual(self.client.get(url).data['data']['rows'], [['Centro', 6]])


class VisibilityAndStoriesTest(InquiryBase):
    def _viz(self, user, visibility='private', **kw):
        self.client.force_authenticate(user=user)
        r = self.client.post('/api/v1/inquiry/visualizations/', {
            'title': 'Fichas por categoría', 'visibility': visibility,
            'spec': {'source': 'heritage_items', 'group_by': ['heritage_category']}, **kw}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return r.data['id']

    def test_private_group_and_public(self):
        group = LearningGroup.objects.create(title='4.º B', city=self.city, owner=self.teacher)
        Enrollment.objects.create(group=group, user=self.citizen)
        self.client.force_authenticate(user=self.teacher)
        q = self.client.post('/api/v1/inquiry/questions/', {'title': '¿Qué patrimonio hay en mi barrio?',
                                                            'visibility': 'group', 'group': str(group.id)},
                             format='json')
        self.assertEqual(q.status_code, 201, q.data)
        self.assertEqual(q.data['city'], 'riobamba')
        self.assertEqual(q.data['author']['name'], 'Profe')
        private = self._viz(self.teacher)
        grouped = self._viz(self.teacher, 'group', question=q.data['id'])
        public = self._viz(self.teacher, 'public')
        for user, expected in ((self.citizen, {grouped, public}), (self.stranger, {public}), (None, {public})):
            self.client.force_authenticate(user=user)
            ids = {v['id'] for v in self.client.get('/api/v1/inquiry/visualizations/').data['results']}
            self.assertEqual(ids, expected, user)
        self.client.force_authenticate(user=self.stranger)
        self.assertEqual(self.client.get(f'/api/v1/inquiry/visualizations/{private}/data/').status_code, 404)
        self.assertEqual(self.client.get('/api/v1/inquiry/questions/').data['count'], 0)
        r = self.client.patch(f'/api/v1/inquiry/visualizations/{public}/', {'title': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_author_name_never_comes_from_the_email(self):
        self.client.force_authenticate(user=self.citizen)
        r = self.client.post('/api/v1/inquiry/questions/', {'title': '¿Cuántas fiestas?', 'visibility': 'public'},
                             format='json')
        self.assertNotIn('ciud', json.dumps(r.data['author']))

    def test_story_publication_and_unit(self):
        private = self._viz(self.teacher)
        public = self._viz(self.teacher, 'public')
        r = self.client.post('/api/v1/inquiry/stories/', {'title': 'El patrimonio de Riobamba en datos', 'blocks': [
            {'type': 'text', 'html': '<p>Hola</p><script>alert(1)</script>'},
            {'type': 'viz', 'visualization': private, 'caption': 'Categorías'},
            {'type': 'text', 'html': '<p>Conclusión</p>'},
        ]}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertNotIn('<script>', r.data['blocks'][0]['html'])
        story = r.data['id']
        self.assertEqual(self.client.post(f'/api/v1/inquiry/stories/{story}/publish/').status_code, 400)
        self.client.patch(f'/api/v1/inquiry/stories/{story}/', {'blocks': [
            {'type': 'text', 'html': '<p>Hola</p>'}, {'type': 'viz', 'visualization': public},
            {'type': 'text', 'html': '<p>Conclusión</p>'}]}, format='json')
        self.assertEqual(self.client.post(f'/api/v1/inquiry/stories/{story}/publish/').status_code, 200)
        self.client.force_authenticate(user=None)
        detail = self.client.get(f'/api/v1/inquiry/stories/{story}/').data
        self.assertIn(public, detail['visualizations'])
        self.client.force_authenticate(user=self.citizen)
        self.assertEqual(self.client.post(f'/api/v1/inquiry/stories/{story}/to-unit/').status_code, 403)
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post(f'/api/v1/inquiry/stories/{story}/to-unit/')
        self.assertEqual(r.status_code, 201, r.data)
        plan = LessonPlan.objects.get(pk=r.data['lesson'])
        self.assertEqual(plan.status, 'draft')
        self.assertEqual([(a.title, a.visualization_id is not None) for a in plan.activities.order_by('order')],
                         [('Contexto', False), ('Fichas por categoría', True), ('Conclusión', False)])
        # The package carries the data as a table.
        from apps.education.player import unit_data
        data, _media = unit_data(plan, platform_base_url='https://hp.test')
        viz = data['activities'][1]['visualization']
        self.assertEqual(viz['rows'], [['Arquitectura', 3], ['Fiestas', 1]])
        self.assertEqual(viz['platform_url'], f'https://hp.test/embed/viz/{public}')

    def test_to_unit_escapes_descriptions_and_captions(self):
        self.client.force_authenticate(user=self.citizen)
        r = self.client.post('/api/v1/inquiry/visualizations/', {
            'title': 'Mala', 'visibility': 'public', 'description': '<img src=x onerror="alert(1)">',
            'spec': {'source': 'heritage_items', 'group_by': ['heritage_category']}}, format='json')
        evil = r.data['id']
        self.client.force_authenticate(user=self.teacher)
        story = self.client.post('/api/v1/inquiry/stories/', {'title': 'S', 'blocks': [
            {'type': 'viz', 'visualization': evil},
            {'type': 'viz', 'visualization': evil, 'caption': '<svg onload=alert(2)>'}]}, format='json').data['id']
        self.client.post(f'/api/v1/inquiry/stories/{story}/publish/')
        plan = self.client.post(f'/api/v1/inquiry/stories/{story}/to-unit/').data['lesson']
        for activity in LessonActivity.objects.filter(lesson_id=plan):
            self.assertNotIn('<img', activity.instructions)
            self.assertNotIn('<svg', activity.instructions)
        self.assertIn('&lt;img', LessonActivity.objects.filter(lesson_id=plan).order_by('order')[0].instructions)

    def test_editing_a_published_story_sends_it_back_to_draft(self):
        public = self._viz(self.teacher, 'public')
        story = self.client.post('/api/v1/inquiry/stories/', {'title': 'S', 'blocks': [
            {'type': 'viz', 'visualization': public}]}, format='json').data['id']
        self.client.post(f'/api/v1/inquiry/stories/{story}/publish/')
        self.client.patch(f'/api/v1/inquiry/stories/{story}/', {'title': 'Nuevo título'}, format='json')
        self.assertEqual(DataStory.objects.get(pk=story).status, 'published')  # text edits keep it
        other = self._viz(self.teacher, 'public')
        self.client.patch(f'/api/v1/inquiry/stories/{story}/', {'blocks': [
            {'type': 'viz', 'visualization': other}]}, format='json')
        self.assertEqual(DataStory.objects.get(pk=story).status, 'draft')

    def test_ai_provenance_token_is_bound_to_its_spec_and_used_once(self):
        from .serializers import ai_token
        spec = engine.validate_spec({'source': 'heritage_items', 'group_by': ['heritage_category']})
        token = ai_token(self.teacher.id, spec)
        self.client.force_authenticate(user=self.teacher)
        make = lambda s: self.client.post('/api/v1/inquiry/visualizations/', {  # noqa: E731
            'title': 'IA', 'spec': s, 'ai_token': token}, format='json').data['ai_assisted']
        edited = {**spec, 'chart': 'pie'}
        self.assertFalse(make(edited))   # the teacher's own variant
        self.assertTrue(make(spec))      # the proposal itself
        self.assertFalse(make(spec))     # once

    def test_malformed_specs_are_400(self):
        self.client.force_authenticate(user=self.teacher)
        for spec in ({'source': ['heritage_items']}, {'source': 'heritage_items', 'group_by': ['city'], 'options': 5},
                     {'source': 'heritage_items', 'group_by': ['city'], 'measure': 'share', 'chart': ['bar']},
                     {'source': 'instrument_responses', 'measure': 'mean', 'options': 'x', 'group_by': ['condition']},
                     {'source': 'field_evidence', 'study': 'nope', 'group_by': ['campaign']}):
            r = self.client.post('/api/v1/inquiry/preview/', {'spec': spec}, format='json')
            self.assertEqual(r.status_code, 400, spec)

    def test_same_name_parishes_of_compared_cities_stay_apart(self):
        Parish.objects.create(city=self.other, name='Centro', population=100)
        HeritageItem.objects.create(title='Muralla', description='x', status='published', city=self.other,
                                    heritage_type=self.tangible, heritage_category=self.arq,
                                    parish=Parish.objects.get(city=self.other, name='Centro'), location=Point(3, 3))
        data = self.run_spec(source='heritage_items', group_by=['parish'], cities=['riobamba', 'tarragona'])
        labels = {r[0] for r in data['rows']}
        self.assertIn('Centro (Riobamba)', labels)
        self.assertIn('Centro (Tarragona)', labels)
        self.assertEqual(engine.century_of(0), -1)

    def test_units_only_take_public_visualizations(self):
        private = Visualization.objects.get(pk=self._viz(self.teacher))
        from apps.education.serializers import LessonPlanWriteSerializer
        from rest_framework.test import APIRequestFactory
        request = APIRequestFactory().post('/')
        request.user = self.teacher
        serializer = LessonPlanWriteSerializer(data={'title': 'U', 'activities': [
            {'title': 'Mira', 'kind': 'content', 'activity_type': 'explore', 'visualization': str(private.id)}]},
            context={'request': request})
        self.assertFalse(serializer.is_valid())


class StudyAnalysisTest(StudyFixture):
    def setUp(self):
        super().setUp()
        self.field = StudyCondition.objects.create(study=self.study, code='campo', label='Campo')
        self.aula = StudyCondition.objects.create(study=self.study, code='aula', label='Aula')
        g1 = LearningGroup.objects.create(title='A', city=self.city, owner=self.teacher, study=self.study)
        g2 = LearningGroup.objects.create(title='B', city=self.city, owner=self.teacher, study=self.study)
        self.groups = (g1, g2)
        self.client.force_authenticate(user=self.researcher)
        for condition, group in ((self.field, g1), (self.aula, g2)):
            r = self.client.post(f'/api/v1/research/conditions/{condition.id}/groups/', {'group': str(group.id)},
                                 format='json')
            self.assertEqual(r.status_code, 200, r.data)
        self.pre = Instrument.objects.create(study=self.study, code='conocimiento-pre', title='Pre', kind='pretest')
        self.post = Instrument.objects.create(study=self.study, code='conocimiento-post', title='Post',
                                              kind='posttest')
        for instrument in (self.pre, self.post):
            for n in range(4):
                InstrumentItem.objects.create(instrument=instrument, code=f'q{n}', item_type='single_choice',
                                              prompt='?', options=[{'value': 'a'}, {'value': 'b'}], correct='a')
        # 5 participants in "Campo" gain a lot; 2 in "Aula" (too few to report).
        for i, (user, pseudonym) in enumerate(self.people):
            group = g1 if i < 5 else g2
            Enrollment.objects.create(group=group, user=user)
            pre_correct, post_correct = (1, 3 + (i % 2)) if i < 5 else (2, 2)
            for instrument, correct in ((self.pre, pre_correct), (self.post, post_correct)):
                InstrumentResponse.objects.create(instrument=instrument, user=user, pseudonym=pseudonym, answers={
                    f'q{n}': 'a' if n < correct else 'b' for n in range(4)})

    def test_prepost_by_condition_with_small_cells_suppressed(self):
        r = self.client.get(f'/api/v1/research/studies/{self.study.id}/analysis/')
        self.assertEqual(r.status_code, 200, r.data)
        pair = r.data['prepost'][0]
        self.assertEqual((pair['pre']['code'], pair['post']['code']), ('conocimiento-pre', 'conocimiento-post'))
        by = {row['condition']: row for row in pair['by_condition']}
        self.assertEqual(by['Campo']['pre']['mean'], 25.0)
        self.assertEqual(by['Campo']['gain']['n'], 5)
        self.assertGreater(by['Campo']['effect_size_dz'], 1)
        self.assertTrue(by['Aula']['gain']['too_few'])
        self.assertIsNone(by['Aula']['gain']['mean'])
        # Total − Campo would give Aula away: the Total is hidden too.
        self.assertTrue(pair['overall']['gain']['too_few'])
        self.assertTrue(pair['overall']['gain']['complementary'])
        self.assertIsNone(pair['overall']['effect_size_dz'])
        self.assertEqual({c['label']: c['participants'] for c in r.data['conditions']}, {'Campo': 5, 'Aula': 2})

    def test_only_data_roles_and_group_must_be_in_the_study(self):
        self.client.force_authenticate(user=self.teacher)
        self.assertEqual(self.client.get(f'/api/v1/research/studies/{self.study.id}/analysis/').status_code, 404)
        self.client.force_authenticate(user=self.researcher)
        outside = LearningGroup.objects.create(title='Fuera', city=self.city, owner=self.teacher)
        r = self.client.post(f'/api/v1/research/conditions/{self.field.id}/groups/', {'group': str(outside.id)},
                             format='json')
        self.assertEqual(r.status_code, 400)

    def test_team_lists_the_study_groups(self):
        r = self.client.get(f'/api/v1/research/studies/{self.study.id}/groups/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([(g['title'], g['members'], g['condition_label']) for g in r.data],
                         [('A', 5, 'Campo'), ('B', 2, 'Aula')])
        self.client.force_authenticate(user=self.stranger)
        self.assertIn(self.client.get(f'/api/v1/research/studies/{self.study.id}/groups/').status_code, (403, 404))

    def test_form_encoded_remove_false_keeps_the_group(self):
        group = self.groups[0]
        r = self.client.post(f'/api/v1/research/conditions/{self.field.id}/groups/',
                             {'group': str(group.id), 'remove': 'false'})
        self.assertEqual(r.status_code, 200)
        group.refresh_from_db()
        self.assertEqual(group.condition, self.field)

    def test_an_arm_unit_must_be_published(self):
        draft = LessonPlan.objects.create(city=self.city, author=self.teacher, title='Borrador', status='draft')
        r = self.client.patch(f'/api/v1/research/conditions/{self.field.id}/', {'lesson': str(draft.id)},
                              format='json')
        self.assertEqual(r.status_code, 400)

    def test_assigning_the_arm_unit_to_its_groups(self):
        plan = LessonPlan.objects.create(city=self.city, author=self.teacher, title='Variante campo',
                                         status='published')
        self.client.patch(f'/api/v1/research/conditions/{self.field.id}/', {'lesson': str(plan.id)}, format='json')
        r = self.client.post(f'/api/v1/research/conditions/{self.field.id}/assign/')
        self.assertEqual(r.data, {'created': 1})
        self.assertEqual(self.client.post(f'/api/v1/research/conditions/{self.field.id}/assign/').data,
                         {'created': 0})

    def test_condition_dimension_in_the_engine(self):
        data = engine.run(engine.validate_spec({
            'source': 'instrument_responses', 'study': str(self.study.id), 'instrument': str(self.post.id),
            'group_by': ['condition']}), city=self.city, study_access=lambda _id: self.study)
        self.assertEqual(dict((r[0], r[1]) for r in data['rows']), {'Campo': 5, 'Aula': 2})


def _env():
    return patch.dict(os.environ, {'AI_PROVIDER': '', 'AI_MODEL': '', 'AI_BASE_URL': '', 'AI_API_KEY_ENV': '',
                                   'ZAI_API_KEY': 'test-key'})


class _Resp:
    def __init__(self, data, status_code=200):
        self.status_code, self._data = status_code, data

    def json(self):
        return self._data


def _completion(content):
    return _Resp({'choices': [{'message': {'role': 'assistant', 'content': content}, 'finish_reason': 'stop'}],
                  'usage': {'prompt_tokens': 100, 'completion_tokens': 50, 'total_tokens': 150}})


class _StreamResp:
    def __init__(self, lines):
        self.status_code, self._lines = 200, lines
        self.headers = {'content-type': 'text/event-stream'}

    def iter_lines(self):
        return iter(self._lines)


class _InlineThread:
    def __init__(self, target=None, **kwargs):
        self._target = target

    def start(self):
        self._target()


class InquiryAITest(InquiryBase):
    def setUp(self):
        super().setUp()
        from apps.ai_services.ai_config import reload_ai_config
        env = _env()
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(reload_ai_config)
        reload_ai_config()

    def test_research_assistant_returns_validated_real_data(self):
        self.client.force_authenticate(user=self.teacher)
        answer = {'title': 'Fichas por siglo', 'rationale': 'Muestra cuándo.',
                  'spec': {'source': 'heritage_items', 'group_by': ['century'], 'chart': 'timeline'}}
        with patch(_POST, return_value=_completion(json.dumps(answer))) as post:
            r = self.client.post('/api/v1/ai/assist/research-visualization/',
                                 {'question': '¿De qué siglos es el patrimonio?'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([row[0] for row in r.data['data']['rows']], ['s. XVIII', 's. XIX', 's. XX'])
        system = post.call_args.kwargs['json']['messages'][0]['content']
        self.assertNotIn('field_evidence', system)  # study sources are not offered
        # Saving with the token records provenance; a client claim alone doesn't.
        r2 = self.client.post('/api/v1/inquiry/visualizations/', {'title': 'IA', 'spec': r.data['spec'],
                                                                  'ai_token': r.data['ai_token']}, format='json')
        self.assertTrue(r2.data['ai_assisted'])
        r3 = self.client.post('/api/v1/inquiry/visualizations/', {'title': 'Yo', 'spec': r.data['spec'],
                                                                  'ai_assisted': True}, format='json')
        self.assertFalse(r3.data['ai_assisted'])
        r4 = self.client.post('/api/v1/inquiry/visualizations/', {'title': 'X', 'spec': r.data['spec'],
                                                                  'ai_token': 'forged'}, format='json')
        self.assertEqual(r4.status_code, 400)
        bad = {'title': 'x', 'spec': {'source': 'heritage_items', 'group_by': ['password']}}
        with patch(_POST, return_value=_completion(json.dumps(bad))):
            r = self.client.post('/api/v1/ai/assist/research-visualization/', {'question': '¿Contraseñas?'},
                                 format='json')
        self.assertEqual((r.status_code, r.data["code"]), (502, "ai_invalid_output"))
        self.client.force_authenticate(user=self.citizen)
        r = self.client.post('/api/v1/ai/assist/research-visualization/', {'question': '¿Siglos?'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_ask_heritage_verifies_citations(self):
        fake_id = '00000000-0000-0000-0000-000000000000'
        text = f'La catedral se reconstruyó tras 1797 [[item:{self.catedral.id}]]. Y otra [[item:{fake_id}]]' \
               f' [[item:{self.draft.id}]].'
        chunks = [{'choices': [{'delta': {'content': text}, 'finish_reason': None}]},
                  {'choices': [{'delta': {}, 'finish_reason': 'stop'}],
                   'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}]

        @contextmanager
        def fake(method, url, **kwargs):
            fake.system = kwargs['json']['messages'][0]['content']
            yield _StreamResp([f'data: {json.dumps(c)}' for c in chunks] + ['data: [DONE]'])

        r = self.client.post('/api/v1/ai/chat/ask-heritage/', {'messages': [{'role': 'user', 'content': '¿Y?'}]},
                             format='json', HTTP_ACCEPT='text/event-stream')
        self.assertEqual(r.status_code, 401)  # signed-in users only by default
        self.client.force_authenticate(user=self.citizen)
        with patch(_STREAM, fake), patch('apps.ai_services.assistant_views.threading.Thread', _InlineThread):
            r = self.client.post('/api/v1/ai/chat/ask-heritage/',
                                 {'messages': [{'role': 'user', 'content': '¿Qué pasó con la catedral?'}]},
                                 format='json', HTTP_ACCEPT='text/event-stream')
            body = b''.join(r.streaming_content).decode()
        citations = json.loads(body.split('event: citations\ndata: ')[1].split('\n\n')[0])
        self.assertEqual(citations['items'], [{'id': str(self.catedral.id), 'title': 'Catedral'}])
        self.assertNotIn('Borrador oculto', fake.system)
        self.assertIn('event: done', body)

    def test_anonymous_limits_key_on_the_client_not_the_proxy(self):
        from rest_framework.test import APIRequestFactory

        from apps.ai_services.assistant_views import AskHeritageChatView
        request = APIRequestFactory().post('/', HTTP_X_FORWARDED_FOR='203.0.113.7', REMOTE_ADDR='172.18.0.5')
        request.user = __import__('django.contrib.auth.models', fromlist=['AnonymousUser']).AnonymousUser()
        self.assertEqual(AskHeritageChatView().stream_owner(request), 'ip:203.0.113.7')

    @override_settings(AI_ASK_HERITAGE_ANONYMOUS=True)
    def test_ask_heritage_can_be_opened_to_visitors(self):
        @contextmanager
        def fake(method, url, **kwargs):
            yield _StreamResp(['data: ' + json.dumps({'choices': [{'delta': {'content': 'Hola'},
                                                                   'finish_reason': 'stop'}]}), 'data: [DONE]'])
        with patch(_STREAM, fake), patch('apps.ai_services.assistant_views.threading.Thread', _InlineThread):
            r = self.client.post('/api/v1/ai/chat/ask-heritage/', {'messages': [{'role': 'user', 'content': 'Hola'}]},
                                 format='json', HTTP_ACCEPT='text/event-stream')
            body = b''.join(r.streaming_content).decode()
        self.assertEqual(r.status_code, 200)
        self.assertIn('event: citations', body)


class InterpretStudyConsentTest(StudyFixture):
    def setUp(self):
        super().setUp()
        from apps.ai_services.ai_config import reload_ai_config
        env = _env()
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(reload_ai_config)
        reload_ai_config()

    def test_study_data_goes_to_the_ai_only_if_consent_allows_it(self):
        viz = Visualization.objects.create(city=self.city, author=self.researcher, title='Oficios',
                                           spec=engine.validate_spec(self.study_spec(group_by=['obs:oficio'])))
        self.client.force_authenticate(user=self.researcher)
        out = json.dumps({'reading': 'Más herreros.', 'caveats': ['Pocos casos.']})
        with patch(_POST, return_value=_completion(out)) as post:
            r = self.client.post('/api/v1/ai/assist/interpret-visualization/', {'visualization': str(viz.id)},
                                 format='json')
        self.assertEqual(r.status_code, 403)
        post.assert_not_called()
        ConsentForm.objects.filter(pk=self.form.pk).update(allows_ai_processing=True)
        with patch(_POST, return_value=_completion(out)) as post:
            r = self.client.post('/api/v1/ai/assist/interpret-visualization/', {'visualization': str(viz.id)},
                                 format='json')
        self.assertEqual(r.status_code, 200, r.data)
        sent = post.call_args.kwargs['json']['messages'][1]['content']
        for _user, pseudonym in self.people:
            self.assertNotIn(pseudonym, sent)  # aggregates only
        self.assertEqual(r.data['caveats'], ['Pocos casos.'])


class SeedInquiryTest(InquiryBase):
    def test_seed_is_idempotent_and_public(self):
        from django.core.management import call_command
        User.objects.create_superuser(email='admin@example.com', password='pw')
        call_command('seed_inquiry', 'riobamba', stdout=open(os.devnull, 'w'))
        call_command('seed_inquiry', 'riobamba', stdout=open(os.devnull, 'w'))
        self.assertEqual(Visualization.objects.filter(city=self.city, visibility='public').count(), 3)
        story = DataStory.objects.get(city=self.city)
        self.assertEqual(story.status, 'published')
        r = self.client.get(f'/api/v1/inquiry/stories/{story.id}/')
        self.assertEqual(len(r.data['visualizations']), 3)
        for viz in Visualization.objects.all():
            self.assertEqual(self.client.get(f'/api/v1/inquiry/visualizations/{viz.id}/data/').status_code, 200)
