from django.contrib import admin

from .models import Assignment, Attempt, Enrollment, LearningGroup, QuestionAnswer


class EnrollmentInline(admin.TabularInline):
    model = Enrollment
    extra = 0


@admin.register(LearningGroup)
class LearningGroupAdmin(admin.ModelAdmin):
    list_display = ['title', 'kind', 'city', 'owner', 'join_code', 'is_open']
    list_filter = ['kind', 'city', 'is_open']
    inlines = [EnrollmentInline]


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ['lesson', 'group', 'opens_at', 'due_at', 'max_attempts']


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    list_display = ['lesson', 'user', 'status', 'score', 'max_score', 'started_at']
    list_filter = ['status']


admin.site.register(QuestionAnswer)
