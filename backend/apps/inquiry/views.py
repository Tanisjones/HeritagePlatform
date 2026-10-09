"""
Inquiry API (V3 Fase 3): /inquiry/questions, /inquiry/visualizations,
/inquiry/stories, plus /inquiry/catalogue (what a spec may use) and
/inquiry/preview (run a spec without saving it).

Visibility: public · group (the question's learning group: owner and
members) · private (author). Lists are city-scoped (X-City); details are not.
Study-sourced visualizations are visible to their study's team; they are
public only after a study lead approves publication, and are then served
with the publication rules (small cells suppressed, no point maps).
"""

from __future__ import annotations

from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils.html import escape
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cities.request import get_request_city, get_request_city_or_default
from apps.education.models import LessonActivity, LessonPlan
from apps.education.sanitize import sanitize_html
from apps.heritage.models import HeritageCategory, HeritageItem, HeritageType, Parish, Tag
from apps.research import dataversion
from apps.research.models import Study, StudyMember
from apps.research.permissions import DATA_ROLES, has_study_role
from apps.users.permissions import can_author_education

from . import engine
from .models import VISIBILITY_GROUP, VISIBILITY_PUBLIC, DataStory, ResearchQuestion, Visualization
from .serializers import DataStorySerializer, ResearchQuestionSerializer, VisualizationSerializer

DATA_CACHE_SECONDS = 300


def _group_q(user, prefix=''):
    return (Q(**{f'{prefix}group__owner': user}) | Q(**{f'{prefix}group__enrollments__user': user}))


def visible_questions(user):
    qs = ResearchQuestion.objects.select_related('city', 'author__profile')
    if user is not None and user.is_authenticated:
        if user.is_staff:
            return qs
        return qs.filter(Q(visibility=VISIBILITY_PUBLIC) | Q(author=user)
                         | (Q(visibility=VISIBILITY_GROUP) & _group_q(user))).distinct()
    return qs.filter(visibility=VISIBILITY_PUBLIC)


def _data_team_studies(user):
    if user is None or not user.is_authenticated:
        return Study.objects.none()
    if user.is_staff:
        return Study.objects.all()
    return Study.objects.filter(members__user=user, members__role__in=DATA_ROLES)


def visible_visualizations(user):
    """Public ones (study data only once approved), the author's own, the
    question group's, and study visualizations for that study's data team."""
    qs = Visualization.objects.select_related('city', 'author__profile')
    public = Q(visibility=VISIBILITY_PUBLIC) & (Q(spec__study__isnull=True)
                                                | Q(publication_approved_by__isnull=False))
    if user is None or not user.is_authenticated:
        return qs.filter(public)
    if user.is_staff:
        return qs
    team = [str(pk) for pk in _data_team_studies(user).values_list('pk', flat=True)]
    return qs.filter(public | Q(author=user) | Q(spec__study__in=team)
                     | (Q(visibility=VISIBILITY_GROUP) & Q(spec__study__isnull=True)
                        & _group_q(user, 'question__'))).distinct()


def _study_access(user):
    def access(study_id):
        try:
            study = Study.objects.get(pk=study_id)
        except (Study.DoesNotExist, ValueError, DjangoValidationError) as exc:
            raise ValidationError({'spec': 'Unknown study.'}) from exc
        if not has_study_role(user, study, DATA_ROLES):
            raise PermissionDenied('Only the study data team can use its data.')
        return study
    return access


def _approved_study_access(viz):
    """For an approved study visualization shown to the public: the study
    itself, without a role check (publication was cleared by its lead)."""
    def access(study_id):
        if str(study_id) != str(viz.spec.get('study')):
            raise PermissionDenied()
        return Study.objects.get(pk=study_id)
    return access


