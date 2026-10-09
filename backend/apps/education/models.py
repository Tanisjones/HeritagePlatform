"""
Education app models for IEEE LOM (Learning Object Metadata) support.

This module implements the IEEE 1484.12.1 Learning Object Metadata standard
to support educational use of heritage items.
"""

import re
import uuid
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.conf import settings

from apps.heritage.licensing import DEFAULT_AUTHORED_LICENSE, LICENSE_CHOICES


# ISO-8601 duration, e.g. "PT30M", "PT1H30M", "P1DT2H". Must contain at least
# one component. Blank is allowed by the field (blank=True), so we only validate
# non-empty values.
_ISO8601_DURATION_RE = re.compile(
    r'^P(?!$)(\d+Y)?(\d+M)?(\d+W)?(\d+D)?(T(?!$)(\d+H)?(\d+M)?(\d+S)?)?$'
)


def validate_iso8601_duration(value):
    if value in (None, ''):
        return
    if not _ISO8601_DURATION_RE.match(value):
        raise ValidationError(
            _('%(value)s is not a valid ISO-8601 duration (e.g. "PT30M").'),
            params={'value': value},
        )


class LOMGeneral(models.Model):
    """
    IEEE LOM General category - General information about the learning object.
    Maps to LOM section 1.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    heritage_item = models.OneToOneField(
        'heritage.HeritageItem',
        on_delete=models.CASCADE,
        related_name='lom_general'
    )

    # 1.2 Title
    title = models.CharField(
        _('title'),
        max_length=500,
        help_text=_('Name given to this learning object')
    )

    # 1.3 Language (primary language of the learning object)
    language = models.CharField(
        _('language'),
        max_length=10,
        default='es',
        choices=[
            ('es', _('Spanish')),
            ('en', _('English')),
            ('qu', _('Quechua')),
        ],
        help_text=_('Primary language of the learning object')
    )

    # 1.4 Description
    description = models.TextField(
        _('description'),
        help_text=_('Description of the content of this learning object')
    )

    # 1.5 Keywords
    keywords = models.TextField(
        _('keywords'),
        blank=True,
        help_text=_('Keywords or phrases describing the topic (comma-separated)')
    )

    # 1.6 Coverage (temporal/spatial characteristics)
    coverage = models.TextField(
        _('coverage'),
        blank=True,
        help_text=_('Time, culture, geography or region to which this learning object applies')
    )

    # 1.7 Structure (organizational structure)
    structure = models.CharField(
        _('structure'),
        max_length=20,
        default='atomic',
        choices=[
            ('atomic', _('Atomic - indivisible object')),
            ('collection', _('Collection - set of objects')),
            ('networked', _('Networked - connected objects')),
            ('hierarchical', _('Hierarchical - tree structure')),
            ('linear', _('Linear - ordered sequence')),
        ],
        help_text=_('Underlying organizational structure')
    )

    # 1.8 Aggregation Level
    aggregation_level = models.IntegerField(
        _('aggregation level'),
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(4)],
        choices=[
            (1, _('Level 1 - Raw media/fragment')),
            (2, _('Level 2 - Lesson/unit')),
            (3, _('Level 3 - Course/module')),
            (4, _('Level 4 - Program/curriculum')),
        ],
        help_text=_('Functional granularity of this learning object')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('LOM General Metadata')
        verbose_name_plural = _('LOM General Metadata')

    def __str__(self):
        return f"LOM General: {self.title}"


class LOMLifeCycle(models.Model):
    """
    IEEE LOM Life Cycle category - History and current state.
    Maps to LOM section 2.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lom_general = models.OneToOneField(
        LOMGeneral,
        on_delete=models.CASCADE,
        related_name='lifecycle'
    )

    # 2.1 Version
    version = models.CharField(
        _('version'),
        max_length=50,
        blank=True,
        help_text=_('Edition of this learning object')
    )

    # 2.2 Status
    status = models.CharField(
        _('status'),
        max_length=20,
        default='draft',
        choices=[
            ('draft', _('Draft')),
            ('final', _('Final')),
            ('revised', _('Revised')),
            ('unavailable', _('Unavailable')),
        ],
        help_text=_('Completion status or condition')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('LOM Life Cycle')
        verbose_name_plural = _('LOM Life Cycles')

    def __str__(self):
        return f"LOM Life Cycle: {self.lom_general.title} v{self.version}"


class LOMContributor(models.Model):
    """
    IEEE LOM Contributor - People or organizations that contributed to the lifecycle.
    Maps to LOM section 2.3.
    """
    ROLE_CHOICES = [
        ('author', _('Author')),
        ('publisher', _('Publisher')),
        ('unknown', _('Unknown')),
        ('initiator', _('Initiator')),
        ('terminator', _('Terminator')),
        ('validator', _('Validator')),
        ('editor', _('Editor')),
        ('graphical_designer', _('Graphical Designer')),
        ('technical_implementer', _('Technical Implementer')),
        ('content_provider', _('Content Provider')),
        ('technical_validator', _('Technical Validator')),
        ('educational_validator', _('Educational Validator')),
        ('script_writer', _('Script Writer')),
        ('instructional_designer', _('Instructional Designer')),
        ('subject_matter_expert', _('Subject Matter Expert')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lifecycle = models.ForeignKey(
        LOMLifeCycle,
        on_delete=models.CASCADE,
        related_name='contributors'
    )

    role = models.CharField(
        _('role'),
        max_length=30,
        choices=ROLE_CHOICES,
        help_text=_('Kind of contribution')
    )

    entity = models.CharField(
        _('entity'),
        max_length=200,
        help_text=_('Name of contributing person or organization')
    )

    date = models.DateField(
        _('date'),
        null=True,
        blank=True,
        help_text=_('Date of contribution')
    )

    class Meta:
        verbose_name = _('LOM Contributor')
        verbose_name_plural = _('LOM Contributors')

    def __str__(self):
        return f"{self.get_role_display()}: {self.entity}"


class LOMEducational(models.Model):
    """
    IEEE LOM Educational category - Educational/pedagogic characteristics.
    Maps to LOM section 5.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lom_general = models.OneToOneField(
        LOMGeneral,
        on_delete=models.CASCADE,
        related_name='educational'
    )

    # 5.1 Interactivity Type
    interactivity_type = models.CharField(
        _('interactivity type'),
        max_length=20,
        default='expositive',
        choices=[
            ('active', _('Active - learning by doing')),
            ('expositive', _('Expositive - learning by reading/watching')),
            ('mixed', _('Mixed - combination')),
        ],
        help_text=_('Type of interactivity supported')
    )

    # 5.2 Learning Resource Type
    learning_resource_type = models.CharField(
        _('learning resource type'),
        max_length=30,
        default='narrative_text',
        choices=[
            ('image', _('Image')),
            ('audio', _('Audio')),
            ('video', _('Video')),
            ('document', _('Document')),
            ('exercise', _('Exercise')),
            ('simulation', _('Simulation')),
            ('questionnaire', _('Questionnaire')),
            ('diagram', _('Diagram')),
            ('figure', _('Figure')),
            ('graph', _('Graph')),
            ('index', _('Index')),
            ('slide', _('Slide')),
            ('table', _('Table')),
            ('narrative_text', _('Narrative Text')),
            ('exam', _('Exam')),
            ('experiment', _('Experiment')),
            ('problem_statement', _('Problem Statement')),
            ('self_assessment', _('Self Assessment')),
            ('lecture', _('Lecture')),
        ],
        help_text=_('Specific kind of learning object')
    )

    # 5.3 Interactivity Level
    interactivity_level = models.CharField(
        _('interactivity level'),
        max_length=20,
        default='medium',
        choices=[
            ('very_low', _('Very Low')),
            ('low', _('Low')),
            ('medium', _('Medium')),
            ('high', _('High')),
            ('very_high', _('Very High')),
        ],
        help_text=_('Degree of interactivity')
    )

    # 5.4 Semantic Density
    semantic_density = models.CharField(
        _('semantic density'),
        max_length=20,
        default='medium',
        choices=[
            ('very_low', _('Very Low')),
            ('low', _('Low')),
            ('medium', _('Medium')),
            ('high', _('High')),
            ('very_high', _('Very High')),
        ],
        help_text=_('Subjective measure of learning object usefulness')
    )

    # 5.5 Intended End User Role
    intended_end_user_role = models.CharField(
        _('intended end user role'),
        max_length=20,
        default='learner',
        choices=[
            ('teacher', _('Teacher')),
            ('author', _('Author')),
            ('learner', _('Learner')),
            ('manager', _('Manager')),
        ],
        help_text=_('Principal user(s) for which this learning object was designed')
    )

    # 5.6 Context
    context = models.CharField(
        _('context'),
        max_length=30,
        default='other',
        choices=[
            ('school', _('School - Primary/Secondary Education')),
            ('higher_education', _('Higher Education - University')),
            ('training', _('Training - Professional Development')),
            ('other', _('Other')),
        ],
        help_text=_('Principal environment within which learning is intended to occur')
    )

    # 5.7 Typical Age Range
    typical_age_range = models.CharField(
        _('typical age range'),
        max_length=50,
        blank=True,
        help_text=_('Age of the typical intended user (e.g., "7-9", "18+")')
    )

    # 5.8 Difficulty
    difficulty = models.CharField(
        _('difficulty'),
        max_length=20,
        default='medium',
        choices=[
            ('very_easy', _('Very Easy')),
            ('easy', _('Easy')),
            ('medium', _('Medium')),
            ('difficult', _('Difficult')),
            ('very_difficult', _('Very Difficult')),
        ],
        help_text=_('How hard it is to work through this learning object')
    )

    # 5.9 Typical Learning Time (ISO-8601 duration, e.g. "PT30M")
    typical_learning_time = models.CharField(
        _('typical learning time'),
        max_length=50,
        blank=True,
        validators=[validate_iso8601_duration],
        help_text=_('Approximate time it takes to work with this learning object (ISO-8601, e.g. "PT30M")')
    )

    # 5.10 Description
    description = models.TextField(
        _('description'),
        blank=True,
        help_text=_('Comments on how this learning object is to be used')
    )

    # --- First-class pedagogical fields (Riobamba extension to LOM §5) ---
    # These make the "how to reuse this for teaching" intent editable in the UI
    # rather than buried in free-text classification taxons.

    learning_objectives = models.JSONField(
        _('learning objectives'),
        default=list,
        blank=True,
        help_text=_('List of learning objectives (what a learner should achieve)')
    )

    prerequisites = models.TextField(
        _('prerequisites'),
        blank=True,
        help_text=_('Prior knowledge or resources needed before using this object')
    )

    competencies = models.TextField(
        _('competencies'),
        blank=True,
        help_text=_('Competencies or skills this resource helps develop')
    )

    pedagogical_approach = models.CharField(
        _('pedagogical approach'),
        max_length=30,
        blank=True,
        choices=[
            ('expository', _('Expository')),
            ('inquiry', _('Inquiry-based')),
            ('constructivist', _('Constructivist')),
            ('project_based', _('Project-based')),
            ('collaborative', _('Collaborative')),
            ('gamified', _('Gamified')),
        ],
        help_text=_('Suggested teaching strategy for this resource')
    )

    curriculum_alignment = models.CharField(
        _('curriculum alignment'),
        max_length=300,
        blank=True,
        help_text=_('National-curriculum alignment (level / grade / subject)')
    )

    suggested_activities = models.TextField(
        _('suggested activities'),
        blank=True,
        help_text=_('Suggested classroom activities / reuse guidance for educators')
    )

    # 5.11 Language (languages the learner is expected to understand)
    language = models.CharField(
        _('language'),
        max_length=10,
        default='es',
        choices=[
            ('es', _('Spanish')),
            ('en', _('English')),
            ('qu', _('Quechua')),
        ],
        help_text=_('Human language of the intended user')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('LOM Educational Metadata')
        verbose_name_plural = _('LOM Educational Metadata')

    def __str__(self):
        return f"LOM Educational: {self.lom_general.title}"


class LOMRights(models.Model):
    """
    IEEE LOM Rights category - Intellectual property rights and conditions of use.
    Maps to LOM section 6.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lom_general = models.OneToOneField(
        LOMGeneral,
        on_delete=models.CASCADE,
        related_name='rights'
    )

    # 6.1 Cost
    cost = models.BooleanField(
        _('cost'),
        default=False,
        help_text=_('Whether use of this learning object requires payment')
    )

    # 6.2 Copyright and Other Restrictions
    copyright_and_other_restrictions = models.BooleanField(
        _('copyright and other restrictions'),
        default=True,
        help_text=_('Whether copyright or other restrictions apply')
    )

    # 6.3 Description
    description = models.TextField(
        _('description'),
        blank=True,
        help_text=_('Comments on the conditions of use of this learning object')
    )

    # Structured licence (exported into 6.3 as a rights statement). Free-text
    # `description` alone can't tell an open resource from a closed one.
    license = models.CharField(
        _('license'), max_length=30, choices=LICENSE_CHOICES, blank=True,
        help_text=_('Empty = not specified (not reusable as an open resource)'),
    )
    attribution = models.CharField(
        _('attribution'), max_length=300, blank=True,
        help_text=_('Author / rights holder to credit'),
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('LOM Rights')
        verbose_name_plural = _('LOM Rights')

    def __str__(self):
        return f"LOM Rights: {self.lom_general.title}"


class LOMClassification(models.Model):
    """
    IEEE LOM Classification category - Where this learning object falls within a classification system.
    Maps to LOM section 9.
    """
    PURPOSE_CHOICES = [
        ('discipline', _('Discipline - Disciplinary taxonomy')),
        ('idea', _('Idea - Idea taxonomy')),
        ('prerequisite', _('Prerequisite - Prerequisites')),
        ('educational_objective', _('Educational Objective - Learning objectives')),
        ('accessibility_restrictions', _('Accessibility Restrictions - Access limitations')),
        ('educational_level', _('Educational Level - Grade level')),
        ('skill_level', _('Skill Level - Skill requirements')),
        ('security_level', _('Security Level - Security classification')),
        ('competency', _('Competency - Competencies addressed')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lom_general = models.ForeignKey(
        LOMGeneral,
        on_delete=models.CASCADE,
        related_name='classifications'
    )

    # 9.1 Purpose
    purpose = models.CharField(
        _('purpose'),
        max_length=40,
        choices=PURPOSE_CHOICES,
        help_text=_('Characteristic described by this classification')
    )

    # 9.2 Taxon Path (simplified as single fields)
    taxon_source = models.CharField(
        _('taxon source'),
        max_length=200,
        help_text=_('Name of the classification system')
    )

    taxon_id = models.CharField(
        _('taxon id'),
        max_length=100,
        blank=True,
        help_text=_('Identifier of the taxon')
    )

    taxon_entry = models.CharField(
        _('taxon entry'),
        max_length=500,
        help_text=_('Label of the taxon')
    )

    # 9.3 Description
    description = models.TextField(
        _('description'),
        blank=True,
        help_text=_('Description of the learning object relative to its classification')
    )

    # 9.4 Keywords
    keywords = models.TextField(
        _('keywords'),
        blank=True,
        help_text=_('Keywords describing the classification (comma-separated)')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('LOM Classification')
        verbose_name_plural = _('LOM Classifications')

    def __str__(self):
        return f"{self.get_purpose_display()}: {self.taxon_entry}"


class LOMRelation(models.Model):
    """
    IEEE LOM Relation category - Relationships between learning objects.
    Maps to LOM section 7.

    This implementation supports relations to:
    - another HeritageItem (CDO)
    - a MediaFile (e.g., two images of the same element)
    - an external URL
    """

    KIND_CHOICES = [
        ('is_part_of', _('Is part of')),
        ('has_part', _('Has part')),
        ('is_version_of', _('Is version of')),
        ('has_version', _('Has version')),
        ('is_format_of', _('Is format of')),
        ('has_format', _('Has format')),
        ('references', _('References')),
        ('is_referenced_by', _('Is referenced by')),
        ('is_similar_to', _('Is similar to')),
        ('requires', _('Requires')),
        ('is_required_by', _('Is required by')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lom_general = models.ForeignKey(
        LOMGeneral,
        on_delete=models.CASCADE,
        related_name='relations',
        verbose_name=_('LOM general')
    )

    kind = models.CharField(
        _('kind'),
        max_length=40,
        choices=KIND_CHOICES,
        help_text=_('Type of relationship')
    )

    target_heritage_item = models.ForeignKey(
        'heritage.HeritageItem',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lom_relations_targeting_item',
        verbose_name=_('target heritage item')
    )

    target_media_file = models.ForeignKey(
        'heritage.MediaFile',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lom_relations_targeting_media',
        verbose_name=_('target media file')
    )

    target_url = models.URLField(
        _('target URL'),
        blank=True,
        help_text=_('External relation target')
    )

    description = models.TextField(_('description'), blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('LOM Relation')
        verbose_name_plural = _('LOM Relations')
        ordering = ['-updated_at']

    def clean(self):
        super().clean()
        targets = [
            bool(self.target_heritage_item_id),
            bool(self.target_media_file_id),
            bool(self.target_url),
        ]
        if sum(1 for t in targets if t) != 1:
            raise ValidationError(
                _('Exactly one target must be set: heritage item, media file, or URL.')
            )

    def __str__(self):
        target = (
            self.target_heritage_item
            or self.target_media_file
            or self.target_url
            or '—'
        )
        return f"{self.lom_general.title} {self.get_kind_display()} {target}"


class AssessmentQuestion(models.Model):
    """
    A single assessment/quiz question attached to a learning object.

    The LOM schema advertises quiz/exam/self_assessment/questionnaire resource
    types (see LOMEducational.learning_resource_type) but has no place to author
    the actual questions. This model fills that gap and feeds the QTI 2.1 export.
    Maps loosely to an IMS QTI ``assessmentItem``.
    """
    QUESTION_TYPE_CHOICES = [
        ('single_choice', _('Single choice')),
        ('multiple_choice', _('Multiple choice')),
        ('true_false', _('True/False')),
        ('short_answer', _('Short answer')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lom_general = models.ForeignKey(
        LOMGeneral,
        on_delete=models.CASCADE,
        related_name='questions',
        verbose_name=_('LOM general')
    )

    order = models.IntegerField(
        _('order'),
        default=0,
        help_text=_('Display order of this question within the assessment')
    )

    question_type = models.CharField(
        _('question type'),
        max_length=20,
        default='single_choice',
        choices=QUESTION_TYPE_CHOICES,
        help_text=_('Kind of question / interaction')
    )

    prompt = models.TextField(
        _('prompt'),
        help_text=_('The question text presented to the learner')
    )

    # For choice questions: list of {"id": str, "text": str, "correct": bool}.
    choices = models.JSONField(
        _('choices'),
        default=list,
        blank=True,
        help_text=_('Answer options for choice questions (list of {id, text, correct})')
    )

    # For short_answer / true_false: the expected answer.
    correct_response = models.TextField(
        _('correct response'),
        blank=True,
        help_text=_('Expected answer for short-answer / true-false questions')
    )

    feedback = models.TextField(
        _('feedback'),
        blank=True,
        help_text=_('Feedback shown to the learner after answering')
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('Assessment Question')
        verbose_name_plural = _('Assessment Questions')
        ordering = ['order']

    def __str__(self):
        return f"{self.get_question_type_display()}: {self.prompt[:60]}"


class ResourceType(models.Model):
    """
    Type of educational resource (e.g., lesson plan, article, video).
    """
    name = models.CharField(_('name'), max_length=100, unique=True)
    slug = models.SlugField(_('slug'), max_length=100, unique=True)

    class Meta:
        verbose_name = _('resource type')
        verbose_name_plural = _('resource types')

    def __str__(self):
        return self.name

class ResourceCategory(models.Model):
    """
    Category for educational resources (e.g., History, Art, Architecture).
    """
    name = models.CharField(_('name'), max_length=100, unique=True)
    slug = models.SlugField(_('slug'), max_length=100, unique=True)

    class Meta:
        verbose_name = _('resource category')
        verbose_name_plural = _('resource categories')

    def __str__(self):
        return self.name

class EducationalResource(models.Model):
    """
    A standalone educational resource, such as a lesson plan, article, or video.
    """
    title = models.CharField(_('title'), max_length=200)
    description = models.TextField(_('description'))
    resource_type = models.ForeignKey(
        ResourceType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='resources',
        verbose_name=_('resource type')
    )
    category = models.ForeignKey(
        ResourceCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='resources',
        verbose_name=_('category')
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='educational_resources',
        verbose_name=_('author')
    )
    content = models.TextField(_('content'))
    license = models.CharField(
        _('license'), max_length=30, choices=LICENSE_CHOICES, default=DEFAULT_AUTHORED_LICENSE, blank=True,
    )
    city = models.ForeignKey(
        'cities.City',
        on_delete=models.PROTECT,
        related_name='educational_resources',
        verbose_name=_('city'),
    )
    related_heritage_items = models.ManyToManyField(
        'heritage.HeritageItem',
        blank=True,
        related_name='educational_resources',
        verbose_name=_('related heritage items')
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('educational resource')
        verbose_name_plural = _('educational resources')
        ordering = ['-created_at']

    def __str__(self):
        return self.title


# --- Pedagogical authoring: structured Lesson Plans (see IMPROVEMENT_PLAN_V2 · Pilar P) ---

PEDAGOGICAL_APPROACH_CHOICES = [
    ('expository', _('Expository')),
    ('inquiry', _('Inquiry-based')),
    ('constructivist', _('Constructivist')),
    ('project_based', _('Project-based')),
    ('collaborative', _('Collaborative')),
    ('gamified', _('Gamified')),
]


class LessonPlan(models.Model):
    """
    A teacher-authored, structured lesson that SEQUENCES existing content
    (heritage items, routes, resources, quizzes) into ordered activities with
    objectives and (optionally) assessment. The composition layer the LOM
    metadata never provided.
    """

    STATUS_DRAFT = 'draft'
    STATUS_REVIEW = 'review'
    STATUS_PUBLISHED = 'published'
    STATUS_ARCHIVED = 'archived'
    STATUS_CHOICES = [
        (STATUS_DRAFT, _('Draft')),
        (STATUS_REVIEW, _('In review')),
        (STATUS_PUBLISHED, _('Published')),
        (STATUS_ARCHIVED, _('Archived')),
    ]

    VISIBILITY_PRIVATE = 'private'
    VISIBILITY_UNLISTED = 'unlisted'
    VISIBILITY_PUBLIC = 'public'
    VISIBILITY_CHOICES = [
        (VISIBILITY_PRIVATE, _('Private')),
        (VISIBILITY_UNLISTED, _('Unlisted')),
        (VISIBILITY_PUBLIC, _('Public')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(_('title'), max_length=200)
    summary = models.TextField(_('summary'), blank=True)
    objectives = models.JSONField(_('learning objectives'), default=list, blank=True)
    subject = models.CharField(_('subject'), max_length=120, blank=True)
    grade_level = models.CharField(_('grade level'), max_length=120, blank=True)
    audience = models.CharField(
        _('audience'),
        max_length=20,
        blank=True,
        choices=[
            ('teacher', _('Teacher')),
            ('author', _('Author')),
            ('learner', _('Learner')),
            ('manager', _('Manager')),
        ],
    )
    curriculum_alignment = models.CharField(_('curriculum alignment'), max_length=300, blank=True)
    pedagogical_approach = models.CharField(
        _('pedagogical approach'), max_length=30, blank=True, choices=PEDAGOGICAL_APPROACH_CHOICES
    )
    estimated_total_minutes = models.IntegerField(_('estimated total minutes'), null=True, blank=True)
    license = models.CharField(
        _('license'), max_length=30, choices=LICENSE_CHOICES, default=DEFAULT_AUTHORED_LICENSE, blank=True,
    )
    # Provenance: drafted with the AI unit designer (V3 D5).
    ai_assisted = models.BooleanField(_('AI-assisted'), default=False)
    # Stable identity of a plan created by ``seed_education`` (``<city>:<key>``);
    # blank for every user-authored plan. The seeder only updates plans that
    # carry their key AND belong to the seed author.
    seed_key = models.CharField(_('seed key'), max_length=100, blank=True, default='', db_index=True,
                                editable=False)
    status = models.CharField(_('status'), max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    visibility = models.CharField(
        _('visibility'), max_length=20, choices=VISIBILITY_CHOICES, default=VISIBILITY_PRIVATE
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lesson_plans',
        verbose_name=_('author'),
    )
    related_route = models.ForeignKey(
        'routes.HeritageRoute',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lesson_plans',
        verbose_name=_('related route'),
    )
    city = models.ForeignKey(
        'cities.City',
        on_delete=models.PROTECT,
        related_name='lesson_plans',
        verbose_name=_('city'),
    )
    # P.6: curated curriculum standards this plan aligns to (beyond the free-text
    # curriculum_alignment). Optional.
    standards = models.ManyToManyField(
        'CurriculumStandard', blank=True, related_name='lesson_plans',
        verbose_name=_('curriculum standards'),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('lesson plan')
        verbose_name_plural = _('lesson plans')
        ordering = ['-updated_at']
        indexes = [
            models.Index(fields=['city', 'status']),
        ]

    def __str__(self):
        return self.title


class LessonActivity(models.Model):
    """One ordered step of a LessonPlan. Optionally binds a piece of existing
    content (heritage item / route / educational resource / a LOM object that
    carries a quiz) so the lesson reuses the catalogue instead of duplicating it.
    """

    ACTIVITY_TYPE_CHOICES = [
        ('hook', _('Hook / engage')),
        ('explore', _('Explore')),
        ('explain', _('Explain')),
        ('practice', _('Practice')),
        ('assess', _('Assess')),
        ('reflect', _('Reflect')),
    ]

    # What the learner DOES in this step (the player renders each kind); the
    # activity_type above is its place in the pedagogical arc.
    KIND_CONTENT = 'content'
    KIND_QUIZ = 'quiz'
    KIND_FIELD_TASK = 'field_task'
    KIND_DISCUSSION = 'discussion'
    KIND_CHOICES = [
        (KIND_CONTENT, _('Read / watch / explore content')),
        (KIND_QUIZ, _('Quiz')),
        (KIND_FIELD_TASK, _('Field task (collect evidence on site)')),
        (KIND_DISCUSSION, _('Discussion / reflection')),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lesson = models.ForeignKey(
        LessonPlan, on_delete=models.CASCADE, related_name='activities', verbose_name=_('lesson')
    )
    order = models.IntegerField(_('order'), default=0)
    title = models.CharField(_('title'), max_length=200)
    activity_type = models.CharField(
        _('activity type'), max_length=20, choices=ACTIVITY_TYPE_CHOICES, default='explore'
    )
    kind = models.CharField(_('kind'), max_length=20, choices=KIND_CHOICES, default=KIND_CONTENT)
    instructions = models.TextField(_('instructions'), blank=True)  # sanitized HTML (see serializer)
    duration_minutes = models.IntegerField(_('duration (minutes)'), null=True, blank=True)
    materials = models.TextField(_('materials'), blank=True)

    # Optional bound content — at most a handful set; all nullable.
    heritage_item = models.ForeignKey(
        'heritage.HeritageItem', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name=_('heritage item'),
    )
    route = models.ForeignKey(
        'routes.HeritageRoute', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name=_('route'),
    )
    educational_resource = models.ForeignKey(
        EducationalResource, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name=_('educational resource'),
    )
    lom_general = models.ForeignKey(
        LOMGeneral, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name=_('quiz (LOM object)'),
    )
    # Field tasks can feed a research observation campaign: the evidence a
    # learner collects on site lands in the study (with its consent rules).
    campaign = models.ForeignKey(
        'research.Campaign', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='lesson_activities', verbose_name=_('observation campaign'),
    )
    # A live data visualization (Fase 3: data stories become units).
    visualization = models.ForeignKey(
        'inquiry.Visualization', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='lesson_activities', verbose_name=_('visualization'),
    )

    class Meta:
        verbose_name = _('lesson activity')
        verbose_name_plural = _('lesson activities')
        ordering = ['order']
        constraints = [
            models.UniqueConstraint(fields=['lesson', 'order'], name='unique_activity_order_per_lesson'),
        ]

    def __str__(self):
        return f"{self.order}. {self.title}"


class ActivityQuestion(models.Model):
    """A quiz question OWNED by one lesson activity. Questions bound from a
    heritage item's bank (AssessmentQuestion) are copied in, so a teacher
    editing their quiz never rewrites the shared answer key."""

    QUESTION_TYPE_CHOICES = AssessmentQuestion.QUESTION_TYPE_CHOICES

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    activity = models.ForeignKey(LessonActivity, on_delete=models.CASCADE, related_name='questions')
    order = models.IntegerField(_('order'), default=0)
    question_type = models.CharField(
        _('question type'), max_length=20, choices=QUESTION_TYPE_CHOICES, default='single_choice',
    )
    prompt = models.TextField(_('prompt'))
    # Choice questions: [{"id", "text", "correct"}]; others use correct_response.
    choices = models.JSONField(_('choices'), default=list, blank=True)
    correct_response = models.TextField(_('correct response'), blank=True)
    feedback = models.TextField(_('feedback'), blank=True)
    points = models.PositiveIntegerField(_('points'), default=1)
    source_question = models.ForeignKey(
        AssessmentQuestion, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text=_('Bank question this was copied from, if any'),
    )
    ai_generated = models.BooleanField(_('AI-generated'), default=False)

    class Meta:
        ordering = ['activity', 'order']

    def __str__(self):
        return self.prompt[:60]

    @property
    def auto_gradable(self):
        return self.question_type != 'short_answer' or bool(self.correct_response.strip())

    def grade(self, response):
        """(is_correct or None when it needs a human, normalised response)."""
        if self.question_type == 'multiple_choice':
            given = sorted({str(v) for v in (response or [])}) if isinstance(response, list) else None
            expected = sorted(str(c.get('id')) for c in self.choices if c.get('correct'))
            return (given == expected if given is not None else False), given
        if self.question_type == 'single_choice':
            expected = next((str(c.get('id')) for c in self.choices if c.get('correct')), None)
            return str(response) == expected, str(response)
        if self.question_type == 'true_false':
            value = str(response).strip().lower()
            return value == self.correct_response.strip().lower(), value
        # short answer: exact (case/space-insensitive) match when an expected
        # answer exists; otherwise the teacher grades it.
        text = str(response or '').strip()
        if not self.correct_response.strip():
            return None, text
        return ' '.join(text.lower().split()) == ' '.join(self.correct_response.lower().split()), text


class CurriculumStandard(models.Model):
    """A curated curriculum standard/competency (P.6).

    Seeded from the Ecuadorian national curriculum so lesson plans can align to a
    governed catalog instead of only free text. `code` is the official identifier
    (e.g. "CS.4.1.1"); `subject`/`grade_level` scope it; `description` is the
    competency text (translatable, es-first).

    Standards are scoped per (country, framework) so several national curricula
    can coexist on the multi-city platform; codes only need to be unique within
    their framework.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(_('code'), max_length=40)
    country = models.CharField(
        _('country code'),
        max_length=2,
        default='EC',
        help_text=_('ISO 3166-1 alpha-2 country the framework belongs to'),
    )
    framework = models.CharField(
        _('framework'),
        max_length=80,
        default='MinEduc',
        help_text=_('Curriculum framework/authority, e.g. MinEduc'),
    )
    subject = models.CharField(_('subject'), max_length=120, blank=True)
    grade_level = models.CharField(_('grade level'), max_length=60, blank=True)
    description = models.TextField(_('description'))
    order = models.IntegerField(_('order'), default=0)

    class Meta:
        verbose_name = _('curriculum standard')
        verbose_name_plural = _('curriculum standards')
        ordering = ['subject', 'grade_level', 'code']
        constraints = [
            models.UniqueConstraint(
                fields=['country', 'framework', 'code'],
                name='unique_standard_per_framework',
            ),
        ]

    def __str__(self):
        return f"{self.code} — {self.subject}"


class Rubric(models.Model):
    """Assessment rubric attached to a lesson plan (P.6).

    A rubric is a small set of ordered criteria, each scored on a max points scale
    with descriptive levels. Reused across a plan's assess activities.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lesson = models.ForeignKey(
        LessonPlan, on_delete=models.CASCADE, related_name='rubrics', verbose_name=_('lesson plan')
    )
    title = models.CharField(_('title'), max_length=200)
    description = models.TextField(_('description'), blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('rubric')
        verbose_name_plural = _('rubrics')
        ordering = ['created_at']

    def __str__(self):
        return self.title


class RubricCriterion(models.Model):
    """One ordered criterion of a Rubric: a label, a max-points value, and
    free-text level descriptors (JSON list of {level, points, descriptor})."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rubric = models.ForeignKey(
        Rubric, on_delete=models.CASCADE, related_name='criteria', verbose_name=_('rubric')
    )
    order = models.IntegerField(_('order'), default=0)
    label = models.CharField(_('label'), max_length=200)
    max_points = models.IntegerField(_('max points'), default=4)
    # [{ "level": "Excelente", "points": 4, "descriptor": "..." }, ...]
    levels = models.JSONField(_('levels'), default=list, blank=True)

    class Meta:
        verbose_name = _('rubric criterion')
        verbose_name_plural = _('rubric criteria')
        ordering = ['order']
        constraints = [
            models.UniqueConstraint(fields=['rubric', 'order'], name='unique_criterion_order_per_rubric'),
        ]

    def __str__(self):
        return self.label
