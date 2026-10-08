"""V3 Fase 2 assistants — provider mocked at the HTTP layer."""

import io
import json
import os
from contextlib import contextmanager
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.cities.testing import make_city, make_city_curator
from apps.education.models import ActivityQuestion, LessonPlan
from apps.heritage.models import HeritageCategory, HeritageItem, HeritageType, ItemSummary, MediaFile, Parish
from apps.users.models import UserProfile, UserRole

from .models import AIJob, AIUsageRecord

User = get_user_model()
_POST = 'apps.ai_services.llm.httpx.post'
_STREAM = 'apps.ai_services.llm.httpx.stream'


class _Resp:
    def __init__(self, data, status_code=200):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


def _completion(content='', tool_calls=None, finish='stop', usage=None):
    message = {'role': 'assistant', 'content': content}
    if tool_calls:
        message['tool_calls'] = tool_calls
    return _Resp({'choices': [{'message': message, 'finish_reason': finish}],
                  'usage': usage or {'prompt_tokens': 100, 'completion_tokens': 50, 'total_tokens': 150}})


def _sse_lines(chunks):
    return [f'data: {json.dumps(c)}' for c in chunks] + ['data: [DONE]']


class _StreamResp:
    def __init__(self, lines, status_code=200):
        self.status_code = status_code
        self._lines = lines

    def iter_lines(self):
        return iter(self._lines)


def _streams(*rounds):
    """Each round: list of SSE chunk dicts. Returns a side_effect for httpx.stream."""
    rounds = list(rounds)

    @contextmanager
    def fake(method, url, **kwargs):
        fake.calls.append(json.loads(json.dumps(kwargs.get('json'))))  # snapshot: the list keeps growing
        yield _StreamResp(_sse_lines(rounds.pop(0)))
    fake.calls = []
    return fake


def _tool_round(name, arguments, call_id='c1'):
    return [{'choices': [{'delta': {'tool_calls': [{'index': 0, 'id': call_id, 'function': {
        'name': name, 'arguments': json.dumps(arguments)}}]}, 'finish_reason': None}]},
            {'choices': [{'delta': {}, 'finish_reason': 'tool_calls'}],
             'usage': {'prompt_tokens': 200, 'completion_tokens': 30, 'total_tokens': 230}}]


class AssistantTestBase(TestCase):
    def setUp(self):
        from django.core.cache import cache
        from .ai_config import reload_ai_config
        cache.clear()
        env = patch.dict(os.environ, {'AI_PROVIDER': '', 'AI_MODEL': '', 'AI_BASE_URL': '', 'AI_API_KEY_ENV': '',
                                      'ZAI_API_KEY': 'test-key'})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(reload_ai_config)
        reload_ai_config()
        self.client = APIClient()
        self.city = make_city(slug='riobamba', name='Riobamba')
        self.client.credentials(HTTP_X_CITY='riobamba')
        role, _ = UserRole.objects.get_or_create(slug='teacher', defaults={'name': 'Teacher'})
        self.teacher = User.objects.create_user(email='t2@example.com', password='pw')
        UserProfile.objects.create(user=self.teacher, role=role)
        self.tourist = User.objects.create_user(email='tour@example.com', password='pw')
        htype = HeritageType.objects.create(name='Tangible', slug='tangible')
        cat = HeritageCategory.objects.create(name='Arq', slug='arq')
        parish = Parish.objects.create(city=self.city, name='Centro')
        common = dict(city=self.city, heritage_type=htype, heritage_category=cat, parish=parish, location='POINT(0 0)')
        self.item = HeritageItem.objects.create(title='Catedral de Riobamba', description='Templo reconstruido en piedra tras 1797.',
                                                status='published', historical_period='colonial', **common)
        self.pending = HeritageItem.objects.create(title='Borrador secreto', description='x', status='pending', **common)


