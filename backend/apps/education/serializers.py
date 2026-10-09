from rest_framework import serializers
from django.db import transaction
from .models import (
    LOMGeneral, LOMLifeCycle, LOMEducational, LOMRights,
    LOMClassification, LOMContributor,
    LOMRelation, AssessmentQuestion,
    EducationalResource, ResourceType, ResourceCategory,
    LessonPlan, LessonActivity, ActivityQuestion,
    CurriculumStandard, Rubric, RubricCriterion,
)
from .sanitize import sanitize_html
from .exports.common import author_display_name, xml_safe, xml_safe_data
from apps.cities.serializers import CityRefSerializer
from apps.users.permissions import can_author_education, is_city_curator

# Plan size caps (V3 Fase 4 review): every export renders the whole plan in
# one request, so its size is bounded on write.
MAX_ACTIVITIES_PER_PLAN = 60
MAX_QUESTIONS_PER_ACTIVITY = 50


class XMLSafeInputMixin:
    """Strip characters XML 1.0 forbids (C0 controls, U+FFFE/FFFF, lone
    surrogates) from every incoming string — nested JSON (objectives,
    choices, levels) included — before validation. Plans, activities and
    questions end up in XML packages; a stray vertical tab must not make
    them ill-formed."""

    def to_internal_value(self, data):
        if hasattr(data, 'getlist') and hasattr(data, 'setlist'):  # QueryDict (form/multipart)
            data = data.copy()
            for key in list(data.keys()):
                data.setlist(key, [xml_safe_data(v) for v in data.getlist(key)])
        else:
            data = xml_safe_data(data)
        return super().to_internal_value(data)


def _model_has_field(model, field_name):
    try:
        model._meta.get_field(field_name)
        return True
    except Exception:  # noqa: BLE001 — FieldDoesNotExist
        return False


@transaction.atomic
def _sync_ordered_children(manager, entries):
    """Reconcile a FK-many relation with a desired list of child dicts.

    Matches existing rows to incoming entries by IDENTITY (``id``), not by list
    position: an entry carrying an ``id`` that matches an existing row updates
    that row in place (preserving its UUID and any external references); an entry
    without a matching ``id`` creates a new row; existing rows whose ``id`` is not
    present in the payload are deleted. This is order-independent, so a client
    reordering the children no longer mis-assigns content to the wrong UUID (the
    bug positional matching had, made worse by unordered querysets).

    ``manager`` is a reverse-FK related manager; the model and parent instance and
    the FK field name are all derived from it.

    Ordering is applied collision-safe: dropped rows are deleted FIRST, and every
    kept row is parked at a temporary non-colliding ``order`` before the final
    orders are written. Without this, a model with a ``UniqueConstraint(parent,
    order)`` (e.g. LessonActivity) raises an IntegrityError the instant an
    intermediate save re-uses an ``order`` still held by another row — which
    happens on any reorder or drop-then-add-at-same-order. The whole reconcile
    runs in one transaction so a mid-flight failure rolls back cleanly.
    """
    model = manager.model
    parent = manager.instance
    field_name = manager.field.name
    has_order = _model_has_field(model, 'order')

    existing = {obj.pk: obj for obj in manager.all()}

    # Resolve which incoming entries map to existing rows vs. new rows, and which
    # existing rows are being dropped — WITHOUT writing anything yet.
    updates = []  # (obj, data-without-id)
    creates = []  # data-without-id
    seen_ids = set()
    for data in entries:
        data = dict(data)
        entry_id = data.pop('id', None)
        obj = existing.get(entry_id) if entry_id is not None else None
        if obj is not None:
            seen_ids.add(obj.pk)
            updates.append((obj, data))
        else:
            creates.append(data)

    # 1) Delete dropped rows first, so their `order` slots are freed before any
    #    new/updated row tries to claim them.
    for pk, obj in existing.items():
        if pk not in seen_ids:
            obj.delete()

    # 2) Park surviving rows at a temporary, guaranteed-free `order` range so no
    #    two rows momentarily share an `order` while we rewrite them. Negative
    #    orders can't collide with the incoming (non-negative) values.
    if has_order and updates:
        for offset, (obj, _data) in enumerate(updates, start=1):
            model.objects.filter(pk=obj.pk).update(order=-offset)

    # 3) Apply the real updates (final `order` included) and create new rows.
    for obj, data in updates:
        for attr, value in data.items():
            setattr(obj, attr, value)
        obj.save()
    for data in creates:
        model.objects.create(**{field_name: parent}, **data)


