from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.education.models import ActivityQuestion, LessonActivity, LessonPlan
from apps.education.serializers import LessonPlanSerializer
from apps.education.views import visible_lesson_plans
from apps.research import tracking
from apps.users.permissions import can_author_education

from .models import Assignment, Attempt, Enrollment, LearningGroup, QuestionAnswer
from .serializers import (
    AssignmentSerializer, AttemptSerializer, GroupMemberSerializer, LearningGroupSerializer,
    QuestionAnswerSerializer, TeacherAnswerSerializer,
)


def playable_lessons(user):
    """Lessons `user` may take: any plan they can see, plus private plans
    assigned to a group they belong to."""
    visible = visible_lesson_plans(user)
    if not user.is_authenticated:
        return visible
    return LessonPlan.objects.filter(
        Q(pk__in=visible.values('pk')) | Q(assignments__group__enrollments__user=user)
    ).distinct()


class IsEducationAuthor(permissions.BasePermission):
    def has_permission(self, request, view):
        return can_author_education(request.user)


class LearningGroupViewSet(viewsets.ModelViewSet):
    """Groups a teacher (or curator/staff) runs. Learners join with the code."""

    serializer_class = LearningGroupSerializer
    # Set per action (join) — ScopedRateThrottle skips views without a scope.
    throttle_scope = None

    def get_permissions(self):
        if self.action in ('join', 'mine', 'leave'):
            return [permissions.IsAuthenticated()]
        return [IsEducationAuthor()]

    def get_queryset(self):
        user = self.request.user
        qs = LearningGroup.objects.select_related('city', 'study')
        return qs if user.is_staff else qs.filter(owner=user)

    def _check_study(self, serializer):
        study = serializer.validated_data.get('study')
        if study is not None:
            from apps.research.permissions import has_study_role
            if not has_study_role(self.request.user, study):
                raise PermissionDenied('You can only link groups to studies you belong to.')

    def perform_create(self, serializer):
        self._check_study(serializer)
        serializer.save(owner=self.request.user)

    def perform_update(self, serializer):
        self._check_study(serializer)
        serializer.save()

    @action(detail=True, methods=['get'])
    def members(self, request, pk=None):
        group = self.get_object()
        return Response(GroupMemberSerializer(group.enrollments.select_related('user'), many=True).data)

    @action(detail=False, methods=['post'], throttle_scope='learning_join')
    def join(self, request):
        code = str(request.data.get('code', '')).strip().upper()
        group = LearningGroup.objects.select_related('study', 'city').filter(join_code=code).first()
        if group is None or not group.accepts_members():
            raise ValidationError({'code': 'Unknown or closed group code.'})
        # Decision D-4: adults only for now.
        if request.data.get('adult_confirmed') is not True:
            raise ValidationError({'adult_confirmed': 'Only adults can join groups for now.'})
        Enrollment.objects.get_or_create(group=group, user=request.user, defaults={'adult_confirmed': True})
        data = LearningGroupSerializer(group).data
        data.pop('join_code', None)
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'])
    def mine(self, request):
        groups = LearningGroup.objects.filter(enrollments__user=request.user).select_related('city', 'study')
        data = LearningGroupSerializer(groups, many=True).data
        for row in data:
            row.pop('join_code', None)
        return Response(data)

    @action(detail=True, methods=['post'])
    def leave(self, request, pk=None):
        Enrollment.objects.filter(group_id=pk, user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AssignmentViewSet(viewsets.ModelViewSet):
    serializer_class = AssignmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = Assignment.objects.select_related('group', 'lesson')
        if self.request.query_params.get('mine') in ('1', 'true'):
            return qs.filter(group__enrollments__user=user)
        return qs if user.is_staff else qs.filter(group__owner=user)

    def _check_owner(self, group):
        if not (self.request.user.is_staff or group.owner_id == self.request.user.id):
            raise PermissionDenied()

    def perform_create(self, serializer):
        group, lesson = serializer.validated_data['group'], serializer.validated_data['lesson']
        self._check_owner(group)
        if not visible_lesson_plans(self.request.user).filter(pk=lesson.pk).exists():
            raise ValidationError({'lesson': 'You can only assign lessons you can see.'})
        serializer.save()

    def perform_update(self, serializer):
        self._check_owner(serializer.instance.group)
        serializer.save()

    def perform_destroy(self, instance):
        self._check_owner(instance.group)
        instance.delete()

    @action(detail=True, methods=['get'])
    def results(self, request, pk=None):
        """Teacher view: per member and per question."""
        assignment = self.get_object()
        self._check_owner(assignment.group)
        questions = list(
            ActivityQuestion.objects.filter(activity__lesson=assignment.lesson)
            .order_by('activity__order', 'order')
        )
        activity_count = assignment.lesson.activities.count()
        attempts = {}
        for attempt in assignment.attempts.order_by('started_at'):
            attempts.setdefault(attempt.user_id, []).append(attempt)
        members = []
        for enrollment in assignment.group.enrollments.select_related('user'):
            mine = attempts.get(enrollment.user_id, [])
            best = max((a for a in mine if a.score is not None), key=lambda a: a.score, default=None)
            last = mine[-1] if mine else None
            members.append({
                'user_id': enrollment.user_id,
                'name': (enrollment.user.get_full_name() or '').strip() or enrollment.user.email,
                'attempts': len(mine),
                'status': last.status if last else 'not_started',
                'progress': (len(last.completed_activities) / activity_count) if last and activity_count else 0,
                'best_score': best.score if best else None,
                'max_score': best.max_score if best else None,
                'pending_review': last.pending_review if last else 0,
                'last_attempt': str(last.id) if last else None,
            })
        answers = QuestionAnswer.objects.filter(
            attempt__assignment=assignment, attempt__status=Attempt.STATUS_COMPLETED,
        )
        per_question = []
        for question in questions:
            qs = answers.filter(question=question)
            answered = qs.count()
            per_question.append({
                'question': str(question.id), 'prompt': question.prompt, 'answered': answered,
                'correct': qs.filter(is_correct=True).count(),
                'pending': qs.filter(is_correct__isnull=True).count(),
            })
        return Response({'assignment': AssignmentSerializer(assignment).data, 'members': members,
                         'questions': per_question})


class PlayViewSet(viewsets.ViewSet):
    """GET /learning/play/{lesson_id}/ — the lesson as a learner takes it."""

    permission_classes = [permissions.AllowAny]

    def retrieve(self, request, pk=None):
        lesson = get_object_or_404(
            playable_lessons(request.user).prefetch_related('activities__questions'), pk=pk,
        )
        data = LessonPlanSerializer(lesson, context={'request': request}).data
        if request.user.is_authenticated:
            data['my_attempts'] = AttemptSerializer(
                Attempt.objects.filter(lesson=lesson, user=request.user), many=True,
            ).data
            data['my_assignments'] = AssignmentSerializer(
                Assignment.objects.filter(lesson=lesson, group__enrollments__user=request.user), many=True,
            ).data
        return Response(data)


class AttemptViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                     viewsets.GenericViewSet):
    serializer_class = AttemptSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Attempt.objects.filter(user=self.request.user).select_related('lesson')

    def create(self, request, *args, **kwargs):
        lesson = get_object_or_404(playable_lessons(request.user), pk=request.data.get('lesson'))
        assignment = None
        if request.data.get('assignment'):
            assignment = get_object_or_404(
                Assignment, pk=request.data['assignment'], lesson=lesson,
                group__enrollments__user=request.user,
            )
            if not assignment.is_open():
                raise ValidationError({'assignment': 'This assignment is not open.'})
        with transaction.atomic():
            if assignment is not None:
                # Serialise concurrent starts of the same assignment: the limit
                # check and the insert must not interleave.
                Assignment.objects.select_for_update().filter(pk=assignment.pk).first()
            existing = Attempt.objects.filter(
                user=request.user, lesson=lesson, assignment=assignment, status=Attempt.STATUS_IN_PROGRESS,
            ).order_by('started_at').first()
            if existing is not None:
                return Response(AttemptSerializer(existing).data)
            if assignment is not None and assignment.max_attempts:
                used = Attempt.objects.filter(user=request.user, assignment=assignment).count()
                if used >= assignment.max_attempts:
                    raise ValidationError({'assignment': 'No attempts left.'})
            attempt = Attempt.objects.create(user=request.user, lesson=lesson, assignment=assignment)
        tracking.emit(request.user, 'attempted', 'unit', lesson.pk, name=lesson.title, city=lesson.city)
        return Response(AttemptSerializer(attempt).data, status=status.HTTP_201_CREATED)

    def _open_attempt(self, pk):
        attempt = get_object_or_404(self.get_queryset(), pk=pk)
        if attempt.status != Attempt.STATUS_IN_PROGRESS:
            raise ValidationError('This attempt is already completed.')
        if attempt.assignment and attempt.assignment.due_at and timezone.now() > attempt.assignment.due_at:
            raise ValidationError('The assignment is closed.')
        return attempt

    @action(detail=True, methods=['post'])
    def answer(self, request, pk=None):
        attempt = self._open_attempt(pk)
        question = get_object_or_404(
            ActivityQuestion.objects.select_related('activity'),
            pk=request.data.get('question'), activity__lesson=attempt.lesson,
        )
        if attempt.assignment_id and QuestionAnswer.objects.filter(attempt=attempt, question=question).exists():
            # Graded work: one answer per question (otherwise trying every
            # option until "correct" scores full marks). Practice attempts —
            # outside any assignment — stay unlimited and never count.
            raise ValidationError({'question': 'Already answered in this attempt.'})
        is_correct, response = question.grade(request.data.get('response'))
        answer, _ = QuestionAnswer.objects.update_or_create(
            attempt=attempt, question=question,
            defaults={'response': response, 'is_correct': is_correct,
                      'points_awarded': (question.points if is_correct else 0) if is_correct is not None else None},
        )
        # Choice answers (option ids) are analysable; free text could identify
        # the learner to a teacher who also leads the study — never sent.
        result = {}
        if question.question_type != 'short_answer':
            result['response'] = '[,]'.join(response) if isinstance(response, list) else str(response)
        if is_correct is not None:
            result['success'] = is_correct
        tracking.emit(request.user, 'answered', 'question', question.pk, name=question.prompt[:80],
                      result=result or None, city=attempt.lesson.city,
                      extensions={tracking.xapi_profile.EXTENSIONS['unit'][0]: str(attempt.lesson_id)})
        return Response(QuestionAnswerSerializer(answer).data)

    @action(detail=True, methods=['post'])
    def progress(self, request, pk=None):
        attempt = self._open_attempt(pk)
        activity = get_object_or_404(LessonActivity, pk=request.data.get('activity'), lesson=attempt.lesson)
        if str(activity.pk) not in attempt.completed_activities:
            attempt.completed_activities = attempt.completed_activities + [str(activity.pk)]
            attempt.save(update_fields=['completed_activities'])
            tracking.emit(request.user, 'experienced', 'unit-activity', activity.pk, name=activity.title,
                          city=attempt.lesson.city)
        return Response(AttemptSerializer(attempt).data)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        attempt = self._open_attempt(pk)
        with transaction.atomic():
            recompute_score(attempt)
            attempt.status = Attempt.STATUS_COMPLETED
            attempt.completed_at = timezone.now()
            attempt.save()
        result = {'completion': True}
        if attempt.max_score:
            result['score'] = {'raw': attempt.score, 'max': attempt.max_score, 'min': 0,
                               'scaled': round(attempt.score / attempt.max_score, 4)}
        tracking.emit(request.user, 'completed', 'unit', attempt.lesson_id, name=attempt.lesson.title,
                      result=result, city=attempt.lesson.city)
        return Response(AttemptSerializer(attempt).data)

    @action(detail=True, methods=['get'])
    def answers(self, request, pk=None):
        attempt = get_object_or_404(self.get_queryset(), pk=pk)
        return Response(QuestionAnswerSerializer(attempt.answers.select_related('question'), many=True).data)


