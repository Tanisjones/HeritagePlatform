from datetime import timedelta
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Max, Q
from django.db.models.functions import TruncDate
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.http import content_disposition_header
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.cities.request import get_request_city

from . import xapi_profile
from .authentication import LRSBasicAuthentication, issue_credential
from .consent import consenting_studies, user_has_active_consent
from .export import build_study_export
from .lrs import MAX_STATEMENTS_PER_REQUEST, StatementError, ingest_from_package, ingest_from_user
from .models import (
    Campaign, ConsentForm, ConsentRecord, DataExportLog, FieldEvidence, Instrument, InstrumentResponse,
    LRSCredential, Study, StudyMember, XAPIStatement,
)
from .permissions import ALL_ROLES, DATA_ROLES, IsResearcher, has_study_role
from .pseudonyms import actor_pseudonym, user_pseudonym
from .serializers import (
    CampaignPublicSerializer, CampaignSerializer, ConsentFormSerializer, FieldEvidenceSerializer,
    FieldEvidenceSubmitSerializer, InstrumentPublicSerializer, InstrumentSerializer,
    LRSCredentialSerializer, StudyMemberSerializer, StudySerializer,
)
from .validation import validate_instrument_answers, validate_observations

User = get_user_model()


def member_studies(user):
    if user.is_staff:
        return Study.objects.all()
    return Study.objects.filter(members__user=user).distinct()


def require_study_role(user, study, roles):
    if not has_study_role(user, study, roles):
        raise PermissionDenied()


# ---------------------------------------------------------------------------
# Team-facing management
# ---------------------------------------------------------------------------