class LOMContributorSerializer(serializers.ModelSerializer):
    class Meta:
        model = LOMContributor
        fields = ['role', 'entity', 'date']

class LOMLifeCycleSerializer(serializers.ModelSerializer):
    contributors = LOMContributorSerializer(many=True, read_only=True)
    
    class Meta:
        model = LOMLifeCycle
        fields = ['version', 'status', 'contributors']

class LOMEducationalSerializer(serializers.ModelSerializer):
    class Meta:
        model = LOMEducational
        exclude = ['id', 'lom_general', 'created_at', 'updated_at']

class LOMRightsSerializer(serializers.ModelSerializer):
    class Meta:
        model = LOMRights
        exclude = ['id', 'lom_general', 'created_at', 'updated_at']

class LOMClassificationSerializer(serializers.ModelSerializer):
    # id is optional-writable so nested replace-all can match existing rows by
    # identity (update in place) instead of by list position. Omit it to create.
    id = serializers.UUIDField(required=False)

    class Meta:
        model = LOMClassification
        exclude = ['lom_general', 'created_at', 'updated_at']


class LOMRelationSerializer(serializers.ModelSerializer):
    class Meta:
        model = LOMRelation
        exclude = ['lom_general', 'created_at', 'updated_at']


class LOMRelationCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = LOMRelation
        exclude = ['created_at', 'updated_at']

class AssessmentQuestionSerializer(serializers.ModelSerializer):
    """Full assessment-question serializer including the answer key
    (``choices[].correct``, ``correct_response``). Use ONLY for authenticated
    authoring/curator/QTI-export paths — never for anonymous reads. Public reads
    go through AssessmentQuestionPublicSerializer, which strips the answers.
    """
    class Meta:
        model = AssessmentQuestion
        exclude = ['lom_general', 'created_at', 'updated_at']


class AssessmentQuestionPublicSerializer(serializers.ModelSerializer):
    """Answer-key-free view of a question for learners (anyone who is not an
    education author): choices
    keep only their id/text, and correct_response is dropped entirely."""
    choices = serializers.SerializerMethodField()

    class Meta:
        model = AssessmentQuestion
        fields = ['id', 'order', 'question_type', 'prompt', 'choices', 'feedback']

    def get_choices(self, obj):
        result = []
        for c in (obj.choices or []):
            if isinstance(c, dict):
                result.append({k: c.get(k) for k in ('id', 'text') if k in c})
        return result


class AssessmentQuestionNestedSerializer(serializers.ModelSerializer):
    """Question shape for nested writes under LOMGeneral (no ``lom_general`` —
    it is bound from the parent). ``id`` is optional-writable so the replace-all
    sync can match existing rows by identity (preserving their UUID) rather than
    by list position. Omit ``id`` to create a new question."""
    id = serializers.UUIDField(required=False)

    class Meta:
        model = AssessmentQuestion
        exclude = ['lom_general', 'created_at', 'updated_at']


class LOMGeneralSerializer(serializers.ModelSerializer):
    heritage_item_id = serializers.UUIDField(read_only=True)
    lifecycle = LOMLifeCycleSerializer(read_only=True)
    educational = LOMEducationalSerializer(read_only=True)
    rights = LOMRightsSerializer(read_only=True)
    classifications = LOMClassificationSerializer(many=True, read_only=True)
    relations = LOMRelationSerializer(many=True, read_only=True)
    # Answer-key protection lives HERE (not just on the /lom-questions/ endpoint)
    # because this serializer is the read shape for /lom/, /lom/by_heritage_item/,
    # /education/lom-packages/ AND the nested lom_metadata on /heritage-items/ —
    # all publicly readable. Only education authors (teacher/curator/staff) get
    # the answer key; everyone else — logged-in learners included — gets the
    # answer-key-free shape.
    questions = serializers.SerializerMethodField()

    class Meta:
        model = LOMGeneral
        exclude = ['heritage_item', 'created_at', 'updated_at']

    def get_questions(self, obj):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        question_qs = obj.questions.all()
        if can_author_education(user):
            return AssessmentQuestionSerializer(question_qs, many=True, context=self.context).data
        return AssessmentQuestionPublicSerializer(question_qs, many=True, context=self.context).data


