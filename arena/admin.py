from django.contrib import admin
from .models import (
    DailyChallenge,
    UserStreak,
    ProblemHint,
    UserProblemNote,
    AISenseiLog,
    RoadmapCertificate,
    DuelRoom,
    Classroom,
    ClassroomAssignment,
    CommunityArticle,
)


@admin.register(DailyChallenge)
class DailyChallengeAdmin(admin.ModelAdmin):
    list_display = ('date', 'basic_problem', 'advanced_problem', 'bonus_xp')
    ordering = ('-date',)


@admin.register(UserStreak)
class UserStreakAdmin(admin.ModelAdmin):
    list_display = ('profile', 'current_streak', 'longest_streak', 'total_xp', 'battle_elo', 'last_ac_date')
    search_fields = ('profile__user__username',)


@admin.register(ProblemHint)
class ProblemHintAdmin(admin.ModelAdmin):
    list_display = ('problem', 'complexity_note', 'generated_by_ai', 'updated_at')
    search_fields = ('problem__code', 'problem__name')


@admin.register(UserProblemNote)
class UserProblemNoteAdmin(admin.ModelAdmin):
    list_display = ('profile', 'problem', 'is_bookmarked', 'needs_review', 'updated_at')
    search_fields = ('profile__user__username', 'problem__code')


@admin.register(AISenseiLog)
class AISenseiLogAdmin(admin.ModelAdmin):
    list_display = ('profile', 'problem', 'mode', 'verdict', 'language', 'created_at')
    search_fields = ('profile__user__username', 'problem__code')


@admin.register(RoadmapCertificate)
class RoadmapCertificateAdmin(admin.ModelAdmin):
    list_display = ('cert_code', 'profile', 'track_title', 'completion_pct', 'issued_at')
    search_fields = ('cert_code', 'profile__user__username', 'track_key')


@admin.register(DuelRoom)
class DuelRoomAdmin(admin.ModelAdmin):
    list_display = ('code', 'creator', 'opponent', 'difficulty', 'status', 'winner', 'created_at')
    search_fields = ('code', 'creator__user__username')


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    list_display = ('name', 'join_code', 'teacher', 'created_at')
    search_fields = ('name', 'join_code', 'teacher__user__username')


@admin.register(ClassroomAssignment)
class ClassroomAssignmentAdmin(admin.ModelAdmin):
    list_display = ('title', 'classroom', 'due_at', 'created_at')


@admin.register(CommunityArticle)
class CommunityArticleAdmin(admin.ModelAdmin):
    list_display = ('title', 'author', 'category', 'views_count', 'is_pinned', 'created_at')
    search_fields = ('title', 'author__user__username')

from .models import LegalConfig, UserPrivacyProfile, UserConsentRecord, DataSubjectRequest, SecurityAuditLog


@admin.register(LegalConfig)
class LegalConfigAdmin(admin.ModelAdmin):
    list_display = ('site_brand', 'controller_name', 'policy_version', 'effective_date', 'dsar_sla_business_days', 'is_active')
    list_filter = ('is_active',)


@admin.register(UserPrivacyProfile)
class UserPrivacyProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'age_group', 'school_affiliation', 'allow_ai_processing', 'allow_learning_analytics', 'allow_public_leaderboard', 'guardian_verified', 'accepted_policy_version', 'onboarding_completed')
    list_filter = ('age_group', 'guardian_verified', 'allow_ai_processing', 'onboarding_completed')
    search_fields = ('user__username', 'user__email', 'school_affiliation')


@admin.register(UserConsentRecord)
class UserConsentRecordAdmin(admin.ModelAdmin):
    list_display = ('recorded_at', 'user_identifier', 'purpose', 'granted', 'policy_version', 'source')
    list_filter = ('purpose', 'granted', 'policy_version', 'source')
    search_fields = ('user_identifier',)
    readonly_fields = ('user', 'user_identifier', 'purpose', 'granted', 'policy_version', 'source', 'ip_hash', 'user_agent', 'recorded_at')


@admin.register(DataSubjectRequest)
class DataSubjectRequestAdmin(admin.ModelAdmin):
    list_display = ('id', 'user_email_snapshot', 'request_type', 'status', 'sla_due_at', 'created_at', 'resolved_at')
    list_filter = ('request_type', 'status')
    search_fields = ('user_email_snapshot', 'details')


@admin.register(SecurityAuditLog)
class SecurityAuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'actor_username', 'event_type', 'status', 'ip_hash')
    list_filter = ('event_type', 'status')
    search_fields = ('actor_username', 'event_type')
    readonly_fields = ('user', 'actor_username', 'event_type', 'status', 'ip_hash', 'user_agent', 'metadata_json', 'created_at')
