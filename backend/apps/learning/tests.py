import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.cities.testing import make_city
from apps.education.models import (
    ActivityQuestion, AssessmentQuestion, LessonActivity, LessonPlan, LOMGeneral,
)
from apps.heritage.models import HeritageCategory, HeritageItem, HeritageType, Parish
from apps.research.models import ConsentForm, ConsentRecord, Study, XAPIStatement
from apps.research.pseudonyms import user_pseudonym
from apps.users.models import UserProfile, UserRole

from .models import Assignment, Attempt, Enrollment, LearningGroup

User = get_user_model()


class LearningTestBase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.city = make_city()
        role, _ = UserRole.objects.get_or_create(slug='teacher', defaults={'name': 'Teacher'})
        self.teacher = User.objects.create_user(email='prof@example.com', password='pw')
        UserProfile.objects.create(user=self.teacher, role=role)
        self.other_teacher = User.objects.create_user(email='prof2@example.com', password='pw')
        UserProfile.objects.create(user=self.other_teacher, role=role)
        self.learner = User.objects.create_user(email='alu@example.com', password='pw')
        self.outsider = User.objects.create_user(email='fuera@example.com', password='pw')

        self.plan = LessonPlan.objects.create(city=self.city, title='La Riobamba colonial', author=self.teacher)
        self.reading = LessonActivity.objects.create(lesson=self.plan, order=0, title='Lee', kind='content')
        self.quiz = LessonActivity.objects.create(lesson=self.plan, order=1, title='Quiz', kind='quiz',
                                                  activity_type='assess')
        self.q_single = ActivityQuestion.objects.create(
            activity=self.quiz, order=0, question_type='single_choice', prompt='¿Siglo de fundación?',
            choices=[{'id': 'a', 'text': 'XVI', 'correct': True}, {'id': 'b', 'text': 'XIX'}],
            feedback='Fundada en 1534.', points=2,
        )
        self.q_open = ActivityQuestion.objects.create(
            activity=self.quiz, order=1, question_type='short_answer', prompt='Explica el terremoto de 1797',
        )
        self.group = LearningGroup.objects.create(title='Grado de Educación', city=self.city, owner=self.teacher)

    def join(self, user=None):
        self.client.force_authenticate(user=user or self.learner)
        return self.client.post('/api/v1/learning/groups/join/',
                                {'code': self.group.join_code.lower(), 'adult_confirmed': True}, format='json')

    def assign(self, **kwargs):
        return Assignment.objects.create(group=self.group, lesson=self.plan, **kwargs)


