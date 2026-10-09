from django.contrib import admin

from .models import DataStory, ResearchQuestion, Visualization


@admin.register(ResearchQuestion)
class ResearchQuestionAdmin(admin.ModelAdmin):
    list_display = ('title', 'city', 'author', 'status', 'visibility', 'updated_at')
    list_filter = ('city', 'status', 'visibility')
    search_fields = ('title',)


@admin.register(Visualization)
class VisualizationAdmin(admin.ModelAdmin):
    list_display = ('title', 'city', 'author', 'visibility', 'updated_at')
    list_filter = ('city', 'visibility')
    search_fields = ('title',)


@admin.register(DataStory)
class DataStoryAdmin(admin.ModelAdmin):
    list_display = ('title', 'city', 'author', 'status', 'published_at')
    list_filter = ('city', 'status')
    search_fields = ('title',)