class IsAuthorOrReadOnly(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.method in permissions.SAFE_METHODS or request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        return request.method in permissions.SAFE_METHODS or obj.author_id == request.user.id or request.user.is_staff


class _CityListMixin:
    def filter_city(self, qs):
        if self.action == 'list':
            city = get_request_city(self.request)
            if city is not None:
                qs = qs.filter(city=city)
            if self.request.query_params.get('mine') == 'true' and self.request.user.is_authenticated:
                qs = qs.filter(author=self.request.user)
        return qs


class ResearchQuestionViewSet(_CityListMixin, viewsets.ModelViewSet):
    serializer_class = ResearchQuestionSerializer
    permission_classes = [IsAuthorOrReadOnly]

    def get_queryset(self):
        qs = self.filter_city(visible_questions(self.request.user)).prefetch_related('compare_cities')
        status_ = self.request.query_params.get('status')
        return qs.filter(status=status_) if status_ else qs

    def perform_create(self, serializer):
        serializer.save(author=self.request.user, city=get_request_city_or_default(self.request))


class VisualizationViewSet(_CityListMixin, viewsets.ModelViewSet):
    """GET {id}/data/ computes the data (cached 5 min). POST
    {id}/approve-publication/ (study lead) clears a study visualization for
    public use."""

    serializer_class = VisualizationSerializer
    permission_classes = [IsAuthorOrReadOnly]
    throttle_scope = None  # set per action in get_throttles()

    def get_queryset(self):
        qs = self.filter_city(visible_visualizations(self.request.user))
        visibility = self.request.query_params.get('visibility')
        if visibility:
            qs = qs.filter(visibility=visibility)
        question = self.request.query_params.get('question')
        if question:
            if not engine._is_uuid(question):
                raise ValidationError({'question': 'A valid id is required.'})
            qs = qs.filter(question_id=question)
        return qs

    def _check_spec_access(self, spec):
        if spec.get('study'):
            _study_access(self.request.user)(spec['study'])

    def perform_create(self, serializer):
        self._check_spec_access(serializer.validated_data['spec'])
        city = get_request_city_or_default(self.request)
        question = serializer.validated_data.get('question')
        serializer.save(author=self.request.user, city=question.city if question else city)

    def get_throttles(self):
        # Writes and data reads recompute aggregates: throttled like preview.
        if self.action in ('create', 'update', 'partial_update', 'data'):
            self.throttle_scope = 'inquiry_data' if self.action == 'data' else 'inquiry'
        return super().get_throttles()

    def get_serializer_context(self):
        context = super().get_serializer_context()
        user = self.request.user
        context['lead_studies'] = (
            {str(pk) for pk in Study.objects.values_list('pk', flat=True)} if user.is_authenticated and user.is_staff
            else {str(pk) for pk in StudyMember.objects.filter(user=user, role=StudyMember.ROLE_LEAD)
                  .values_list('study_id', flat=True)} if user.is_authenticated else set())
        return context

    def perform_update(self, serializer):
        viz = serializer.instance
        data = serializer.validated_data
        spec = data.get('spec')
        if spec is not None:
            self._check_spec_access(spec)
        extra = {}
        # An approval covers exactly what the lead saw: a changed spec, title
        # or description needs a new one.
        if any(key in data and data[key] != getattr(viz, key) for key in ('spec', 'title', 'description')):
            extra['publication_approved_by'] = None
        serializer.save(**extra)

    @action(detail=True, methods=['get'], permission_classes=[permissions.AllowAny])
    def data(self, request, pk=None):
        viz = self.get_object()
        user = request.user
        study = Study.objects.filter(pk=viz.spec['study']).first() if viz.is_study_data else None
        # Anyone outside the study's data team sees the published form — and
        # only of a public, lead-approved visualization (an ex-member who
        # authored it doesn't keep access to unapproved data).
        public = study is not None and not has_study_role(user, study, DATA_ROLES)
        if public and (viz.visibility != VISIBILITY_PUBLIC or viz.publication_approved_by_id is None):
            raise Http404
        version = dataversion.version(study.pk) if study is not None else 0
        key = f'inquiry:viz:{viz.pk}:{viz.updated_at.timestamp()}:{int(public)}:{version}'
        data = cache.get(key)
        if data is None:
            access = _approved_study_access(viz) if public else _study_access(user)
            try:
                data = engine.run(viz.spec, city=viz.city, study_access=access, public=public)
            except DjangoValidationError as exc:
                raise ValidationError(exc.message_dict if hasattr(exc, 'error_dict') else exc.messages) from exc
            cache.set(key, data, DATA_CACHE_SECONDS)
        return Response({'visualization': VisualizationSerializer(viz, context={'request': request}).data,
                         'data': data})

    @action(detail=True, methods=['post'], url_path='approve-publication',
            permission_classes=[permissions.IsAuthenticated])
    def approve_publication(self, request, pk=None):
        # Any lead of the study approves (not only the author: four eyes);
        # the role check is here, not in the author-only object permission.
        viz = self.get_object()
        if not viz.is_study_data:
            raise ValidationError('Only study visualizations need approval.')
        study = Study.objects.filter(pk=viz.spec.get('study')).first()
        if study is None or not has_study_role(request.user, study, (StudyMember.ROLE_LEAD,)):
            raise PermissionDenied('Only a lead of the study can approve publication.')
        if viz.spec.get('chart') in ('map_points', 'heatmap'):
            raise ValidationError('Point maps of participants cannot be published; aggregate by parish.')
        try:  # dry run with the publication rules (e.g. totals are refused)
            engine.run(viz.spec, city=viz.city, public=True, study_access=lambda _id: study)
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, 'error_dict') else exc.messages) from exc
        viz.publication_approved_by = request.user
        viz.save(update_fields=['publication_approved_by', 'updated_at'])
        return Response(VisualizationSerializer(viz, context={'request': request}).data)