class ActivityQuestionTest(LearningTestBase):
    def test_answer_key_only_for_plan_editors(self):
        self.plan.status, self.plan.visibility = 'published', 'public'
        self.plan.save()
        for user, sees_key in ((self.teacher, True), (self.other_teacher, False), (self.learner, False)):
            self.client.force_authenticate(user=user)
            r = self.client.get(f'/api/v1/lesson-plans/{self.plan.id}/')
            dumped = json.dumps(r.data, default=str)
            self.assertEqual('"correct"' in dumped, sees_key, user.email)
            self.assertEqual('Fundada en 1534' in dumped, sees_key, user.email)

    def test_editor_replaces_questions_and_others_cannot(self):
        url = f'/api/v1/lesson-activities/{self.quiz.id}/questions/'
        payload = [{'question_type': 'true_false', 'prompt': '¿Riobamba se refundó?', 'correct_response': 'true'}]
        self.client.force_authenticate(user=self.other_teacher)
        self.assertEqual(self.client.put(url, payload, format='json').status_code, 404)  # private plan
        self.client.force_authenticate(user=self.teacher)
        bad = [{'question_type': 'single_choice', 'prompt': 'x', 'choices': [{'id': 'a', 'text': 'A'}]}]
        self.assertEqual(self.client.put(url, bad, format='json').status_code, 400)
        r = self.client.put(url, payload, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.quiz.questions.count(), 1)

    def test_import_bank_copies_without_touching_the_bank(self):
        htype = HeritageType.objects.create(name='T', slug='t')
        cat = HeritageCategory.objects.create(name='C', slug='c')
        parish = Parish.objects.create(city=self.city, name='P')
        item = HeritageItem.objects.create(city=self.city, title='Catedral', description='d', status='published',
                                           heritage_type=htype, heritage_category=cat, parish=parish,
                                           location='POINT(0 0)')
        lom = LOMGeneral.objects.create(heritage_item=item, title='Catedral', language='es')
        bank = AssessmentQuestion.objects.create(lom_general=lom, question_type='true_false', prompt='¿Piedra?',
                                                 correct_response='true')
        self.quiz.lom_general = lom
        self.quiz.save()
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post(f'/api/v1/lesson-activities/{self.quiz.id}/import-bank/')
        self.assertEqual(r.status_code, 201)
        copy = self.quiz.questions.get(source_question=bank)
        copy.prompt = 'Cambiada'
        copy.save()
        bank.refresh_from_db()
        self.assertEqual(bank.prompt, '¿Piedra?')

    def test_duplicate_copies_questions(self):
        self.plan.license = 'CC-BY-4.0'
        self.plan.save()
        self.client.force_authenticate(user=self.teacher)
        r = self.client.post(f'/api/v1/lesson-plans/{self.plan.id}/duplicate/', {}, format='json')
        clone = LessonPlan.objects.get(pk=r.data['id'])
        self.assertEqual(ActivityQuestion.objects.filter(activity__lesson=clone).count(), 2)


class GroupsTest(LearningTestBase):
    def test_join_requires_adult_and_open_group(self):
        self.client.force_authenticate(user=self.learner)
        r = self.client.post('/api/v1/learning/groups/join/', {'code': self.group.join_code}, format='json')
        self.assertEqual(r.status_code, 400)
        self.group.is_open = False
        self.group.save()
        self.assertEqual(self.join().status_code, 400)
        self.group.is_open = True
        self.group.save()
        r = self.join()
        self.assertEqual(r.status_code, 201)
        self.assertNotIn('join_code', r.data)
        self.assertTrue(Enrollment.objects.filter(group=self.group, user=self.learner).exists())

    def test_only_education_authors_create_groups_and_owners_see_them(self):
        payload = {'title': 'G', 'city': self.city.slug}
        self.client.force_authenticate(user=self.learner)
        self.assertEqual(self.client.post('/api/v1/learning/groups/', payload, format='json').status_code, 403)
        self.client.force_authenticate(user=self.other_teacher)
        self.assertEqual(self.client.get(f'/api/v1/learning/groups/{self.group.id}/').status_code, 404)


