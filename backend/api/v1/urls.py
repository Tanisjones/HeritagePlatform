from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from apps.users.views import UserViewSet, UserRoleViewSet
from apps.cities.views import CityViewSet
from apps.heritage.views import (
    HeritageCategoryViewSet, HeritageTypeViewSet, ParishViewSet,
    MediaFileViewSet, HeritageItemViewSet, HeritageRelationViewSet,
    ContributionViewSet, AnnotationViewSet
)
from apps.education.views import (
    LOMGeneralViewSet, LOMLifeCycleViewSet, LOMContributorViewSet,
    LOMEducationalViewSet, LOMRightsViewSet, LOMClassificationViewSet,
    EducationalResourceViewSet, ResourceTypeViewSet, ResourceCategoryViewSet,
    LOMPackageViewSet,
    LOMRelationViewSet,
    AssessmentQuestionViewSet,
    SCORMPackageViewSet,
    RoutePackageViewSet,
    CollectionPackageViewSet,
    LessonPlanViewSet, LessonActivityViewSet,
    CurriculumStandardViewSet,
    RubricViewSet,
)
from apps.moderation.views import ModerationViewSet, ReviewChecklistViewSet, ContributionFlagViewSet
from apps.routes.views import RouteViewSet, UserRouteProgressViewSet, RouteThemeViewSet
from apps.gamification import views as gamification_views
from apps.ai_services import views as ai_services_views
from apps.ai_services.assist_views import (
    ContributionDraftAssistView,
    ContributionMetadataAssistView,
    CuratorReviewAssistView,
    EducationalMetadataAssistView,
    RouteMetadataAssistView,
    TranslateAssistView,
    LessonPlanDraftAssistView,
)
from apps.ai_services.status_views import AIStatusView
from apps.ai_services.assistant_views import (
    AIJobViewSet, AskHeritageChatView, ContributionFromPhotoView, CurriculumAlignView, InterpretVisualizationView, ItemSummaryViewSet,
    QuizGenerateView, ResearchAssistView, UnitDesignerChatView,
    UnitDesignerCreateView,
)
from apps.ai_services.usage_views import (
    AIUsageSummaryView,
    AIUsageTimeseriesView,
    AIUsageRecentView,
)
from apps.notifications.views import NotificationTemplateViewSet, UserNotificationViewSet
from apps.contributions.views import MyContributionsViewSet
from apps.learning.views import (
    AssignmentViewSet, AttemptViewSet, GradeAnswerViewSet, LearningGroupViewSet, PlayViewSet,
)
from apps.users.legal import PrivacyNoticeView
from apps.inquiry.views import (
    CatalogueView as InquiryCatalogueView, DataStoryViewSet, PreviewView as InquiryPreviewView,
    ResearchQuestionViewSet, VisualizationViewSet,
)
from apps.research.views import (
    CampaignViewSet, ConsentFormViewSet, FieldEvidenceViewSet, InstrumentViewSet, LRSCredentialViewSet,
    StudyConditionViewSet,
    EvidenceFileView, OpenCampaignsView, ParticipationViewSet, StudyViewSet, XAPIAboutView, XAPIConsentView, XAPIStatementsView,
)

# Create router for automatic URL routing
router = DefaultRouter()

# Research & data collection (V3 Fase 1A)
router.register(r'research/studies', StudyViewSet, basename='research-study')
router.register(r'research/consent-forms', ConsentFormViewSet, basename='research-consent-form')
router.register(r'research/instruments', InstrumentViewSet, basename='research-instrument')
router.register(r'research/campaigns', CampaignViewSet, basename='research-campaign')
router.register(r'research/conditions', StudyConditionViewSet, basename='research-condition')

# Inquiry: questions, visualizations, data stories (V3 Fase 3)
router.register(r'inquiry/questions', ResearchQuestionViewSet, basename='inquiry-question')
router.register(r'inquiry/visualizations', VisualizationViewSet, basename='inquiry-visualization')
router.register(r'inquiry/stories', DataStoryViewSet, basename='inquiry-story')
router.register(r'research/evidence', FieldEvidenceViewSet, basename='research-evidence')
router.register(r'research/lrs-credentials', LRSCredentialViewSet, basename='research-lrs-credential')
router.register(r'research/participation', ParticipationViewSet, basename='research-participation')