class UnitDesignerTest(AssistantTestBase):
    def _unit(self, item_id):
        return {'title': 'La catedral', 'summary': 's', 'objectives': ['Comprender'], 'activities': [
            {'title': 'Observa', 'activity_type': 'hook', 'kind': 'content', 'heritage_item_id': item_id,
             'instructions': '<p>Mira</p><script>x</script>'},
            {'title': 'Comprueba', 'activity_type': 'assess', 'kind': 'quiz', 'questions': [
                {'question_type': 'true_false', 'prompt': '¿Piedra?', 'correct_response': 'true'},
                {'question_type': 'single_choice', 'prompt': 'mal', 'choices': [{'id': 'a', 'text': 'A'}]},
            ]},
        ]}

    def _chat(self, fake):
        self.client.force_authenticate(user=self.teacher)
        with patch(_STREAM, fake):
            r = self.client.post('/api/v1/ai/chat/unit-designer/', {
                'messages': [{'role': 'user', 'content': 'Unidad sobre la catedral para Educación'}]}, format='json')
            body = b''.join(r.streaming_content).decode()
        return r, body

    def test_streams_tool_use_and_a_validated_proposal(self):
        fake = _streams(
            _tool_round('search_heritage', {'query': 'catedral'}),
            [{'choices': [{'delta': {'content': 'Te propongo '}, 'finish_reason': None}]},
             {'choices': [{'delta': {'content': 'esta unidad.'}, 'finish_reason': None}]}]
            + _tool_round('propose_unit', {'unit': self._unit(str(self.pending.id))}, 'c2'),
        )
        r, body = self._chat(fake)
        self.assertEqual(r['Content-Type'], 'text/event-stream; charset=utf-8')
        self.assertEqual(r['X-Accel-Buffering'], 'no')
        self.assertIn('event: status\ndata: {"text": "search_heritage"}', body)
        self.assertIn('Te propongo ', body)
        proposal = json.loads(body.split('event: proposal\ndata: ')[1].split('\n\n')[0])
        first = proposal['unit']['activities'][0]
        self.assertIsNone(first['heritage_item_id'])  # unpublished item never gets through
        self.assertNotIn('<script>', first['instructions'])
        self.assertEqual(len(proposal['unit']['activities'][1]['questions']), 1)
        self.assertEqual(len(proposal['warnings']), 2)
        self.assertIn('event: done', body)
        # Grounding: only published items reach the model; tool results went back.
        system = fake.calls[0]['messages'][0]['content']
        self.assertIn('Catedral de Riobamba', system)
        self.assertNotIn('Borrador secreto', system)
        self.assertEqual(fake.calls[1]['messages'][-1]['role'], 'tool')
        record = AIUsageRecord.objects.get(operation='unit_designer')
        self.assertEqual(record.input_tokens, 400)

    def test_provider_error_ends_the_stream_cleanly(self):
        @contextmanager
        def failing(method, url, **kwargs):
            yield _StreamResp([], status_code=500)
        r, body = self._chat(failing)
        self.assertIn('event: error', body)
        self.assertIn('ai_provider_error', body)
        self.assertEqual(AIUsageRecord.objects.get().status, AIUsageRecord.STATUS_ERROR)

    def test_only_education_authors(self):
        self.client.force_authenticate(user=self.tourist)
        r = self.client.post('/api/v1/ai/chat/unit-designer/', {'messages': [{'role': 'user', 'content': 'x'}]},
                             format='json')
        self.assertEqual(r.status_code, 403)

    def test_create_revalidates_and_saves_a_draft(self):
        self.client.force_authenticate(user=self.teacher)
        unit = self._unit(str(self.item.id))
        r = self.client.post('/api/v1/ai/unit-designer/create/', {'unit': unit}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        plan = LessonPlan.objects.get(pk=r.data['id'])
        self.assertEqual((plan.status, plan.ai_assisted, plan.author), ('draft', True, self.teacher))
        self.assertEqual(plan.activities.first().heritage_item, self.item)
        self.assertTrue(ActivityQuestion.objects.get(activity__lesson=plan).ai_generated)
        smuggled = self._unit(str(self.pending.id))
        r = self.client.post('/api/v1/ai/unit-designer/create/', {'unit': smuggled}, format='json')
        self.assertIsNone(LessonPlan.objects.get(pk=r.data['id']).activities.first().heritage_item)


class QuizAndSummaryTest(AssistantTestBase):
    def test_quiz_generation_is_grounded_and_validated(self):
        self.client.force_authenticate(user=self.teacher)
        content = json.dumps({'questions': [
            {'question_type': 'true_false', 'prompt': '¿Se reconstruyó tras 1797?', 'correct_response': 'true', 'feedback': 'Sí.'},
            {'question_type': 'single_choice', 'prompt': 'roto', 'choices': []},
        ]})
        with patch(_POST, return_value=_completion(content)) as post:
            r = self.client.post('/api/v1/ai/assist/quiz-generate/', {'heritage_items': [str(self.item.id)], 'count': 3},
                                 format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(r.data['questions']), 1)
        sent = post.call_args.kwargs['json']['messages'][1]['content']
        self.assertIn('Templo reconstruido', sent)
        with patch(_POST) as post:
            r = self.client.post('/api/v1/ai/assist/quiz-generate/', {'heritage_items': [str(self.pending.id)]}, format='json')
        self.assertEqual(r.status_code, 400)
        post.assert_not_called()

    def test_summaries_need_curator_approval(self):
        curator = User.objects.create_user(email='cur2@example.com', password='pw')
        make_city_curator(curator, self.city)
        self.client.force_authenticate(user=self.teacher)
        with patch(_POST, return_value=_completion(json.dumps({'text': 'Una iglesia grande de piedra.'}))):
            r = self.client.post('/api/v1/heritage-summaries/generate/',
                                 {'heritage_item': str(self.item.id), 'level': 'easy', 'language': 'es'}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        summary_id = r.data['id']
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(f'/api/v1/heritage-summaries/?heritage_item={self.item.id}').data['count'], 0)
        self.client.force_authenticate(user=self.teacher)
        self.assertEqual(self.client.post(f'/api/v1/heritage-summaries/{summary_id}/approve/').status_code, 403)
        self.client.force_authenticate(user=curator)
        self.assertEqual(self.client.post(f'/api/v1/heritage-summaries/{summary_id}/approve/').status_code, 200)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(f'/api/v1/heritage-summaries/?heritage_item={self.item.id}').data['count'], 1)
        self.client.force_authenticate(user=self.teacher)
        self.client.patch(f'/api/v1/heritage-summaries/{summary_id}/', {'text': 'Editado'}, format='json')
        self.assertEqual(ItemSummary.objects.get(pk=summary_id).status, 'draft')