class AttemptTest(LearningTestBase):
    def setUp(self):
        super().setUp()
        self.join()
        self.assignment = self.assign()

    def start(self):
        return self.client.post('/api/v1/learning/attempts/',
                                {'lesson': str(self.plan.id), 'assignment': str(self.assignment.id)}, format='json')

    def test_assigned_private_lesson_is_playable_without_answer_key(self):
        r = self.client.get(f'/api/v1/learning/play/{self.plan.id}/')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('"correct"', json.dumps(r.data, default=str))
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(self.client.get(f'/api/v1/learning/play/{self.plan.id}/').status_code, 404)

    def test_full_attempt_is_graded_on_the_server(self):
        attempt = self.start().data
        url = f"/api/v1/learning/attempts/{attempt['id']}/"
        wrong = self.client.post(url + 'answer/', {'question': str(self.q_single.id), 'response': 'b'}, format='json')
        self.assertFalse(wrong.data['is_correct'])
        self.assertEqual(wrong.data['feedback'], 'Fundada en 1534.')
        right = self.client.post(url + 'answer/', {'question': str(self.q_single.id), 'response': 'a'}, format='json')
        self.assertTrue(right.data['is_correct'])
        self.client.post(url + 'answer/', {'question': str(self.q_open.id), 'response': 'Destruyó la ciudad'},
                         format='json')
        self.client.post(url + 'progress/', {'activity': str(self.reading.id)}, format='json')
        done = self.client.post(url + 'complete/').data
        self.assertEqual((done['score'], done['max_score'], done['pending_review']), (2.0, 3.0, 1))
        self.assertEqual(self.client.post(url + 'answer/', {'question': str(self.q_single.id), 'response': 'b'},
                                          format='json').status_code, 400)

    def test_teacher_grades_open_answers_and_sees_results(self):
        attempt = self.start().data
        url = f"/api/v1/learning/attempts/{attempt['id']}/"
        self.client.post(url + 'answer/', {'question': str(self.q_open.id), 'response': 'Algo'}, format='json')
        self.client.post(url + 'complete/')
        self.client.force_authenticate(user=self.teacher)
        answers = self.client.get(f"/api/v1/learning/answers/?attempt={attempt['id']}").data['results']
        r = self.client.post(f"/api/v1/learning/answers/{answers[0]['id']}/grade/",
                             {'is_correct': True, 'feedback': 'Bien'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Attempt.objects.get(pk=attempt['id']).pending_review, 0)
        results = self.client.get(f'/api/v1/learning/assignments/{self.assignment.id}/results/').data
        self.assertEqual(results['members'][0]['best_score'], 1.0)
        self.client.force_authenticate(user=self.other_teacher)
        self.assertEqual(self.client.get(f"/api/v1/learning/answers/?attempt={attempt['id']}").data['count'], 0)

    def test_attempt_limits_and_windows(self):
        first = self.start().data
        self.assertEqual(self.start().data['id'], first['id'])  # resumes the open attempt
        self.client.post(f"/api/v1/learning/attempts/{first['id']}/complete/")
        self.assertEqual(self.start().status_code, 400)  # max_attempts=1
        closed = self.assign(opens_at=timezone.now() + timedelta(days=1))
        r = self.client.post('/api/v1/learning/attempts/',
                             {'lesson': str(self.plan.id), 'assignment': str(closed.id)}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_outsiders_cannot_use_the_assignment(self):
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(self.start().status_code, 404)


class LearningTrackingTest(LearningTestBase):
    """Server-side statements reach the LRS only with consent."""

    def setUp(self):
        super().setUp()
        self.study = Study.objects.create(title='S', research_question='Q', status=Study.STATUS_ACTIVE)
        self.study.cities.add(self.city)
        self.form = ConsentForm.objects.create(study=self.study, version=1, title='C', body='B')
        self.join()
        self.assignment = self.assign(max_attempts=0)

    def _run_attempt(self):
        attempt = self.client.post('/api/v1/learning/attempts/', {'lesson': str(self.plan.id),
                                                                  'assignment': str(self.assignment.id)},
                                   format='json').data
        url = f"/api/v1/learning/attempts/{attempt['id']}/"
        self.client.post(url + 'answer/', {'question': str(self.q_single.id), 'response': 'a'}, format='json')
        self.client.post(url + 'complete/')

    def test_no_consent_no_statements(self):
        self._run_attempt()
        self.assertFalse(XAPIStatement.objects.exists())

    def test_with_consent_statements_are_pseudonymous(self):
        ConsentRecord.objects.create(consent_form=self.form, study=self.study, user=self.learner,
                                     pseudonym=user_pseudonym(self.study, self.learner.id), adult_confirmed=True)
        self._run_attempt()
        verbs = sorted(s.verb.rsplit('/', 1)[-1] for s in XAPIStatement.objects.all())
        self.assertEqual(verbs, ['answered', 'attempted', 'completed'])
        completed = XAPIStatement.objects.get(verb__endswith='/completed')
        self.assertEqual(completed.raw['result']['score']['raw'], 2.0)
        # The actor is exactly the study pseudonym — no user id, no e-mail.
        self.assertEqual(completed.raw['actor']['account']['name'],
                         user_pseudonym(self.study, self.learner.id))
        self.assertNotIn(self.learner.email, json.dumps(completed.raw))
