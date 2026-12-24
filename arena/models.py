from django.db import models
from django.utils import timezone


class DailyChallenge(models.Model):
    date = models.DateField(unique=True, db_index=True)
    basic_problem = models.ForeignKey(
        'judge.Problem', on_delete=models.CASCADE, related_name='daily_basic_challenges'
    )
    advanced_problem = models.ForeignKey(
        'judge.Problem', on_delete=models.CASCADE, related_name='daily_advanced_challenges'
    )
    bonus_xp = models.PositiveIntegerField(default=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-date',)

    def __str__(self):
        return f"DailyChallenge({self.date}: {self.basic_problem.code} / {self.advanced_problem.code})"


class UserStreak(models.Model):
    profile = models.OneToOneField('judge.Profile', on_delete=models.CASCADE, related_name='arena_streak')
    current_streak = models.PositiveIntegerField(default=0)
    longest_streak = models.PositiveIntegerField(default=0)
    last_ac_date = models.DateField(null=True, blank=True)
    total_xp = models.PositiveIntegerField(default=0, db_index=True)
    battle_elo = models.IntegerField(default=1200, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"UserStreak({self.profile.user.username}: {self.current_streak}d, {self.total_xp} EXP)"


class ProblemHint(models.Model):
    problem = models.OneToOneField('judge.Problem', on_delete=models.CASCADE, related_name='arena_hint')
    hint_1 = models.TextField(blank=True)
    hint_2 = models.TextField(blank=True)
    hint_3 = models.TextField(blank=True)
    complexity_note = models.CharField(max_length=160, blank=True)
    editorial_md = models.TextField(blank=True)
    sample_code_cpp = models.TextField(blank=True)
    generated_by_ai = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"ProblemHint({self.problem.code})"


class UserProblemNote(models.Model):
    profile = models.ForeignKey('judge.Profile', on_delete=models.CASCADE, related_name='arena_notes')
    problem = models.ForeignKey('judge.Problem', on_delete=models.CASCADE, related_name='arena_user_notes')
    note_md = models.TextField(blank=True)
    is_bookmarked = models.BooleanField(default=False, db_index=True)
    needs_review = models.BooleanField(default=False, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('profile', 'problem')
        ordering = ('-updated_at',)

    def __str__(self):
        return f"Note({self.profile.user.username} -> {self.problem.code})"


class AISenseiLog(models.Model):
    profile = models.ForeignKey('judge.Profile', on_delete=models.CASCADE, related_name='sensei_logs')
    problem = models.ForeignKey('judge.Problem', on_delete=models.CASCADE, related_name='sensei_logs')
    mode = models.CharField(max_length=32, default='debug')
    verdict = models.CharField(max_length=16, blank=True)
    language = models.CharField(max_length=32, blank=True)
    code_excerpt = models.TextField(blank=True)
    response_md = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return f"AISensei({self.profile.user.username} on {self.problem.code} [{self.mode}])"


class RoadmapCertificate(models.Model):
    profile = models.ForeignKey('judge.Profile', on_delete=models.CASCADE, related_name='arena_certificates')
    track_key = models.CharField(max_length=64)
    track_title = models.CharField(max_length=160)
    solved_count = models.PositiveIntegerField(default=0)
    total_count = models.PositiveIntegerField(default=0)
    completion_pct = models.FloatField(default=0.0)
    cert_code = models.CharField(max_length=32, unique=True)
    issued_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ('profile', 'track_key')
        ordering = ('-issued_at',)

    def __str__(self):
        return f"Cert({self.cert_code}: {self.profile.user.username} - {self.track_key})"


class DuelRoom(models.Model):
    DIFFICULTY_CHOICES = (
        ('basic', 'Cơ bản (Basic)'),
        ('intermediate', 'Trung bình (Intermediate)'),
        ('advanced', 'Nâng cao (Advanced)'),
    )
    STATUS_CHOICES = (
        ('waiting', 'Đang chờ đối thủ'),
        ('active', 'Đang thi đấu'),
        ('finished', 'Đã kết thúc'),
    )
    code = models.CharField(max_length=16, unique=True, db_index=True)
    creator = models.ForeignKey('judge.Profile', on_delete=models.CASCADE, related_name='created_duels')
    opponent = models.ForeignKey('judge.Profile', on_delete=models.SET_NULL, null=True, blank=True, related_name='joined_duels')
    difficulty = models.CharField(max_length=24, choices=DIFFICULTY_CHOICES, default='basic')
    problem_count = models.PositiveIntegerField(default=2)
    duration_minutes = models.PositiveIntegerField(default=20)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='waiting', db_index=True)
    problems = models.ManyToManyField('judge.Problem', blank=True, related_name='duel_rooms')
    started_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    winner = models.ForeignKey('judge.Profile', on_delete=models.SET_NULL, null=True, blank=True, related_name='won_duels')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return f"DuelRoom({self.code} [{self.status}])"


class Classroom(models.Model):
    name = models.CharField(max_length=120)
    join_code = models.CharField(max_length=16, unique=True, db_index=True)
    description = models.TextField(blank=True)
    teacher = models.ForeignKey('judge.Profile', on_delete=models.CASCADE, related_name='taught_classrooms')
    members = models.ManyToManyField('judge.Profile', blank=True, related_name='joined_classrooms')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return f"Classroom({self.name} [{self.join_code}])"


class ClassroomAssignment(models.Model):
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE, related_name='assignments')
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    problems = models.ManyToManyField('judge.Problem', blank=True, related_name='classroom_assignments')
    due_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)

    def __str__(self):
        return f"Assignment({self.classroom.name}: {self.title})"


