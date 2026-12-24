import json
from django.db import migrations


def update_supporter_copy(apps, schema_editor):
    MembershipPlan = apps.get_model('arena', 'MembershipPlan')

    updates = {
        'ROADMAP_YEAR': {
            'name': 'Đồng hành 1 Năm',
            'name_en': 'Annual Supporter',
            'tagline': 'Góp sức duy trì cụm máy chủ 61 ngôn ngữ chạy 24/7 trong 365 ngày (~13.000đ/tháng).',
            'tagline_en': 'Help keep our 61-language judge servers running 24/7 for 365 days.',
            'badge_label': 'SUPPORTER',
            'badge_icon': 'fa-heart',
            'features_json': json.dumps([
                {'vi': 'Quà tri ân: mở toàn bộ 12 chặng Roadmap Nâng cao đã sắp xếp bài bản', 'en': 'Thank-you perk: full 12 curated Advanced Roadmap stages'},
                {'vi': 'Đề xuất bài tiếp theo tăng dần theo năng lực (Next Challenge)', 'en': 'Progressive Next Challenge guidance'},
                {'vi': '60 lượt AI Sensei mỗi ngày (gấp 3× mức miễn phí)', 'en': '60 AI Sensei turns/day (3× free quota)'},
                {'vi': 'Huy hiệu SUPPORTER & viền avatar cam tri ân trên toàn Arena', 'en': 'Exclusive SUPPORTER badge & avatar ring across Arena'},
                {'vi': 'Ủng hộ 1 lần cho 365 ngày — không tự động gia hạn', 'en': 'One-time contribution for 365 days — no auto-renewal'},
            ], ensure_ascii=False),
        },
        'ROADMAP_LIFETIME': {
            'name': 'Bảo trợ Trọn Đời',
            'name_en': 'Lifetime Patron',
            'tagline': 'Đóng góp 1 lần giúp nuôi dưỡng sân chơi thuật toán cho các thế hệ bạn trẻ Việt Nam.',
            'tagline_en': 'One-time contribution sustaining a free algorithms arena for young learners.',
            'badge_label': 'PATRON',
            'badge_icon': 'fa-trophy',
            'features_json': json.dumps([
                {'vi': 'Quà tri ân: mở VĨNH VIỄN toàn bộ 12 chặng Roadmap Cơ bản & Nâng cao', 'en': 'LIFETIME access to all 12 Basic & Advanced Roadmap stages'},
                {'vi': 'Tự động mở mọi chuyên đề & lộ trình mới cập nhật sau này', 'en': 'All future roadmap expansions included automatically'},
                {'vi': '150 lượt AI Sensei mỗi ngày (gấp 7,5× mức miễn phí)', 'en': '150 AI Sensei turns/day (7.5× free quota)'},
                {'vi': 'Huy hiệu PATRON vàng kim & vòng sáng avatar độc quyền trên BXH', 'en': 'Gold PATRON badge & glowing avatar ring on Leaderboard'},
                {'vi': 'Ghi danh tri ân & ưu tiên hỗ trợ, cấp chứng chỉ không giới hạn', 'en': 'Priority support & unlimited roadmap certificates'},
            ], ensure_ascii=False),
        },
    }

    for code, vals in updates.items():
        MembershipPlan.objects.filter(code=code).update(**vals)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('arena', '0005_seed_billing_defaults'),
    ]

    operations = [
        migrations.RunPython(update_supporter_copy, noop_reverse),
    ]
