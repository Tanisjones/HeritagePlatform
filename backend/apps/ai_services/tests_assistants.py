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
        if isinstance(self._data, Exception):
            raise self._data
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
    def __init__(self, lines, status_code=200, content_type='text/event-stream'):
        self.status_code = status_code
        self._lines = lines
        self.headers = {'content-type': content_type}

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


class _InlineThread:
    """The designer streams from a worker thread; in a TestCase that thread
    couldn't see the test transaction, so run it inline (same code path)."""

    def __init__(self, target=None, **kwargs):
        self._target = target

    def start(self):
        self._target()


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

    def _chat(self, fake, accept='text/event-stream, application/json'):
        self.client.force_authenticate(user=self.teacher)
        with patch(_STREAM, fake), patch('apps.ai_services.assistant_views.threading.Thread', _InlineThread):
            r = self.client.post('/api/v1/ai/chat/unit-designer/', {
                'messages': [{'role': 'user', 'content': 'Unidad sobre la catedral para Educación'}]},
                format='json', HTTP_ACCEPT=accept)
            body = b''.join(r.streaming_content).decode() if r.streaming else ''
        return r, body

    def _proposal(self, unit):
        r, body = self._chat(_streams(_tool_round('propose_unit', {'unit': unit})))
        return json.loads(body.split('event: proposal\ndata: ')[1].split('\n\n')[0])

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

    def test_browser_accept_header_is_not_refused(self):
        # Regression: DRF answered 406 to `Accept: text/event-stream`.
        for accept in ('text/event-stream', 'text/event-stream, application/json', '*/*'):
            r, body = self._chat(_streams(_tool_round('propose_unit', {'unit': self._unit(str(self.item.id))})),
                                 accept=accept)
            self.assertEqual(r.status_code, 200, accept)
            self.assertIn('event: done', body)

    def test_early_errors_are_json_even_for_event_stream_clients(self):
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post('/api/v1/ai/chat/unit-designer/', {'messages': 'nope'}, format='json',
                             HTTP_ACCEPT='text/event-stream')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r['Content-Type'], 'application/json')

    def test_one_stream_per_user(self):
        from .governance import acquire_stream_slot
        release = acquire_stream_slot(self.teacher.id)
        r, _ = self._chat(_streams())
        self.assertEqual((r.status_code, r.json()['code']), (429, 'ai_stream_busy'))
        release()
        r, body = self._chat(_streams(_tool_round('propose_unit', {'unit': self._unit(str(self.item.id))})))
        self.assertEqual(r.status_code, 200)
        # The finished stream released its slot.
        self.assertEqual(self._chat(_streams(_tool_round('propose_unit', {
            'unit': self._unit(str(self.item.id))})))[0].status_code, 200)

    def test_site_wide_stream_cap(self):
        from .governance import acquire_stream_slot
        releases = [acquire_stream_slot(1000 + i) for i in range(6)]
        r, _ = self._chat(_streams())
        self.assertEqual((r.status_code, r.json()['code']), (429, 'ai_capacity'))
        for release in releases:
            release()

    def test_client_abort_still_records_usage(self):
        from . import assistant_views
        original = assistant_views.designer.run

        def run_cancelled(*args, **kwargs):
            kwargs['cancel'].set()  # what a client disconnect does mid-stream
            return original(*args, **kwargs)
        fake = _streams([{'choices': [{'delta': {'content': 'Hola'}, 'finish_reason': None}]}])
        with patch.object(assistant_views.designer, 'run', run_cancelled):
            r, body = self._chat(fake)
        self.assertIn('ai_cancelled', body)
        record = AIUsageRecord.objects.get(operation='unit_designer')
        self.assertEqual(record.status, AIUsageRecord.STATUS_ERROR)
        self.assertGreater(record.input_tokens, 0)  # estimated, not lost

    def test_provider_200_that_is_not_a_stream_is_an_error(self):
        @contextmanager
        def html(method, url, **kwargs):
            yield _StreamResp(['<html>maintenance</html>'], content_type='text/html')
        r, body = self._chat(html)
        self.assertIn('ai_provider_error', body)

    def test_budget_is_rechecked_between_tool_rounds(self):
        from .budget import AIBudgetExceeded
        fake = _streams(_tool_round('search_heritage', {'query': 'catedral'}), [])
        # begin() admitted the call; the cap is hit during the first round.
        with patch('apps.ai_services.budget.enforce_budget', side_effect=AIBudgetExceeded()):
            r, body = self._chat(fake)
        self.assertIn('event: error', body)
        self.assertEqual(len(fake.calls), 1)  # the second round never reached the provider

    def test_create_requires_the_proposal_token_and_sets_provenance_from_it(self):
        unit = self._unit(str(self.item.id))
        proposal = self._proposal(unit)
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post('/api/v1/ai/unit-designer/create/', {'unit': proposal['unit']}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('proposal_token', r.data)
        edited = json.loads(json.dumps(proposal['unit']))
        edited['activities'][1]['questions'].append(
            {'question_type': 'true_false', 'prompt': 'Escrita por la docente', 'correct_response': 'false'})
        r = self.client.post('/api/v1/ai/unit-designer/create/',
                             {'unit': edited, 'proposal_token': proposal['proposal_token']}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        plan = LessonPlan.objects.get(pk=r.data['id'])
        self.assertEqual((plan.status, plan.ai_assisted, plan.author), ('draft', True, self.teacher))
        self.assertEqual(plan.activities.first().heritage_item, self.item)
        flags = dict(ActivityQuestion.objects.filter(activity__lesson=plan).values_list('prompt', 'ai_generated'))
        self.assertEqual(flags, {'¿Piedra?': True, 'Escrita por la docente': False})
        # Another teacher can't reuse the token.
        other = User.objects.create_user(email='t3@example.com', password='pw')
        UserProfile.objects.create(user=other, role=self.teacher.profile.role)
        self.client.force_authenticate(user=other)
        r = self.client.post('/api/v1/ai/unit-designer/create/',
                             {'unit': edited, 'proposal_token': proposal['proposal_token']}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_create_drops_unpublished_items_and_refuses_oversize_units(self):
        proposal = self._proposal(self._unit(str(self.item.id)))
        self.client.force_authenticate(user=self.teacher)
        smuggled = json.loads(json.dumps(proposal['unit']))
        smuggled['activities'][0]['heritage_item_id'] = str(self.pending.id)
        r = self.client.post('/api/v1/ai/unit-designer/create/',
                             {'unit': smuggled, 'proposal_token': proposal['proposal_token']}, format='json')
        self.assertIsNone(LessonPlan.objects.get(pk=r.data['id']).activities.first().heritage_item)
        huge = dict(smuggled, activities=[{'title': f'A{i}', 'kind': 'content'} for i in range(16)])
        r = self.client.post('/api/v1/ai/unit-designer/create/',
                             {'unit': huge, 'proposal_token': proposal['proposal_token']}, format='json')
        self.assertEqual(r.status_code, 400)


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
        # Approved = public: the teacher can no longer edit or regenerate it.
        self.client.force_authenticate(user=self.teacher)
        r = self.client.patch(f'/api/v1/heritage-summaries/{summary_id}/', {'text': 'Editado'}, format='json')
        self.assertEqual(r.status_code, 403)
        with patch(_POST) as post:
            r = self.client.post('/api/v1/heritage-summaries/generate/',
                                 {'heritage_item': str(self.item.id), 'level': 'easy', 'language': 'es'}, format='json')
        self.assertEqual(r.status_code, 403)
        post.assert_not_called()
        self.client.force_authenticate(user=curator)
        self.client.patch(f'/api/v1/heritage-summaries/{summary_id}/', {'text': 'Editado'}, format='json')
        self.assertEqual(ItemSummary.objects.get(pk=summary_id).status, 'draft')

    def test_summary_usage_is_charged_to_the_items_city(self):
        other = make_city(slug='tarragona', name='Tarragona')
        self.client.force_authenticate(user=self.teacher)
        with patch(_POST, return_value=_completion(json.dumps({'text': 'Resumen.'}))) as post:
            r = self.client.post('/api/v1/heritage-summaries/generate/',
                                 {'heritage_item': str(self.item.id), 'level': 'general', 'language': 'es'},
                                 format='json', HTTP_X_CITY='tarragona')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIn('Riobamba', post.call_args.kwargs['json']['messages'][0]['content'])
        self.assertEqual(AIUsageRecord.objects.get(operation='item_summary').city, self.city)
        self.assertNotEqual(other, self.city)

    def test_malformed_ids_are_400_not_500(self):
        self.client.force_authenticate(user=self.teacher)
        for url, body in (('/api/v1/heritage-summaries/generate/', {'heritage_item': 'x', 'level': 'easy'}),
                          ('/api/v1/ai/assist/quiz-generate/', {'heritage_items': ['x']}),
                          ('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': 'x'}),
                          ('/api/v1/ai/assist/contribution-from-photo/', {'media': ['x']}),
                          ('/api/v1/learning/attempts/', {'lesson': 'not-a-uuid'})):
            with patch(_POST) as post:
                r = self.client.post(url, body, format='json')
            self.assertEqual(r.status_code, 400, (url, r.status_code))
            post.assert_not_called()
        self.assertEqual(self.client.get('/api/v1/ai/jobs/?media=x').status_code, 400)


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
        # Own media already shown on a published item is not "a draft photo".
        self.item.main_image = media
        self.item.save(update_fields=['main_image'])
        with patch(_POST) as post:
            r = self.client.post('/api/v1/ai/assist/contribution-from-photo/', {'media': [str(media.id)]}, format='json')
        self.assertEqual(r.status_code, 400)
        post.assert_not_called()

    def _audio(self, user):
        return MediaFile.objects.create(file=SimpleUploadedFile('a.mp3', b'ID3fake', content_type='audio/mpeg'),
                                        file_type='audio', uploaded_by=user)

    def test_transcription_is_for_education_authors_only(self):
        audio = self._audio(self.tourist)
        self.client.force_authenticate(user=self.tourist)
        r = self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)}, format='json')
        self.assertEqual(r.status_code, 403)
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)}, format='json')
        self.assertEqual(r.status_code, 403)  # not their media

    def test_transcription_job_lifecycle(self):
        from .jobs import run_one
        audio = self._audio(self.teacher)
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)}, format='json')
        self.assertEqual(r.status_code, 202, r.data)
        summary = json.dumps({'summary': 'Relato del terremoto.', 'topics': [], 'people': [], 'places': ['Riobamba'],
                              'dates': ['1797'], 'possible_errors': []})
        spoken = ('En 1797 la tierra tembló en Riobamba. Me llamo Rosa, mi cédula es 0601234567, '
                  'llámeme al 099 123 4567 o escriba a rosa@example.com. Nací el 12-05-1950.')
        with patch('apps.ai_services.jobs.transcribe_file', return_value=spoken), \
                patch(_POST, return_value=_completion(summary)) as post:
            self.assertTrue(run_one())
        sent = post.call_args.kwargs['json']['messages'][1]['content']
        for secret in ('0601234567', '099 123 4567', 'rosa@example.com'):
            self.assertNotIn(secret, sent)
        self.assertIn('12-05-1950', sent)  # dates are the substance; kept
        job = AIJob.objects.get(pk=r.data['id'])
        self.assertEqual(job.status, 'done')
        self.assertEqual(job.result['summary']['dates'], ['1797'])
        self.assertIn('0601234567', job.result['transcript'])  # the requester's private copy is verbatim
        audio.refresh_from_db()
        self.assertEqual(audio.text_content or '', '')  # private until a curator publishes it
        listed = self.client.get(f'/api/v1/ai/jobs/?media={audio.id}').data
        self.assertEqual([j['id'] for j in listed['results']], [r.data['id']])

    def _transcribe(self, user, audio):
        from .jobs import run_one
        self.client.force_authenticate(user=user)
        r = self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)}, format='json')
        self.assertEqual(r.status_code, 202, r.data)
        with patch('apps.ai_services.jobs.transcribe_file', return_value='Relato del abuelo'), \
                patch(_POST, return_value=_completion(json.dumps({'summary': 's'}))):
            run_one()
        return f"/api/v1/ai/jobs/{r.data['id']}/publish/"

    def test_only_a_city_curator_publishes_a_transcript(self):
        audio = self._audio(self.teacher)
        self.item.audio.add(audio)
        url = self._transcribe(self.teacher, audio)
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 403)
        curator = User.objects.create_user(email='cur3@example.com', password='pw')
        make_city_curator(curator, self.city)
        # Jobs are private to their requester; the curator runs their own.
        self.client.force_authenticate(user=curator)
        self.assertEqual(self.client.post(url, {}, format='json').status_code, 404)
        url = self._transcribe(curator, audio)
        r = self.client.post(url, {'text': 'Relato del abuelo (revisado)'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        audio.refresh_from_db()
        self.assertEqual(audio.text_content, 'Relato del abuelo (revisado)')

    def test_huge_files_are_refused(self):
        from .assistant_views import MAX_TRANSCRIPTION_BYTES
        audio = self._audio(self.teacher)
        MediaFile.objects.filter(pk=audio.pk).update(size=MAX_TRANSCRIPTION_BYTES + 1)
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_stale_jobs_give_up_after_max_attempts(self):
        from django.utils import timezone

        from .jobs import MAX_ATTEMPTS, requeue_stale
        old = timezone.now() - timezone.timedelta(hours=2)
        retry = AIJob.objects.create(kind='transcribe', user=self.teacher, city=self.city, params={},
                                     status='running', started_at=old, attempts=1)
        dead = AIJob.objects.create(kind='transcribe', user=self.teacher, city=self.city, params={},
                                    status='running', started_at=old, attempts=MAX_ATTEMPTS)
        self.assertEqual(requeue_stale(), 1)
        retry.refresh_from_db()
        dead.refresh_from_db()
        self.assertEqual((retry.status, dead.status), ('queued', 'failed'))

    def test_missing_engine_fails_clearly(self):
        from .jobs import TranscriptionUnavailable, run_one
        audio = self._audio(self.teacher)
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post('/api/v1/ai/jobs/', {'kind': 'transcribe', 'media': str(audio.id)}, format='json')
        with patch('apps.ai_services.jobs.transcribe_file', side_effect=TranscriptionUnavailable('not installed')):
            run_one()
        job = AIJob.objects.get(pk=r.data['id'])
        self.assertEqual((job.status, job.error), ('failed', 'not installed'))


class RedactionTest(TestCase):
    def test_identifiers_are_redacted_but_dates_survive(self):
        from .jobs import redact
        text = redact('DNI 12345678Z, NIE X1234567L, tel +34 600 11 22 33, año 1797, el 3/4/1950, 1.200 personas')
        for secret in ('12345678Z', 'X1234567L', '600 11 22 33'):
            self.assertNotIn(secret, text)
        for kept in ('1797', '3/4/1950', '1.200'):
            self.assertIn(kept, text)


class ActivityQuestionLimitsTest(TestCase):
    def test_points_choices_and_keys_are_bounded(self):
        from apps.education.serializers import ActivityQuestionSerializer
        base = {'question_type': 'single_choice', 'prompt': 'p',
                'choices': [{'id': 'a', 'text': 'A', 'correct': True, 'onclick': 'x'}, {'id': 'b', 'text': 'B'}]}
        ok = ActivityQuestionSerializer(data=base)
        self.assertTrue(ok.is_valid(), ok.errors)
        self.assertEqual(ok.validated_data['choices'][0], {'id': 'a', 'text': 'A', 'correct': True})
        for bad in ({'points': 101}, {'choices': [{'id': str(i), 'text': 't'} for i in range(11)]},
                    {'choices': [{'id': 'a', 'text': 'A', 'correct': True}, {'id': 'a', 'text': 'B'}]},
                    {'prompt': 'x' * 4001}):
            self.assertFalse(ActivityQuestionSerializer(data={**base, **bad}).is_valid(), bad)
