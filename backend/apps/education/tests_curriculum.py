"""V3 Fase 4 (B7): multi-country curricula and AI alignment."""

import json
import os
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.cities.testing import make_city
from apps.education.models import CurriculumStandard, LessonActivity, LessonPlan
from apps.users.models import UserProfile, UserRole

User = get_user_model()


class _Resp:
    def __init__(self, data):
        self.status_code, self._data = 200, data

    def json(self):
        return self._data


class CurriculumTest(TestCase):
    def setUp(self):
        call_command('seed_curriculum', '--all', stdout=StringIO())
        self.client = APIClient()
        self.rio = make_city(slug='riobamba', name='Riobamba')
        self.tgn = make_city(slug='tarragona', name='Tarragona', country='ES', country_name='España')
        role, _ = UserRole.objects.get_or_create(slug='teacher', defaults={'name': 'Teacher'})
        self.teacher = User.objects.create_user(email='t@example.com', password='pw')
        UserProfile.objects.create(user=self.teacher, role=role)
        self.client.force_authenticate(user=self.teacher)

    def test_spain_catalogue_is_seeded_idempotently(self):
        call_command('seed_curriculum', '--dataset', 'es_lomloe', stdout=StringIO())
        es = CurriculumStandard.objects.filter(country='ES', framework='LOMLOE')
        self.assertEqual(es.filter(code__in=['CCEC', 'GH.CE.7', 'GH.SB.B']).count(), 3)
        self.assertEqual(es.count(), len(__import__('data.curriculum.es_lomloe', fromlist=['x']).STANDARDS))
        self.assertTrue(CurriculumStandard.objects.filter(country='EC').exists())
        r = self.client.get('/api/v1/curriculum-standards/?country=ES')
        self.assertEqual({s['country'] for s in r.data}, {'ES'})

    def test_a_plan_aligns_to_its_own_countrys_curricula(self):
        ec = CurriculumStandard.objects.filter(country='EC').first()
        es = CurriculumStandard.objects.get(country='ES', code='GH.CE.7')
        payload = {'title': 'Tárraco', 'standards': [str(ec.id)]}
        r = self.client.post('/api/v1/lesson-plans/', payload, format='json', HTTP_X_CITY='tarragona')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/v1/lesson-plans/', {**payload, 'standards': [str(es.id)]}, format='json',
                             HTTP_X_CITY='tarragona')
        self.assertEqual(r.status_code, 201, r.data)

    def test_ai_alignment_suggests_only_catalogue_codes(self):
        plan = LessonPlan.objects.create(city=self.tgn, author=self.teacher, title='Tárraco romana',
                                         objectives=['Valorar el patrimonio romano'])
        LessonActivity.objects.create(lesson=plan, title='Visita al anfiteatro', kind='field_task')
        content = json.dumps({'suggestions': [{'code': 'GH.CE.7', 'reason': 'La visita pone en valor el patrimonio.'},
                                              {'code': 'CS.4.1.1', 'reason': 'De otro país'},
                                              {'code': 'INVENTADO', 'reason': 'x'}]})
        env = {'AI_PROVIDER': '', 'AI_MODEL': '', 'AI_BASE_URL': '', 'AI_API_KEY_ENV': '', 'ZAI_API_KEY': 'k'}
        from apps.ai_services.ai_config import reload_ai_config
        with patch.dict(os.environ, env):
            reload_ai_config()
            try:
                with patch('apps.ai_services.llm.httpx.post', return_value=_Resp({
                        'choices': [{'message': {'content': content}, 'finish_reason': 'stop'}],
                        'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2}})) as post:
                    r = self.client.post('/api/v1/ai/assist/curriculum-align/', {'lesson': str(plan.id)},
                                         format='json')
            finally:
                reload_ai_config()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([s['code'] for s in r.data['suggestions']], ['GH.CE.7'])
        sent = post.call_args.kwargs['json']['messages'][1]['content']
        self.assertIn('GH.CE.7', sent)
        self.assertNotIn('CS.', sent)  # only the plan's country catalogue
        other = User.objects.create_user(email='o@example.com', password='pw')
        UserProfile.objects.create(user=other, role=self.teacher.profile.role)
        self.client.force_authenticate(user=other)
        r = self.client.post('/api/v1/ai/assist/curriculum-align/', {'lesson': str(plan.id)}, format='json')
        self.assertEqual(r.status_code, 403)
