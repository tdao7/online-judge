import random
import uuid
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import get_language as _get_language


def t(vi_text, en_text=None):
    if en_text is None:
        return vi_text
    lang = (_get_language() or "en").lower()
    return vi_text if lang.startswith("vi") else en_text


EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

TOPIC_NAME_EN = {
    "Cấu trúc dữ liệu": "Data Structures",
    "Cấu trúc rẽ nhánh": "Conditionals & Branching",
    "Cơ bản & Nhập xuất": "Basics & Fast I/O",
    "Hàm & Đệ quy": "Functions & Recursion",
    "Mảng hai chiều": "2D Arrays & Matrices",
    "Mảng một chiều": "1D Arrays",
    "Quy hoạch động": "Dynamic Programming",
    "Quy hoạch động (DP)": "Dynamic Programming (DP)",
    "Sắp xếp & Tìm kiếm": "Sorting & Searching",
    "Số học & Toán rời rạc": "Number Theory & Math",
    "Vòng lặp & Dãy số": "Loops & Sequences",
    "Xử lý chuỗi ký tự": "Strings & Parsing",
    "Đồ thị & Cây": "Graphs & Trees",
    "Lý thuyết Đồ thị": "Graph Theory",
    "Tham lam (Greedy)": "Greedy Algorithms",
    "Khác": "Other",
}

TRACK_TITLE_EN = {
    "basic": "Foundation Track Certificate (Level Basic)",
    "advanced": "Algorithms & DS Certificate (Level Advanced)",
    "overall": "VCoder Complete Competitive Programming Certificate",
}


def translate_topic_name(name):
    raw = (name or "Khác").strip()
    if raw in ("Uncategorized", "Khác"):
        return t("Chuyên đề tổng hợp", "General & Uncategorized")
    en = TOPIC_NAME_EN.get(raw, raw)
    return t(raw, en)


def get_community_category_label(cat):
    mapping = {
        "algorithm": ("Thuật toán & Cấu trúc dữ liệu", "Algorithms & Data Structures"),
        "editorial": ("Phân tích đề & Lời giải", "Problem Analysis & Editorials"),
        "experience": ("Kinh nghiệm thi Chuyên Tin / HSG", "Olympiad & Exam Strategies"),
        "tips": ("Kỹ thuật C++ / Tối ưu hóa", "C++ Techniques & Optimization"),
    }
    vi, en = mapping.get(cat, (cat, cat))
    return t(vi, en)


def get_community_categories():
    return [
        ("algorithm", get_community_category_label("algorithm")),
        ("editorial", get_community_category_label("editorial")),
        ("experience", get_community_category_label("experience")),
        ("tips", get_community_category_label("tips")),
    ]


def get_duel_difficulty_label(diff):
    mapping = {
        "basic": ("Cơ bản (Basic)", "Basic"),
        "intermediate": ("Trung bình (Intermediate)", "Intermediate"),
        "advanced": ("Nâng cao (Advanced)", "Advanced"),
    }
    vi, en = mapping.get(diff, (diff, diff))
    return t(vi, en)


def get_duel_status_label(status):
    mapping = {
        "waiting": ("Đang chờ đối thủ", "Waiting for opponent"),
        "active": ("Đang thi đấu", "In Progress"),
        "finished": ("Đã kết thúc", "Finished"),
    }
    vi, en = mapping.get(status, (status, status))
    return t(vi, en)


def get_exam_category(contest):
    key_lower = contest.key.lower()
    name_lower = contest.name.lower()
    if "voi" in key_lower or "quốc gia" in name_lower:
        return "voi", t("VOI / Quốc gia", "National Olympiad (VOI)")
    if "hsg" in key_lower or "tỉnh" in name_lower:
        return "hsg_tinh", t("HSG Tỉnh / TP", "Provincial Olympiad")
    if "chuyentin" in key_lower or "ct10" in key_lower or "vào 10" in name_lower or "chuyên tin" in name_lower:
        return "chuyentin10", t("Thi vào 10 Chuyên Tin", "Grade 10 CS Entrance")
    if "weekly" in key_lower or "round" in name_lower:
        return "weekly", t("Weekly Round", "Weekly Round")
    return "weekly", t("Kỳ thi Tổng hợp", "General Mock Exam")
from django.utils.text import slugify

from judge.models import Language, Problem, ProblemGroup, Profile, Solution, Submission
from .llm_client import ArenaLLMError, call_arena_llm, extract_json_block
from .models import (
    AISenseiLog,
    Classroom,
    CommunityArticle,
    DailyChallenge,
    DuelRoom,
    ProblemHint,
    RoadmapCertificate,
    UserProblemNote,
    UserStreak,
)

