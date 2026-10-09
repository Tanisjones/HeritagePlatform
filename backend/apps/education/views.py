"""
Views for education app (IEEE LOM metadata API endpoints).
"""

import datetime
import json
import uuid

from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.http import FileResponse
from django.utils.http import content_disposition_header
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters

from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils.translation import gettext_lazy as _

from .models import (
    LOMGeneral, LOMLifeCycle, LOMContributor, LOMEducational,
    LOMRights, LOMClassification, LOMRelation, AssessmentQuestion,
    EducationalResource, ResourceType, ResourceCategory,
    LessonPlan, LessonActivity, ActivityQuestion,
    CurriculumStandard, Rubric,
)
from .serializers import (
    LOMGeneralSerializer, LOMGeneralCreateSerializer, LOMGeneralWriteSerializer,
    LOMLifeCycleSerializer, LOMContributorSerializer,
    LOMEducationalSerializer, LOMRightsSerializer,
    LOMClassificationSerializer, LOMRelationSerializer, LOMRelationCreateSerializer,
    AssessmentQuestionSerializer, AssessmentQuestionPublicSerializer,
    EducationalResourceSerializer,
    ResourceTypeSerializer, ResourceCategorySerializer,
    LessonPlanSerializer, LessonPlanWriteSerializer,
    ActivityQuestionSerializer, ActivityQuestionPublicSerializer, can_edit_plan,
    MAX_QUESTIONS_PER_ACTIVITY,
    CurriculumStandardSerializer, RubricSerializer,
)
from apps.cities.request import get_request_city, get_request_city_or_default
from apps.moderation.permissions import IsTeacher
from apps.heritage.models import HeritageItem
from apps.routes.models import HeritageRoute

from .scorm import (
    build_scorm_12_pif_zip, build_scorm_2004_pif_zip, build_cmi5_zip,
    build_collection_scorm_zip,
)
from .qti import build_qti_21_zip
from apps.heritage.licensing import allows_derivatives


# Consolidated role helpers (city-aware since the multi-city refactor).
from apps.users.permissions import (
    can_author_education,
    get_role_slug as _role_slug,
    is_city_curator,
    is_curator_anywhere,
    user_city_ids,
)


def visible_lesson_plans(user, base_qs=None, city=None):
    """LessonPlans `user` may see — the ONE source of truth for plan visibility.

    Curator/staff → all; authenticated → own (any state) OR published-public;
    anonymous → published-public only. Shared by LessonPlanViewSet.get_queryset and
    RubricViewSet so a rubric can never leak the assessment of a plan the caller
    can't see, and the two never drift.

    `city` is a BROWSE filter (multi-city catalog scoping), applied on top of
    the security rule. RubricViewSet deliberately calls this WITHOUT a city:
    rubric access is a security question, and a mismatched city header must
    not lock a teacher out of their own rubric.
    """
    from .models import LessonPlan  # local import: module also imported early

    from apps.cities.models import CityRole

    qs = LessonPlan.objects.all() if base_qs is None else base_qs
    if city is not None:
        qs = qs.filter(city=city)
    if user and user.is_authenticated and user.is_staff:
        return qs
    published_public = qs.filter(
        status=LessonPlan.STATUS_PUBLISHED, visibility=LessonPlan.VISIBILITY_PUBLIC
    )
    if user and user.is_authenticated:
        visible = qs.filter(author=user) | published_public
        # Curators review unpublished plans — but only for their own cities.
        curator_city_ids = user_city_ids(user, CityRole.ROLE_CURATOR)
        if curator_city_ids:
            visible = visible | qs.filter(city_id__in=curator_city_ids)
        return visible.distinct()
    return published_public


class IsAuthenticatedOrReadOnly(permissions.BasePermission):
    """
    Custom permission to allow read-only access to unauthenticated users
    and full access to authenticated users.
    """
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return request.user and request.user.is_authenticated


class IsTeacherOrCuratorOrReadOnly(permissions.BasePermission):
    """Public reads; writes restricted to teachers, curators, or staff.

    Guards the LOM authoring surface (educational metadata + the AssessmentQuestion
    answer key). Plain authenticated users (tourists/contributors) must NOT be able
    to create or overwrite a learning object's questions/answers — mirrors the
    frontend's canEditLom gate (curator || teacher || is_staff).
    """
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        # Teacher is a global capability; the curator leg is any-city on this
        # authoring surface (documented scope rule in apps.users.permissions).
        return can_author_education(request.user)


class IsEducationAuthor(permissions.BasePermission):
    """Teacher, curator (any city) or staff — for every method."""
    def has_permission(self, request, view):
        return can_author_education(request.user)


def visible_heritage_queryset(user, queryset, path=''):
    """Restrict `queryset` to rows whose heritage item `user` may see; `path` is
    the lookup from the queryset's model to HeritageItem ('' when it IS the
    item, 'heritage_item__' from LOM, 'lom_general__heritage_item__' from a LOM
    sub-resource…).

    Mirrors HeritageItemViewSet's visibility (published for everyone, plus the
    contributor's own drafts/pending, all for staff), adding the item city's
    curators so moderation can still read the educational layer of a pending
    item. One rule for /lom/, its sub-resources and every package export, so a
    pending item can't leak through a side door.
    """
    from apps.cities.models import CityRole

    if user and user.is_authenticated and user.is_staff:
        return queryset
    visible = Q(**{f'{path}status': 'published'})
    if user and user.is_authenticated:
        visible |= Q(**{f'{path}contributor': user})
        curator_city_ids = user_city_ids(user, CityRole.ROLE_CURATOR)
        if curator_city_ids:
            visible |= Q(**{f'{path}city_id__in': curator_city_ids})
    return queryset.filter(visible)


def visible_lom_queryset(user, queryset, path=''):
    """visible_heritage_queryset for LOM rows (`path` leads to LOMGeneral)."""
    return visible_heritage_queryset(user, queryset, f'{path}heritage_item__')


def visible_routes_queryset(user, queryset):
    """Same rule as RouteViewSet._visibility_filter: published, the creator's
    own, every state in the user's curated cities, all for staff."""
    from apps.cities.models import CityRole

    if user and user.is_authenticated and user.is_staff:
        return queryset
    visible = Q(status='published')
    if user and user.is_authenticated:
        visible |= Q(creator=user)
        curator_city_ids = user_city_ids(user, CityRole.ROLE_CURATOR)
        if curator_city_ids:
            visible |= Q(city_id__in=curator_city_ids)
    return queryset.filter(visible)


class LOMVisibilityMixin:
    """LOM sub-resources (rights, educational, questions…) inherit the parent
    item's visibility. `lom_path` is the lookup from the model to LOMGeneral."""

    lom_path = 'lom_general__'

    def get_queryset(self):
        return visible_lom_queryset(self.request.user, super().get_queryset(), self.lom_path)

