from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.cities.models import City
from apps.education.sanitize import sanitize_html

from . import engine
from .models import VISIBILITY_GROUP, VISIBILITY_PUBLIC, DataStory, ResearchQuestion, Visualization

MAX_BLOCKS = 40
AI_VIZ_SALT = 'inquiry.ai-visualization'


def spec_fingerprint(spec):
    import hashlib
    import json
    return hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def ai_token(user_id, spec):
    """Issued with a research-assistant proposal: marks ai_assisted on the
    visualization saved with THAT spec, once."""
    import secrets
    from django.core import signing
    return signing.dumps({'u': user_id, 's': spec_fingerprint(spec), 'n': secrets.token_hex(8)}, salt=AI_VIZ_SALT)


def _author(obj):
    user = obj.author
    profile = getattr(user, 'profile', None)
    # Public pages: never derive a name from the e-mail address.
    name = getattr(profile, 'display_name', '') or user.first_name or 'Participante'
    return {'name': name}  # no user id on public pages


class ResearchQuestionSerializer(serializers.ModelSerializer):
    city = serializers.SlugRelatedField(slug_field='slug', read_only=True)
    compare_cities = serializers.SlugRelatedField(slug_field='slug', many=True, queryset=City.objects.all(),
                                                  required=False)
    author = serializers.SerializerMethodField()
    visualization_count = serializers.IntegerField(source='visualizations.count', read_only=True)
    story_count = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = ResearchQuestion
        fields = ['id', 'city', 'compare_cities', 'title', 'description', 'group', 'status', 'visibility',
                  'author', 'is_mine', 'visualization_count', 'story_count', 'created_at', 'updated_at']
        read_only_fields = ['created_at', 'updated_at']

    def get_author(self, obj):
        return _author(obj)

    def get_is_mine(self, obj):
        request = self.context.get('request')
        return bool(request and request.user.is_authenticated and obj.author_id == request.user.id)

    def get_story_count(self, obj):
        return obj.stories.filter(status=DataStory.STATUS_PUBLISHED).count()

    def validate_compare_cities(self, value):
        if len(value) > engine.MAX_CITIES - 1:
            raise serializers.ValidationError(f'Up to {engine.MAX_CITIES - 1} cities to compare.')
        return value

    def validate(self, attrs):
        visibility = attrs.get('visibility', getattr(self.instance, 'visibility', None))
        group = attrs.get('group', getattr(self.instance, 'group', None))
        if visibility == VISIBILITY_GROUP and group is None:
            raise serializers.ValidationError({'group': 'Choose the group that can see it.'})
        if group is not None:
            user = self.context['request'].user
            if group.owner_id != user.id and not group.enrollments.filter(user=user).exists():
                raise serializers.ValidationError({'group': 'Not one of your groups.'})
        return attrs


class VisualizationSerializer(serializers.ModelSerializer):
    city = serializers.SlugRelatedField(slug_field='slug', read_only=True)
    author = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()
    is_study_data = serializers.BooleanField(read_only=True)
    publication_approved = serializers.SerializerMethodField()
    can_approve = serializers.SerializerMethodField()
    # Provenance comes from the research assistant's signed token, never
    # from the client's say-so (see ai_token()).
    ai_token = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = Visualization
        fields = ['id', 'city', 'question', 'title', 'description', 'spec', 'visibility', 'is_study_data',
                  'publication_approved', 'can_approve', 'ai_assisted', 'ai_token', 'author', 'is_mine',
                  'created_at', 'updated_at']
        read_only_fields = ['ai_assisted', 'created_at', 'updated_at']

    def get_can_approve(self, obj):
        """Whether the viewer (a lead of the study) may approve publication."""
        if not obj.is_study_data:
            return False
        leads = self.context.get('lead_studies')
        if leads is None:
            from apps.research.models import Study, StudyMember
            from apps.research.permissions import has_study_role
            request = self.context.get('request')
            study = Study.objects.filter(pk=obj.spec.get('study')).first()
            return bool(request and study and has_study_role(request.user, study, (StudyMember.ROLE_LEAD,)))
        return obj.spec.get('study') in leads

    def validate(self, attrs):
        token = attrs.pop('ai_token', None)
        if token:
            from django.core import signing
            try:
                data = signing.loads(token, salt=AI_VIZ_SALT, max_age=24 * 3600)
            except signing.BadSignature as exc:
                raise serializers.ValidationError({'ai_token': 'Invalid or expired; ask the assistant again.'}) \
                    from exc
            if data.get('u') != self.context['request'].user.id:
                raise serializers.ValidationError({'ai_token': 'This proposal belongs to another user.'})
            from django.core.cache import cache
            spec = attrs.get('spec')
            # Provenance holds for the chart the assistant proposed, used once:
            # an edited spec is the author's own chart.
            if spec is not None and data.get('s') == spec_fingerprint(spec) and \
                    cache.add(f'inquiry:ai-token:{data.get("n")}', 1, 25 * 3600):
                attrs['ai_assisted'] = True
        return attrs

    def get_author(self, obj):
        return _author(obj)

    def get_is_mine(self, obj):
        request = self.context.get('request')
        return bool(request and request.user.is_authenticated and obj.author_id == request.user.id)

    def get_publication_approved(self, obj):
        return obj.publication_approved_by_id is not None

    def validate_spec(self, value):
        try:
            return engine.validate_spec(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict.get('spec', exc.messages)) from exc

    def validate_question(self, value):
        user = self.context['request'].user
        if value is not None and value.author_id != user.id:
            raise serializers.ValidationError('Not your question.')
        return value


