import base64
import io
import json
import uuid
import zipfile

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.cities.testing import make_city
from apps.heritage.models import MediaFile
from apps.users.models import UserProfile, UserRole

from . import xapi_profile
from .authentication import issue_credential
from .models import (
    Campaign, ConsentForm, ConsentRecord, DataExportLog, FieldEvidence, Instrument, InstrumentItem,
    InstrumentResponse, Study, StudyMember, XAPIStatement,
)
from .pseudonyms import actor_pseudonym, user_pseudonym

User = get_user_model()
STUDIES = '/api/v1/research/studies/'
PARTICIPATION = '/api/v1/research/participation/'
XAPI = '/api/v1/xapi/statements'


def _statement(verb='experienced', obj='https://heritageplatform.ddns.net/xapi/activities/heritage-item/1',
               actor=None, **extra):
    statement = {
        'actor': actor or {'mbox': 'mailto:ana@example.com', 'name': 'Ana Pérez'},
        'verb': {'id': xapi_profile.VERBS[verb][0]},
        'object': {'id': obj},
    }
    statement.update(extra)
    return statement


class ResearchTestBase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.city = make_city(slug='riobamba', name='Riobamba')
        self.other_city = make_city(slug='tarragona', name='Tarragona', country_name='España')
        role, _ = UserRole.objects.get_or_create(slug='researcher', defaults={'name': 'Researcher'})
        self.researcher = User.objects.create_user(email='res@example.com', password='pw')
        UserProfile.objects.create(user=self.researcher, role=role)
        self.assistant = User.objects.create_user(email='asis@example.com', password='pw')
        self.participant = User.objects.create_user(email='ana@example.com', password='pw')
        self.stranger = User.objects.create_user(email='otro@example.com', password='pw')

        self.study = Study.objects.create(
            title='Rutas y comprensión histórica', research_question='¿Mejora la ruta…?',
            status=Study.STATUS_ACTIVE, created_by=self.researcher,
        )
        self.study.cities.add(self.city)
        StudyMember.objects.create(study=self.study, user=self.researcher, role=StudyMember.ROLE_LEAD)
        StudyMember.objects.create(study=self.study, user=self.assistant, role=StudyMember.ROLE_ASSISTANT)
        self.form = ConsentForm.objects.create(
            study=self.study, version=1, title='Consentimiento', body='Texto', data_uses=['Análisis'],
        )

    def consent(self, user=None, version=1):
        self.client.force_authenticate(user=user or self.participant)
        return self.client.post(f'{PARTICIPATION}{self.study.id}/consent/',
                                {'version': version, 'adult_confirmed': True}, format='json')