class DataStoryViewSet(_CityListMixin, viewsets.ModelViewSet):
    """Drafts are private to their author; published stories are public.
    POST {id}/publish/ · {id}/unpublish/ · {id}/to-unit/ (education authors:
    a DRAFT learning unit with one activity per block)."""

    serializer_class = DataStorySerializer
    permission_classes = [IsAuthorOrReadOnly]

    def get_queryset(self):
        user = self.request.user
        qs = DataStory.objects.select_related('city', 'author__profile')
        if not (user.is_authenticated and user.is_staff):
            visible = Q(status=DataStory.STATUS_PUBLISHED)
            if user.is_authenticated:
                visible |= Q(author=user)
            qs = qs.filter(visible)
        qs = self.filter_city(qs)
        question = self.request.query_params.get('question')
        if question:
            if not engine._is_uuid(question):
                raise ValidationError({'question': 'A valid id is required.'})
            qs = qs.filter(question_id=question)
        return qs

    def perform_create(self, serializer):
        question = serializer.validated_data.get('question')
        serializer.save(author=self.request.user,
                        city=question.city if question else get_request_city_or_default(self.request))

    def perform_update(self, serializer):
        story = serializer.instance
        extra = {}
        if story.status == DataStory.STATUS_PUBLISHED and 'blocks' in serializer.validated_data \
                and serializer.validated_data['blocks'] != story.blocks:
            # New blocks haven't passed the publish checks: back to draft.
            extra['status'] = DataStory.STATUS_DRAFT
        serializer.save(**extra)

    @staticmethod
    def _publishable(viz):
        return viz.visibility == VISIBILITY_PUBLIC and (not viz.is_study_data or viz.publication_approved_by_id)

    def _story_visualizations(self, story):
        ids = [b['visualization'] for b in story.blocks if b.get('type') == 'viz']
        found = {str(v.id): v for v in Visualization.objects.filter(pk__in=[i for i in ids if engine._is_uuid(i)])}
        return ids, found

    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        story = self.get_object()
        if story.author_id != request.user.id and not request.user.is_staff:
            raise PermissionDenied()
        ids, found = self._story_visualizations(story)
        blocked = [found[i].title if i in found else i for i in ids if i not in found
                   or not self._publishable(found[i])]
        if blocked:
            raise ValidationError({'blocks': 'Make these visualizations public (study ones need the lead\'s '
                                             'approval) before publishing: ' + ', '.join(blocked)})
        if not story.blocks:
            raise ValidationError({'blocks': 'An empty story cannot be published.'})
        story.publish()
        story.save(update_fields=['status', 'published_at', 'updated_at'])
        return Response(self.get_serializer(story).data)

    @action(detail=True, methods=['post'])
    def unpublish(self, request, pk=None):
        story = self.get_object()
        if story.author_id != request.user.id and not request.user.is_staff:
            raise PermissionDenied()
        story.status = DataStory.STATUS_DRAFT
        story.save(update_fields=['status', 'updated_at'])
        return Response(self.get_serializer(story).data)

    @action(detail=True, methods=['post'], url_path='to-unit')
    def to_unit(self, request, pk=None):
        story = self.get_object()
        if not can_author_education(request.user):
            raise PermissionDenied('Only teachers and curators create units.')
        if story.status != DataStory.STATUS_PUBLISHED:
            raise ValidationError('Publish the story first: its visualizations must be public for learners.')
        ids, found = self._story_visualizations(story)
        found = {k: v for k, v in found.items() if self._publishable(v)}
        with transaction.atomic():
            plan = LessonPlan.objects.create(
                city=story.city, author=request.user, title=story.title[:200], summary=story.summary,
                objectives=[f'Interpretar datos sobre: {story.question.title}'] if story.question_id else [],
            )
            order = 0
            pending_text = []

            def flush(title):
                nonlocal order
                if pending_text:
                    LessonActivity.objects.create(lesson=plan, order=order, title=title[:200], kind='content',
                                                  activity_type='explore',
                                                  instructions=sanitize_html(''.join(pending_text)))
                    order += 1
                    pending_text.clear()

            for block in story.blocks:
                if block['type'] == 'text':
                    pending_text.append(block['html'])
                    continue
                viz = found.get(block['visualization'])
                if viz is None:
                    continue
                flush('Contexto')
                text = block.get('caption') or viz.description
                LessonActivity.objects.create(
                    lesson=plan, order=order, title=viz.title[:200], kind='content', activity_type='explore',
                    # Captions/descriptions are plain text from anyone: escape, then sanitize.
                    instructions=sanitize_html(f'<p>{escape(text)}</p>') if text else '',
                    visualization=viz,
                )
                order += 1
            flush('Conclusión')
            story.lesson = plan
            story.save(update_fields=['lesson', 'updated_at'])
        return Response({'lesson': str(plan.id)}, status=status.HTTP_201_CREATED)