import re


def clean_markdown_excerpt(md_text, length=165):
    text = str(md_text or "")
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", text)
    text = re.sub(r"(?m)^\s*[-*+]\s+", "• ", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"(\*\*|__|\*|_)", "", text)
    # Clean common inline LaTeX math for plain-text previews & meta descriptions
    def _clean_math(m):
        inner = m.group(1)
        inner = inner.replace("\\le", "≤").replace("\\ge", "≥").replace("\\times", "×").replace("\\cdot", "·").replace("\\dots", "...")
        inner = inner.replace("\\neq", "≠").replace("\\approx", "≈")
        return inner
    text = re.sub(r"\$\$([^$]+)\$\$", _clean_math, text)
    text = re.sub(r"\$([^$]+)\$", _clean_math, text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= length:
        return text
    return text[:length].rsplit(" ", 1)[0].rstrip(",;:") + "..."


TOPIC_PALETTE = [
    "#F97316",
    "#3B82F6",
    "#10B981",
    "#8B5CF6",
    "#EC4899",
    "#F59E0B",
    "#06B6D4",
    "#6366F1",
]


def get_avatar_frame(solved_count, battle_elo=1200):
    if solved_count >= 200 or battle_elo >= 1600:
        return "tier-diamond"
    if solved_count >= 80 or battle_elo >= 1450:
        return "tier-gold"
    if solved_count >= 25 or battle_elo >= 1300:
        return "tier-silver"
    if solved_count >= 5:
        return "tier-bronze"
    return "tier-newbie"


def get_or_create_user_streak(profile):
    streak, _ = UserStreak.objects.get_or_create(profile=profile)
    return streak


def get_or_create_daily_challenge(today=None, user=None):
    today = today or timezone.localdate()
    challenge = DailyChallenge.objects.filter(date=today).select_related("basic_problem", "advanced_problem").first()
    if challenge is None:
        public_qs = Problem.get_public_problems().filter(is_organization_private=False)
        basic_ids = list(public_qs.filter(points__lte=10).order_by("id").values_list("id", flat=True))
        if not basic_ids:
            basic_ids = list(public_qs.order_by("id").values_list("id", flat=True))
        adv_ids = list(public_qs.filter(points__gt=10).order_by("id").values_list("id", flat=True))
        if not adv_ids:
            adv_ids = list(public_qs.order_by("-points", "id").values_list("id", flat=True))
        if basic_ids and adv_ids:
            rng = random.Random(int(today.strftime("%Y%m%d")))
            basic_id = rng.choice(basic_ids)
            adv_id = rng.choice(adv_ids)
            if adv_id == basic_id and len(adv_ids) > 1:
                adv_id = adv_ids[(adv_ids.index(adv_id) + 1) % len(adv_ids)]
            challenge, _ = DailyChallenge.objects.get_or_create(
                date=today,
                defaults={
                    "basic_problem_id": basic_id,
                    "advanced_problem_id": adv_id,
                    "bonus_xp": 50,
                },
            )
            challenge = DailyChallenge.objects.select_related("basic_problem", "advanced_problem").get(pk=challenge.pk)

    basic_solved = False
    advanced_solved = False
    if challenge and user and getattr(user, "is_authenticated", False) and hasattr(user, "profile"):
        ac_ids = set(
            Submission.objects.filter(
                user=user.profile,
                result="AC",
                problem_id__in=[challenge.basic_problem_id, challenge.advanced_problem_id],
            ).values_list("problem_id", flat=True)
        )
        basic_solved = challenge.basic_problem_id in ac_ids
        advanced_solved = challenge.advanced_problem_id in ac_ids

    now_local = timezone.localtime(timezone.now())
    tomorrow_local = (now_local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    seconds_until_reset = max(0, int((tomorrow_local - now_local).total_seconds()))
    return {
        "challenge": challenge,
        "basic_solved": basic_solved,
        "advanced_solved": advanced_solved,
        "seconds_until_reset": seconds_until_reset,
    }


def compute_user_analytics(profile):
    today = timezone.localdate()
    start_year = today - timedelta(days=364)

    # Fetch all submissions for profile once to compute real streaks, heatmap, and topics cleanly
    subs = list(
        Submission.objects.filter(user=profile, is_archived=False)
        .values_list("date", "result", "problem_id", "problem__group__full_name", "problem__group_id")
    )

    daily_counts = defaultdict(lambda: {"total": 0, "ac": 0})
    ac_dates_set = set()
    ac_problems = {}  # problem_id -> (group_id, group_name)

    for dt, result, prob_id, group_name, group_id in subs:
        if dt is None:
            continue
        local_day = timezone.localtime(dt).date()
        daily_counts[local_day]["total"] += 1
        if result == "AC":
            daily_counts[local_day]["ac"] += 1
            ac_dates_set.add(local_day)
            if prob_id not in ac_problems:
                ac_problems[prob_id] = (group_id, group_name or "Khác")

    # Compute current and longest streaks from AC dates
    current_streak = 0
    cursor = today if today in ac_dates_set else (today - timedelta(days=1))
    while cursor in ac_dates_set:
        current_streak += 1
        cursor -= timedelta(days=1)

    longest_streak = 0
    if ac_dates_set:
        sorted_days = sorted(ac_dates_set)
        run = 1
        longest_streak = 1
        for i in range(1, len(sorted_days)):
            if sorted_days[i] == sorted_days[i - 1] + timedelta(days=1):
                run += 1
                if run > longest_streak:
                    longest_streak = run
            else:
                run = 1

    # Build 53-week GitHub-style calendar grid starting Sunday
    days_since_sunday = (today.weekday() + 1) % 7
    grid_end_sunday = today - timedelta(days=days_since_sunday)
    grid_start = grid_end_sunday - timedelta(weeks=52)
    heatmap_weeks = []
    active_days_year = 0
    total_submissions_year = 0

    def _fmt_month(m_num):
        return f"T{m_num}" if (_get_language() or "en").lower().startswith("vi") else EN_MONTHS[m_num - 1]

    raw_months = []
    last_month_seen = None
    for w in range(53):
        week_start = grid_start + timedelta(days=w * 7)
        week_end = week_start + timedelta(days=6)
        m_label = ""
        if not week_start > today:
            if w == 0:
                m_label = _fmt_month(week_start.month)
                last_month_seen = week_start.month
            elif week_end.month != last_month_seen and week_end <= today:
                m_label = _fmt_month(week_end.month)
                last_month_seen = week_end.month
            elif week_start.month != last_month_seen:
                m_label = _fmt_month(week_start.month)
                last_month_seen = week_start.month
        raw_months.append(m_label)
    # Prevent adjacent month label collisions (e.g. T11T12)
    heatmap_months = []
    last_lbl_col = -10
    for idx, lbl in enumerate(raw_months):
        if lbl:
            if idx == 0 and any(raw_months[1:3]):
                heatmap_months.append("")
                continue
            if idx - last_lbl_col < 3:
                heatmap_months.append("")
                continue
            last_lbl_col = idx
        heatmap_months.append(lbl)
    for w in range(53):
        week_cells = []
        for d in range(7):
            cell_date = grid_start + timedelta(days=w * 7 + d)
            is_future = cell_date > today
            stats = daily_counts.get(cell_date, {"total": 0, "ac": 0})
            total_c = stats["total"]
            ac_c = stats["ac"]
            if not is_future and start_year <= cell_date <= today:
                total_submissions_year += total_c
                if total_c > 0:
                    active_days_year += 1
            if is_future or total_c == 0:
                level = 0
            elif ac_c == 0:
                level = 1
            elif ac_c == 1:
                level = 2
            elif ac_c <= 3:
                level = 3
            else:
                level = 4
            week_cells.append({
                "date_str": cell_date.strftime("%Y-%m-%d"),
                "count": total_c,
                "ac_count": ac_c,
                "level": level,
                "is_future": is_future,
            })
        heatmap_weeks.append(week_cells)

    # Topic strengths from REAL AC problems
    group_totals = dict(
        Problem.get_public_problems()
        .values("group_id")
        .annotate(c=Count("id"))
        .values_list("group_id", "c")
    )
    topic_counts = defaultdict(lambda: {"name": "", "group_id": None, "solved": 0})
    for prob_id, (gid, gname) in ac_problems.items():
        key = gid or gname
        topic_counts[key]["name"] = gname
        topic_counts[key]["group_id"] = gid
        topic_counts[key]["solved"] += 1

    sorted_topics = sorted(
        topic_counts.values(),
        key=lambda x: (
            x["group_id"] is None or x["name"] in ("Uncategorized", "Khác"),
            -x["solved"],
        ),
    )[:8]
    topic_strengths = []
    for idx, top_item in enumerate(sorted_topics):
        total_in_group = max(group_totals.get(top_item["group_id"], top_item["solved"]), top_item["solved"], 1)
        real_pct = round((top_item["solved"] / total_in_group) * 100, 1)
        pct = min(100.0, max(2.0, real_pct))
        topic_strengths.append({
            "name": translate_topic_name(top_item["name"]),
            "solved": top_item["solved"],
            "total": total_in_group,
            "pct": pct,
            "real_pct": real_pct,
            "color": TOPIC_PALETTE[idx % len(TOPIC_PALETTE)],
        })

    likes_received = CommunityArticle.objects.filter(author=profile).aggregate(c=Count("likes"))["c"] or 0
    solved_count = len(ac_problems)
    total_xp = max(0, solved_count * 100 + longest_streak * 20 + likes_received * 15)

    streak_obj, _ = UserStreak.objects.get_or_create(profile=profile)
    last_ac = max(ac_dates_set) if ac_dates_set else None
    changed = False
    if streak_obj.current_streak != current_streak:
        streak_obj.current_streak = current_streak
        changed = True
    if streak_obj.longest_streak != longest_streak:
        streak_obj.longest_streak = longest_streak
        changed = True
    if streak_obj.last_ac_date != last_ac:
        streak_obj.last_ac_date = last_ac
        changed = True
    if streak_obj.total_xp != total_xp:
        streak_obj.total_xp = total_xp
        changed = True
    if changed:
        streak_obj.save()

    avatar_frame = get_avatar_frame(solved_count, streak_obj.battle_elo)
    certs = list(RoadmapCertificate.objects.filter(profile=profile).order_by("-issued_at"))
    duel_wins = DuelRoom.objects.filter(winner=profile, status="finished").count()

    def _badge(name, desc, icon, cur, tgt, color):
        cur_val = min(cur, tgt)
        return {
            "name": name,
            "desc": desc,
            "icon": icon,
            "unlocked": cur >= tgt,
            "current": cur_val,
            "target": tgt,
            "pct": min(100, round(cur_val * 100 / tgt)) if tgt > 0 else 100,
            "color": color,
        }

    badges = [
        _badge(t("Khởi hành", "First Step"), t("Giải thành công bài tập đầu tiên", "Solve your first problem"), "fa-flag", solved_count, 1, "#10B981"),
        _badge(t("Chiến binh 7 ngày", "7-Day Warrior"), t("Duy trì chuỗi AC 7 ngày liên tiếp", "Maintain a 7-day AC streak"), "fa-fire", longest_streak, 7, "#F97316"),
        _badge(t("50 Bài AC", "50 AC Club"), t("Chinh phục 50 bài tập trên Arena", "Solve 50 problems on Arena"), "fa-check-circle", solved_count, 50, "#3B82F6"),
        _badge(t("150 Bài AC", "150 AC Master"), t("Chinh phục 150 bài tập thuật toán", "Solve 150 algorithmic problems"), "fa-star", solved_count, 150, "#8B5CF6"),
        _badge(t("Đấu sĩ 1v1", "1v1 Duelist"), t("Chiến thắng trận Speed Duel 1v1", "Win a 1v1 Speed Duel match"), "fa-bolt", duel_wins, 1, "#EAB308"),
        _badge(t("Học giả Chứng chỉ", "Certified Scholar"), t("Nhận chứng chỉ Hoàn thành Lộ trình", "Earn a Roadmap Certificate"), "fa-certificate", len(certs), 1, "#EC4899"),
    ]

    return {
        "heatmap_weeks": heatmap_weeks,
        "heatmap_months": heatmap_months,
        "active_days_year": active_days_year,
        "total_submissions_year": total_submissions_year,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "total_xp": total_xp,
        "battle_elo": streak_obj.battle_elo,
        "avatar_frame": avatar_frame,
        "topic_strengths": topic_strengths,
        "badges": badges,
        "badges_unlocked": sum(1 for b in badges if b["unlocked"]),
        "certificates": certs,
        "duel_wins": duel_wins,
        "real_solved_count": solved_count,
    }


def compute_timeframe_rankings(timeframe="all"):
    if timeframe == "all":
        return None
    now = timezone.now()
    if timeframe == "day":
        cutoff = now - timedelta(days=1)
    elif timeframe == "week":
        cutoff = now - timedelta(days=7)
    else:
        cutoff = now - timedelta(days=30)

    ac_rows = (
        Submission.objects.filter(
            result="AC",
            is_archived=False,
            date__gte=cutoff,
            user__is_unlisted=False,
            user__user__is_staff=False,
            user__user__is_superuser=False,
            problem__is_public=True,
        )
        .values_list("user_id", "problem_id", "problem__points")
    )
    user_probs = defaultdict(dict)
    for uid, pid, pts in ac_rows:
        if pid not in user_probs[uid]:
            user_probs[uid][pid] = float(pts or 0)

    if not user_probs:
        return []

    profiles = {
        p.id: p
        for p in Profile.objects.filter(
            id__in=list(user_probs.keys()),
            is_unlisted=False,
            user__is_staff=False,
            user__is_superuser=False,
        )
        .select_related("user", "arena_streak")
        .prefetch_related("organizations")
    }
    results = []
    for uid, probs_map in user_probs.items():
        prof = profiles.get(uid)
        if prof is None:
            continue
        prof.period_solved = len(probs_map)
        prof.period_points = round(sum(probs_map.values()))
        prof.avatar_frame = get_avatar_frame(prof.problem_count)
        streak_obj = getattr(prof, "arena_streak", None)
        prof.streak_days = streak_obj.current_streak if streak_obj else 0
        results.append(prof)

    results.sort(key=lambda p: (p.period_points, p.period_solved, p.performance_points), reverse=True)
    for idx, prof in enumerate(results, start=1):
        prof.rank = idx
    return results


def generate_problem_hints(problem):
    desc_excerpt = (problem.description or "")[:3000]
    tags = ", ".join(problem.types.values_list("full_name", flat=True)) or "Thuật toán"
    group_name = problem.group.full_name if problem.group else "Tổng hợp"
    messages = [
        {
            "role": "system",
            "content": (
                "Bạn là huấn luyện viên đội tuyển Chuyên Tin / HSG Quốc gia Việt Nam. "
                "Hãy tạo hệ thống gợi ý 3 tầng và lời giải chuẩn bằng tiếng Việt cho bài tập lập trình. "
                "Trả về ĐÚNG 1 JSON object hợp lệ (không thêm giải thích ngoài JSON) với các key: "
                '"hint_1" (gợi ý hướng tư duy/thuật toán chính, 1-2 câu), '
                '"hint_2" (phân tích chi tiết trạng thái/cấu trúc dữ liệu/bẫy tràn số/biên, 2-4 câu), '
                '"hint_3" (từng bước thuật toán giả mã rõ ràng trước khi code), '
                '"complexity_note" (độ phức tạp Thời gian & Không gian chuẩn Big-O, ngắn gọn), '
                '"editorial_md" (bài giảng phân tích lời giải hoàn chỉnh Markdown), '
                '"sample_code_cpp" (code mẫu C++20 sạch sẽ dùng cin/cout và Fast I/O, không dùng freopen).'
            ),
        },
        {
            "role": "user",
            "content": (
                f"Mã bài: {problem.code}\nTên bài: {problem.name}\n"
                f"Chủ đề: {group_name} | Tags: {tags}\n"
                f"Giới hạn: {problem.time_limit}s, {problem.memory_limit} KB | Điểm: {problem.points}\n\n"
                f"Đề bài:\n{desc_excerpt}"
            ),
        },
    ]
    raw = call_arena_llm(messages, max_tokens=1600, temperature=0.25, timeout=90, retries=1)
    try:
        data = extract_json_block(raw)
    except ArenaLLMError:
        import re as _re
        cpp_m = _re.search(r"```(?:cpp|c\+\+)?\s*([\s\S]*?)```", raw, _re.IGNORECASE)
        cpp_code = cpp_m.group(1).strip() if cpp_m else ""
        plain = _re.sub(r"```[\s\S]*?```", "", raw).strip()
        paras = [p.strip() for p in _re.split(r"\n{2,}", plain) if p.strip()]
        data = {
            "hint_1": paras[0] if len(paras) >= 1 else "Đọc kỹ giới hạn dữ liệu và thử mô phỏng bằng tay trên các test ví dụ.",
            "hint_2": paras[1] if len(paras) >= 2 else (paras[0] if paras else "Kiểm tra kiểu dữ liệu (long long) và độ phức tạp vòng lặp."),
            "hint_3": "\n\n".join(paras[2:4]) if len(paras) >= 3 else "Cài đặt thuật toán theo phân tích chi tiết bên dưới.",
            "complexity_note": "Xem chi tiết trong lời giải",
            "editorial_md": plain or raw,
            "sample_code_cpp": cpp_code,
        }

    hint_obj, _ = ProblemHint.objects.update_or_create(
        problem=problem,
        defaults={
            "hint_1": str(data.get("hint_1", "")).strip(),
            "hint_2": str(data.get("hint_2", "")).strip(),
            "hint_3": str(data.get("hint_3", "")).strip(),
            "complexity_note": str(data.get("complexity_note", ""))[:160].strip(),
            "editorial_md": str(data.get("editorial_md", "")).strip(),
            "sample_code_cpp": str(data.get("sample_code_cpp", "")).strip(),
            "generated_by_ai": True,
        },
    )

    # Also ensure native DMOJ Solution object exists if not yet created
    if not Solution.objects.filter(problem=problem).exists() and (hint_obj.editorial_md or hint_obj.sample_code_cpp):
        sol_md = hint_obj.editorial_md
        if hint_obj.complexity_note:
            sol_md = f"**Độ phức tạp:** `{hint_obj.complexity_note}`\n\n" + sol_md
        if hint_obj.sample_code_cpp:
            sol_md += f"\n\n### Code mẫu (C++20)\n```cpp\n{hint_obj.sample_code_cpp}\n```"
        Solution.objects.create(
            problem=problem,
            is_public=True,
            publish_on=timezone.now() - timedelta(minutes=1),
            content=sol_md,
        )
    return hint_obj


def ask_ai_sensei(profile, problem, source_code, language, verdict="", mode="debug", user_question=""):
    from arena.billing import get_user_sensei_daily_limit, has_roadmap_pro_access
    today_start = timezone.localtime(timezone.now()).replace(hour=0, minute=0, second=0, microsecond=0)
    daily_limit = get_user_sensei_daily_limit(profile.user)
    used_today = AISenseiLog.objects.filter(profile=profile, created_at__gte=today_start).count()
    if used_today >= daily_limit:
        is_pro = has_roadmap_pro_access(profile.user)
        msg = (
            f"Bạn đã dùng hết {daily_limit} lượt AI Sensei trong ngày hôm nay. Hãy quay lại vào ngày mai nhé!"
            if is_pro
            else f"Bạn đã dùng hết {daily_limit} lượt AI Sensei miễn phí hôm nay. Ủng hộ duy trì máy chủ từ 159k/năm để nhận 60–150 lượt/ngày nhé!"
        )
        return {
            "ok": False,
            "error": msg,
            "remaining": 0,
            "daily_limit": daily_limit,
            "upgrade_url": "/arena/upgrade/" if not is_pro else "",
        }

    desc_excerpt = (problem.description or "")[:2500]
    code_excerpt = (source_code or "")[:3500]
    mode_instructions = {
        "debug": "Phân tích lỗi sai tiềm ẩn (WA, tràn số int/long long, trường hợp biên, TLE độ phức tạp, lỗi bộ nhớ/RE) trong code của học sinh. Nếu tìm thấy lỗ hổng, hãy tạo 1 test case nhỏ minh họa khiến code sai để học sinh tự debug.",
        "complexity": "Đánh giá chi tiết độ phức tạp Thời gian & Bộ nhớ của code hiện tại so với giới hạn bài toán, chỉ ra nút thắt cổ chai nếu có và gợi ý hướng tối ưu.",
        "approach": "Gợi ý tư duy giải bài theo từng bước ngắn gọn (không viết code giải hoàn chỉnh).",
    }
    extra_rule = mode_instructions.get(mode, mode_instructions["debug"])

    messages = [
        {
            "role": "system",
            "content": (
                "Bạn là AI Sensei - trợ giảng sư phạm môn Chuyên Tin trên VCoder Arena. "
                "NGUYÊN TẮC VÀNG: Trả lời bằng tiếng Việt súc tích, rõ ràng, dễ hiểu cho học sinh cấp 2/cấp 3; "
                "TUYỆT ĐỐI KHÔNG chép sẵn toàn bộ code AC hoàn chỉnh cho học sinh nộp bài, mà chỉ chỉ rõ chỗ sai, giải thích nguyên nhân, "
                "cho ví dụ test nhỏ phản chứng (nếu cần) và gợi ý hướng sửa. "
                + extra_rule
            ),
        },
        {
            "role": "user",
            "content": (
                f"Bài: {problem.code} - {problem.name} (TL: {problem.time_limit}s, ML: {problem.memory_limit}KB)\n"
                f"Đề bài:\n{desc_excerpt}\n\n"
                f"Ngôn ngữ: {language} | Kết quả gần nhất: {verdict or 'Chưa nộp'}\n"
                f"Câu hỏi thêm: {user_question or 'Không có'}\n\n"
                f"Code hiện tại:\n```\n{code_excerpt or '(Trống)'}\n```"
            ),
        },
    ]
    reply = call_arena_llm(messages, max_tokens=1200, temperature=0.35, timeout=90, retries=1)
    AISenseiLog.objects.create(
        profile=profile,
        problem=problem,
        mode=mode,
        verdict=(verdict or "")[:16],
        language=(language or "")[:32],
        code_excerpt=code_excerpt[:1500],
        response_md=reply,
    )
    return {
        "ok": True,
        "response_md": reply,
        "remaining": max(0, daily_limit - used_today - 1),
        "daily_limit": daily_limit,
    }


def evaluate_user_certificates(profile):
    from judge.views.roadmap import build_roadmap_data

    rm = build_roadmap_data(profile.user, include_problems=False)
    existing = {c.track_key: c for c in RoadmapCertificate.objects.filter(profile=profile)}

    tracks = []
    # Main Level tracks + Overall
    main_defs = [
        ("basic", t("Chứng chỉ Chặng Cơ Bản (Level Basic)", TRACK_TITLE_EN["basic"]), rm["basic_track"]["solved"], rm["basic_track"]["total"]),
        ("advanced", t("Chứng chỉ Chặng Nâng Cao (Level Advanced)", TRACK_TITLE_EN["advanced"]), rm["advanced_track"]["solved"], rm["advanced_track"]["total"]),
        ("overall", t("Chứng chỉ Toàn Lộ Trình Chuyên Tin VCoder", TRACK_TITLE_EN["overall"]), rm["total_solved"], rm["total_problems"]),
    ]
    for key, title, solved, total in main_defs:
        pct = round((solved / total) * 100, 1) if total > 0 else 0.0
        tracks.append({
            "track_key": key,
            "track_title": title,
            "solved": solved,
            "total": total,
            "pct": pct,
            "eligible": total > 0 and pct >= 80.0,
            "certificate": existing.get(key),
            "tier": "major",
        })

    for cat in rm.get("categories", []):
        key = f"cat_{cat['slug']}"
        solved = cat.get("solved_count", 0)
        total = cat.get("total_count", 0)
        pct = round((solved / total) * 100, 1) if total > 0 else 0.0
        tracks.append({
            "track_key": key,
            "track_title": t(f"Chứng chỉ Chuyên đề: {cat['title']}", f"Track Certificate: {cat['title']}"),
            "solved": solved,
            "total": total,
            "pct": pct,
            "eligible": total > 0 and pct >= 80.0,
            "certificate": existing.get(key),
            "tier": "stage",
        })
    return tracks


def issue_certificate(profile, track_key, allow_staff_override=False):
    tracks = {t["track_key"]: t for t in evaluate_user_certificates(profile)}
    tr_obj = tracks.get(track_key)
    if not tr_obj:
        return None, ("Không tìm thấy lộ trình hợp lệ." if (_get_language() or "en").lower().startswith("vi") else "Valid track not found.")
    if tr_obj["certificate"]:
        return tr_obj["certificate"], None
    if not tr_obj["eligible"] and not allow_staff_override:
        pct_now = tr_obj["pct"]
        msg = (
            f"Bạn cần hoàn thành tối thiểu 80% ({pct_now}% hiện tại) để nhận chứng chỉ này."
            if (_get_language() or "en").lower().startswith("vi")
            else f"Complete at least 80% ({pct_now}% currently) to claim this certificate."
        )
        return None, msg

    cert_code = f"VC-{uuid.uuid4().hex[:8].upper()}"
    cert = RoadmapCertificate.objects.create(
        profile=profile,
        track_key=tr_obj["track_key"],
        track_title=tr_obj["track_title"],
        solved_count=tr_obj["solved"],
        total_count=tr_obj["total"],
        completion_pct=tr_obj["pct"],
        cert_code=cert_code,
    )
    return cert, None


def create_duel_room(creator_profile, difficulty="basic", problem_count=2, duration_minutes=20):
    public_qs = Problem.get_public_problems().filter(is_organization_private=False)
    if difficulty == "basic":
        pool = list(public_qs.filter(points__lte=10).values_list("id", flat=True))
    elif difficulty == "intermediate":
        pool = list(public_qs.filter(points__gt=10, points__lte=25).values_list("id", flat=True))
    else:
        pool = list(public_qs.filter(points__gt=20).values_list("id", flat=True))
    if len(pool) < problem_count:
        pool = list(public_qs.values_list("id", flat=True))

    # Exclude problems creator has already solved if enough remain
    solved_creator = set(
        Submission.objects.filter(user=creator_profile, result="AC").values_list("problem_id", flat=True)
    )
    unsolved_pool = [pid for pid in pool if pid not in solved_creator]
    chosen_pool = unsolved_pool if len(unsolved_pool) >= problem_count else pool
    selected_ids = random.sample(chosen_pool, min(problem_count, len(chosen_pool)))

    code = uuid.uuid4().hex[:6].upper()
    while DuelRoom.objects.filter(code=code).exists():
        code = uuid.uuid4().hex[:6].upper()

    duel = DuelRoom.objects.create(
        code=code,
        creator=creator_profile,
        difficulty=difficulty,
        problem_count=len(selected_ids),
        duration_minutes=max(5, min(90, int(duration_minutes))),
        status="waiting",
    )
    if selected_ids:
        duel.problems.add(*selected_ids)
    return duel


def join_duel_room(duel, opponent_profile):
    with transaction.atomic():
        locked = DuelRoom.objects.select_for_update().get(pk=duel.pk)
        if locked.status != "waiting" or locked.opponent_id is not None:
            return locked, False
        if locked.creator_id == opponent_profile.id:
            return locked, False
        now = timezone.now()
        locked.opponent = opponent_profile
        locked.status = "active"
        locked.started_at = now
        locked.ends_at = now + timedelta(minutes=locked.duration_minutes)
        locked.save(update_fields=["opponent", "status", "started_at", "ends_at"])
        return locked, True


def update_duel_room_state(duel):
    problems = list(duel.problems.all().order_by("points", "id"))
    players = [duel.creator] + ([duel.opponent] if duel.opponent else [])
    scoreboard = {}

    if duel.started_at:
        problem_ids = [p.id for p in problems]
        player_ids = [pl.id for pl in players]
        subs = list(
            Submission.objects.filter(
                user_id__in=player_ids,
                problem_id__in=problem_ids,
                date__gte=duel.started_at,
            )
            .exclude(result="")
            .order_by("id")
            .values("id", "user_id", "problem_id", "result", "date")
        )
        for pl in players:
            solved_map = {}
            attempts_map = defaultdict(int)
            for s in subs:
                if s["user_id"] != pl.id:
                    continue
                pid = s["problem_id"]
                if pid in solved_map:
                    continue
                attempts_map[pid] += 1
                if s["result"] == "AC":
                    secs = int(max(0, (s["date"] - duel.started_at).total_seconds()))
                    solved_map[pid] = {
                        "time_sec": secs,
                        "attempts": attempts_map[pid],
                        "submission_id": s["id"],
                    }
            total_solved = len(solved_map)
            total_penalty = sum(
                v["time_sec"] + (v["attempts"] - 1) * 120 for v in solved_map.values()
            )
            scoreboard[pl.id] = {
                "profile": pl,
                "solved_map": solved_map,
                "attempts_map": dict(attempts_map),
                "total_solved": total_solved,
                "total_penalty": total_penalty,
            }

    now = timezone.now()
    if duel.status == "active" and duel.opponent and duel.ends_at:
        c_stats = scoreboard.get(duel.creator_id, {"total_solved": 0, "total_penalty": 0})
        o_stats = scoreboard.get(duel.opponent_id, {"total_solved": 0, "total_penalty": 0})
        all_solved_winner = None
        if duel.problem_count > 0:
            if c_stats["total_solved"] >= duel.problem_count and o_stats["total_solved"] < duel.problem_count:
                all_solved_winner = duel.creator_id
            elif o_stats["total_solved"] >= duel.problem_count and c_stats["total_solved"] < duel.problem_count:
                all_solved_winner = duel.opponent_id

        if all_solved_winner or now >= duel.ends_at:
            with transaction.atomic():
                locked = DuelRoom.objects.select_for_update().get(pk=duel.pk)
                if locked.status == "active":
                    winner_id = all_solved_winner
                    if winner_id is None:
                        c_key = (c_stats["total_solved"], -c_stats["total_penalty"])
                        o_key = (o_stats["total_solved"], -o_stats["total_penalty"])
                        if c_key > o_key and c_stats["total_solved"] > 0:
                            winner_id = locked.creator_id
                        elif o_key > c_key and o_stats["total_solved"] > 0:
                            winner_id = locked.opponent_id
                    locked.status = "finished"
                    locked.winner_id = winner_id
                    locked.save(update_fields=["status", "winner"])

                    if winner_id is not None:
                        loser_id = locked.opponent_id if winner_id == locked.creator_id else locked.creator_id
                        w_streak, _ = UserStreak.objects.get_or_create(profile_id=winner_id)
                        l_streak, _ = UserStreak.objects.get_or_create(profile_id=loser_id)
                        w_streak.battle_elo += 25
                        l_streak.battle_elo = max(800, l_streak.battle_elo - 15)
                        w_streak.save(update_fields=["battle_elo"])
                        l_streak.save(update_fields=["battle_elo"])
                    duel = locked

    remaining_seconds = 0
    if duel.status == "active" and duel.ends_at:
        remaining_seconds = max(0, int((duel.ends_at - now).total_seconds()))

    return {
        "duel": duel,
        "problems": problems,
        "scoreboard": scoreboard,
        "remaining_seconds": remaining_seconds,
    }


def make_unique_article_slug(title):
    base = slugify(title) or "bai-viet"
    slug = base[:140]
    if not CommunityArticle.objects.filter(slug=slug).exists():
        return slug
    return f"{slug[:130]}-{uuid.uuid4().hex[:6]}"