class StudyGovernanceTest(ResearchTestBase):
    def test_only_researchers_create_studies_and_become_lead(self):
        payload = {'title': 'T', 'research_question': 'Q', 'cities': ['riobamba']}
        self.client.force_authenticate(user=self.stranger)
        self.assertEqual(self.client.post(STUDIES, payload, format='json').status_code, 403)
        self.client.force_authenticate(user=self.researcher)
        r = self.client.post(STUDIES, payload, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['my_role'], 'lead')
        self.assertNotIn('pseudonym_salt', r.data)

    def test_non_members_cannot_see_a_study(self):
        self.client.force_authenticate(user=self.stranger)
        self.assertEqual(self.client.get(f'{STUDIES}{self.study.id}/').status_code, 404)
        self.assertEqual(self.client.get(STUDIES).data['count'], 0)

    def test_activation_requires_a_consent_form(self):
        study = Study.objects.create(title='S', research_question='Q', created_by=self.researcher)
        study.cities.add(self.city)
        StudyMember.objects.create(study=study, user=self.researcher, role=StudyMember.ROLE_LEAD)
        self.client.force_authenticate(user=self.researcher)
        r = self.client.patch(f'{STUDIES}{study.id}/', {'status': 'active'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_researcher_role_is_not_self_assignable(self):
        from apps.users.serializers import PRIVILEGED_ROLE_SLUGS
        self.assertIn('researcher', PRIVILEGED_ROLE_SLUGS)


class ConsentTest(ResearchTestBase):
    def test_join_by_code_then_consent(self):
        self.client.force_authenticate(user=self.participant)
        r = self.client.get(f'{PARTICIPATION}join/{self.study.join_code.lower()}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['consent_form']['version'], 1)
        self.assertIsNone(r.data['my_consent'])
        r = self.consent()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['my_consent']['version'], 1)
        record = ConsentRecord.objects.get()
        self.assertEqual(record.pseudonym, user_pseudonym(self.study, self.participant.id))

    def test_consent_requires_adult_confirmation_and_current_version(self):
        self.client.force_authenticate(user=self.participant)
        url = f'{PARTICIPATION}{self.study.id}/consent/'
        self.assertEqual(self.client.post(url, {'version': 1}, format='json').status_code, 400)
        self.assertEqual(self.client.post(url, {'version': 2, 'adult_confirmed': True}, format='json').status_code, 400)
        self.assertFalse(ConsentRecord.objects.exists())

    def test_accepted_versions_are_locked_and_new_versions_ask_again(self):
        self.consent()
        self.client.force_authenticate(user=self.researcher)
        r = self.client.patch(f'/api/v1/research/consent-forms/{self.form.id}/', {'body': 'Otro'}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/v1/research/consent-forms/', {
            'study': str(self.study.id), 'title': 'v2', 'body': 'Nuevo', 'data_uses': [],
        }, format='json')
        self.assertEqual(r.data['version'], 2)
        self.client.force_authenticate(user=self.participant)
        r = self.client.get(f'{PARTICIPATION}join/{self.study.join_code}/')
        self.assertTrue(r.data['needs_reconsent'])

    def test_pseudonyms_are_per_study(self):
        other = Study.objects.create(title='B', research_question='Q', created_by=self.researcher)
        self.assertNotEqual(user_pseudonym(self.study, 7), user_pseudonym(other, 7))
        self.assertEqual(user_pseudonym(self.study, 7), user_pseudonym(self.study, 7))


class InstrumentTest(ResearchTestBase):
    def setUp(self):
        super().setUp()
        self.instrument = Instrument.objects.create(study=self.study, code='pre', title='Pretest',
                                                    kind=Instrument.KIND_PRETEST, is_open=True)
        InstrumentItem.objects.create(instrument=self.instrument, code='q1', item_type='likert', prompt='¿?',
                                      scale={'min': 1, 'max': 5})
        InstrumentItem.objects.create(instrument=self.instrument, code='q2', item_type='single_choice',
                                      prompt='¿Siglo?', options=[{'value': 'xvi', 'label': 'XVI'},
                                                                  {'value': 'xix', 'label': 'XIX'}],
                                      correct='xvi')
        self.url = f'{PARTICIPATION}instruments/{self.instrument.id}/'

    def test_needs_consent_and_hides_correct_answers(self):
        self.client.force_authenticate(user=self.participant)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.consent()
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('correct', json.dumps(r.data))

    def test_answers_are_validated_and_single_shot(self):
        self.consent()
        bad = self.client.post(self.url, {'answers': {'q1': 9, 'q2': 'xvi'}}, format='json')
        self.assertEqual(bad.status_code, 400)
        ok = self.client.post(self.url, {'answers': {'q1': 4, 'q2': 'xvi'}}, format='json')
        self.assertEqual(ok.status_code, 201, ok.data)
        again = self.client.post(self.url, {'answers': {'q1': 4, 'q2': 'xvi'}}, format='json')
        self.assertEqual(again.status_code, 400)

    def test_items_lock_once_answered(self):
        self.consent()
        self.client.post(self.url, {'answers': {'q1': 4, 'q2': 'xix'}}, format='json')
        self.client.force_authenticate(user=self.researcher)
        r = self.client.patch(f'/api/v1/research/instruments/{self.instrument.id}/', {'items': []}, format='json')
        self.assertEqual(r.status_code, 400)


class LRSTest(ResearchTestBase):
    def test_platform_statement_without_consent_is_discarded(self):
        self.client.force_authenticate(user=self.participant)
        r = self.client.post(XAPI, _statement(), format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['X-HP-Discarded'], '1')
        self.assertEqual(r['X-Experience-API-Version'], '1.0.3')
        self.assertFalse(XAPIStatement.objects.exists())

    def test_platform_statement_is_stored_pseudonymised_and_idempotent(self):
        self.consent()
        statement = _statement(id=str(uuid.uuid4()), authority={'mbox': 'mailto:lms@x.org'})
        r = self.client.post(XAPI, statement, format='json')
        self.assertEqual(len(r.data), 1)
        stored = XAPIStatement.objects.get()
        self.assertEqual(stored.pseudonym, user_pseudonym(self.study, self.participant.id))
        dumped = json.dumps(stored.raw)
        self.assertNotIn('ana@example.com', dumped)
        self.assertNotIn('Ana Pérez', dumped)
        self.assertNotIn('authority', stored.raw)
        self.client.post(XAPI, statement, format='json')
        self.assertEqual(XAPIStatement.objects.count(), 1)

    def test_city_extension_routes_to_matching_studies(self):
        self.consent()
        st = _statement(context={'extensions': {xapi_profile.CITY_EXTENSION: 'tarragona'}})
        r = self.client.post(XAPI, st, format='json')
        self.assertEqual(r['X-HP-Discarded'], '1')

    def test_voiding(self):
        self.consent()
        original = _statement(id=str(uuid.uuid4()))
        self.client.post(XAPI, original, format='json')
        self.client.post(XAPI, _statement('voided', obj=original['id'],
                                          **{'object': {'objectType': 'StatementRef', 'id': original['id']}}),
                         format='json')
        self.assertTrue(XAPIStatement.objects.get(verb=xapi_profile.VERBS['experienced'][0]).voided)

    def test_invalid_statement_is_rejected(self):
        self.client.force_authenticate(user=self.participant)
        r = self.client.post(XAPI, {'actor': {}, 'verb': {'id': 'nope'}}, format='json')
        self.assertEqual(r.status_code, 400)

    def _basic(self, key, secret):
        return {'HTTP_AUTHORIZATION': 'Basic ' + base64.b64encode(f'{key}:{secret}'.encode()).decode()}

    def test_package_statements_need_the_actors_consent(self):
        credential, secret = issue_credential(self.study, 'Moodle', self.researcher)
        actor = {'account': {'homePage': 'https://moodle.example.org', 'name': '42'}}
        client = APIClient()
        r = client.post(XAPI, _statement(actor=actor), format='json', **self._basic(credential.key, secret))
        self.assertEqual(r['X-HP-Discarded'], '1')
        ConsentRecord.objects.create(
            consent_form=self.form, study=self.study, pseudonym=actor_pseudonym(self.study, actor),
            adult_confirmed=True, source=ConsentRecord.SOURCE_PACKAGE,
        )
        r = client.post(XAPI, _statement(actor=actor), format='json', **self._basic(credential.key, secret))
        self.assertEqual(len(r.data), 1)
        self.assertEqual(XAPIStatement.objects.get().source, 'package')

    def test_bad_or_revoked_credentials_and_reads(self):
        credential, secret = issue_credential(self.study, 'Moodle', self.researcher)
        client = APIClient()
        r = client.post(XAPI, _statement(), format='json', **self._basic(credential.key, 'wrong'))
        self.assertEqual(r.status_code, 401)
        r = client.get(f'{XAPI}?study={self.study.id}', **self._basic(credential.key, secret))
        self.assertEqual(r.status_code, 403)
        credential.revoked_at = credential.created_at
        credential.save()
        r = client.post(XAPI, _statement(), format='json', **self._basic(credential.key, secret))
        self.assertEqual(r.status_code, 401)

    def test_team_reads_statements_others_cannot(self):
        self.consent()
        self.client.post(XAPI, _statement(), format='json')
        self.client.force_authenticate(user=self.stranger)
        self.assertEqual(self.client.get(f'{XAPI}?study={self.study.id}').status_code, 403)
        self.client.force_authenticate(user=self.researcher)
        r = self.client.get(f'{XAPI}?study={self.study.id}')
        self.assertEqual(len(r.data['statements']), 1)


class EvidenceTest(ResearchTestBase):
    def setUp(self):
        super().setUp()
        self.campaign = Campaign.objects.create(
            study=self.study, city=self.city, title='Oficios', question='¿Qué oficios?',
            status=Campaign.STATUS_OPEN,
            observation_form=[{'code': 'oficio', 'label': 'Oficio', 'type': 'single_choice', 'required': True,
                               'options': [{'value': 'telar', 'label': 'Telar'}]}],
        )
        self.payload = {'campaign': str(self.campaign.id), 'location': {'lat': -1.67, 'lng': -78.65},
                        'observations': {'oficio': 'telar'}, 'note': 'Taller en la calle Colón'}

    def test_requires_consent_and_validates(self):
        self.client.force_authenticate(user=self.participant)
        r = self.client.post('/api/v1/research/evidence/', self.payload, format='json')
        self.assertEqual(r.status_code, 403)
        self.consent()
        bad = dict(self.payload, observations={'oficio': 'otro'})
        self.assertEqual(self.client.post('/api/v1/research/evidence/', bad, format='json').status_code, 400)
        ok = self.client.post('/api/v1/research/evidence/', self.payload, format='json')
        self.assertEqual(ok.status_code, 201, ok.data)
        self.assertEqual(FieldEvidence.objects.get().city, self.city)

    def test_cannot_attach_someone_elses_media(self):
        self.consent()
        media = MediaFile.objects.create(file='x.jpg', file_type='image', uploaded_by=self.stranger)
        r = self.client.post('/api/v1/research/evidence/', dict(self.payload, media=[str(media.id)]), format='json')
        self.assertEqual(r.status_code, 400)

    def test_closed_campaign_refuses(self):
        self.consent()
        self.campaign.status = Campaign.STATUS_CLOSED
        self.campaign.save()
        r = self.client.post('/api/v1/research/evidence/', self.payload, format='json')
        self.assertEqual(r.status_code, 400)

    def test_team_sees_pseudonyms_and_reviews(self):
        self.consent()
        self.client.post('/api/v1/research/evidence/', self.payload, format='json')
        self.client.force_authenticate(user=self.assistant)
        r = self.client.get(f'/api/v1/research/evidence/?campaign={self.campaign.id}')
        row = r.data['results'][0]
        self.assertNotIn('user', row)
        self.assertEqual(row['pseudonym'], user_pseudonym(self.study, self.participant.id))
        r = self.client.post(f"/api/v1/research/evidence/{row['id']}/review/",
                             {'review_status': 'accepted'}, format='json')
        self.assertEqual(r.status_code, 200)


class ExportAndRevocationTest(ResearchTestBase):
    def setUp(self):
        super().setUp()
        self.instrument = Instrument.objects.create(study=self.study, code='post', title='Post', is_open=True)
        InstrumentItem.objects.create(instrument=self.instrument, code='q1', item_type='single_choice',
                                      prompt='¿?', options=[{'value': 'a', 'label': 'A'}, {'value': 'b', 'label': 'B'}],
                                      correct='a')
        for user in (self.participant, self.stranger):
            self.consent(user)
            self.client.post(f'{PARTICIPATION}instruments/{self.instrument.id}/', {'answers': {'q1': 'a'}},
                             format='json')
            self.client.post(XAPI, _statement(), format='json')

    def _export(self, user):
        self.client.force_authenticate(user=user)
        return self.client.get(f'{STUDIES}{self.study.id}/export/')

    def _zip(self, response):
        return zipfile.ZipFile(io.BytesIO(b''.join(response.streaming_content)))

    def test_export_is_pseudonymised_scored_and_logged(self):
        r = self._export(self.researcher)
        self.assertEqual(r.status_code, 200)
        zf = self._zip(r)
        self.assertEqual(
            set(zf.namelist()),
            {'participants.csv', 'instrument_post.csv', 'evidence.csv', 'statements.jsonl', 'codebook.json', 'README.txt'},
        )
        everything = ' '.join(zf.read(n).decode('utf-8-sig') for n in zf.namelist())
        for email in ('ana@example.com', 'otro@example.com'):
            self.assertNotIn(email, everything)
        self.assertNotIn(self.study.pseudonym_salt, everything)
        rows = zf.read('instrument_post.csv').decode('utf-8-sig').strip().splitlines()
        self.assertEqual(rows[0].split(','), ['pseudonym', 'submitted_at', 'q1', 'q1__correct', 'score', 'max_score'])
        self.assertEqual(len(rows), 3)
        self.assertEqual(DataExportLog.objects.get().contents['participants'], 2)

    def test_assistants_and_strangers_cannot_export(self):
        self.assertEqual(self._export(self.assistant).status_code, 403)
        self.assertEqual(self._export(User.objects.create_user(email='z@example.com', password='pw')).status_code, 404)

    def test_revoked_participants_leave_the_export_and_can_erase(self):
        self.client.force_authenticate(user=self.participant)
        r = self.client.post(f'{PARTICIPATION}{self.study.id}/revoke/', {'delete_data': True}, format='json')
        self.assertEqual(r.data['deleted'], {'statements': 1, 'responses': 1, 'evidence': 0})
        zf = self._zip(self._export(self.researcher))
        participants = zf.read('participants.csv').decode('utf-8-sig').strip().splitlines()
        self.assertEqual(len(participants), 2)  # header + the remaining participant
        self.assertFalse(InstrumentResponse.objects.filter(user=self.participant).exists())

    def test_revoked_without_erasure_is_still_excluded(self):
        self.client.force_authenticate(user=self.stranger)
        self.client.post(f'{PARTICIPATION}{self.study.id}/revoke/', {}, format='json')
        zf = self._zip(self._export(self.researcher))
        self.assertEqual(len(zf.read('statements.jsonl').decode().strip().splitlines()), 1)
        self.assertEqual(XAPIStatement.objects.count(), 2)  # kept, just not exported
