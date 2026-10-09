from django.contrib.gis.geos import Point
from django.db import transaction
from rest_framework import serializers

from apps.cities.models import City
from apps.cities.serializers import CityRefSerializer

from .models import (
    Campaign, ConsentForm, FieldEvidence, Instrument, InstrumentItem, LRSCredential, Study, StudyCondition,
    StudyMember,
)
from .validation import validate_observation_form


class StudyMemberSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', read_only=True)
    # Readable: the team UI removes members by it (DELETE members/?user_id=).
    user_id = serializers.IntegerField(source='user.id', read_only=True)

    class Meta:
        model = StudyMember
        fields = ['id', 'user_id', 'email', 'role', 'created_at']
        read_only_fields = ['created_at']


class StudySerializer(serializers.ModelSerializer):
    """Team-facing shape. Never includes the pseudonym salt."""

    cities = serializers.SlugRelatedField(slug_field='slug', many=True, queryset=City.objects.all())
    cities_detail = CityRefSerializer(source='cities', many=True, read_only=True)
    my_role = serializers.SerializerMethodField()

    class Meta:
        model = Study
        fields = [
            'id', 'title', 'research_question', 'description', 'cities', 'cities_detail', 'status',
            'ethics_reference', 'starts_at', 'ends_at', 'join_code', 'my_role', 'created_at', 'updated_at',
        ]
        read_only_fields = ['join_code', 'created_at', 'updated_at']

    def get_my_role(self, obj):
        from .permissions import study_role
        return study_role(self.context['request'].user, obj)

    def validate_cities(self, value):
        if not value:
            raise serializers.ValidationError('A study covers at least one city.')
        # Participants consented to the cities they were told about: adding one
        # would widen what is collected without a new consent.
        if self.instance is not None and self.instance.consent_records.exists():
            added = {c.pk for c in value} - set(self.instance.cities.values_list('pk', flat=True))
            if added:
                raise serializers.ValidationError(
                    'People already take part: cities can be removed but not added. Create a new study.')
        return value


class StudyConditionSerializer(serializers.ModelSerializer):
    groups = serializers.SerializerMethodField()
    lesson_title = serializers.CharField(source='lesson.title', read_only=True, default=None)

    class Meta:
        model = StudyCondition
        fields = ['id', 'study', 'code', 'label', 'description', 'lesson', 'lesson_title', 'groups', 'created_at']
        read_only_fields = ['created_at']

    def get_groups(self, obj):
        return [{'id': str(g.id), 'title': g.title, 'members': g.enrollments.count()} for g in obj.groups.all()]

    def validate(self, attrs):
        study = attrs.get('study') or getattr(self.instance, 'study', None)
        lesson = attrs.get('lesson')
        if lesson is not None and study is not None and not study.cities.filter(pk=lesson.city_id).exists():
            raise serializers.ValidationError({'lesson': "The unit must belong to one of the study's cities."})
        if lesson is not None and lesson.status != 'published':
            raise serializers.ValidationError({'lesson': 'Choose a published unit.'})
        return attrs


class ConsentFormSerializer(serializers.ModelSerializer):
    is_locked = serializers.BooleanField(read_only=True)

    class Meta:
        model = ConsentForm
        fields = ['id', 'study', 'version', 'title', 'body', 'data_uses', 'allows_ai_processing',
                  'is_locked', 'created_at']
        read_only_fields = ['version', 'created_at']

    def validate_data_uses(self, value):
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            raise serializers.ValidationError('Must be a list of non-empty strings.')
        return value


class InstrumentItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InstrumentItem
        fields = ['id', 'order', 'code', 'item_type', 'prompt', 'options', 'scale', 'required', 'correct']

    def validate(self, attrs):
        item_type = attrs.get('item_type')
        if item_type in (InstrumentItem.TYPE_SINGLE, InstrumentItem.TYPE_MULTIPLE):
            options = attrs.get('options') or []
            if not options or not all(isinstance(o, dict) and 'value' in o and 'label' in o for o in options):
                raise serializers.ValidationError({'options': 'Choice items need [{value, label}] options.'})
        if item_type == InstrumentItem.TYPE_LIKERT:
            scale = attrs.get('scale') or {}
            low, high = scale.get('min', 1), scale.get('max', 5)
            if not (isinstance(low, int) and isinstance(high, int) and low < high <= 11):
                raise serializers.ValidationError({'scale': 'Likert needs integer min < max (max ≤ 11).'})
        return attrs


class InstrumentSerializer(serializers.ModelSerializer):
    """Team shape with nested items (replace-all on write, refused once the
    instrument has responses — answers must stay comparable)."""

    items = InstrumentItemSerializer(many=True, required=False)
    is_locked = serializers.BooleanField(read_only=True)
    response_count = serializers.IntegerField(source='responses.count', read_only=True)

    class Meta:
        model = Instrument
        fields = ['id', 'study', 'code', 'title', 'instructions', 'kind', 'is_open', 'items',
                  'is_locked', 'response_count', 'created_at', 'updated_at']
        read_only_fields = ['created_at', 'updated_at']

    def validate_items(self, items):
        codes = [i['code'] for i in items]
        if len(codes) != len(set(codes)):
            raise serializers.ValidationError('Item codes must be unique.')
        return items

    def validate(self, attrs):
        if self.instance is not None and 'study' in attrs and attrs['study'] != self.instance.study:
            raise serializers.ValidationError({'study': 'An instrument cannot move to another study.'})
        if self.instance is not None and 'items' in attrs and self.instance.is_locked:
            raise serializers.ValidationError({'items': 'This instrument already has responses; create a new one.'})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop('items', [])
        instrument = Instrument.objects.create(**validated_data)
        self._write_items(instrument, items)
        return instrument

    @transaction.atomic
    def update(self, instance, validated_data):
        items = validated_data.pop('items', None)
        instance = super().update(instance, validated_data)
        if items is not None:
            instance.items.all().delete()
            self._write_items(instance, items)
        return instance

    @staticmethod
    def _write_items(instrument, items):
        for position, item in enumerate(items):
            item.setdefault('order', position)
            InstrumentItem.objects.create(instrument=instrument, **item)


class InstrumentItemPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = InstrumentItem
        fields = ['order', 'code', 'item_type', 'prompt', 'options', 'scale', 'required']


class InstrumentPublicSerializer(serializers.ModelSerializer):
    """Participant shape: no correct answers, no counts."""

    items = InstrumentItemPublicSerializer(many=True, read_only=True)

    class Meta:
        model = Instrument
        fields = ['id', 'code', 'title', 'instructions', 'kind', 'is_open', 'items']


class CampaignSerializer(serializers.ModelSerializer):
    city = serializers.SlugRelatedField(slug_field='slug', queryset=City.objects.all())
    evidence_count = serializers.IntegerField(source='evidence.count', read_only=True)

    class Meta:
        model = Campaign
        fields = ['id', 'study', 'city', 'title', 'question', 'instructions', 'parishes',
                  'observation_form', 'status', 'starts_at', 'ends_at', 'evidence_count', 'created_at']
        read_only_fields = ['created_at']

    def validate_observation_form(self, value):
        return validate_observation_form(value)

    def validate(self, attrs):
        study = attrs.get('study') or getattr(self.instance, 'study', None)
        city = attrs.get('city') or getattr(self.instance, 'city', None)
        if study is not None and city is not None and not study.cities.filter(pk=city.pk).exists():
            raise serializers.ValidationError({'city': "The campaign's city must be one of the study's cities."})
        parishes = attrs.get('parishes')
        if parishes and city is not None and any(p.city_id != city.pk for p in parishes):
            raise serializers.ValidationError({'parishes': "Parishes must belong to the campaign's city."})
        return attrs


class CampaignPublicSerializer(serializers.ModelSerializer):
    city = serializers.SlugRelatedField(slug_field='slug', read_only=True)
    accepting = serializers.SerializerMethodField()

    class Meta:
        model = Campaign
        fields = ['id', 'study', 'city', 'title', 'question', 'instructions', 'observation_form',
                  'starts_at', 'ends_at', 'accepting']

    def get_accepting(self, obj):
        return obj.is_accepting()


class _PointField(serializers.Field):
    """{"lat": .., "lng": ..} <-> Point(lng, lat)."""

    def to_representation(self, value):
        return {'lat': value.y, 'lng': value.x} if value else None

    def to_internal_value(self, data):
        try:
            lat, lng = float(data['lat']), float(data['lng'])
        except (TypeError, KeyError, ValueError) as exc:
            raise serializers.ValidationError('Expected {"lat": number, "lng": number}.') from exc
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise serializers.ValidationError('Coordinates out of range.')
        return Point(lng, lat, srid=4326)


def _media_files(evidence, request):
    """The evidence's private files as signed, expiring URLs (img src-able).
    Only serializers handed to the team or to the uploader call this."""
    from .files import signed_url
    return [{'id': str(f.id), 'url': signed_url(request, f), 'file_type': f.file_type}
            for f in evidence.files.all()]


class FieldEvidenceSerializer(serializers.ModelSerializer):
    """Team shape: identified only by pseudonym."""

    location = _PointField(required=False, allow_null=True)
    media_files = serializers.SerializerMethodField()

    class Meta:
        model = FieldEvidence
        fields = ['id', 'campaign', 'pseudonym', 'location', 'location_accuracy_m', 'note',
                  'observations', 'media_files', 'review_status', 'created_at']
        read_only_fields = ['campaign', 'pseudonym', 'location', 'location_accuracy_m', 'note',
                            'observations', 'created_at']

    def get_media_files(self, obj):
        return _media_files(obj, self.context.get('request'))


class FieldEvidenceSubmitSerializer(serializers.ModelSerializer):
    """Participant shape. `media` takes the participant's own uploads (ids);
    they are moved into private storage on submit and come back as
    `media_files` (signed URLs)."""

    location = _PointField(required=False, allow_null=True)
    media_files = serializers.SerializerMethodField()

    class Meta:
        model = FieldEvidence
        fields = ['id', 'campaign', 'location', 'location_accuracy_m', 'note', 'observations', 'media',
                  'media_files', 'review_status', 'created_at']
        read_only_fields = ['review_status', 'created_at']
        extra_kwargs = {'media': {'write_only': True}}

    def get_media_files(self, obj):
        return _media_files(obj, self.context.get('request'))


class LRSCredentialSerializer(serializers.ModelSerializer):
    class Meta:
        model = LRSCredential
        fields = ['id', 'study', 'label', 'key', 'expires_at', 'revoked_at', 'quarantined', 'last_used_at',
                  'created_at']
        read_only_fields = ['key', 'revoked_at', 'quarantined', 'last_used_at', 'created_at']
