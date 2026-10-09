from rest_framework import serializers

from apps.cities.models import City

from .models import Assignment, Attempt, Enrollment, LearningGroup, QuestionAnswer


class LearningGroupSerializer(serializers.ModelSerializer):
    city = serializers.SlugRelatedField(slug_field='slug', queryset=City.objects.all())
    member_count = serializers.IntegerField(source='enrollments.count', read_only=True)
    study_join_code = serializers.CharField(source='study.join_code', read_only=True, default=None)
    # Set by the study team (research/conditions/{id}/groups/), not here.
    condition_label = serializers.CharField(source='condition.label', read_only=True, default=None)

    class Meta:
        model = LearningGroup
        fields = ['id', 'title', 'kind', 'city', 'join_code', 'is_open', 'expires_at', 'study',
                  'study_join_code', 'condition', 'condition_label', 'member_count', 'created_at']
        read_only_fields = ['join_code', 'condition', 'created_at']

    def update(self, instance, validated_data):
        if 'study' in validated_data and validated_data['study'] != instance.study:
            validated_data['condition'] = None  # an arm belongs to one study
        return super().update(instance, validated_data)


class GroupMemberSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source='user.id', read_only=True)
    email = serializers.EmailField(source='user.email', read_only=True)
    name = serializers.SerializerMethodField()

    class Meta:
        model = Enrollment
        fields = ['user_id', 'email', 'name', 'joined_at']

    def get_name(self, obj):
        return (obj.user.get_full_name() or '').strip() or obj.user.email


class AssignmentSerializer(serializers.ModelSerializer):
    lesson_title = serializers.CharField(source='lesson.title', read_only=True)
    lesson_city = serializers.CharField(source='lesson.city.slug', read_only=True)
    group_title = serializers.CharField(source='group.title', read_only=True)
    is_open = serializers.SerializerMethodField()

    class Meta:
        model = Assignment
        fields = ['id', 'group', 'group_title', 'lesson', 'lesson_title', 'lesson_city', 'opens_at', 'due_at',
                  'max_attempts', 'is_open', 'created_at']
        read_only_fields = ['created_at']

    def get_is_open(self, obj):
        return obj.is_open()

    def validate(self, attrs):
        # An assignment is a (group, lesson) pair: re-pointing either on update
        # bypassed the create-time checks (another teacher's group, a private
        # plan). Create a new assignment instead.
        if self.instance is not None:
            for field in ('group', 'lesson'):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field: 'Cannot be changed; create a new assignment.'})
        opens = attrs.get('opens_at', getattr(self.instance, 'opens_at', None))
        due = attrs.get('due_at', getattr(self.instance, 'due_at', None))
        if opens and due and due <= opens:
            raise serializers.ValidationError({'due_at': 'Must be after the opening date.'})
        return attrs


class AttemptSerializer(serializers.ModelSerializer):
    lesson_title = serializers.CharField(source='lesson.title', read_only=True)

    class Meta:
        model = Attempt
        fields = ['id', 'lesson', 'lesson_title', 'assignment', 'status', 'completed_activities', 'score',
                  'max_score', 'pending_review', 'started_at', 'completed_at']
        read_only_fields = ['status', 'completed_activities', 'score', 'max_score', 'pending_review',
                            'started_at', 'completed_at']


class QuestionAnswerSerializer(serializers.ModelSerializer):
    """What the learner sees after answering: correctness + the author's
    feedback (formative), never the answer key itself."""

    feedback = serializers.CharField(source='question.feedback', read_only=True)

    class Meta:
        model = QuestionAnswer
        fields = ['question', 'response', 'is_correct', 'points_awarded', 'feedback', 'teacher_feedback',
                  'answered_at']


class TeacherAnswerSerializer(serializers.ModelSerializer):
    prompt = serializers.CharField(source='question.prompt', read_only=True)
    question_type = serializers.CharField(source='question.question_type', read_only=True)
    max_points = serializers.IntegerField(source='question.points', read_only=True)
    response_display = serializers.SerializerMethodField()

    class Meta:
        model = QuestionAnswer
        fields = ['id', 'attempt', 'question', 'prompt', 'question_type', 'response', 'response_display',
                  'is_correct', 'points_awarded', 'max_points', 'teacher_feedback', 'answered_at']

    def get_response_display(self, obj):
        """Choice answers as the option text the learner saw, not its id."""
        labels = {str(c.get('id')): c.get('text') for c in obj.question.choices or [] if isinstance(c, dict)}
        if isinstance(obj.response, list):
            return ', '.join(str(labels.get(str(v), v)) for v in obj.response)
        return str(labels.get(str(obj.response), obj.response if obj.response is not None else ''))