class LOMGeneralWriteSerializer(serializers.ModelSerializer):
    """
    Writable, nested serializer so the whole educational layer can be authored
    in a single PATCH /lom/{id}/ : the general fields plus nested `educational`,
    `rights`, `lifecycle` (one-to-one, update-or-create) and `classifications`
    (replace-all). Reads back through LOMGeneralSerializer's nested children.
    """
    educational = LOMEducationalSerializer(required=False)
    rights = LOMRightsSerializer(required=False)
    lifecycle = LOMLifeCycleSerializer(required=False)
    classifications = LOMClassificationSerializer(many=True, required=False)
    questions = AssessmentQuestionNestedSerializer(many=True, required=False)

    class Meta:
        model = LOMGeneral
        exclude = ['heritage_item', 'created_at', 'updated_at']

    def update(self, instance, validated_data):
        educational = validated_data.pop('educational', None)
        rights = validated_data.pop('rights', None)
        lifecycle = validated_data.pop('lifecycle', None)
        classifications = validated_data.pop('classifications', None)
        questions = validated_data.pop('questions', None)

        # General (own) fields.
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # One-to-one children: update in place or create.
        if educational is not None:
            LOMEducational.objects.update_or_create(
                lom_general=instance, defaults=educational
            )
        if rights is not None:
            LOMRights.objects.update_or_create(
                lom_general=instance, defaults=rights
            )
        if lifecycle is not None:
            # contributors is read-only in the serializer, so it won't be here.
            LOMLifeCycle.objects.update_or_create(
                lom_general=instance, defaults=lifecycle
            )

        # FK-many children: sync by identity (id) rather than delete-and-recreate,
        # so existing rows keep their UUIDs across edits AND reorders. Rows the
        # client dropped are removed; entries without an id create new rows.
        if classifications is not None:
            _sync_ordered_children(instance.classifications, classifications)
        if questions is not None:
            _sync_ordered_children(instance.questions, questions)

        instance.refresh_from_db()
        return instance

    def to_representation(self, instance):
        # Always return the rich read shape after a write.
        return LOMGeneralSerializer(instance, context=self.context).data


class LOMGeneralCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = LOMGeneral
        fields = '__all__'

class ResourceTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResourceType
        fields = '__all__'

class ResourceCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ResourceCategory
        fields = '__all__'

class EducationalResourceSerializer(serializers.ModelSerializer):
    resource_type = ResourceTypeSerializer(read_only=True)
    category = ResourceCategorySerializer(read_only=True)
    # Server-assigned from the request city context (see perform_create).
    city = CityRefSerializer(read_only=True)

    class Meta:
        model = EducationalResource
        fields = '__all__'
        # `author` is set from the request user in the view; it must not be
        # settable from the payload (would let a client attribute a resource to
        # anyone). created/updated are auto timestamps.
        read_only_fields = ['author', 'created_at', 'updated_at']

    def validate_content(self, value):
        # `content` is rendered as raw HTML (v-html) in the SPA; sanitize on
        # write so a stored payload can't XSS every reader. See sanitize.py.
        return sanitize_html(value)


# --- Lesson plans (pedagogical authoring · Pilar P) ---

def can_edit_plan(user, plan):
    """The plan's author, a curator of its city, or staff — the people who may
    see a plan's answer keys."""
    return bool(
        user and user.is_authenticated
        and (user.is_staff or plan.author_id == user.id or is_city_curator(user, plan.city_id))
    )