def _image_upload(user):
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (20, 20), 'blue').save(buf, format='JPEG')
    return MediaFile.objects.create(file=SimpleUploadedFile('p.jpg', buf.getvalue(), content_type='image/jpeg'),
                                    file_type='image', uploaded_by=user)


class PhotoAndJobsTest(AssistantTestBase):
    def test_contribution_from_own_photo_uses_vision(self):
        media = _image_upload(self.tourist)
        self.client.force_authenticate(user=self.tourist)
        content = json.dumps({'title': 'Portada de piedra', 'description': 'Arco tallado.', 'historical_period': 'medieval',
                              'keywords': ['piedra']})
        with patch(_POST, return_value=_completion(content)) as post:
            r = self.client.post('/api/v1/ai/assist/contribution-from-photo/', {'media': [str(media.id)]}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(r.data['historical_period'])  # off-list value dropped
        parts = post.call_args.kwargs['json']['messages'][1]['content']
        self.assertTrue(parts[1]['image_url']['url'].startswith('data:image/jpeg;base64,'))
        other = _image_upload(self.teacher)
        r = self.client.post('/api/v1/ai/assist/contribution-from-photo/', {'media': [str(other.id)]}, format='json')
        self.assertEqual(r.status_code, 400)

    def _audio(self, user):
        return MediaFile.objects.create(file=SimpleUploadedFile('a.mp3', b'ID3fake', content_type='audio/mpeg'),
                                        file_type='audio', uploaded_by=user)

    def test_transcription_job_lifecycle(self):
        from .jobs import run_one
        audio = self._audio(self.tourist)
        self.client.force_authenticate(user=self.teacher)
        self.assertEqual(self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)},
                                          format='json').status_code, 403)
        self.client.force_authenticate(user=self.tourist)
        r = self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)}, format='json')
        self.assertEqual(r.status_code, 202)
        summary = json.dumps({'summary': 'Relato del terremoto.', 'topics': [], 'people': [], 'places': ['Riobamba'],
                              'dates': ['1797'], 'possible_errors': []})
        with patch('apps.ai_services.jobs.transcribe_file', return_value='En 1797 la tierra tembló en Riobamba'), \
                patch(_POST, return_value=_completion(summary)):
            self.assertTrue(run_one())
        job = AIJob.objects.get(pk=r.data['id'])
        self.assertEqual(job.status, 'done')
        self.assertEqual(job.result['summary']['dates'], ['1797'])
        audio.refresh_from_db()
        self.assertIn('1797', audio.text_content)

    def test_missing_engine_fails_clearly(self):
        from .jobs import TranscriptionUnavailable, run_one
        audio = self._audio(self.tourist)
        self.client.force_authenticate(user=self.tourist)
        r = self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)}, format='json')
        with patch('apps.ai_services.jobs.transcribe_file', side_effect=TranscriptionUnavailable('not installed')):
            run_one()
        job = AIJob.objects.get(pk=r.data['id'])
        self.assertEqual((job.status, job.error), ('failed', 'not installed'))