class CommunityArticle(models.Model):
    CATEGORY_CHOICES = (
        ('algorithm', 'Thuật toán & Cấu trúc dữ liệu'),
        ('editorial', 'Phân tích đề & Lời giải'),
        ('experience', 'Kinh nghiệm thi Chuyên Tin / HSG'),
        ('tips', 'Kỹ thuật C++ / Tối ưu hóa'),
    )
    author = models.ForeignKey('judge.Profile', on_delete=models.CASCADE, related_name='community_articles')
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=160, unique=True)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default='algorithm')
    tags = models.CharField(max_length=180, blank=True)
    content_md = models.TextField()
    likes = models.ManyToManyField('judge.Profile', blank=True, related_name='liked_community_articles')
    views_count = models.PositiveIntegerField(default=0)
    is_pinned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-is_pinned', '-created_at')

    def __str__(self):
        return self.title


import datetime
from django.conf import settings as django_settings


class LegalConfig(models.Model):
    site_brand = models.CharField(max_length=120, default='VCoderLog Arena')
    controller_name = models.CharField(max_length=160, default='VCoderLog Education Platform')
    dpo_title = models.CharField(max_length=120, default='Data Protection Officer (DPO)')
    contact_email = models.EmailField(default='privacy@vcoderlog.com')
    support_email = models.EmailField(default='support@vcoderlog.com')
    jurisdiction = models.CharField(max_length=120, default='Vietnam')
    policy_version = models.CharField(max_length=32, default='2026.1-ND356')
    effective_date = models.DateField(default=datetime.date(2026, 1, 1))
    dsar_sla_business_days = models.PositiveSmallIntegerField(default=2)
    breach_notify_hours = models.PositiveSmallIntegerField(default=72)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Legal & Privacy Config'
        verbose_name_plural = 'Legal & Privacy Configs'

    def __str__(self):
        return f"{self.site_brand} ({self.policy_version})"


