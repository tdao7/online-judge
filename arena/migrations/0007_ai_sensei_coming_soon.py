import json
from django.db import migrations


def set_ai_sensei_coming_soon(apps, schema_editor):
    MembershipPlan = apps.get_model('arena', 'MembershipPlan')

    updates = {
        'ROADMAP_YEAR': json.dumps([
            {'vi': 'Quà tri ân: mở toàn bộ 12 chặng Roadmap Nâng cao đã sắp xếp bài bản', 'en': 'Thank-you perk: full 12 curated Advanced Roadmap stages'},
            {'vi': 'Đề xuất bài tiếp theo tăng dần theo năng lực (Next Challenge)', 'en': 'Progressive Next Challenge guidance'},
            {'vi': 'AI Sensei phân tích code & gợi ý thuật toán (Coming Soon — dự kiến sắp ra mắt)', 'en': 'AI Sensei code review & hints (Coming Soon)'},
            {'vi': 'Huy hiệu SUPPORTER & viền avatar cam tri ân trên toàn Arena', 'en': 'Exclusive SUPPORTER badge & avatar ring across Arena'},
            {'vi': 'Ủng hộ 1 lần cho 365 ngày — không tự động gia hạn', 'en': 'One-time contribution for 365 days — no auto-renewal'},
        ], ensure_ascii=False),
        'ROADMAP_LIFETIME': json.dumps([
            {'vi': 'Quà tri ân: mở VĨNH VIỄN toàn bộ 12 chặng Roadmap Cơ bản & Nâng cao', 'en': 'LIFETIME access to all 12 Basic & Advanced Roadmap stages'},
            {'vi': 'Tự động mở mọi chuyên đề & lộ trình mới cập nhật sau này', 'en': 'All future roadmap expansions included automatically'},
            {'vi': 'Ưu tiên trải nghiệm AI Sensei phân tích & gợi ý thuật toán (Coming Soon — dự kiến sắp ra mắt)', 'en': 'Priority access to AI Sensei code review & hints (Coming Soon)'},
            {'vi': 'Huy hiệu PATRON vàng kim & vòng sáng avatar độc quyền trên BXH', 'en': 'Gold PATRON badge & glowing avatar ring on Leaderboard'},
            {'vi': 'Ghi danh tri ân & ưu tiên hỗ trợ, cấp chứng chỉ không giới hạn', 'en': 'Priority support & unlimited roadmap certificates'},
        ], ensure_ascii=False),
    }

    for code, features_json in updates.items():
        MembershipPlan.objects.filter(code=code).update(features_json=features_json)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('arena', '0006_update_supporter_copy'),
    ]

    operations = [
        migrations.RunPython(set_ai_sensei_coming_soon, noop_reverse),
    ]
