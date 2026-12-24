import json
from django.db import migrations


def seed_billing_defaults(apps, schema_editor):
    PaymentSetting = apps.get_model('arena', 'PaymentSetting')
    MembershipPlan = apps.get_model('arena', 'MembershipPlan')

    PaymentSetting.objects.get_or_create(
        setting_key='DEFAULT',
        defaults={
            'bank_name': 'TPBank',
            'bank_bin': '970423',
            'account_number': '',
            'account_name': 'VCODERLOG',
            'display_name': 'TPBank - VCoderLog Arena',
            'payment_code_prefix': 'VCAR',
            'qr_enabled': True,
            'support_zalo': '083.55.28.228',
            'sepay_enabled': False,
            'auto_confirm_enabled': True,
            'webhook_auth_mode': 'API_KEY',
        },
    )

    plans = [
        {
            'code': 'ROADMAP_YEAR',
            'name': 'Arena Pro — 1 Năm',
            'name_en': 'Arena Pro — 1 Year',
            'tagline': 'Mở khóa toàn bộ 12 chặng Roadmap Nâng cao trong 365 ngày (~13.000đ/tháng).',
            'tagline_en': 'Unlock all 12 curated Advanced Roadmap stages for 365 days.',
            'price_vnd': 159000,
            'original_price_vnd': 249000,
            'duration_days': 365,
            'is_lifetime': False,
            'badge_tier': 'pro',
            'badge_label': 'PRO',
            'badge_icon': 'fa-diamond',
            'ai_daily_limit': 60,
            'features_json': json.dumps([
                {'vi': 'Mở khóa toàn bộ 12 chặng Roadmap Nâng cao đã sắp xếp bài bản', 'en': 'Unlock all 12 curated Advanced Roadmap stages'},
                {'vi': 'Đề xuất bài tiếp theo tăng dần theo năng lực (Next Challenge)', 'en': 'Smart progressive Next Challenge guidance'},
                {'vi': '60 lượt AI Sensei mỗi ngày (gấp 3× gói Miễn phí)', 'en': '60 AI Sensei turns/day (3× Free tier)'},
                {'vi': 'Huy hiệu PRO & viền avatar nổi bật trên Navbar, Hồ sơ & BXH', 'en': 'Exclusive PRO badge & avatar ring across Arena'},
                {'vi': 'Không tự động gia hạn — chủ động gia hạn khi hết hạn', 'en': 'No auto-renewal — renew only when you choose'},
            ], ensure_ascii=False),
            'is_featured': False,
            'sort_order': 1,
            'is_active': True,
        },
        {
            'code': 'ROADMAP_LIFETIME',
            'name': 'Arena Legend — Trọn Đời',
            'name_en': 'Arena Legend — Lifetime',
            'tagline': 'Thanh toán 1 lần, sở hữu vĩnh viễn toàn bộ Roadmap & các chặng mở rộng tương lai.',
            'tagline_en': 'Pay once, own the full Roadmap & future updates forever.',
            'price_vnd': 299000,
            'original_price_vnd': 599000,
            'duration_days': 0,
            'is_lifetime': True,
            'badge_tier': 'legend',
            'badge_label': 'LEGEND',
            'badge_icon': 'fa-trophy',
            'ai_daily_limit': 150,
            'features_json': json.dumps([
                {'vi': 'Mở khóa VĨNH VIỄN toàn bộ 12 chặng Roadmap Cơ bản & Nâng cao', 'en': 'LIFETIME access to all 12 Basic & Advanced Roadmap stages'},
                {'vi': 'Tự động mở khóa mọi chuyên đề & lộ trình mới cập nhật sau này', 'en': 'Automatic access to all future roadmap expansions'},
                {'vi': '150 lượt AI Sensei mỗi ngày (gấp 7,5× gói Miễn phí)', 'en': '150 AI Sensei turns/day (7.5× Free tier)'},
                {'vi': 'Huy hiệu LEGEND vàng kim & vòng sáng avatar độc quyền trên BXH', 'en': 'Gold LEGEND badge & glowing avatar ring on Leaderboard'},
                {'vi': 'Ưu tiên hỗ trợ & cấp chứng chỉ lộ trình không giới hạn', 'en': 'Priority support & unlimited roadmap certificates'},
            ], ensure_ascii=False),
            'is_featured': True,
            'sort_order': 2,
            'is_active': True,
        },
    ]

    for p in plans:
        MembershipPlan.objects.get_or_create(code=p['code'], defaults=p)


def unseed_noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('arena', '0004_billing_membership'),
    ]

    operations = [
        migrations.RunPython(seed_billing_defaults, unseed_noop),
    ]