def recompute_score(attempt):
    questions = ActivityQuestion.objects.filter(activity__lesson=attempt.lesson)
    answers = {a.question_id: a for a in attempt.answers.all()}
    attempt.max_score = float(sum(q.points for q in questions))
    attempt.score = float(sum(answers[q.pk].points_awarded or 0 for q in questions if q.pk in answers))
    attempt.pending_review = sum(1 for a in answers.values() if a.is_correct is None)


class GradeAnswerViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Teacher side of answers: GET /learning/answers/?attempt=<id> lists an
    attempt's answers (group owner only); POST /learning/answers/{id}/grade/
    grades an open one (short answers without an expected answer)."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = TeacherAnswerSerializer

    def get_queryset(self):
        user = self.request.user
        qs = QuestionAnswer.objects.select_related('attempt__assignment__group', 'question')
        if not user.is_staff:
            qs = qs.filter(Q(attempt__assignment__group__owner=user))
        attempt = self.request.query_params.get('attempt')
        return qs.filter(attempt_id=attempt) if attempt else qs

    @action(detail=True, methods=['post'])
    def grade(self, request, pk=None):
        answer = get_object_or_404(self.get_queryset(), pk=pk)
        if answer.attempt.status != Attempt.STATUS_COMPLETED:
            # Feedback on work in progress would hand out the answer.
            raise ValidationError('Grade answers once the attempt is completed.')
        is_correct = request.data.get('is_correct')
        if not isinstance(is_correct, bool):
            raise ValidationError({'is_correct': 'true or false.'})
        points = request.data.get('points', answer.question.points if is_correct else 0)
        if isinstance(points, bool) or not isinstance(points, (int, float)) or not 0 <= points <= answer.question.points:
            raise ValidationError({'points': f'Between 0 and {answer.question.points}.'})
        answer.is_correct = is_correct
        answer.points_awarded = points
        answer.teacher_feedback = str(request.data.get('feedback', ''))[:2000]
        answer.graded_by = request.user
        answer.save()
        attempt = answer.attempt
        recompute_score(attempt)
        attempt.save(update_fields=['score', 'max_score', 'pending_review'])
        return Response(QuestionAnswerSerializer(answer).data)