class StudyViewSet(viewsets.ModelViewSet):
    """Studies the caller belongs to. Researchers create them (becoming lead);
    the lead edits settings and the team; data roles export."""

    serializer_class = StudySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return member_studies(self.request.user).prefetch_related('cities')

    def get_permissions(self):
        if self.action == 'create':
            return [IsResearcher()]
        return super().get_permissions()

    def perform_create(self, serializer):
        study = serializer.save(created_by=self.request.user)
        StudyMember.objects.create(study=study, user=self.request.user, role=StudyMember.ROLE_LEAD)

    def perform_update(self, serializer):
        study = serializer.instance
        require_study_role(self.request.user, study, (StudyMember.ROLE_LEAD,))
        new_status = serializer.validated_data.get('status')
        if new_status == Study.STATUS_ACTIVE and not study.consent_forms.exists():
            raise ValidationError({'status': 'Add a consent form before activating the study.'})
        serializer.save()

    def perform_destroy(self, instance):
        require_study_role(self.request.user, instance, (StudyMember.ROLE_LEAD,))
        if instance.consent_records.exists():
            raise ValidationError('A study with participants cannot be deleted; close it instead.')
        instance.delete()

    @action(detail=True, methods=['get', 'post', 'delete'])
    def members(self, request, pk=None):
        study = self.get_object()
        if request.method == 'GET':
            return Response(StudyMemberSerializer(study.members.select_related('user'), many=True).data)
        require_study_role(request.user, study, (StudyMember.ROLE_LEAD,))
        if request.method == 'POST':
            email = (request.data.get('email') or '').strip()
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                raise ValidationError({'email': 'No user with that e-mail.'})
            role = request.data.get('role', StudyMember.ROLE_RESEARCHER)
            if role not in dict(StudyMember.ROLE_CHOICES):
                raise ValidationError({'role': 'Unknown role.'})
            current = StudyMember.objects.filter(study=study, user=user).first()
            if (current and current.role == StudyMember.ROLE_LEAD and role != StudyMember.ROLE_LEAD
                    and study.members.filter(role=StudyMember.ROLE_LEAD).count() == 1):
                raise ValidationError({'role': 'A study keeps at least one lead.'})
            member, _ = StudyMember.objects.update_or_create(study=study, user=user, defaults={'role': role})
            return Response(StudyMemberSerializer(member).data, status=status.HTTP_201_CREATED)
        member = get_object_or_404(StudyMember, study=study, user_id=request.query_params.get('user_id'))
        if member.role == StudyMember.ROLE_LEAD and study.members.filter(role=StudyMember.ROLE_LEAD).count() == 1:
            raise ValidationError('A study keeps at least one lead.')
        member.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get'])
    def dashboard(self, request, pk=None):
        """Collection monitoring: participation, instrument completion,
        statements per day, evidence per campaign. Aggregates only."""
        study = self.get_object()
        records = study.consent_records
        since = timezone.now() - timedelta(days=30)
        per_day = (
            study.statements.filter(stored__gte=since, voided=False)
            .annotate(day=TruncDate('stored')).values('day').annotate(n=Count('id')).order_by('day')
        )
        return Response({
            'participants': {
                'active': records.filter(revoked_at__isnull=True).values('pseudonym').distinct().count(),
                'revoked': records.filter(revoked_at__isnull=False).values('pseudonym').distinct().count(),
                'by_source': list(
                    records.filter(revoked_at__isnull=True).values('source').annotate(n=Count('id'))
                ),
            },
            'instruments': [
                {'id': str(i.id), 'code': i.code, 'title': i.title, 'kind': i.kind, 'is_open': i.is_open,
                 'responses': i.n}
                for i in study.instruments.annotate(n=Count('responses'))
            ],
            'campaigns': [
                {'id': str(c.id), 'title': c.title, 'status': c.status, 'evidence': c.n,
                 'pending_review': c.pending}
                for c in study.campaigns.annotate(
                    n=Count('evidence'),
                    pending=Count('evidence', filter=Q(evidence__review_status=FieldEvidence.REVIEW_PENDING)),
                )
            ],
            'statements': {
                'total': study.statements.filter(voided=False).count(),
                'last': study.statements.aggregate(last=Max('stored'))['last'],
                'per_day': [{'day': row['day'], 'n': row['n']} for row in per_day],
            },
        })

    @action(detail=True, methods=['get'])
    def export(self, request, pk=None):
        study = self.get_object()
        require_study_role(request.user, study, DATA_ROLES)
        zip_file, filename, summary = build_study_export(study)
        DataExportLog.objects.create(study=study, user=request.user, contents=summary)
        response = FileResponse(zip_file, content_type='application/zip')
        response['Content-Disposition'] = content_disposition_header(as_attachment=True, filename=filename)
        return response


class _StudyChildViewSet(viewsets.ModelViewSet):
    """Objects owned by a study: team members read; data roles write."""

    permission_classes = [permissions.IsAuthenticated]
    write_roles = DATA_ROLES

    def get_queryset(self):
        qs = self.queryset.filter(study__in=member_studies(self.request.user))
        study = self.request.query_params.get('study')
        return qs.filter(study_id=study) if study else qs

    def _check_write(self, study):
        require_study_role(self.request.user, study, self.write_roles)

    def perform_create(self, serializer):
        self._check_write(serializer.validated_data['study'])
        serializer.save()

    def perform_update(self, serializer):
        self._check_write(serializer.instance.study)
        moved_to = serializer.validated_data.get('study')
        if moved_to is not None and moved_to != serializer.instance.study:
            raise ValidationError({'study': 'Cannot move to another study.'})
        serializer.save()

    def perform_destroy(self, instance):
        self._check_write(instance.study)
        instance.delete()


class ConsentFormViewSet(_StudyChildViewSet):
    queryset = ConsentForm.objects.all()
    serializer_class = ConsentFormSerializer

    def perform_create(self, serializer):
        study = serializer.validated_data['study']
        self._check_write(study)
        latest = study.consent_forms.aggregate(v=Max('version'))['v'] or 0
        serializer.save(version=latest + 1)

    def perform_update(self, serializer):
        if serializer.instance.is_locked:
            raise ValidationError('People already accepted this version; publish a new version instead.')
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        if instance.is_locked:
            raise ValidationError('People already accepted this version.')
        super().perform_destroy(instance)


