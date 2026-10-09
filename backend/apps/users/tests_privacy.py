"""V3 Fase 4: data-subject rights (export, deletion) and the privacy notice."""

import json

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import TestCase
from rest_framework.test import APIClient

from apps.cities.testing import make_city
from apps.education.models import LessonPlan
from apps.heritage.models import HeritageCategory, HeritageItem, HeritageType, Parish
from apps.inquiry.models import DataStory, Visualization
from apps.learning.models import LearningGroup
from apps.research.models import (
    Campaign, ConsentForm, ConsentRecord, FieldEvidence, Study, StudyMember, XAPIStatement,
)
from apps.research.pseudonyms import user_pseudonym
from apps.users.models import UserProfile

User = get_user_model()
SPEC = {'source': 'heritage_items', 'group_by': ['heritage_category'], 'chart': 'bar', 'measure': 'count',
        'filters': {}, 'cities': [], 'options': {'limit': 30}}


class PrivacyTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.city = make_city(slug='riobamba', name='Riobamba')
        self.user = User.objects.create_user(email='ana@example.com', password='Clave-2026')
        UserProfile.objects.create(user=self.user, display_name='Ana')
        self.client.force_authenticate(user=self.user)
        common = dict(city=self.city, heritage_type=HeritageType.objects.create(name='T', slug='t'),
                      heritage_category=HeritageCategory.objects.create(name='C', slug='c'),
                      parish=Parish.objects.create(city=self.city, name='Centro'), location=Point(0, 0))
        self.item = HeritageItem.objects.create(title='Mi aportación', description='x', status='published',
                                                contributor=self.user, **common)
        self.study = Study.objects.create(title='Estudio', research_question='?', status='active')
        self.study.cities.add(self.city)
        lead = User.objects.create_user(email='lead@example.com', password='pw')
        StudyMember.objects.create(study=self.study, user=lead, role='lead')
        form = ConsentForm.objects.create(study=self.study, version=1, title='C', body='B')
        self.pseudonym = user_pseudonym(self.study, self.user.id)
        ConsentRecord.objects.create(consent_form=form, study=self.study, user=self.user, pseudonym=self.pseudonym,
                                     adult_confirmed=True)
        campaign = Campaign.objects.create(study=self.study, city=self.city, title='Camp', question='?')
        FieldEvidence.objects.create(campaign=campaign, city=self.city, user=self.user, pseudonym=self.pseudonym,
                                     note='Mi nota de campo')
        from django.utils import timezone
        XAPIStatement.objects.create(study=self.study, pseudonym=self.pseudonym, verb='v', object_id='o',
                                     timestamp=timezone.now(), raw={'verb': {'id': 'v'}}, source='platform')

    def test_export_contains_my_data_and_no_secrets(self):
        r = self.client.get('/api/v1/users/me/export/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('attachment; filename="mis-datos-', r['Content-Disposition'])
        data = json.loads(r.content)
        self.assertEqual(data['account']['email'], 'ana@example.com')
        dumped = json.dumps(data, ensure_ascii=False)
        for expected in ('Mi aportación', 'Mi nota de campo', self.pseudonym):
            self.assertIn(expected, dumped)
        self.assertNotIn('pbkdf2', dumped)
        self.assertNotIn('password', json.dumps(data['account']))

    def test_delete_requires_password_and_confirmation(self):
        r = self.client.post('/api/v1/users/me/delete/', {'password': 'mal', 'confirm': 'borrar'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.data), {'password', 'confirm'})
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_delete_keeps_public_content_detached_and_erases_the_rest(self):
        public_viz = Visualization.objects.create(city=self.city, author=self.user, title='Pública', spec=SPEC,
                                                  visibility='public')
        private_viz = Visualization.objects.create(city=self.city, author=self.user, title='Privada', spec=SPEC)
        story = DataStory.objects.create(city=self.city, author=self.user, title='Publicada', blocks=[],
                                         status='published')
        draft_plan = LessonPlan.objects.create(city=self.city, author=self.user, title='Borrador')
        published_plan = LessonPlan.objects.create(city=self.city, author=self.user, title='Pub', status='published')
        group = LearningGroup.objects.create(title='Mi grupo', city=self.city, owner=self.user)
        r = self.client.post('/api/v1/users/me/delete/', {'password': 'Clave-2026', 'confirm': 'ELIMINAR'},
                             format='json')
        self.assertEqual(r.status_code, 204, getattr(r, 'data', None))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.item.refresh_from_db()
        self.assertIsNone(self.item.contributor)  # the item stays, without the name
        public_viz.refresh_from_db()
        story.refresh_from_db()
        self.assertEqual(public_viz.author.profile.display_name, 'Cuenta eliminada')
        self.assertEqual(story.author, public_viz.author)
        self.assertFalse(Visualization.objects.filter(pk=private_viz.pk).exists())
        self.assertFalse(LessonPlan.objects.filter(pk=draft_plan.pk).exists())
        self.assertIsNone(LessonPlan.objects.get(pk=published_plan.pk).author)
        self.assertFalse(LearningGroup.objects.filter(pk=group.pk).exists())
        # Research: withdrawn and erased (pseudonymous rows too).
        self.assertFalse(XAPIStatement.objects.filter(pseudonym=self.pseudonym).exists())
        self.assertFalse(FieldEvidence.objects.filter(pseudonym=self.pseudonym).exists())

    def test_the_only_lead_of_a_study_must_hand_it_over_first(self):
        StudyMember.objects.create(study=self.study, user=self.user, role='lead')
        StudyMember.objects.filter(study=self.study).exclude(user=self.user).delete()
        r = self.client.post('/api/v1/users/me/delete/', {'password': 'Clave-2026', 'confirm': 'ELIMINAR'},
                             format='json')
        self.assertEqual((r.status_code, r.data['code']), (400, 'sole_study_lead'))
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_privacy_notice(self):
        self.client.force_authenticate(user=None)
        with self.settings(PRIVACY_CONTROLLER_NAME='Universidad X', PRIVACY_CONTACT_EMAIL='dpo@x.test'):
            r = self.client.get('/api/v1/legal/privacy/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['controller'], {'name': 'Universidad X', 'contact_email': 'dpo@x.test'})
        text = json.dumps(r.data, ensure_ascii=False)
        self.assertIn('dpo@x.test', text)
        self.assertIn('EXIF', text)
        self.assertNotIn('{contact}', text)


class DashboardWithoutProfileTest(TestCase):
    def test_an_account_without_profile_gets_its_dashboard(self):
        user = User.objects.create_user(email='sinperfil@example.com', password='pw')
        client = APIClient()
        client.force_authenticate(user=user)
        self.assertEqual(client.get('/api/v1/users/dashboard/').status_code, 200)