class ActivityQuestionSerializer(XMLSafeInputMixin, serializers.ModelSerializer):
    """Editor shape, answer key included. Plan editors only."""

    id = serializers.UUIDField(required=False)

    class Meta:
        model = ActivityQuestion
        fields = ['id', 'order', 'question_type', 'prompt', 'choices', 'correct_response', 'feedback',
                  'points', 'source_question', 'ai_generated']
        read_only_fields = ['source_question', 'ai_generated']

    MAX_CHOICES = 10
    MAX_TEXT = 2000

    def validate_points(self, value):
        if value is not None and not 0 <= value <= 100:
            raise serializers.ValidationError('Between 0 and 100.')
        return value

    def validate_prompt(self, value):
        if len(value or '') > 4000:
            raise serializers.ValidationError('Up to 4000 characters.')
        return value

    def validate_choices(self, value):
        if value in (None, ''):
            return []
        if not isinstance(value, list) or len(value) > self.MAX_CHOICES:
            raise serializers.ValidationError(f'A list of up to {self.MAX_CHOICES} choices.')
        cleaned = []
        for choice in value:
            if not isinstance(choice, dict):
                raise serializers.ValidationError('Each choice is an object.')
            # Whitelist the stored keys: choices are copied verbatim into
            # packages and learner views.
            entry = {'id': str(choice.get('id') or '')[:40], 'text': str(choice.get('text') or '')[:self.MAX_TEXT]}
            if choice.get('correct'):
                entry['correct'] = True
            cleaned.append(entry)
        if len({c['id'] for c in cleaned}) != len(cleaned):
            raise serializers.ValidationError('Choice ids must be unique.')
        return cleaned

    def validate(self, attrs):
        qtype = attrs.get('question_type', 'single_choice')
        choices = attrs.get('choices') or []
        for key in ('feedback', 'correct_response'):
            if len(attrs.get(key) or '') > self.MAX_TEXT:
                raise serializers.ValidationError({key: f'Up to {self.MAX_TEXT} characters.'})
        if qtype in ('single_choice', 'multiple_choice'):
            if len(choices) < 2 or not all(isinstance(c, dict) and c.get('id') and c.get('text') for c in choices):
                raise serializers.ValidationError({'choices': 'At least two choices with id and text.'})
            correct = [c for c in choices if c.get('correct')]
            if qtype == 'single_choice' and len(correct) != 1:
                raise serializers.ValidationError({'choices': 'Exactly one correct choice.'})
            if qtype == 'multiple_choice' and not correct:
                raise serializers.ValidationError({'choices': 'Mark at least one correct choice.'})
        if qtype == 'true_false' and attrs.get('correct_response', '').strip().lower() not in ('true', 'false'):
            raise serializers.ValidationError({'correct_response': 'true or false.'})
        return attrs


class ActivityQuestionPublicSerializer(serializers.ModelSerializer):
    """Learner shape: no answer key, no feedback until answered."""

    choices = serializers.SerializerMethodField()

    class Meta:
        model = ActivityQuestion
        fields = ['id', 'order', 'question_type', 'prompt', 'choices', 'points']

    def get_choices(self, obj):
        return [{'id': c.get('id'), 'text': c.get('text')} for c in obj.choices or [] if isinstance(c, dict)]


class LessonActivitySerializer(XMLSafeInputMixin, serializers.ModelSerializer):
    """Nested read/write shape for a lesson activity. `id` is optional-writable
    so the parent can reconcile the list by identity (see _sync_ordered_children).
    Read-only labels for the bound content help the UI render without extra fetches.
    """

    id = serializers.UUIDField(required=False)
    heritage_item_title = serializers.CharField(source='heritage_item.title', read_only=True, default=None)
    route_title = serializers.CharField(source='route.title', read_only=True, default=None)
    educational_resource_title = serializers.CharField(
        source='educational_resource.title', read_only=True, default=None
    )
    lom_general_title = serializers.CharField(source='lom_general.title', read_only=True, default=None)
    campaign_title = serializers.CharField(source='campaign.title', read_only=True, default=None)
    visualization_title = serializers.CharField(source='visualization.title', read_only=True, default=None)
    quiz_question_count = serializers.SerializerMethodField()
    questions = serializers.SerializerMethodField()

    class Meta:
        model = LessonActivity
        fields = [
            'id', 'order', 'title', 'activity_type', 'kind', 'instructions',
            'duration_minutes', 'materials',
            'heritage_item', 'route', 'educational_resource', 'lom_general', 'campaign', 'visualization',
            'heritage_item_title', 'route_title', 'educational_resource_title',
            'lom_general_title', 'campaign_title', 'visualization_title', 'quiz_question_count', 'questions',
        ]

    def _can_edit(self, plan):
        """can_edit_plan for the requesting user, memoised per plan in the
        (shared, root) serializer context — it is asked twice per activity."""
        cache = self.context.setdefault('_can_edit_plan', {}) if isinstance(self.context, dict) else {}
        if plan.pk not in cache:
            request = self.context.get('request')
            cache[plan.pk] = can_edit_plan(getattr(request, 'user', None), plan)
        return cache[plan.pk]

    def get_quiz_question_count(self, obj):
        # Own questions first; a bound bank quiz (legacy) otherwise.
        own = obj.questions.count()
        if own:
            return own
        if obj.lom_general_id is None:
            return None
        return obj.lom_general.questions.count()

    def get_questions(self, obj):
        """The activity's own questions — with the answer key only for the
        plan's editors. Written through /lesson-activities/{id}/questions/."""
        questions = obj.questions.all()
        if self._can_edit(obj.lesson):
            return ActivityQuestionSerializer(questions, many=True).data
        return ActivityQuestionPublicSerializer(questions, many=True).data

    def validate_instructions(self, value):
        # Rendered as HTML in the lesson view — sanitize on write. See sanitize.py.
        return sanitize_html(value)

    # Bound content a non-editor may not see any more (it went back to draft,
    # was withdrawn…): shown as unbound, title included.
    _GATED_BINDINGS = (('heritage_item', 'heritage_item_title'), ('route', 'route_title'))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if self._can_edit(instance.lesson):
            return data
        for field, title in self._GATED_BINDINGS:
            bound = getattr(instance, field, None) if getattr(instance, f'{field}_id', None) else None
            if bound is not None and bound.status != 'published':
                data[field] = None
                data[title] = None
        return data