class InstrumentViewSet(_StudyChildViewSet):
    queryset = Instrument.objects.prefetch_related('items')
    serializer_class = InstrumentSerializer

    def perform_destroy(self, instance):
        if instance.is_locked:
            raise ValidationError('This instrument has responses; close it instead.')
        super().perform_destroy(instance)


class CampaignViewSet(_StudyChildViewSet):
    queryset = Campaign.objects.select_related('city', 'study')
    serializer_class = CampaignSerializer

    def perform_destroy(self, instance):
        # Deleting would cascade to participants' evidence: close it instead.
        if instance.evidence.exists():
            raise ValidationError('This campaign has evidence; close it instead.')
        super().perform_destroy(instance)


class LRSCredentialViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    queryset = LRSCredential.objects.all()
    serializer_class = LRSCredentialSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = self.queryset.filter(study__in=member_studies(self.request.user))
        study = self.request.query_params.get('study')
        return qs.filter(study_id=study) if study else qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        study = serializer.validated_data['study']
        require_study_role(request.user, study, DATA_ROLES)
        credential, secret = issue_credential(
            study, serializer.validated_data['label'], request.user,
            serializer.validated_data.get('expires_at'),
        )
        data = LRSCredentialSerializer(credential).data
        data['secret'] = secret  # shown once
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def revoke(self, request, pk=None):
        credential = self.get_object()
        require_study_role(request.user, credential.study, DATA_ROLES)
        credential.revoked_at = timezone.now()
        credential.save(update_fields=['revoked_at'])
        return Response(LRSCredentialSerializer(credential).data)


class FieldEvidenceViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                           viewsets.GenericViewSet):
    """Participants submit (with consent, into an accepting campaign) and list
    their own; the study team lists and reviews everything, by pseudonym."""

    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = FieldEvidence.objects.select_related('campaign__study').prefetch_related('media')
        if self.request.query_params.get('mine') in ('1', 'true') or self.action == 'create':
            qs = qs.filter(user=user)
        else:
            qs = qs.filter(campaign__study__in=member_studies(user))
        campaign = self.request.query_params.get('campaign')
        return qs.filter(campaign_id=campaign) if campaign else qs

    def get_serializer_class(self):
        if self.action == 'create' or self.request.query_params.get('mine') in ('1', 'true'):
            return FieldEvidenceSubmitSerializer
        return FieldEvidenceSerializer

    def perform_create(self, serializer):
        campaign = serializer.validated_data['campaign']
        user = self.request.user
        if not campaign.is_accepting():
            raise ValidationError({'campaign': 'This campaign is not accepting evidence.'})
        if not user_has_active_consent(campaign.study, user):
            raise PermissionDenied('Join the study (consent) before submitting evidence.')
        media = serializer.validated_data.get('media', [])
        if any(m.uploaded_by_id != user.id for m in media):
            raise ValidationError({'media': 'You can only attach your own uploads.'})
        observations = validate_observations(campaign, serializer.validated_data.get('observations', {}))
        serializer.save(
            user=user, city=campaign.city, observations=observations,
            pseudonym=user_pseudonym(campaign.study, user.id),
        )

    @action(detail=True, methods=['post'])
    def review(self, request, pk=None):
        evidence = get_object_or_404(
            FieldEvidence.objects.filter(campaign__study__in=member_studies(request.user)), pk=pk,
        )
        require_study_role(request.user, evidence.campaign.study, ALL_ROLES)
        decision = request.data.get('review_status')
        if decision not in (FieldEvidence.REVIEW_ACCEPTED, FieldEvidence.REVIEW_REJECTED,
                            FieldEvidence.REVIEW_PENDING):
            raise ValidationError({'review_status': 'accepted, rejected or pending.'})
        evidence.review_status = decision
        evidence.reviewed_by = request.user
        evidence.save(update_fields=['review_status', 'reviewed_by'])
        return Response(FieldEvidenceSerializer(evidence).data)