# AI assistants (V3 Fase 2)
router.register(r'heritage-summaries', ItemSummaryViewSet, basename='heritage-summary')
router.register(r'ai/jobs', AIJobViewSet, basename='ai-job')

# Learners: groups, assignments, attempts (V3 Fase 1B)
router.register(r'learning/groups', LearningGroupViewSet, basename='learning-group')
router.register(r'learning/assignments', AssignmentViewSet, basename='learning-assignment')
router.register(r'learning/play', PlayViewSet, basename='learning-play')
router.register(r'learning/attempts', AttemptViewSet, basename='learning-attempt')
router.register(r'learning/answers', GradeAnswerViewSet, basename='learning-answer')

# User endpoints
router.register(r'users', UserViewSet, basename='user')
router.register(r'roles', UserRoleViewSet, basename='role')

# City endpoints (multi-city catalog; content scoping via ?city= / X-City)
router.register(r'cities', CityViewSet, basename='city')

# Heritage endpoints
router.register(r'categories', HeritageCategoryViewSet, basename='category')
router.register(r'types', HeritageTypeViewSet, basename='type')
router.register(r'parishes', ParishViewSet, basename='parish')
router.register(r'media', MediaFileViewSet, basename='media')
router.register(r'heritage-items', HeritageItemViewSet, basename='heritage-item')
router.register(r'contributions', ContributionViewSet, basename='contribution')
router.register(r'relations', HeritageRelationViewSet, basename='relation')
router.register(r'annotations', AnnotationViewSet, basename='annotation')

# Education/LOM endpoints
router.register(r'lom', LOMGeneralViewSet, basename='lom')
router.register(r'lom-lifecycle', LOMLifeCycleViewSet, basename='lom-lifecycle')
router.register(r'lom-contributors', LOMContributorViewSet, basename='lom-contributor')
router.register(r'lom-educational', LOMEducationalViewSet, basename='lom-educational')
router.register(r'lom-rights', LOMRightsViewSet, basename='lom-rights')
router.register(r'lom-classifications', LOMClassificationViewSet, basename='lom-classification')
router.register(r'lom-relations', LOMRelationViewSet, basename='lom-relation')
router.register(r'lom-questions', AssessmentQuestionViewSet, basename='lom-question')
router.register(r'educational-resources', EducationalResourceViewSet, basename='educational-resource')
router.register(r'lesson-activities', LessonActivityViewSet, basename='lesson-activity')
router.register(r'lesson-plans', LessonPlanViewSet, basename='lesson-plan')
router.register(r'curriculum-standards', CurriculumStandardViewSet, basename='curriculum-standard')
router.register(r'rubrics', RubricViewSet, basename='rubric')
router.register(r'resource-types', ResourceTypeViewSet, basename='resource-type')
router.register(r'resource-categories', ResourceCategoryViewSet, basename='resource-category')
router.register(r'education/lom-packages', LOMPackageViewSet, basename='lom-packages')
router.register(r'education/scorm-packages', SCORMPackageViewSet, basename='scorm-packages')
router.register(r'education/route-packages', RoutePackageViewSet, basename='route-packages')
router.register(r'education/collection-packages', CollectionPackageViewSet, basename='collection-packages')

# Moderation endpoints
# router.register(r'moderation', ModerationViewSet, basename='moderation')
router.register(r'moderation/queue', ModerationViewSet, basename='moderation-queue')
router.register(r'moderation/checklists', ReviewChecklistViewSet, basename='moderation-checklists')
router.register(r'moderation/flags', ContributionFlagViewSet, basename='moderation-flags')

# Contributor self-service endpoints
router.register(r'my-contributions', MyContributionsViewSet, basename='my-contributions')

# Route endpoints
router.register(r'routes', RouteViewSet, basename='route')
router.register(r'route-themes', RouteThemeViewSet, basename='route-theme')
router.register(r'route-progress', UserRouteProgressViewSet, basename='route-progress')