class CurriculumStandardSerializer(serializers.ModelSerializer):
    """Curated curriculum standard (P.6). Read shape for the catalog + nested reads."""

    class Meta:
        model = CurriculumStandard
        fields = ['id', 'code', 'country', 'framework', 'subject', 'grade_level', 'description']


class RubricCriterionSerializer(XMLSafeInputMixin, serializers.ModelSerializer):
    """Nested rubric criterion; `id` optional-writable for identity reconciliation."""

    id = serializers.UUIDField(required=False)

    class Meta:
        model = RubricCriterion
        fields = ['id', 'order', 'label', 'max_points', 'levels']


class RubricSerializer(XMLSafeInputMixin, serializers.ModelSerializer):
    """A rubric with its ordered criteria, scoped to a lesson plan (P.6)."""

    criteria = RubricCriterionSerializer(many=True, required=False)

    class Meta:
        model = Rubric
        fields = ['id', 'lesson', 'title', 'description', 'criteria', 'created_at', 'updated_at']
        read_only_fields = ['created_at', 'updated_at']

    def validate_criteria(self, value):
        # `order` is unique per rubric (DB constraint). Reject duplicates in the
        # payload with a clean 400 instead of a 500 IntegrityError on insert (the
        # collision-safe sync only protects reorders of EXISTING rows, not two new
        # rows sharing an order in one create).
        orders = [c.get('order') for c in value if c.get('order') is not None]
        if len(orders) != len(set(orders)):
            raise serializers.ValidationError('Each criterion must have a unique order.')
        return value

    @transaction.atomic
    def create(self, validated_data):
        criteria = validated_data.pop('criteria', None)
        rubric = Rubric.objects.create(**validated_data)
        if criteria is not None:
            _sync_ordered_children(rubric.criteria, criteria)
        return rubric

    @transaction.atomic
    def update(self, instance, validated_data):
        criteria = validated_data.pop('criteria', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if criteria is not None:
            _sync_ordered_children(instance.criteria, criteria)
        return instance


class LessonPlanSerializer(serializers.ModelSerializer):
    """Read shape: the plan plus its ordered activities and the author's display."""

    activities = LessonActivitySerializer(many=True, read_only=True)
    author_name = serializers.SerializerMethodField()
    rubrics = RubricSerializer(many=True, read_only=True)
    standards_detail = CurriculumStandardSerializer(source='standards', many=True, read_only=True)
    city = CityRefSerializer(read_only=True)

    class Meta:
        model = LessonPlan
        fields = [
            'id', 'title', 'summary', 'objectives', 'subject', 'grade_level',
            'audience', 'curriculum_alignment', 'pedagogical_approach',
            'estimated_total_minutes', 'license', 'ai_assisted', 'status', 'visibility', 'related_route',
            'standards', 'standards_detail', 'rubrics',
            'author', 'author_name', 'city', 'activities', 'created_at', 'updated_at',
        ]
        read_only_fields = ['author', 'ai_assisted', 'created_at', 'updated_at']

    def get_author_name(self, obj):
        """Public name only — full name, else profile display name, else a
        generic label. NEVER the e-mail (plans are public)."""
        author = obj.author
        if not author:
            return None
        return author_display_name(author) or 'Docente'



class LessonPlanWriteSerializer(XMLSafeInputMixin, serializers.ModelSerializer):
    """Write shape: create/update the plan AND reconcile its `activities` in a
    single PATCH, matching activities by id (preserving UUIDs on reorder)."""

    activities = LessonActivitySerializer(many=True, required=False)
    # Server-assigned from the request city context (see perform_create).
    city = CityRefSerializer(read_only=True)

    class Meta:
        model = LessonPlan
        fields = [
            'id', 'title', 'summary', 'objectives', 'subject', 'grade_level',
            'audience', 'curriculum_alignment', 'pedagogical_approach',
            'estimated_total_minutes', 'license', 'status', 'visibility', 'related_route',
            'standards', 'activities', 'city',
        ]
        # `status` is a state machine — it must ONLY change via the submit/publish/
        # archive actions (which enforce the curator gate + required activities).
        # Leaving it writable here let an owning teacher self-publish by PATCH,
        # bypassing that gate. `visibility` stays writable (a plain user setting).
        read_only_fields = ['status']

    @transaction.atomic
    def create(self, validated_data):
        activities = validated_data.pop('activities', None)
        standards = validated_data.pop('standards', None)  # M2M — set after create.
        plan = LessonPlan.objects.create(**validated_data)
        if standards is not None:
            plan.standards.set(standards)
        if activities is not None:
            _sync_ordered_children(plan.activities, activities)
        return plan

    @transaction.atomic
    def update(self, instance, validated_data):
        activities = validated_data.pop('activities', None)
        standards = validated_data.pop('standards', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if standards is not None:
            instance.standards.set(standards)
        if activities is not None:
            _sync_ordered_children(instance.activities, activities)
        return instance

    def _plan_city(self):
        from apps.cities.request import get_request_city_or_default

        if self.instance is not None:
            return self.instance.city
        return get_request_city_or_default(self.context.get('request'))

    @staticmethod
    def _check_bindable(bound, city, label):
        """A unit may only bind PUBLISHED content of its own city: packages and
        PDFs carry the bound text out of the platform, and the plan's readers
        must be able to open it."""
        if bound.status != 'published':
            raise serializers.ValidationError(f'Only a published {label} can be used in a unit.')
        if city is not None and bound.city_id != city.pk:
            raise serializers.ValidationError(f"The {label} must belong to the plan's city.")

    def validate_related_route(self, route):
        if route is None:
            return route
        if self.instance is not None and self.instance.related_route_id == route.pk:
            return route  # unchanged
        self._check_bindable(route, self._plan_city(), 'route')
        return route

    def validate_standards(self, standards):
        """A plan aligns to its own country's curricula (a Riobamba unit can't
        cite Spain's LOMLOE, nor the other way round)."""
        from apps.cities.request import get_request_city_or_default

        request = self.context.get('request')
        city = self.instance.city if self.instance is not None else get_request_city_or_default(request)
        country = getattr(city, 'country', None)
        if country and any(s.country != country for s in standards):
            raise serializers.ValidationError(f"Use curriculum standards of the plan's country ({country}).")
        return standards

    def validate_activities(self, activities):
        """A field task may only feed an observation campaign of the plan's
        city that the author can see (open, or a study they belong to)."""
        from apps.cities.request import get_request_city_or_default
        from apps.research.permissions import has_study_role

        request = self.context.get('request')
        city = self._plan_city()
        if len(activities) > MAX_ACTIVITIES_PER_PLAN:
            raise serializers.ValidationError(f'A unit holds up to {MAX_ACTIVITIES_PER_PLAN} activities.')
        # Bindings already on this plan's activities (id → {field: pk}): an
        # unchanged binding is kept even if that content has since been
        # unpublished (exports skip it), so editing an old unit still works.
        current = {}
        if self.instance is not None:
            for row in self.instance.activities.values('id', 'heritage_item_id', 'route_id'):
                current[row['id']] = row
        for activity in activities:
            existing = current.get(activity.get('id'), {})
            for field, label in (('heritage_item', 'heritage item'), ('route', 'route')):
                bound = activity.get(field)
                if bound is None or existing.get(f'{field}_id') == bound.pk:
                    continue
                self._check_bindable(bound, city, label)
            visualization = activity.get('visualization')
            if visualization is not None and visualization.visibility != 'public':
                # Learners must be able to load it (and packages embed it).
                raise serializers.ValidationError('Only public visualizations can be used in a unit.')
            campaign = activity.get('campaign')
            if campaign is None:
                continue
            if campaign.city_id != getattr(city, 'pk', None):
                raise serializers.ValidationError("A campaign must belong to the plan's city.")
            if campaign.status != 'open' and not has_study_role(getattr(request, 'user', None), campaign.study):
                raise serializers.ValidationError('That campaign is not available.')
        return activities

    def to_representation(self, instance):
        # Return the read shape (with nested activities + author) after a write.
        return LessonPlanSerializer(instance, context=self.context).data