# ---------------------------------------------------------------------------
# Participation (any signed-in adult)
# ---------------------------------------------------------------------------

def _public_study(study, user):
    form = study.current_consent_form()
    consent = None
    if user.is_authenticated:
        record = ConsentRecord.objects.filter(
            study=study, pseudonym=user_pseudonym(study, user.id), revoked_at__isnull=True,
        ).select_related('consent_form').first()
        if record:
            consent = {'version': record.consent_form.version, 'accepted_at': record.accepted_at}
    answered = set()
    if consent:
        answered = set(InstrumentResponse.objects.filter(
            instrument__study=study, user=user).values_list('instrument_id', flat=True))
    return {
        'id': str(study.id),
        'join_code': study.join_code,
        'title': study.title,
        'research_question': study.research_question,
        'description': study.description,
        'status': study.status,
        'cities': [c.slug for c in study.cities.all()],
        'ethics_reference': study.ethics_reference,
        'consent_form': None if form is None else {
            'version': form.version, 'title': form.title, 'body': form.body,
            'data_uses': form.data_uses, 'allows_ai_processing': form.allows_ai_processing,
        },
        'my_consent': consent,
        'needs_reconsent': bool(consent and form and consent['version'] < form.version),
        'instruments': [
            {'id': str(i.id), 'title': i.title, 'kind': i.kind, 'answered': i.id in answered}
            for i in study.instruments.filter(is_open=True)
        ] if consent else [],
        'campaigns': CampaignPublicSerializer(
            study.campaigns.filter(status=Campaign.STATUS_OPEN), many=True,
        ).data if consent else [],
    }