class UserPrivacyProfile(models.Model):
    AGE_GROUP_CHOICES = (
        ('under_16', 'Dưới 16 tuổi'),
        ('adult_16_plus', 'Từ 16 tuổi trở lên'),
    )
    user = models.OneToOneField(django_settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='privacy_profile')
    age_group = models.CharField(max_length=20, choices=AGE_GROUP_CHOICES, default='adult_16_plus')
    display_nickname = models.CharField(max_length=40, blank=True)
    preferred_ui_language = models.CharField(max_length=8, blank=True, choices=(('', 'Tự động'), ('vi', 'Tiếng Việt'), ('en', 'English')))
    school_affiliation = models.CharField(max_length=120, blank=True)
    guardian_confirmed = models.BooleanField(default=False)
    guardian_contact_email = models.EmailField(blank=True)
    guardian_verified = models.BooleanField(default=False)
    guardian_verify_token = models.CharField(max_length=64, blank=True, db_index=True)
    guardian_verified_at = models.DateTimeField(null=True, blank=True)

    allow_ai_processing = models.BooleanField(default=False)
    allow_learning_analytics = models.BooleanField(default=False)
    allow_public_leaderboard = models.BooleanField(default=True)
    allow_optional_comms = models.BooleanField(default=False)

    accepted_policy_version = models.CharField(max_length=32, blank=True)
    accepted_terms_at = models.DateTimeField(null=True, blank=True)
    onboarding_completed = models.BooleanField(default=False)

    restriction_requested = models.BooleanField(default=False)
    restriction_note = models.CharField(max_length=255, blank=True)
    erasure_requested_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'User Privacy Profile'
        verbose_name_plural = 'User Privacy Profiles'

    def __str__(self):
        return f"Privacy({self.user.username}, v={self.accepted_policy_version or 'none'})"


class UserConsentRecord(models.Model):
    PURPOSE_CHOICES = (
        ('core_account_tos', 'Tài khoản & Điều khoản cơ bản'),
        ('ai_tutor_sensitive', 'Xử lý AI Sensei & nhật ký gợi ý'),
        ('learning_analytics_sensitive', 'Phân tích hành vi & tiến độ học tập'),
        ('public_leaderboard', 'Hiển thị bảng xếp hạng công khai'),
        ('optional_communications', 'Thông báo kỳ thi & cập nhật học thuật'),
        ('guardian_consent_under16', 'Xác nhận người giám hộ (<16 tuổi)'),
    )
    user = models.ForeignKey(django_settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='consent_records')
    user_identifier = models.CharField(max_length=150, db_index=True)
    purpose = models.CharField(max_length=48, choices=PURPOSE_CHOICES, db_index=True)
    granted = models.BooleanField()
    policy_version = models.CharField(max_length=32)
    source = models.CharField(max_length=32, default='web')
    ip_hash = models.CharField(max_length=64, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    recorded_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('-recorded_at',)
        verbose_name = 'User Consent Record'
        verbose_name_plural = 'User Consent Records'

    def __str__(self):
        return f"{self.user_identifier}:{self.purpose}={self.granted} ({self.policy_version})"


class DataSubjectRequest(models.Model):
    REQUEST_TYPE_CHOICES = (
        ('access', 'Truy cập & Xuất dữ liệu'),
        ('rectify', 'Chỉnh sửa dữ liệu'),
        ('withdraw', 'Rút lại sự đồng ý'),
        ('restrict', 'Hạn chế xử lý'),
        ('erasure', 'Xoá / Ẩn danh dữ liệu'),
    )
    STATUS_CHOICES = (
        ('pending', 'Đang chờ xử lý'),
        ('in_review', 'Đang xác minh'),
        ('completed', 'Đã hoàn thành'),
        ('rejected', 'Từ chối hợp lệ'),
    )
    user = models.ForeignKey(django_settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='dsar_requests')
    user_email_snapshot = models.EmailField(blank=True)
    request_type = models.CharField(max_length=32, choices=REQUEST_TYPE_CHOICES, db_index=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='pending', db_index=True)
    details = models.TextField(blank=True)
    sla_due_at = models.DateTimeField()
    resolution_note = models.TextField(blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('-created_at',)
        verbose_name = 'Data Subject Request (DSAR)'
        verbose_name_plural = 'Data Subject Requests (DSAR)'

    def __str__(self):
        return f"DSAR#{self.id} {self.request_type} [{self.status}]"


class SecurityAuditLog(models.Model):
    user = models.ForeignKey(django_settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='security_audit_logs')
    actor_username = models.CharField(max_length=150, blank=True, db_index=True)
    event_type = models.CharField(max_length=48, db_index=True)
    status = models.CharField(max_length=20, default='ok')
    ip_hash = models.CharField(max_length=64, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    metadata_json = models.TextField(blank=True, default='{}')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('-created_at',)
        verbose_name = 'Security Audit Log'
        verbose_name_plural = 'Security Audit Logs'

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.actor_username} {self.event_type} ({self.status})"