class LOMGeneralViewSet(viewsets.ModelViewSet):
    """
    ViewSet for LOM General metadata.

    Provides CRUD operations for IEEE LOM metadata associated with heritage items.
    """
    queryset = LOMGeneral.objects.select_related(
        'heritage_item', 'lifecycle', 'educational', 'rights'
    ).prefetch_related('classifications', 'relations', 'questions', 'lifecycle__contributors')
    # Writes author the educational layer incl. the quiz answer key — teacher/
    # curator/staff only (a tourist must not be able to rewrite answers).
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = {
        'language': ['exact'],
        'structure': ['exact'],
        'aggregation_level': ['exact'],
        'heritage_item': ['exact'],
        # /learn catalogue filters, server-side so they see every page.
        'educational__learning_resource_type': ['exact'],
        'educational__context': ['exact'],
        'educational__difficulty': ['exact', 'in'],
    }
    search_fields = ['title', 'description', 'keywords']
    ordering_fields = ['created_at', 'updated_at', 'title']

    def get_queryset(self):
        queryset = visible_lom_queryset(self.request.user, super().get_queryset())
        # Multi-city scope via the parent heritage item (LOM has no city of its
        # own) — list-only, so /learn is city-local while LOM detail/downloads
        # keep working across cities.
        if getattr(self, 'action', None) == 'list':
            city = get_request_city(self.request)
            if city is not None:
                queryset = queryset.filter(heritage_item__city=city)
            # ?has_questions=1 — only learning objects that carry a quiz. Powers
            # the plan editor's "Cuestionario" content tab (A.5).
            if self.request.query_params.get('has_questions') in ('1', 'true'):
                queryset = queryset.filter(questions__isnull=False).distinct()
        return queryset
    ordering = ['-created_at']

    def get_serializer_class(self):
        """Return appropriate serializer based on action."""
        if self.action in ['update', 'partial_update']:
            # Writable nested serializer: edit the whole LOM layer in one PATCH.
            return LOMGeneralWriteSerializer
        if self.action == 'create':
            return LOMGeneralCreateSerializer
        return LOMGeneralSerializer

    @action(detail=False, methods=['get'])
    def by_heritage_item(self, request):
        """
        Get LOM metadata for a specific heritage item.

        Query params:
        - heritage_item_id: UUID of the heritage item
        """
        heritage_item_id = request.query_params.get('heritage_item_id')
        if not heritage_item_id:
            return Response(
                {'error': 'heritage_item_id parameter is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            lom = self.get_queryset().get(heritage_item_id=heritage_item_id)
            serializer = self.get_serializer(lom)
            return Response(serializer.data)
        except LOMGeneral.DoesNotExist:
            return Response(
                {'error': 'LOM metadata not found for this heritage item'},
                status=status.HTTP_404_NOT_FOUND
            )


class LOMLifeCycleViewSet(LOMVisibilityMixin, viewsets.ModelViewSet):
    """ViewSet for LOM Life Cycle metadata."""
    queryset = LOMLifeCycle.objects.select_related('lom_general').prefetch_related('contributors')
    serializer_class = LOMLifeCycleSerializer
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['status', 'lom_general']
    ordering_fields = ['created_at', 'updated_at']
    ordering = ['-updated_at']


class LOMContributorViewSet(LOMVisibilityMixin, viewsets.ModelViewSet):
    """ViewSet for LOM Contributors."""
    lom_path = 'lifecycle__lom_general__'
    queryset = LOMContributor.objects.select_related('lifecycle__lom_general')
    serializer_class = LOMContributorSerializer
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['role', 'lifecycle']
    search_fields = ['entity']
    ordering_fields = ['date']
    ordering = ['-date']


class LOMEducationalViewSet(LOMVisibilityMixin, viewsets.ModelViewSet):
    """ViewSet for LOM Educational metadata."""
    queryset = LOMEducational.objects.select_related('lom_general')
    serializer_class = LOMEducationalSerializer
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = [
        'learning_resource_type', 'interactivity_type', 'context',
        'intended_end_user_role', 'difficulty', 'lom_general'
    ]
    ordering_fields = ['created_at', 'updated_at']
    ordering = ['-updated_at']


class LOMRightsViewSet(LOMVisibilityMixin, viewsets.ModelViewSet):
    """ViewSet for LOM Rights metadata."""
    queryset = LOMRights.objects.select_related('lom_general')
    serializer_class = LOMRightsSerializer
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['cost', 'copyright_and_other_restrictions', 'lom_general']
    ordering_fields = ['created_at', 'updated_at']
    ordering = ['-updated_at']


class LOMClassificationViewSet(LOMVisibilityMixin, viewsets.ModelViewSet):
    """ViewSet for LOM Classifications."""
    queryset = LOMClassification.objects.select_related('lom_general')
    serializer_class = LOMClassificationSerializer
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['purpose', 'lom_general']
    search_fields = ['taxon_source', 'taxon_entry', 'keywords']
    ordering_fields = ['created_at']
    ordering = ['-created_at']


class LOMRelationViewSet(LOMVisibilityMixin, viewsets.ModelViewSet):
    """ViewSet for LOM Relations (LOM section 7)."""

    queryset = LOMRelation.objects.select_related(
        'lom_general', 'target_heritage_item', 'target_media_file'
    )
    serializer_class = LOMRelationSerializer
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['kind', 'lom_general', 'target_heritage_item', 'target_media_file']
    ordering_fields = ['created_at', 'updated_at']
    ordering = ['-updated_at']

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return LOMRelationCreateSerializer
        return LOMRelationSerializer


class ResourceTypeViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for viewing resource types.
    """
    queryset = ResourceType.objects.all()
    serializer_class = ResourceTypeSerializer
    permission_classes = [permissions.AllowAny]


class ResourceCategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for viewing resource categories.
    """
    queryset = ResourceCategory.objects.all()
    serializer_class = ResourceCategorySerializer
    permission_classes = [permissions.AllowAny]


class EducationalResourceViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing educational resources.
    """
    queryset = EducationalResource.objects.all()
    serializer_class = EducationalResourceSerializer
    # Public reads; authoring is a teacher/curator/staff action (mirrors the
    # frontend gate). A plain tourist must not be able to create resources.
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['resource_type', 'category']
    search_fields = ['title', 'description', 'content']
    ordering_fields = ['created_at', 'updated_at', 'title']
    ordering = ['-created_at']

    def get_queryset(self):
        queryset = super().get_queryset().select_related('city')
        # List-only city scope (deep links to a resource keep working).
        if getattr(self, 'action', None) == 'list':
            city = get_request_city(self.request)
            if city is not None:
                queryset = queryset.filter(city=city)
        return queryset

    def perform_create(self, serializer):
        """Attribute the resource to the creating user (author is read-only on the
        serializer, so it can't be spoofed via the request body)."""
        serializer.save(
            author=self.request.user,
            city=get_request_city_or_default(self.request),
        )


class LOMPackageViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Endpoint for downloading LOM "packages" (JSON exports of LOMGeneral +
    related metadata).

    Listing/reading is public so the ``/learn`` catalogue works for anonymous
    visitors, but downloading a package requires authentication (removing the
    old "teacher-only" claim that was contradicted by ``AllowAny``).
    """

    queryset = LOMGeneral.objects.select_related(
        'heritage_item', 'lifecycle', 'educational', 'rights'
    ).prefetch_related('classifications', 'relations', 'questions', 'lifecycle__contributors')
    serializer_class = LOMGeneralSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_permissions(self):
        # Downloading a package is an authenticated action; browsing is public.
        if self.action == 'download':
            return [permissions.IsAuthenticated()]
        return super().get_permissions()
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['language', 'structure', 'aggregation_level']
    ordering_fields = ['created_at', 'updated_at', 'title']
    ordering = ['-updated_at']

    def get_queryset(self):
        queryset = visible_lom_queryset(self.request.user, super().get_queryset())
        # E5 — same request-city seam as /lom (via the parent heritage item):
        # list-only, so package detail/download keep working cross-city.
        if getattr(self, 'action', None) == 'list':
            city = get_request_city(self.request)
            if city is not None:
                queryset = queryset.filter(heritage_item__city=city)
        return queryset

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        lom = self.get_object()
        data = self.get_serializer(lom).data
        filename = f"lom-package-{str(lom.id)[:8]}.json"
        response = HttpResponse(
            content=json.dumps(data, ensure_ascii=False),
            content_type="application/json",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


# Maximum number of items that may be bundled into a single collection package.
MAX_COLLECTION_ITEMS = 50

# Single-item package formats keyed by ?format= query param.
_SINGLE_ITEM_BUILDERS = {
    'scorm12': build_scorm_12_pif_zip,
    'scorm2004': build_scorm_2004_pif_zip,
    'cmi5': build_cmi5_zip,
}


def _gather_item_media(item):
    """Return a de-duplicated list of every MediaFile attached to a heritage item."""
    media_by_id = {}
    for qs in (item.images.all(), item.audio.all(), item.video.all(), item.documents.all()):
        for mf in qs:
            media_by_id[str(mf.id)] = mf
    return list(media_by_id.values())


def _lom_data_for_item(item):
    """Serialize the item's LOMGeneral (or {} when it has none)."""
    lom = (
        LOMGeneral.objects.select_related('lifecycle', 'educational', 'rights')
        .prefetch_related('classifications', 'relations', 'questions', 'lifecycle__contributors')
        .filter(heritage_item=item)
        .first()
    )
    return LOMGeneralSerializer(lom).data if lom else {}


def _zip_file_response(zip_file, filename):
    """Wrap a file-like zip in a FileResponse with the download headers used
    across the SCORM/cmi5/QTI endpoints (attachment name + nosniff + length)."""
    try:
        zip_file.seek(0, 2)
        size = zip_file.tell()
        zip_file.seek(0)
    except Exception:
        size = None

    response = FileResponse(zip_file, content_type='application/zip')
    response['Content-Disposition'] = content_disposition_header(as_attachment=True, filename=filename)
    if size is not None:
        response['Content-Length'] = str(size)
    response['X-Content-Type-Options'] = 'nosniff'
    return response


class SCORMPackageViewSet(viewsets.ViewSet):
    """Generate a learning package for a single heritage item.

    Bundles all media (images, audio, video, documents) and embeds all available
    LOM data (JSON + valid IEEE LOM XML) into the package. The ``?variant=`` query
    param selects the packaging profile: ``scorm12`` (default), ``scorm2004`` or
    ``cmi5``.

    NB: the param is ``variant``, NOT ``format`` — ``format`` is reserved by DRF
    content negotiation, and an unrecognised value there yields a 404 before the
    view runs.

    Route (via router): /api/v1/education/scorm-packages/{heritage_item_id}/download/?variant=scorm12

    Downloading requires authentication; the ``/learn`` catalogue itself stays
    public.
    """

    permission_classes = [permissions.IsAuthenticated]

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        item = get_object_or_404(visible_heritage_queryset(request.user, HeritageItem.objects.all()), pk=pk)

        variant = request.query_params.get('variant', 'scorm12')
        builder = _SINGLE_ITEM_BUILDERS.get(variant)
        if builder is None:
            return Response(
                {'error': f"Unknown variant '{variant}'. Use one of: {', '.join(_SINGLE_ITEM_BUILDERS)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        lom_data = _lom_data_for_item(item)
        media_files = _gather_item_media(item)

        zip_file, filename = builder(
            title=item.title,
            description=item.description,
            lom_data=lom_data,
            media_files=media_files,
        )
        return _zip_file_response(zip_file, filename)


class AssessmentQuestionViewSet(LOMVisibilityMixin, viewsets.ModelViewSet):
    """CRUD for assessment/quiz questions attached to a learning object.

    Browsing is public (so quizzes render in the ``/learn`` catalogue) BUT only
    education authors (teacher/curator/staff) get the ``correct`` flags and
    ``correct_response``; everyone else gets an answer-key-free serializer.
    Writing is author-only too. A QTI 2.1 export (which embeds the answer key)
    is available to authors at
    ``/api/v1/lom-questions/export-qti/?lom_general=<uuid>``.
    """

    queryset = AssessmentQuestion.objects.select_related('lom_general')
    serializer_class = AssessmentQuestionSerializer
    # Answer-key writes are teacher/curator/staff only (see IsTeacherOrCuratorOrReadOnly).
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['lom_general', 'question_type']
    ordering_fields = ['order', 'created_at', 'updated_at']
    ordering = ['order']
    throttle_scope = None  # per action: 'export' on export-qti

    def get_serializer_class(self):
        # Only education authors (teacher/curator/staff) see the answer key —
        # being logged in is not enough.
        if not can_author_education(getattr(self.request, 'user', None)):
            return AssessmentQuestionPublicSerializer
        return AssessmentQuestionSerializer

    def get_permissions(self):
        # The QTI package embeds correct answers: education authors only.
        if self.action == 'export_qti':
            return [IsEducationAuthor()]
        return super().get_permissions()

    @action(detail=False, methods=['get'], url_path='export-qti', throttle_scope='export')
    def export_qti(self, request):
        """Export a learning object's questions as an IMS QTI 2.1 package.

        Query params: ``lom_general`` (UUID) — required; ``version`` — ``2.1``
        (default) or ``3.0`` (IMS QTI 3.0 items + test + manifest). Education
        authors only, because the package contains the answer key.
        """
        lom_general_id = request.query_params.get('lom_general')
        if not lom_general_id:
            return Response(
                {'error': 'lom_general query parameter is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            uuid.UUID(str(lom_general_id))
        except ValueError:
            return Response({'error': 'lom_general must be a valid id'}, status=status.HTTP_400_BAD_REQUEST)
        # Same visibility as /lom/: a pending/draft item's bank (answer key
        # included) is not exportable by someone who can't see the item.
        lom = get_object_or_404(
            visible_lom_queryset(request.user, LOMGeneral.objects.select_related('heritage_item__city')),
            pk=lom_general_id,
        )
        questions = list(lom.questions.all())
        if not questions:
            return Response(
                {'error': 'This learning object has no questions to export'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        version = request.query_params.get('version', '2.1')
        if version not in ('2.1', '3.0'):
            return Response({'error': "version must be '2.1' (default) or '3.0'."},
                            status=status.HTTP_400_BAD_REQUEST)
        if version == '3.0':
            from .exports.common import bank_attribution
            from .exports.qti3 import build_qti3_zip
            base_url = settings.PUBLIC_BASE_URL or request.build_absolute_uri('/').rstrip('/')
            zip_file, filename = build_qti3_zip(
                title=lom.title, groups=[{'activity_title': lom.title, 'questions': questions}],
                identifier=str(lom.id), lang=(lom.language or 'es')[:2],
                attribution=bank_attribution(lom, platform_base_url=base_url),
            )
            return _zip_file_response(zip_file, filename)

        zip_file, filename = build_qti_21_zip(
            title=lom.title,
            questions=questions,
            identifier=str(lom.id),
        )
        return _zip_file_response(zip_file, filename)


class RoutePackageViewSet(viewsets.ViewSet):
    """Generate a collection learning package for a whole heritage route.

    Loads the route, walks its ordered stops, and bundles each stop's heritage
    item (with its LOM + media) into ONE package titled after the route. The
    ``?variant=`` query param selects ``scorm12`` (default) or ``scorm2004``.

    cmi5 is intentionally NOT accepted here: a cmi5 *collection* isn't modelled,
    and silently downgrading it to SCORM 2004 would hand the user a mislabelled
    file. Callers wanting cmi5 should export single items.

    NB: the param is ``variant``, NOT ``format`` — ``format`` is reserved by DRF
    content negotiation (an unknown value there 404s before the view runs).

    Route (via router): /api/v1/education/route-packages/{route_id}/download/?variant=scorm12
    """

    permission_classes = [permissions.IsAuthenticated]

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        route = get_object_or_404(visible_routes_queryset(request.user, HeritageRoute.objects.all()), pk=pk)

        variant = request.query_params.get('variant', 'scorm12')
        if variant not in ('scorm12', 'scorm2004'):
            return Response(
                {'error': (
                    f"Unsupported route package variant '{variant}'. "
                    "Route packages support: scorm12, scorm2004."
                )},
                status=status.HTTP_400_BAD_REQUEST,
            )
        package_format = variant

        # A visible route can still reference stops the caller may not see
        # (e.g. an item later unpublished) — those are left out of the package.
        visible_item_ids = set(
            visible_heritage_queryset(
                request.user, HeritageItem.objects.filter(route_stops__route=route)
            ).values_list('id', flat=True)
        )
        entries = []
        for stop in route.stops.order_by('order').select_related('heritage_item'):
            item = stop.heritage_item
            if item is None or item.id not in visible_item_ids:
                continue
            entries.append({
                'heritage_item': item,
                'lom_data': _lom_data_for_item(item),
                'media_files': _gather_item_media(item),
            })

        if not entries:
            return Response(
                {'error': 'This route has no stops to package'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        zip_file, filename = build_collection_scorm_zip(
            title=route.title,
            description=route.description,
            entries=entries,
            package_format=package_format,
        )
        return _zip_file_response(zip_file, filename)


class CollectionPackageViewSet(viewsets.ViewSet):
    """Export an arbitrary set of heritage items as ONE collection package.

    Route (via router): /api/v1/education/collection-packages/download/?ids=<uuid>,<uuid>&variant=scorm12

    ``ids`` is a comma-separated list of HeritageItem UUIDs (max
    ``MAX_COLLECTION_ITEMS``). ``variant`` is ``scorm12`` (default) or
    ``scorm2004``. Requires authentication.

    NB: the param is ``variant``, NOT ``format`` — ``format`` is reserved by DRF
    content negotiation (an unknown value there 404s before the view runs).
    """

    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=['get'])
    def download(self, request):
        raw_ids = request.query_params.get('ids', '')
        ids = [i.strip() for i in raw_ids.split(',') if i.strip()]

        if not ids:
            return Response(
                {'error': 'ids query parameter is required (comma-separated HeritageItem UUIDs)'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(ids) > MAX_COLLECTION_ITEMS:
            return Response(
                {'error': f'Too many items requested ({len(ids)}); maximum is {MAX_COLLECTION_ITEMS}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        variant = request.query_params.get('variant', 'scorm12')
        if variant not in ('scorm12', 'scorm2004'):
            return Response(
                {'error': f"Unknown variant '{variant}'. Use one of: scorm12, scorm2004."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Preserve the caller's ordering; skip ids that don't resolve.
        items_by_id = {
            str(i.id): i
            for i in visible_heritage_queryset(request.user, HeritageItem.objects.filter(id__in=ids))
        }
        entries = []
        for item_id in ids:
            item = items_by_id.get(item_id)
            if item is None:
                continue
            entries.append({
                'heritage_item': item,
                'lom_data': _lom_data_for_item(item),
                'media_files': _gather_item_media(item),
            })

        if not entries:
            return Response(
                {'error': 'None of the requested ids matched a heritage item'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        zip_file, filename = build_collection_scorm_zip(
            title='Heritage Collection',
            description=f'Collection of {len(entries)} heritage items',
            entries=entries,
            package_format=variant,
        )
        return _zip_file_response(zip_file, filename)


class LessonPlanViewSet(viewsets.ModelViewSet):
    """
    Structured lesson plans (pedagogical authoring · Pilar P).

    Reads: published + public plans are visible to everyone; an author sees their
    own plans in any state; curators/staff see all. Writes: teachers/staff only,
    and a plan is edited by its author (or a curator).
    """

    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['subject', 'grade_level', 'status', 'related_route']
    # V3 Fase 4 quiz/unit exports — all carry the answer key.
    QUIZ_EXPORT_ACTIONS = ('export_moodle_xml', 'export_gift', 'export_qti3', 'export_cc')
    search_fields = ['title', 'summary', 'subject']
    ordering_fields = ['updated_at', 'created_at', 'title']
    ordering = ['-updated_at']
    throttle_scope = None  # per action: 'export' on every export_* action

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return LessonPlanWriteSerializer
        return LessonPlanSerializer

    def get_permissions(self):
        # Reading is open (list/retrieve filtered by visibility). Exporting a
        # package is available to any authenticated user (matches the other
        # /education/*-packages exports). Authoring a new plan (create/
        # duplicate) is teacher-gated. Edit/delete/state transitions admit
        # teachers AND curators at the view level — the object-level checks
        # (_require_owner_or_curator, the publish gate in _transition) then
        # enforce owner-or-THIS-city's-curator, so a non-staff city curator
        # can review/publish their city's plans (they could not reach these
        # actions at all when everything was IsTeacher-gated).
        if self.action in ('list', 'retrieve'):
            return [permissions.AllowAny()]
        if self.action in ('export_scorm', *self.QUIZ_EXPORT_ACTIONS):
            return [permissions.IsAuthenticated()]
        if self.action == 'export_pdf':
            # The participant sheet is for anyone who can see the plan; the
            # teacher guide (answer key) is checked inside the action.
            return [permissions.AllowAny()]
        if self.action in ('create', 'duplicate'):
            return [IsTeacher()]
        return [IsTeacherOrCuratorOrReadOnly()]

    def get_queryset(self):
        # Prefetch activities WITH their bound content so the serializer's
        # heritage_item_title / route_title / educational_resource_title reads don't
        # trigger a query per activity (N+1 on every list/retrieve).
        activities_qs = LessonActivity.objects.select_related(
            'heritage_item', 'route', 'educational_resource', 'lom_general'
        )
        base = LessonPlan.objects.select_related('city').prefetch_related(
            Prefetch('activities', queryset=activities_qs),
            'standards',
            'rubrics__criteria',
        )
        # City scope is list-only: a deep link to a public plan in another
        # city must keep working whatever the visitor's active city is.
        city = get_request_city(self.request) if self.action == 'list' else None
        qs = visible_lesson_plans(self.request.user, base_qs=base, city=city)
        if self.action == 'list':
            params = self.request.query_params
            # ?mine=1 — only the caller's own plans (teacher dashboard, A.3).
            user = self.request.user
            if params.get('mine') in ('1', 'true') and user.is_authenticated:
                qs = qs.filter(author=user)
            # ?standard=<uuid or code prefix> — plans aligned to a curriculum
            # standard (A.6). A code prefix matches whole families ("ECA.3").
            standard = (params.get('standard') or '').strip()
            if standard:
                try:
                    uuid.UUID(standard)
                    qs = qs.filter(standards__id=standard)
                except ValueError:
                    qs = qs.filter(standards__code__istartswith=standard)
                qs = qs.distinct()
        return qs

    def perform_create(self, serializer):
        serializer.save(
            author=self.request.user,
            city=get_request_city_or_default(self.request),
        )

    def _require_owner_or_curator(self, plan):
        user = self.request.user
        if user.is_staff or is_city_curator(user, plan.city_id) or plan.author_id == user.id:
            return
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied('You can only edit your own lesson plans.')

    def perform_update(self, serializer):
        self._require_owner_or_curator(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._require_owner_or_curator(instance)
        instance.delete()

    @staticmethod
    def _equivalent_in_city(model, title, city):
        """Best-effort 'same content in another city': exact title match (case-
        insensitive) within the target city — only PUBLISHED records when the
        model has a status field (a unit may not bind someone's draft, see
        LessonPlanWriteSerializer.validate_activities). None when nothing matches."""
        qs = model.objects.filter(city=city, title__iexact=title)
        try:
            model._meta.get_field('status')
        except Exception:
            return qs.first()
        return qs.filter(status='published').first()

    @action(detail=True, methods=['post'])
    def duplicate(self, request, pk=None):
        """Clone a plan — its activities, curriculum standards, AND rubrics (with
        criteria) — as a fresh draft owned by the caller.

        Duplicate-and-adapt (A.7): pass ``{"city": "<slug>"}`` to re-home the copy
        in another city. Each activity's bound content (heritage item / route /
        resource / quiz) is re-linked to the target city's equivalent, matched by
        title; content with no local equivalent is unlinked. The response then
        carries an ``adaptation`` report so the teacher sees what needs re-binding.
        """
        from django.db import transaction as _txn
        from apps.cities.models import City

        source = self.get_object()

        # Duplicating is adapting: the copy is an editable derivative. Content
        # whose licence doesn't allow derivatives (ND, all rights reserved, or
        # no licence chosen) may only be duplicated by its author or a curator
        # of its city. The copy always keeps the source's licence — it is never
        # silently relicensed.
        if not allows_derivatives(source.license) and not (
            source.author_id == request.user.id or is_city_curator(request.user, source.city_id)
        ):
            return Response(
                {'detail': _('The licence of this lesson plan does not allow adaptations.'),
                 'code': 'license_forbids_derivatives'},
                status=status.HTTP_403_FORBIDDEN,
            )

        target_city = None
        payload = request.data if isinstance(request.data, dict) else {}
        city_param = payload.get('city')
        if city_param:
            target_city = City.objects.filter(slug=city_param, is_active=True).first()
            if target_city is None:
                return Response(
                    {'detail': f"Unknown or inactive city '{city_param}'."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        adapting = target_city is not None and target_city.pk != source.city_id
        clone_city = target_city if adapting else source.city

        relinked, dropped, details = 0, 0, []

        def _adapt(field_label, model, bound):
            """Re-link `bound` to its target-city equivalent; record the outcome."""
            nonlocal relinked, dropped
            if bound is None:
                return None
            match = self._equivalent_in_city(model, bound.title, target_city)
            if match is not None:
                relinked += 1
            else:
                dropped += 1
            details.append({
                'field': field_label,
                'source_title': bound.title,
                'matched_title': match.title if match is not None else None,
            })
            return match

        with _txn.atomic():
            related_route = source.related_route
            if adapting:
                related_route = _adapt('related_route', HeritageRoute, source.related_route)
            clone = LessonPlan.objects.create(
                title=f"{source.title} ({target_city.name})" if adapting
                      else f"{source.title} (copy)",
                summary=source.summary,
                objectives=list(source.objectives or []),
                subject=source.subject,
                grade_level=source.grade_level,
                audience=source.audience,
                curriculum_alignment=source.curriculum_alignment,
                pedagogical_approach=source.pedagogical_approach,
                estimated_total_minutes=source.estimated_total_minutes,
                license=source.license,
                related_route=related_route,
                status=LessonPlan.STATUS_DRAFT,
                visibility=LessonPlan.VISIBILITY_PRIVATE,
                author=request.user,
                city=clone_city,
            )
            for activity in source.activities.all():
                questions = list(activity.questions.all())
                activity.pk = None
                activity.id = None
                activity.lesson = clone
                if adapting and activity.campaign_id and activity.campaign.city_id != target_city.pk:
                    # An observation campaign belongs to one city's study.
                    dropped += 1
                    details.append({'field': 'campaign', 'source_title': activity.campaign.title,
                                    'matched_title': None})
                    activity.campaign = None
                if adapting:
                    activity.heritage_item = _adapt(
                        'heritage_item', HeritageItem, activity.heritage_item)
                    activity.route = _adapt('route', HeritageRoute, activity.route)
                    activity.educational_resource = _adapt(
                        'educational_resource', EducationalResource,
                        activity.educational_resource)
                    if activity.lom_general_id:
                        # A quiz lives on a heritage item's LOM record — the
                        # equivalent quiz is the matched item's LOM (if any).
                        src_item = activity.lom_general.heritage_item
                        matched_item = self._equivalent_in_city(
                            HeritageItem, src_item.title, target_city)
                        target_lom = getattr(matched_item, 'lom_general', None)
                        if target_lom is not None:
                            relinked += 1
                        else:
                            dropped += 1
                        details.append({
                            'field': 'quiz',
                            'source_title': activity.lom_general.title,
                            'matched_title': target_lom.title if target_lom else None,
                        })
                        activity.lom_general = target_lom
                activity.save()
                for question in questions:
                    question.pk = None
                    question.id = None
                    question.activity = activity
                    question.save()
            # Standards belong to a country's curriculum: a copy re-homed in
            # another country keeps only those of its new country (the same
            # rule LessonPlanWriteSerializer.validate_standards enforces).
            standards = list(source.standards.all())
            country = getattr(clone_city, 'country', None)
            kept = [st for st in standards if not country or st.country == country]
            for st in standards:
                if st not in kept:
                    dropped += 1
                    details.append({'field': 'standard', 'source_title': f'{st.code} ({st.framework})',
                                    'matched_title': None})
            clone.standards.set(kept)
            for rubric in source.rubrics.prefetch_related('criteria'):
                criteria = list(rubric.criteria.all())
                rubric.pk = None
                rubric.id = None
                rubric.lesson = clone
                rubric.save()
                for crit in criteria:
                    crit.pk = None
                    crit.id = None
                    crit.rubric = rubric
                    crit.save()
        data = LessonPlanSerializer(clone, context={'request': request}).data
        if adapting:
            data['adaptation'] = {
                'city': target_city.slug,
                'relinked': relinked,
                'dropped': dropped,
                'details': details,
            }
        return Response(data, status=status.HTTP_201_CREATED)

    # ---- state machine: draft → review → published → archived --------------
    #
    # submit (draft/changes → review), publish (review/draft → published),
    # archive (any → archived). Only the owner or a curator/staff may transition;
    # publishing is additionally restricted to curators/staff (a teacher submits,
    # a curator publishes) and requires at least one activity.

    # Allowed source states per transition — the state machine is directional
    # (draft → review → published → archived), with sensible back-edges. Anything
    # not listed is rejected with 409, so a published plan can't jump back to review
    # nor an archived plan re-publish out of order.
    _ALLOWED_SOURCES = {
        LessonPlan.STATUS_REVIEW: {LessonPlan.STATUS_DRAFT},
        LessonPlan.STATUS_PUBLISHED: {LessonPlan.STATUS_DRAFT, LessonPlan.STATUS_REVIEW},
        LessonPlan.STATUS_ARCHIVED: {
            LessonPlan.STATUS_DRAFT, LessonPlan.STATUS_REVIEW, LessonPlan.STATUS_PUBLISHED,
        },
    }

    def _transition(self, request, *, to_status, require_curator=False, require_activities=False):
        plan = self.get_object()
        self._require_owner_or_curator(plan)
        user = request.user
        # Publishing is gatekeeping: it takes THIS plan's city curatorship.
        is_curator = user.is_staff or is_city_curator(user, plan.city_id)
        if require_curator and not is_curator:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('Only a curator can publish a lesson plan.')
        # Source-state guard: reject out-of-order transitions (e.g. published→review).
        if plan.status not in self._ALLOWED_SOURCES.get(to_status, set()):
            return Response(
                {'detail': f"Cannot move a '{plan.status}' plan to '{to_status}'."},
                status=status.HTTP_409_CONFLICT,
            )
        if require_activities and not plan.activities.exists():
            return Response(
                {'detail': 'A lesson plan needs at least one activity before it can be published.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        update_fields = ['status', 'updated_at']
        plan.status = to_status
        # Publishing makes the plan publicly visible. get_queryset exposes only
        # PUBLISHED + PUBLIC plans to non-owners, so any non-public visibility
        # (private OR unlisted) must be bumped to public on publish — otherwise the
        # plan is "published" yet still 404s on the public detail route.
        if to_status == LessonPlan.STATUS_PUBLISHED and plan.visibility != LessonPlan.VISIBILITY_PUBLIC:
            plan.visibility = LessonPlan.VISIBILITY_PUBLIC
            update_fields.append('visibility')
        plan.save(update_fields=update_fields)
        return Response(LessonPlanSerializer(plan, context={'request': request}).data)

    @action(detail=True, methods=['post'])
    def submit(self, request, pk=None):
        """Owner sends a draft for review (draft → review)."""
        return self._transition(request, to_status=LessonPlan.STATUS_REVIEW)

    @action(detail=True, methods=['post'])
    def publish(self, request, pk=None):
        """Curator publishes a plan (draft/review → published); requires ≥1 activity
        and makes a private plan public."""
        return self._transition(
            request, to_status=LessonPlan.STATUS_PUBLISHED,
            require_curator=True, require_activities=True,
        )

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        """Retire a plan (any non-archived state → archived)."""
        return self._transition(request, to_status=LessonPlan.STATUS_ARCHIVED)

    @action(detail=True, methods=['get'], url_path='export-scorm', throttle_scope='export')
    def export_scorm(self, request, pk=None):
        """The plan as a playable package on the shared hp-player runtime.

        ``?variant=scorm12|scorm2004|cmi5`` (default scorm12). Every block,
        question and bound item travels in the package; completion, score and
        per-question interactions are reported to the LMS as they happen.

        ``?study=<id>`` builds an "LMS + study" package: it embeds the study's
        consent text and a fresh write-only LRS credential, and reports xAPI
        to the platform only for learners who consent inside the package.
        Requires a data role in that study. ``?mastery=0.5`` sets the pass
        mark (otherwise only completion is reported).

        Packages contain the answer key (they grade inside the LMS), so they
        are for education authors (teachers/curators/staff) and plan editors.
        """
        from apps.research.authentication import issue_credential
        from apps.research.models import Study
        from apps.research.permissions import DATA_ROLES, has_study_role
        from apps.research import xapi_profile
        from .player import VARIANTS, build_unit_package

        plan = self.get_object()
        if not (can_author_education(request.user) or can_edit_plan(request.user, plan)):
            raise PermissionDenied('Packages include the answer key: for teachers and the plan\'s editors.')

        variant = request.query_params.get('variant', 'scorm12')
        if variant not in VARIANTS:
            return Response(
                {'error': f"Unknown variant '{variant}'. Use one of: {', '.join(VARIANTS)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not plan.activities.exists():
            return Response({'error': 'This lesson plan has no activities to package.'},
                            status=status.HTTP_400_BAD_REQUEST)

        mastery = request.query_params.get('mastery')
        if mastery is not None:
            try:
                mastery = float(mastery)
            except ValueError:
                mastery = -1
            if not 0 <= mastery <= 1:
                return Response({'error': 'mastery must be between 0 and 1.'}, status=status.HTTP_400_BAD_REQUEST)

        base_url = settings.PUBLIC_BASE_URL or request.build_absolute_uri('/').rstrip('/')
        study_config = None
        study_id = request.query_params.get('study')
        if study_id:
            study = Study.objects.filter(pk=study_id).first()
            if study is None or not has_study_role(request.user, study, DATA_ROLES):
                raise PermissionDenied('You need a researcher role in that study.')
            form = study.current_consent_form()
            if not study.is_collecting or form is None:
                return Response({'error': 'The study must be active and have a consent form.'},
                                status=status.HTTP_400_BAD_REQUEST)
            expires = None
            if study.ends_at:
                expires = timezone.make_aware(
                    datetime.datetime.combine(study.ends_at, datetime.time.max))
            credential, secret = issue_credential(
                study, f'Paquete {variant} · {plan.title}'[:200], request.user, expires_at=expires,
            )
            study_config = {
                'study': {
                    'id': str(study.pk), 'title': study.title, 'consent_version': form.version,
                    'consent_title': form.title, 'consent_body': form.body, 'data_uses': form.data_uses,
                },
                'lrs': {
                    'endpoint': f'{base_url}/api/v1/xapi', 'key': credential.key, 'secret': secret,
                    'iri_base': xapi_profile.BASE,
                    'verbs': {k: iri for k, (iri, _m) in xapi_profile.VERBS.items()},
                    'activity_types': xapi_profile.ACTIVITY_TYPES,
                },
            }

        zip_file, filename = build_unit_package(
            plan, variant=variant, study_config=study_config, mastery_score=mastery,
            platform_base_url=base_url,
        )
        return _zip_file_response(zip_file, filename)

    @action(detail=True, methods=['get'], url_path='export-pdf', throttle_scope='export')
    def export_pdf(self, request, pk=None):
        """The plan as a printable PDF (P.6; two documents since V3 Fase 4).

        ``?audience=teacher`` (default) — the teacher guide, WITH the answer key
        and feedback: education authors and the plan's editors only.
        ``?audience=participant`` — the participant sheet (questions without
        answers, space to write, field-task checklist): anyone who can see the
        plan, signed in or not (visibility is enforced by get_queryset).
        """
        from rest_framework.exceptions import NotAuthenticated
        from .pdf import AUDIENCES, PDFLayoutTooComplex, build_lesson_plan_pdf

        audience = request.query_params.get('audience', 'teacher')
        if audience not in AUDIENCES:
            return Response({'error': f"Unknown audience '{audience}'. Use one of: {', '.join(AUDIENCES)}."},
                            status=status.HTTP_400_BAD_REQUEST)
        if audience == 'teacher' and not request.user.is_authenticated:
            raise NotAuthenticated()
        plan = self.get_object()
        if audience == 'teacher':
            self._require_answer_key_access(plan)
        try:
            pdf_buf, filename = build_lesson_plan_pdf(plan, audience, platform_base_url=self._base_url(request))
        except PDFLayoutTooComplex as exc:
            return Response({'error': str(exc), 'code': 'pdf_layout'}, status=status.HTTP_400_BAD_REQUEST)
        response = FileResponse(pdf_buf, content_type='application/pdf')
        response['Content-Disposition'] = content_disposition_header(as_attachment=True, filename=filename)
        return response

    # ---- V3 Fase 4: quiz + unit exports (all contain the answer key) --------

    def _require_answer_key_access(self, plan):
        if not (can_author_education(self.request.user) or can_edit_plan(self.request.user, plan)):
            raise PermissionDenied('Exports include the answer key: for teachers and the plan\'s editors.')

    def _base_url(self, request):
        return settings.PUBLIC_BASE_URL or request.build_absolute_uri('/').rstrip('/')

    def get_object(self):
        plan = super().get_object()
        if (self.action or '').startswith('export_'):
            # Size caps also bound exports of plans written before the caps
            # existed (each export renders every activity and question).
            from django.db.models import Count

            from .serializers import MAX_ACTIVITIES_PER_PLAN, MAX_QUESTIONS_PER_ACTIVITY
            activities = plan.activities.annotate(n=Count('questions'))
            if activities.count() > MAX_ACTIVITIES_PER_PLAN or activities.filter(
                    n__gt=MAX_QUESTIONS_PER_ACTIVITY).exists():
                from rest_framework.exceptions import ValidationError as DRFValidationError
                raise DRFValidationError({'detail': f'Units over {MAX_ACTIVITIES_PER_PLAN} activities or '
                                                 f'{MAX_QUESTIONS_PER_ACTIVITY} questions per activity '
                                                 'cannot be exported.', 'code': 'plan_too_large'})
        return plan

    def _quiz_context(self, request):
        """(plan, groups, attribution) or a 400 Response when there's no quiz."""
        from .exports import export_context

        plan = self.get_object()
        self._require_answer_key_access(plan)
        _activities, groups, attribution = export_context(plan, platform_base_url=self._base_url(request))
        if not groups:
            return plan, None, Response({'error': 'This lesson plan has no questions to export.'},
                                        status=status.HTTP_400_BAD_REQUEST)
        return plan, groups, attribution

    @staticmethod
    def _attachment(content, content_type, filename):
        response = HttpResponse(content, content_type=content_type)
        response['Content-Disposition'] = content_disposition_header(as_attachment=True, filename=filename)
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    @action(detail=True, methods=['get'], url_path='export-moodle-xml', throttle_scope='export')
    def export_moodle_xml(self, request, pk=None):
        """The plan's questions as a Moodle XML quiz (category ``$course$/<title>``)."""
        from .exports.moodle import build_moodle_xml

        plan, groups, attribution = self._quiz_context(request)
        if groups is None:
            return attribution
        content, filename = build_moodle_xml(plan, groups, attribution)
        return self._attachment(content, 'application/xml; charset=utf-8', filename)

    @action(detail=True, methods=['get'], url_path='export-gift', throttle_scope='export')
    def export_gift(self, request, pk=None):
        """The plan's questions in Moodle GIFT (plain text)."""
        from .exports.gift import build_gift

        plan, groups, attribution = self._quiz_context(request)
        if groups is None:
            return attribution
        text, filename = build_gift(plan, groups, attribution)
        return self._attachment(text.encode('utf-8'), 'text/plain; charset=utf-8', filename)

    @action(detail=True, methods=['get'], url_path='export-qti3', throttle_scope='export')
    def export_qti3(self, request, pk=None):
        """The plan's quiz as an IMS QTI 3.0 package (items + test + manifest)."""
        from .exports.qti3 import build_qti3_zip

        plan, groups, attribution = self._quiz_context(request)
        if groups is None:
            return attribution
        lang = (getattr(plan.city, 'default_language', None) or 'es')[:2]
        zip_file, filename = build_qti3_zip(title=plan.title, groups=groups, identifier=str(plan.id),
                                            attribution=attribution, lang=lang)
        return _zip_file_response(zip_file, filename)

    @action(detail=True, methods=['get'], url_path='export-cc', throttle_scope='export')
    def export_cc(self, request, pk=None):
        """The whole unit as an IMS Common Cartridge 1.3 (``.imscc``)."""
        from .exports import export_context
        from .exports.cc import build_common_cartridge

        plan = self.get_object()
        self._require_answer_key_access(plan)
        if not plan.activities.exists():
            return Response({'error': 'This lesson plan has no activities to package.'},
                            status=status.HTTP_400_BAD_REQUEST)
        base_url = self._base_url(request)
        _activities, groups, attribution = export_context(plan, platform_base_url=base_url)
        zip_file, filename = build_common_cartridge(plan, groups, attribution, platform_base_url=base_url)
        response = _zip_file_response(zip_file, filename)
        response['Content-Type'] = 'application/vnd.ims.imscc+zip'
        return response


class LessonActivityViewSet(viewsets.GenericViewSet):
    """/lesson-activities/{id}/questions/ — an activity's own quiz.

    GET: editors (plan author, city curator, staff) get the answer key,
    everyone else the learner shape. PUT replaces the whole list (editors).
    POST import-bank/ copies the bound heritage item's question bank in, so
    the plan can then diverge from it without touching the shared bank.
    """

    queryset = LessonActivity.objects.select_related('lesson', 'lom_general')
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        plans = visible_lesson_plans(self.request.user)
        return super().get_queryset().filter(lesson__in=plans)

    def _require_editor(self, activity):
        if not can_edit_plan(self.request.user, activity.lesson):
            raise PermissionDenied()

    @action(detail=True, methods=['get', 'put'])
    def questions(self, request, pk=None):
        activity = self.get_object()
        if request.method == 'GET':
            serializer_class = (ActivityQuestionSerializer if can_edit_plan(request.user, activity.lesson)
                                else ActivityQuestionPublicSerializer)
            return Response(serializer_class(activity.questions.all(), many=True).data)
        self._require_editor(activity)
        serializer = ActivityQuestionSerializer(data=request.data, many=True,
                                                max_length=MAX_QUESTIONS_PER_ACTIVITY)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            keep = {str(q['id']) for q in serializer.validated_data if q.get('id')}
            activity.questions.exclude(id__in=keep).delete()
            existing = {str(q.id): q for q in activity.questions.all()}
            raw = request.data if isinstance(request.data, list) else []
            for position, data in enumerate(serializer.validated_data):
                data = dict(data)
                question = existing.get(str(data.pop('id', '')))
                data.setdefault('order', position)
                if question is None:
                    # Provenance can be declared when a question is first
                    # created (accepted from the AI generator); never changed.
                    sent = raw[position] if position < len(raw) and isinstance(raw[position], dict) else {}
                    ActivityQuestion.objects.create(activity=activity, ai_generated=sent.get('ai_generated') is True,
                                                    **data)
                else:
                    for attr, value in data.items():
                        setattr(question, attr, value)
                    question.save()
        return Response(ActivityQuestionSerializer(activity.questions.all(), many=True).data)

    @action(detail=True, methods=['post'], url_path='import-bank')
    def import_bank(self, request, pk=None):
        activity = self.get_object()
        self._require_editor(activity)
        if activity.lom_general_id is None:
            return Response({'detail': 'This activity has no bound question bank.'},
                            status=status.HTTP_400_BAD_REQUEST)
        offset = activity.questions.count()
        bank = list(activity.lom_general.questions.all())
        if offset + len(bank) > MAX_QUESTIONS_PER_ACTIVITY:
            return Response({'detail': f'An activity holds up to {MAX_QUESTIONS_PER_ACTIVITY} questions.'},
                            status=status.HTTP_400_BAD_REQUEST)
        for position, source in enumerate(bank):
            ActivityQuestion.objects.create(
                activity=activity, order=offset + position, question_type=source.question_type,
                prompt=source.prompt, choices=source.choices, correct_response=source.correct_response,
                feedback=source.feedback, source_question=source,
            )
        return Response(ActivityQuestionSerializer(activity.questions.all(), many=True).data,
                        status=status.HTTP_201_CREATED)


class CurriculumStandardViewSet(viewsets.ReadOnlyModelViewSet):
    """Curated curriculum-standard catalog (P.6), for the plan editor's picker.

    Read-only + public; the vocabulary is seeded/managed in the admin. Filterable by
    subject/grade_level and searchable by code/description.
    """
    queryset = CurriculumStandard.objects.all()
    serializer_class = CurriculumStandardSerializer
    permission_classes = [permissions.AllowAny]
    # Curated, small vocabulary — return the whole catalog so the editor's picker
    # isn't silently capped at the default page size (20).
    pagination_class = None
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['subject', 'grade_level', 'country', 'framework']
    search_fields = ['code', 'description', 'subject']
    ordering = ['subject', 'grade_level', 'code']


class RubricViewSet(viewsets.ModelViewSet):
    """CRUD for lesson-plan rubrics (P.6) with nested criteria.

    Reads are scoped to rubrics whose parent plan the caller can SEE (same
    visibility rule as LessonPlanViewSet — a rubric must never leak a private plan's
    assessment). Writes require teacher/curator AND ownership of the parent plan
    (a teacher cannot write a rubric onto someone else's plan).
    """
    serializer_class = RubricSerializer
    permission_classes = [IsTeacherOrCuratorOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['lesson']

    def get_queryset(self):
        # Reuse the single source of truth for plan visibility so rubric access can
        # never drift from LessonPlanViewSet.
        visible = visible_lesson_plans(self.request.user).values_list('pk', flat=True)
        return (
            Rubric.objects.prefetch_related('criteria').select_related('lesson')
            .filter(lesson__in=visible)
        )

    def _require_lesson_owner(self, lesson):
        user = self.request.user
        if user.is_staff or is_city_curator(user, lesson.city_id) or lesson.author_id == user.id:
            return
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied('You can only edit rubrics on your own lesson plans.')

    def perform_create(self, serializer):
        lesson = serializer.validated_data.get('lesson')
        if lesson is not None:
            self._require_lesson_owner(lesson)
        serializer.save()

    def perform_update(self, serializer):
        # Guard both the current lesson and any attempt to re-home the rubric.
        self._require_lesson_owner(serializer.instance.lesson)
        new_lesson = serializer.validated_data.get('lesson')
        if new_lesson is not None and new_lesson.pk != serializer.instance.lesson_id:
            self._require_lesson_owner(new_lesson)
        serializer.save()

    def perform_destroy(self, instance):
        self._require_lesson_owner(instance.lesson)
        instance.delete()