class ParticipationViewSet(viewsets.ViewSet):
    """/research/participation/… — join by code, consent, revoke, my studies."""

    permission_classes = [permissions.IsAuthenticated]

    def get_permissions(self):
        # The study landing (what it is about, the consent text) is readable
        # before signing in; taking part still needs an account.
        if self.action == 'join':
            return [permissions.AllowAny()]
        return super().get_permissions()

    def _active_study(self, pk):
        return get_object_or_404(Study.objects.prefetch_related('cities'), pk=pk, status=Study.STATUS_ACTIVE)

    @action(detail=False, methods=['get'], url_path=r'join/(?P<code>[A-Za-z0-9]+)')
    def join(self, request, code=None):
        study = get_object_or_404(Study, join_code=code.upper(), status=Study.STATUS_ACTIVE)
        return Response(_public_study(study, request.user))

    @action(detail=False, methods=['get'])
    def mine(self, request):
        """Studies I take part in (active consent) — also what the SPA's
        learning tracker checks before sending any statement."""
        studies = consenting_studies(request.user)
        return Response([_public_study(s, request.user) for s in studies])

    @action(detail=True, methods=['post'])
    def consent(self, request, pk=None):
        study = self._active_study(pk)
        form = study.current_consent_form()
        if form is None:
            raise ValidationError('This study has no consent form.')
        if request.data.get('version') != form.version:
            raise ValidationError({'version': 'Please read and accept the current version.'})
        # Fase 1 is adults-only (decision D-4): the confirmation is mandatory.
        if request.data.get('adult_confirmed') is not True:
            raise ValidationError({'adult_confirmed': 'Only adults can take part in studies.'})
        pseudonym = user_pseudonym(study, request.user.id)
        ConsentRecord.objects.update_or_create(
            consent_form=form, pseudonym=pseudonym,
            defaults={'study': study, 'user': request.user, 'adult_confirmed': True,
                      'source': ConsentRecord.SOURCE_PLATFORM, 'accepted_at': timezone.now(),
                      'revoked_at': None},
        )
        return Response(_public_study(study, request.user), status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def revoke(self, request, pk=None):
        """Withdraw from a study. Revoked participants are excluded from every
        export; with {"delete_data": true} their data is erased as well."""
        study = get_object_or_404(Study, pk=pk)
        pseudonym = user_pseudonym(study, request.user.id)
        with transaction.atomic():
            updated = ConsentRecord.objects.filter(
                study=study, pseudonym=pseudonym, revoked_at__isnull=True,
            ).update(revoked_at=timezone.now())
            if not updated:
                raise ValidationError('You are not taking part in this study.')
            deleted = {}
            if request.data.get('delete_data') is True:
                deleted['statements'] = XAPIStatement.objects.filter(study=study, pseudonym=pseudonym).delete()[0]
                deleted['responses'] = InstrumentResponse.objects.filter(instrument__study=study, pseudonym=pseudonym).delete()[0]
                deleted['evidence'] = FieldEvidence.objects.filter(campaign__study=study, pseudonym=pseudonym).delete()[0]
        return Response({'revoked': True, 'deleted': deleted})

    @action(detail=False, methods=['get', 'post'], url_path=r'instruments/(?P<instrument_id>[0-9a-f-]+)')
    def instrument(self, request, instrument_id=None):
        """GET the participant view of an open instrument; POST the answers."""
        instrument = get_object_or_404(
            Instrument.objects.select_related('study').prefetch_related('items'), pk=instrument_id,
        )
        study = instrument.study
        if not (study.is_collecting and instrument.is_open and user_has_active_consent(study, request.user)):
            raise PermissionDenied('This questionnaire is not available to you.')
        if request.method == 'GET':
            return Response(InstrumentPublicSerializer(instrument).data)
        if InstrumentResponse.objects.filter(instrument=instrument, user=request.user).exists():
            raise ValidationError('You already answered this questionnaire.')
        answers = validate_instrument_answers(instrument, request.data.get('answers'))
        InstrumentResponse.objects.create(
            instrument=instrument, user=request.user, answers=answers,
            pseudonym=user_pseudonym(study, request.user.id),
        )
        return Response({'submitted': True}, status=status.HTTP_201_CREATED)


class OpenCampaignsView(APIView):
    """Open campaigns in the request city (anyone can see what is being
    collected; taking part needs the study's consent)."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        campaigns = Campaign.objects.filter(
            status=Campaign.STATUS_OPEN, study__status=Study.STATUS_ACTIVE,
        ).select_related('city', 'study')
        city = get_request_city(request)
        if city is not None:
            campaigns = campaigns.filter(city=city)
        data = CampaignPublicSerializer([c for c in campaigns if c.is_accepting()], many=True).data
        for row, campaign in zip(data, [c for c in campaigns if c.is_accepting()]):
            row['study_title'] = campaign.study.title
            row['join_code'] = campaign.study.join_code
        return Response(data)


# ---------------------------------------------------------------------------
# xAPI (LRS)
# ---------------------------------------------------------------------------

class _XAPIView(APIView):
    authentication_classes = [LRSBasicAuthentication, JWTAuthentication]
    permission_classes = [permissions.AllowAny]  # checked per method below

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['X-Experience-API-Version'] = xapi_profile.XAPI_VERSION
        return response


class XAPIAboutView(_XAPIView):
    authentication_classes = []

    def get(self, request):
        return Response({'version': [xapi_profile.XAPI_VERSION]})


class XAPIConsentView(_XAPIView):
    """POST /xapi/consent — the consent screen inside an exported "LMS +
    study" package. LRS credential only; the LMS actor is pseudonymised like
    in statements. {actor, version, adult_confirmed: true} records consent to
    that version; {actor, revoke: true} withdraws it (and its data stays out
    of every export)."""

    def post(self, request):
        credential = request.auth
        if not isinstance(credential, LRSCredential):
            return Response({'detail': 'LRS credential required.'}, status=status.HTTP_401_UNAUTHORIZED)
        study = credential.study
        pseudonym = actor_pseudonym(study, request.data.get('actor'))
        if pseudonym is None:
            raise ValidationError({'actor': 'An identifiable xAPI agent is required.'})
        if request.data.get('revoke') is True:
            ConsentRecord.objects.filter(study=study, pseudonym=pseudonym, revoked_at__isnull=True).update(
                revoked_at=timezone.now())
            return Response({'revoked': True})
        if not study.is_collecting:
            raise ValidationError('The study is not collecting data.')
        if request.data.get('adult_confirmed') is not True:
            raise ValidationError({'adult_confirmed': 'Only adults can take part in studies.'})
        form = study.consent_forms.filter(version=request.data.get('version')).first()
        if form is None:
            raise ValidationError({'version': 'Unknown consent version.'})
        ConsentRecord.objects.update_or_create(
            consent_form=form, pseudonym=pseudonym,
            defaults={'study': study, 'user': None, 'adult_confirmed': True,
                      'source': ConsentRecord.SOURCE_PACKAGE, 'accepted_at': timezone.now(), 'revoked_at': None},
        )
        return Response({'accepted': True, 'version': form.version}, status=status.HTTP_201_CREATED)


class XAPIStatementsView(_XAPIView):
    """POST/PUT statements (platform users via JWT, packages via an LRS
    credential); GET for the study team."""

    def _ingest(self, request, statements):
        if len(statements) > MAX_STATEMENTS_PER_REQUEST:
            raise ValidationError(f'At most {MAX_STATEMENTS_PER_REQUEST} statements per request.')
        try:
            if isinstance(request.auth, LRSCredential):
                stored, discarded = ingest_from_package(statements, request.auth)
            elif request.user and request.user.is_authenticated:
                stored, discarded = ingest_from_user(statements, request.user, city=get_request_city(request))
            else:
                return Response({'detail': 'Authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
        except StatementError as exc:
            raise ValidationError({'statement': str(exc)}) from exc
        response = Response([str(i) for i in stored], status=status.HTTP_200_OK)
        response['X-HP-Discarded'] = str(discarded)
        return response

    def post(self, request):
        data = request.data
        statements = data if isinstance(data, list) else [data]
        return self._ingest(request, statements)

    def put(self, request):
        statement_id = request.query_params.get('statementId')
        if not statement_id or not isinstance(request.data, dict):
            raise ValidationError('PUT needs ?statementId= and a single statement.')
        statement = dict(request.data)
        if statement.get('id') not in (None, statement_id):
            raise ValidationError('statementId does not match the statement id.')
        statement['id'] = statement_id
        response = self._ingest(request, [statement])
        if response.status_code == 200:
            response.status_code = status.HTTP_204_NO_CONTENT
            response.data = None
        return response

    def get(self, request):
        user = request.user
        if isinstance(request.auth, LRSCredential) or not (user and user.is_authenticated):
            raise PermissionDenied('Reading statements is for the study team.')
        study = get_object_or_404(Study, pk=request.query_params.get('study'))
        require_study_role(user, study, DATA_ROLES)
        qs = study.statements.filter(voided=False)
        params = request.query_params
        if params.get('verb'):
            qs = qs.filter(verb=params['verb'])
        if params.get('activity'):
            qs = qs.filter(object_id=params['activity'])
        if params.get('registration'):
            qs = qs.filter(registration=params['registration'])
        # since/until are the xAPI filters; `before` is our exclusive cursor
        # for the `more` link.
        for key, lookup in (('since', 'stored__gt'), ('until', 'stored__lte'), ('before', 'stored__lt')):
            if params.get(key):
                moment = parse_datetime(params[key])
                if moment is None:
                    raise ValidationError({key: 'ISO 8601 date-time expected.'})
                qs = qs.filter(**{lookup: moment})
        try:
            limit = min(max(int(params.get('limit', 100)), 1), 500)
        except ValueError as exc:
            raise ValidationError({'limit': 'Integer expected.'}) from exc
        rows = list(qs.order_by('-stored')[:limit + 1])
        more = ''
        if len(rows) > limit:
            rows = rows[:limit]
            more = f"{request.path}?study={study.pk}&before={quote(rows[-1].stored.isoformat())}&limit={limit}"
        return Response({'statements': [r.raw for r in rows], 'more': more})
