from django.contrib import admin

from .models import (
    Campaign, ConsentForm, ConsentRecord, DataExportLog, FieldEvidence, Instrument, InstrumentItem,
    LRSCredential, Study, StudyMember, XAPIStatement,
)


class StudyMemberInline(admin.TabularInline):
    model = StudyMember
    extra = 0
    autocomplete_fields = ['user']


@admin.register(Study)
class StudyAdmin(admin.ModelAdmin):
    list_display = ['title', 'status', 'join_code', 'created_at']
    list_filter = ['status', 'cities']
    search_fields = ['title', 'research_question']
    inlines = [StudyMemberInline]
    exclude = ['pseudonym_salt']


class InstrumentItemInline(admin.TabularInline):
    model = InstrumentItem
    extra = 0


@admin.register(Instrument)
class InstrumentAdmin(admin.ModelAdmin):
    list_display = ['code', 'title', 'study', 'kind', 'is_open']
    list_filter = ['kind', 'is_open']
    inlines = [InstrumentItemInline]


@admin.register(ConsentForm)
class ConsentFormAdmin(admin.ModelAdmin):
    list_display = ['study', 'version', 'title', 'created_at']


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    # Identity stays out of the list: pseudonyms only.
    list_display = ['pseudonym', 'study', 'consent_form', 'source', 'accepted_at', 'revoked_at']
    list_filter = ['source', 'study']
    readonly_fields = [f.name for f in ConsentRecord._meta.fields]


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ['title', 'study', 'city', 'status']
    list_filter = ['status', 'city']


@admin.register(FieldEvidence)
class FieldEvidenceAdmin(admin.ModelAdmin):
    list_display = ['pseudonym', 'campaign', 'review_status', 'created_at']
    list_filter = ['review_status', 'campaign']
    exclude = ['user']


@admin.register(LRSCredential)
class LRSCredentialAdmin(admin.ModelAdmin):
    list_display = ['label', 'study', 'key', 'expires_at', 'revoked_at', 'last_used_at']
    readonly_fields = ['key', 'secret_hash', 'last_used_at']


@admin.register(XAPIStatement)
class XAPIStatementAdmin(admin.ModelAdmin):
    list_display = ['study', 'pseudonym', 'verb', 'object_id', 'timestamp', 'source', 'voided']
    list_filter = ['source', 'voided', 'study']
    readonly_fields = [f.name for f in XAPIStatement._meta.fields]


@admin.register(DataExportLog)
class DataExportLogAdmin(admin.ModelAdmin):
    list_display = ['study', 'user', 'created_at']
    readonly_fields = ['study', 'user', 'created_at', 'contents']