class _BlocksField(serializers.JSONField):
    def to_internal_value(self, data):
        data = super().to_internal_value(data)
        if not isinstance(data, list) or len(data) > MAX_BLOCKS:
            raise serializers.ValidationError(f'A list of up to {MAX_BLOCKS} blocks.')
        clean = []
        for block in data:
            if not isinstance(block, dict) or block.get('type') not in ('text', 'viz'):
                raise serializers.ValidationError('Each block is {type: text|viz, …}.')
            if block['type'] == 'text':
                clean.append({'type': 'text', 'html': sanitize_html(str(block.get('html') or '')[:20000])})
            else:
                clean.append({'type': 'viz', 'visualization': str(block.get('visualization') or ''),
                              'caption': str(block.get('caption') or '')[:500]})
        return clean


class DataStorySerializer(serializers.ModelSerializer):
    city = serializers.SlugRelatedField(slug_field='slug', read_only=True)
    blocks = _BlocksField()
    author = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()
    visualizations = serializers.SerializerMethodField()

    class Meta:
        model = DataStory
        fields = ['id', 'city', 'question', 'title', 'summary', 'blocks', 'status', 'license', 'published_at',
                  'lesson', 'author', 'is_mine', 'visualizations', 'created_at', 'updated_at']
        read_only_fields = ['status', 'published_at', 'lesson', 'created_at', 'updated_at']

    def get_author(self, obj):
        return _author(obj)

    def get_is_mine(self, obj):
        request = self.context.get('request')
        return bool(request and request.user.is_authenticated and obj.author_id == request.user.id)

    def get_visualizations(self, obj):
        """The story's visualizations the viewer may see, keyed by id."""
        from .views import visible_visualizations

        ids = [b['visualization'] for b in obj.blocks or [] if b.get('type') == 'viz']
        request = self.context.get('request')
        qs = visible_visualizations(request.user if request else None).filter(
            pk__in=[i for i in ids if engine._is_uuid(i)])
        return {str(v.id): VisualizationSerializer(v, context=self.context).data for v in qs}

    def validate_blocks(self, blocks):
        user = self.context['request'].user
        ids = [b['visualization'] for b in blocks if b['type'] == 'viz']
        if any(not engine._is_uuid(i) for i in ids):
            raise serializers.ValidationError('Unknown visualization.')
        found = set(map(str, Visualization.objects.filter(pk__in=ids).filter(
            author=user).values_list('id', flat=True))) | set(map(str, Visualization.objects.filter(
                pk__in=ids, visibility=VISIBILITY_PUBLIC).values_list('id', flat=True)))
        if set(ids) - found:
            raise serializers.ValidationError('Use your own or public visualizations.')
        return blocks

    def validate_question(self, value):
        user = self.context['request'].user
        if value is not None and value.author_id != user.id and value.visibility != VISIBILITY_PUBLIC:
            raise serializers.ValidationError('Not a question you can use.')
        return value