# Gamification endpoints
router.register(r'badges', gamification_views.BadgeViewSet, basename='badge')
router.register(r'levels', gamification_views.LevelViewSet, basename='level')
router.register(r'user-badges', gamification_views.UserBadgeViewSet, basename='user-badge')
router.register(r'point-transactions', gamification_views.PointTransactionViewSet, basename='point-transaction')

# AI Service endpoints
router.register(r'ai-suggestions', ai_services_views.AISuggestionViewSet, basename='ai-suggestion')

# Notification endpoints
router.register(r'notification-templates', NotificationTemplateViewSet, basename='notification-template')
router.register(r'notifications', UserNotificationViewSet, basename='notification')

urlpatterns = [
    # JWT token endpoints
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    # Router URLs
    path('', include(router.urls)),

    # xAPI LRS (statements from the platform and from exported packages)
    path('xapi/about', XAPIAboutView.as_view(), name='xapi-about'),
    path('xapi/statements', XAPIStatementsView.as_view(), name='xapi-statements'),
    path('xapi/consent', XAPIConsentView.as_view(), name='xapi-consent'),
    path('research/open-campaigns/', OpenCampaignsView.as_view(), name='research-open-campaigns'),
    path('research/evidence-files/<uuid:pk>/', EvidenceFileView.as_view(), name='research-evidence-file'),
    path('inquiry/catalogue/', InquiryCatalogueView.as_view(), name='inquiry-catalogue'),
    path('legal/privacy/', PrivacyNoticeView.as_view(), name='legal-privacy'),
    path('inquiry/preview/', InquiryPreviewView.as_view(), name='inquiry-preview'),

    # AI assist endpoints (provider configured in config/ai.yaml)
    path('ai/status/', AIStatusView.as_view(), name='ai-status'),
    path('ai/chat/unit-designer/', UnitDesignerChatView.as_view(), name='ai-unit-designer-chat'),
    path('ai/unit-designer/create/', UnitDesignerCreateView.as_view(), name='ai-unit-designer-create'),
    path('ai/chat/ask-heritage/', AskHeritageChatView.as_view(), name='ai-ask-heritage-chat'),
    path('ai/assist/research-visualization/', ResearchAssistView.as_view(), name='ai-research-visualization'),
    path('ai/assist/curriculum-align/', CurriculumAlignView.as_view(), name='ai-curriculum-align'),
    path('ai/assist/interpret-visualization/', InterpretVisualizationView.as_view(),
         name='ai-interpret-visualization'),
    path('ai/assist/quiz-generate/', QuizGenerateView.as_view(), name='ai-quiz-generate'),
    path('ai/assist/contribution-from-photo/', ContributionFromPhotoView.as_view(), name='ai-contribution-from-photo'),
    path('ai/assist/contribution-draft/', ContributionDraftAssistView.as_view(), name='ai-contribution-draft'),
    path(
        'ai/assist/contribution-metadata/',
        ContributionMetadataAssistView.as_view(),
        name='ai-contribution-metadata',
    ),
    path('ai/assist/curator-review/', CuratorReviewAssistView.as_view(), name='ai-curator-review'),
    path(
        'ai/assist/educational-metadata/',
        EducationalMetadataAssistView.as_view(),
        name='ai-educational-metadata',
    ),
    path('ai/assist/route-metadata/', RouteMetadataAssistView.as_view(), name='ai-route-metadata'),
    path('ai/assist/translate/', TranslateAssistView.as_view(), name='ai-translate'),
    path('ai/assist/lesson-plan-draft/', LessonPlanDraftAssistView.as_view(), name='ai-lesson-plan-draft'),

    # AI-economy dashboard aggregation endpoints (staff/curator only)
    path('ai/usage/summary/', AIUsageSummaryView.as_view(), name='ai-usage-summary'),
    path('ai/usage/timeseries/', AIUsageTimeseriesView.as_view(), name='ai-usage-timeseries'),
    path('ai/usage/recent/', AIUsageRecentView.as_view(), name='ai-usage-recent'),
]