class CatalogueView(APIView):
    """GET /inquiry/catalogue/ → sources, dimensions, measures, charts and the
    filter values of the request city (for the builder and the assistant)."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        city = get_request_city_or_default(request)
        items = HeritageItem.objects.filter(city=city, status='published')
        return Response({
            **engine.catalogue(),
            'values': filter_values(city, items),
        })


def filter_values(city, items=None):
    items = items if items is not None else HeritageItem.objects.filter(city=city, status='published')
    return {
        'heritage_type': [{'value': t.slug, 'label': t.name}
                          for t in HeritageType.objects.filter(heritage_items__in=items).distinct()],
        'heritage_category': [{'value': c.slug, 'label': c.name}
                              for c in HeritageCategory.objects.filter(heritage_items__in=items).distinct()],
        'parish': [{'value': p.name, 'label': p.name} for p in Parish.objects.filter(city=city)],
        'historical_period': [{'value': k, 'label': str(v)} for k, v in HeritageItem.HISTORICAL_PERIOD_CHOICES],
        'tag': [{'value': t.slug, 'label': t.name} for t in Tag.objects.filter(heritage_items__in=items).distinct()[:200]],
    }


class PreviewView(APIView):
    """POST /inquiry/preview/ {spec} → data for an unsaved spec (the builder's
    live preview). Study sources need the caller's data role."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = 'inquiry'

    def post(self, request):
        try:
            spec = engine.validate_spec(request.data.get('spec'))
            data = engine.run(spec, city=get_request_city_or_default(request),
                              study_access=_study_access(request.user))
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict if hasattr(exc, 'error_dict') else exc.messages) from exc
        return Response({'spec': spec, 'data': data})
