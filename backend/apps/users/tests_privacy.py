"""V3 Fase 4: data-subject rights (export, deletion) and the privacy notice."""

import json
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import TestCase, override_settings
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
_MEDIA = tempfile.mkdtemp(prefix='hp-test-media-')


def tearDownModule():
    shutil.rmtree(_MEDIA, ignore_errors=True)


SPEC = {'source': 'heritage_items', 'group_by': ['heritage_category'], 'chart': 'bar', 'measure': 'count',
        'filters': {}, 'cities': [], 'options': {'limit': 30}}


@override_settings(MEDIA_ROOT=_MEDIA)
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

    def _export(self):
        import io
        import zipfile
        r = self.client.get('/api/v1/users/me/export/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('attachment; filename="mis-datos-', r['Content-Disposition'])
        archive = zipfile.ZipFile(io.BytesIO(r.content))
        return archive, json.loads(archive.read('data.json'))

    def test_export_contains_my_data_and_no_secrets(self):
        archive, data = self._export()
        self.assertEqual(data['account']['email'], 'ana@example.com')
        dumped = json.dumps(data, ensure_ascii=False)
        for expected in ('Mi aportación', 'Mi nota de campo', self.pseudonym):
            self.assertIn(expected, dumped)
        self.assertNotIn('pbkdf2', dumped)
        self.assertNotIn('password', json.dumps(data['account']))

    def test_export_has_my_quiz_answers_and_files_but_not_what_i_reviewed(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.education.models import ActivityQuestion, LessonActivity
        from apps.heritage.models import MediaFile
        from apps.learning.models import Attempt, QuestionAnswer
        plan = LessonPlan.objects.create(city=self.city, title='U', status='published')
        question = ActivityQuestion.objects.create(
            activity=LessonActivity.objects.create(lesson=plan, title='Q', kind='quiz'),
            question_type='short_answer', prompt='¿Año?', correct_response='1797')
        attempt = Attempt.objects.create(lesson=plan, user=self.user)
        QuestionAnswer.objects.create(attempt=attempt, question=question, response='1797', is_correct=True,
                                      teacher_feedback='Muy bien, Ana')
        MediaFile.objects.create(file=SimpleUploadedFile('mia.jpg', b'bytes-de-ana'), file_type='image',
                                 uploaded_by=self.user, alt_text='x')
        other = User.objects.create_user(email='otra@example.com', password='pw')
        HeritageItem.objects.create(title='Ficha ajena rechazada', description='privada', status='rejected',
                                    contributor=other, curator=self.user, curator_feedback='nota interna',
                                    city=self.city, heritage_type=self.item.heritage_type,
                                    heritage_category=self.item.heritage_category, parish=self.item.parish,
                                    location=Point(0, 0))
        archive, data = self._export()
        dumped = json.dumps(data, ensure_ascii=False)
        self.assertIn('Muy bien, Ana', dumped)
        self.assertNotIn('Ficha ajena rechazada', dumped)
        self.assertNotIn('nota interna', dumped)
        media_files = [n for n in archive.namelist() if n.startswith('files/media/')]
        self.assertTrue(any('mia' in n for n in media_files), archive.namelist())
        self.assertIn(b'bytes-de-ana', [archive.read(n) for n in media_files])

    def test_every_user_foreign_key_is_classified(self):
        from .privacy import OWN, REVIEWER_SIDE, user_foreign_keys
        classified = {(label, field) for label, field, _skip in OWN} | REVIEWER_SIDE
        missing = user_foreign_keys() - classified - {('learning.questionanswer', 'graded_by')}
        self.assertEqual(missing, set(), 'New FK to the user: add it to OWN or REVIEWER_SIDE in users/privacy.py')

    def test_delete_requires_password_and_confirmation(self):
        r = self.client.post('/api/v1/users/me/delete/', {'password': 'mal', 'confirm': 'borrar'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.data), {'password', 'confirm'})
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def _delete(self):
        return self.client.post('/api/v1/users/me/delete/', {'password': 'Clave-2026', 'confirm': 'eliminar'},
                                format='json')

    def test_delete_keeps_public_content_detached_and_erases_the_rest(self):
        import os

        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.heritage.models import MediaFile
        from apps.learning.models import Assignment, Attempt
        from apps.routes.models import HeritageRoute
        public_viz = Visualization.objects.create(city=self.city, author=self.user, title='Pública', spec=SPEC,
                                                  visibility='public')
        private_viz = Visualization.objects.create(city=self.city, author=self.user, title='Privada', spec=SPEC)
        story = DataStory.objects.create(city=self.city, author=self.user, title='Publicada', blocks=[],
                                         status='published')
        draft_plan = LessonPlan.objects.create(city=self.city, author=self.user, title='Borrador')
        published_plan = LessonPlan.objects.create(city=self.city, author=self.user, title='Pub', status='published')
        # An archived unit someone else's group used: their records must survive.
        archived = LessonPlan.objects.create(city=self.city, author=self.user, title='Usada', status='archived')
        teacher2 = User.objects.create_user(email='t2@example.com', password='pw')
        student = User.objects.create_user(email='al@example.com', password='pw')
        group2 = LearningGroup.objects.create(title='Grupo ajeno', city=self.city, owner=teacher2)
        Assignment.objects.create(group=group2, lesson=archived)
        Attempt.objects.create(lesson=archived, user=student, score=3)
        own_group = LearningGroup.objects.create(title='Mi grupo vacío', city=self.city, owner=self.user)
        draft_item = HeritageItem.objects.create(
            title='Casa de mi abuela', description='calle X 12', status='draft', contributor=self.user,
            city=self.city, heritage_type=self.item.heritage_type, heritage_category=self.item.heritage_category,
            parish=self.item.parish, location=Point(0, 0))
        draft_route = HeritageRoute.objects.create(title='Mi ruta', description='x', city=self.city,
                                                   creator=self.user)
        loose = MediaFile.objects.create(file=SimpleUploadedFile('suelta.jpg', b'x'), file_type='image',
                                         uploaded_by=self.user, alt_text='x')
        used = MediaFile.objects.create(file=SimpleUploadedFile('publicada.jpg', b'y'), file_type='image',
                                        uploaded_by=self.user, alt_text='y')
        self.item.images.add(used)
        loose_path = loose.file.path
        with self.captureOnCommitCallbacks(execute=True):
            r = self._delete()  # lower-case confirmation is fine
        self.assertEqual(r.status_code, 204, getattr(r, 'data', None))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.item.refresh_from_db()
        self.assertIsNone(self.item.contributor)  # published item stays, without the name
        public_viz.refresh_from_db()
        story.refresh_from_db()
        self.assertTrue(public_viz.author.is_deleted_placeholder)
        self.assertFalse(public_viz.author.is_active)
        self.assertFalse(public_viz.author.has_usable_password())
        self.assertEqual(story.author, public_viz.author)
        self.assertFalse(Visualization.objects.filter(pk=private_viz.pk).exists())
        self.assertFalse(LessonPlan.objects.filter(pk=draft_plan.pk).exists())
        self.assertIsNone(LessonPlan.objects.get(pk=published_plan.pk).author)
        self.assertTrue(Attempt.objects.filter(lesson=archived, user=student).exists())
        self.assertFalse(LearningGroup.objects.filter(pk=own_group.pk).exists())
        self.assertFalse(HeritageItem.objects.filter(pk=draft_item.pk).exists())
        self.assertFalse(HeritageRoute.objects.filter(pk=draft_route.pk).exists())
        self.assertFalse(MediaFile.objects.filter(pk=loose.pk).exists())
        self.assertFalse(os.path.exists(loose_path))
        self.assertTrue(MediaFile.objects.filter(pk=used.pk).exists())
        self.assertFalse(XAPIStatement.objects.filter(pseudonym=self.pseudonym).exists())
        self.assertFalse(FieldEvidence.objects.filter(pseudonym=self.pseudonym).exists())

    def test_a_pre_registered_placeholder_address_gains_nothing(self):
        # As if someone registered the usual address before the migration ran.
        User.objects.filter(is_deleted_placeholder=True).delete()
        attacker = User.objects.create_user(email='cuenta-eliminada@heritageplatform.invalid', password='pw')
        Visualization.objects.create(city=self.city, author=self.user, title='Pública', spec=SPEC,
                                     visibility='public')
        self.assertEqual(self._delete().status_code, 204)
        viz = Visualization.objects.get(title='Pública')
        self.assertNotEqual(viz.author, attacker)
        self.assertTrue(viz.author.is_deleted_placeholder)
        client = APIClient()
        r = client.post('/api/v1/users/register/', {'email': 'x@algo.invalid', 'password': 'Clave-larga-2026',
                                                    'password_confirm': 'Clave-larga-2026'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('email', r.data)

    def test_owners_of_groups_with_participants_must_hand_them_over(self):
        from apps.learning.models import Enrollment
        group = LearningGroup.objects.create(title='4.º B', city=self.city, owner=self.user)
        Enrollment.objects.create(group=group, user=User.objects.create_user(email='p@example.com', password='pw'))
        r = self._delete()
        self.assertEqual((r.status_code, r.data['code']), (400, 'owns_groups'))
        self.assertIn('4.º B', r.data['detail'])

    def test_the_only_lead_of_a_study_must_hand_it_over_first(self):
        StudyMember.objects.create(study=self.study, user=self.user, role='lead')
        # The other lead is inactive: doesn't count.
        User.objects.filter(email='lead@example.com').update(is_active=False)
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
        self.assertIn('ZIP', text)
        self.assertNotIn('{contact}', text)


class DashboardWithoutProfileTest(TestCase):
    def test_an_account_without_profile_gets_its_dashboard(self):
        user = User.objects.create_user(email='sinperfil@example.com', password='pw')
        client = APIClient()
        client.force_authenticate(user=user)
        self.assertEqual(client.get('/api/v1/users/dashboard/').status_code, 200)


@override_settings(MEDIA_ROOT=_MEDIA)
class ImageHygieneTest(TestCase):
    """EXIF is stripped on every image save; alt text is required."""

    def setUp(self):
        self.client = APIClient()
        self.city = make_city(slug='riobamba', name='Riobamba')
        self.user = User.objects.create_user(email='foto@example.com', password='pw')
        UserProfile.objects.create(user=self.user)
        self.client.force_authenticate(user=self.user)

    @staticmethod
    def _gps_jpeg(name='gps.jpg'):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        image = Image.new('RGB', (8, 8), 'red')
        exif = Image.Exif()
        exif[0x010F] = 'CamaraEspia'  # Make
        exif[0x8825] = {2: (1.0, 2.0, 3.0)}  # GPS IFD
        buf = io.BytesIO()
        image.save(buf, format='JPEG', exif=exif)
        return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')

    def _exif(self, field_file):
        from PIL import Image
        with field_file.open('rb') as fh:
            return Image.open(fh).getexif()

    def test_alt_text_is_required_unless_provisional(self):
        r = self.client.post('/api/v1/media/', {'file': self._gps_jpeg(), 'file_type': 'image'}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertIn('alt_text', r.data)
        r = self.client.post('/api/v1/media/', {'file': self._gps_jpeg(), 'file_type': 'image', 'provisional': True},
                             format='multipart')
        self.assertEqual(r.status_code, 201, r.data)

    def test_replacing_a_file_strips_its_exif_too(self):
        from apps.heritage.models import MediaFile
        r = self.client.post('/api/v1/media/', {'file': self._gps_jpeg(), 'file_type': 'image', 'alt_text': 'a'},
                             format='multipart')
        media = MediaFile.objects.get(pk=r.data['id'])
        self.assertNotIn(0x010F, self._exif(media.file))
        r = self.client.patch(f'/api/v1/media/{media.id}/', {'file': self._gps_jpeg('otra.jpg')}, format='multipart')
        self.assertEqual(r.status_code, 200, r.data)
        media.refresh_from_db()
        self.assertNotIn(0x010F, self._exif(media.file))
        self.assertNotIn(0x8825, self._exif(media.file))

    def test_unreadable_formats_are_refused(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        heic = SimpleUploadedFile('foto.heic', b'\x00\x00\x00\x18ftypheic' + b'\x00' * 64, content_type='image/heic')
        r = self.client.post('/api/v1/media/', {'file': heic, 'file_type': 'image', 'alt_text': 'a'},
                             format='multipart')
        self.assertEqual(r.status_code, 400)

    def test_avatar_loses_its_exif(self):
        r = self.client.patch('/api/v1/users/me/', {'avatar': self._gps_jpeg('yo.jpg')}, format='multipart')
        self.assertIn(r.status_code, (200, 202), getattr(r, 'data', None))
        profile = UserProfile.objects.get(user=self.user)
        self.assertTrue(profile.avatar)
        self.assertNotIn(0x010F, self._exif(profile.avatar))


class SentryScrubTest(TestCase):
    def test_events_lose_personal_data(self):
        from config.sentry import scrub_sentry_event
        event = {
            'user': {'email': 'ana@example.com'}, 'extra': {'answers': {'q': 'secreto'}},
            'request': {'url': 'https://x/api/v1/users/?email=ana@example.com', 'data': {'answers': 1},
                        'cookies': 'c', 'headers': {'Authorization': 'Bearer t', 'User-Agent': 'UA'}},
            'exception': {'values': [{'value': 'fallo para ana@example.com',
                                      'stacktrace': {'frames': [{'vars': {'user': 'ana@example.com'}}]}}]},
        }
        out = json.dumps(scrub_sentry_event(event))
        self.assertNotIn('ana@example.com', out)
        self.assertNotIn('secreto', out)
        self.assertNotIn('Bearer', out)


class PrivacyControllerCheckTest(TestCase):
    def ids(self):
        from apps.users.checks import privacy_controller_check
        return [w.id for w in privacy_controller_check(None)]

    @override_settings(DEBUG=False, PRIVACY_CONTROLLER_NAME='', PRIVACY_CONTACT_EMAIL='')
    def test_warns_outside_debug_when_unset(self):
        self.assertEqual(self.ids(), ['users.W001'])

    @override_settings(DEBUG=False, PRIVACY_CONTROLLER_NAME='Ayto.', PRIVACY_CONTACT_EMAIL='dpo@example.org')
    def test_quiet_when_configured(self):
        self.assertEqual(self.ids(), [])

    @override_settings(DEBUG=True, PRIVACY_CONTROLLER_NAME='', PRIVACY_CONTACT_EMAIL='')
    def test_quiet_in_debug(self):
        self.assertEqual(self.ids(), [])
