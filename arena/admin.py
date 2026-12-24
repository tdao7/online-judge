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


from django.contrib import messages as django_messages
from .billing import activate_membership_for_order, sepay_test_connection, sync_sepay_transactions
from .models import (
    PaymentSetting,
    MembershipPlan,
    PaymentOrder,
    UserMembership,
    PaymentTransaction,
    PaymentWebhookLog,
)


@admin.action(description='Kiểm tra kết nối SePay API')
def test_sepay_connection_action(modeladmin, request, queryset):
    for setting in queryset:
        ok, msg, _ = sepay_test_connection(setting)
        level = django_messages.SUCCESS if ok else django_messages.ERROR
        modeladmin.message_user(request, f'[{setting.display_name}] {msg}', level=level)


@admin.action(description='Đồng bộ giao dịch SePay ngay')
def sync_sepay_transactions_action(modeladmin, request, queryset):
    for setting in queryset:
        res = sync_sepay_transactions(setting, limit=50)
        if res['ok']:
            modeladmin.message_user(
                request,
                f"[{setting.display_name}] Đã quét {res['synced']} giao dịch tiền vào, khớp {res['matched']} đơn hàng.",
                level=django_messages.SUCCESS,
            )
        else:
            modeladmin.message_user(
                request,
                f"[{setting.display_name}] Lỗi đồng bộ SePay: {res['error']}",
                level=django_messages.ERROR,
            )


@admin.register(PaymentSetting)
class PaymentSettingAdmin(admin.ModelAdmin):
    list_display = ('display_name', 'bank_name', 'bank_bin', 'account_number', 'payment_code_prefix', 'qr_enabled', 'sepay_enabled', 'auto_confirm_enabled', 'last_webhook_at')
    readonly_fields = ('last_webhook_at', 'updated_at')
    actions = [test_sepay_connection_action, sync_sepay_transactions_action]
    fieldsets = (
        ('Tài khoản ngân hàng (VietQR Offline)', {
            'fields': ('setting_key', 'display_name', 'bank_name', 'bank_bin', 'account_number', 'account_name', 'payment_code_prefix', 'qr_enabled', 'support_zalo'),
        }),
        ('Tích hợp SePay Webhook (tự động đối soát)', {
            'fields': ('sepay_enabled', 'auto_confirm_enabled', 'webhook_auth_mode', 'webhook_secret', 'webhook_ip_whitelist', 'api_base_url', 'api_token', 'last_webhook_at', 'updated_at'),
        }),
    )


@admin.register(MembershipPlan)
class MembershipPlanAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'price_vnd', 'duration_days', 'is_lifetime', 'badge_tier', 'badge_label', 'ai_daily_limit', 'is_featured', 'sort_order', 'is_active')
    list_editable = ('price_vnd', 'ai_daily_limit', 'is_featured', 'sort_order', 'is_active')
    search_fields = ('code', 'name')


@admin.action(description='Xác nhận thanh toán & Kích hoạt gói thành viên')
def approve_and_activate_orders(modeladmin, request, queryset):
    activated = 0
    for order in queryset:
        if order.status in ('PENDING', 'PROOF_SUBMITTED', 'UNDERPAID', 'EXPIRED'):
            activate_membership_for_order(
                order,
                verified_by=request.user,
                note=f'Approved manually in Django Admin by {request.user.username}',
            )
            activated += 1
    modeladmin.message_user(request, f'Đã xác nhận & kích hoạt {activated} đơn hàng.', level=django_messages.SUCCESS)


@admin.register(PaymentOrder)
class PaymentOrderAdmin(admin.ModelAdmin):
    list_display = ('payment_code', 'user', 'plan', 'expected_amount_vnd', 'received_amount_vnd', 'status', 'proof_note', 'created_at', 'paid_at')
    list_filter = ('status', 'plan', 'bank_name')
    search_fields = ('payment_code', 'user__username', 'user__email', 'proof_note', 'provider_tx_id')
    readonly_fields = ('qr_payload', 'created_at', 'updated_at')
    actions = [approve_and_activate_orders]


@admin.register(UserMembership)
class UserMembershipAdmin(admin.ModelAdmin):
    list_display = ('user', 'plan', 'status', 'is_lifetime', 'started_at', 'expires_at', 'source_order', 'granted_by')
    list_filter = ('status', 'is_lifetime', 'plan')
    search_fields = ('user__username', 'user__email', 'note')


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'provider', 'amount_vnd', 'gateway', 'order', 'reference_code', 'reconciled_at')
    list_filter = ('provider', 'gateway', 'transfer_type')
    search_fields = ('provider_tx_id', 'reference_code', 'content', 'order__payment_code')
    readonly_fields = ('provider', 'provider_tx_id', 'dedup_fingerprint', 'order', 'gateway', 'account_number', 'transfer_type', 'amount_vnd', 'reference_code', 'content', 'transaction_date', 'raw_payload_json', 'reconciled_at', 'created_at')


@admin.register(PaymentWebhookLog)
class PaymentWebhookLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'provider', 'http_status', 'auth_mode', 'signature_valid', 'remote_ip', 'processing_status', 'provider_tx_id')
    list_filter = ('http_status', 'signature_valid', 'processing_status')
    search_fields = ('provider_tx_id', 'remote_ip', 'payload_preview', 'error_message')
    readonly_fields = ('provider', 'http_status', 'auth_mode', 'signature_valid', 'remote_ip', 'provider_tx_id', 'processing_status', 'error_message', 'payload_preview', 'created_at')
