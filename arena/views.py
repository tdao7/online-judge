import csv
import json
import re
import uuid
from collections import Counter, defaultdict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Q
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST

from judge.models import BlogPost, Contest, ContestParticipation, Problem, Profile, Submission
from .llm_client import ArenaLLMError
from .models import (
    AISenseiLog,
    Classroom,
    ClassroomAssignment,
    CommunityArticle,
    DuelRoom,
    ProblemHint,
    RoadmapCertificate,
    UserProblemNote,
    UserStreak,
)
from .services import (
    ask_ai_sensei,
    clean_markdown_excerpt,
    create_duel_room,
    evaluate_user_certificates,
    generate_problem_hints,
    get_avatar_frame,
    get_community_categories,
    get_community_category_label,
    get_duel_difficulty_label,
    get_duel_status_label,
    get_exam_category,
    issue_certificate,
    join_duel_room,
    make_unique_article_slug,
    t,
    translate_topic_name,
    update_duel_room_state,
)


def _seo_ctx(request, title, description, og_type="website", json_ld_obj=None):
    return {
        "meta_description": description,
        "og_title": f"{title} — VCoder Arena",
        "og_type": og_type,
        "json_ld": json.dumps(json_ld_obj, ensure_ascii=False) if json_ld_obj else "",
    }


def _get_accessible_problem(request, code):
    problem = get_object_or_404(Problem, code=code)
    if not problem.is_accessible_by(request.user):
        return None
    return problem


def _normalize_article_md_and_toc(md_text):
    lines = (md_text or "").splitlines()
    # Find minimum heading level >= 2 outside fenced code blocks so top section becomes <h2>
    min_level = 6
    in_code = False
    has_any_h = False
    for ln in lines:
        if ln.strip().startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            mh = re.match(r"^(#{2,6})\s+", ln)
            if mh:
                has_any_h = True
                min_level = min(min_level, len(mh.group(1)))
    shift = max(0, min_level - 2) if has_any_h else 0

    normalized = []
    toc_items = []
    in_code = False
    for idx, ln in enumerate(lines):
        if ln.strip().startswith("```"):
            in_code = not in_code
            normalized.append(ln)
            continue
        if not in_code and shift > 0:
            mh = re.match(r"^(#{2,6})(\s+.+)$", ln)
            if mh:
                new_lvl = max(2, len(mh.group(1)) - shift)
                ln = ("#" * new_lvl) + mh.group(2)
        if not in_code:
            m2 = re.match(r"^##\s+(.+)$", ln)
            m3 = re.match(r"^###\s+(.+)$", ln)
            if m2 or m3:
                raw_title = (m2 or m3).group(1).strip()
                # Format raw ASCII math comparators/exponents in headings cleanly
                ln = ln.replace(" >= ", " ≥ ").replace(" <= ", " ≤ ").replace("10^5", "10⁵").replace("10^6", "10⁶").replace("10^9", "10⁹").replace("10^18", "10¹⁸")
                clean_title = re.sub(r"`([^`]+)`", r"\1", raw_title)
                clean_title = re.sub(r"\*\*(.+?)\*\*", r"\1", clean_title).strip()
                clean_title = clean_title.replace(" >= ", " ≥ ").replace(" <= ", " ≤ ").replace("10^5", "10⁵").replace("10^6", "10⁶").replace("10^9", "10⁹").replace("10^18", "10¹⁸")
                toc_items.append({
                    "level": 2 if m2 else 3,
                    "title": clean_title,
                    "anchor": slugify(clean_title) or f"sec-{idx}",
                })
        normalized.append(ln)
    return "\n".join(normalized), toc_items


def problem_hints_api(request, code):
    problem = _get_accessible_problem(request, code)
    if problem is None:
        return JsonResponse({"error": "Không tìm thấy bài tập hoặc bạn không có quyền truy cập."}, status=404)


    if getattr(request, "in_contest", False):
        return JsonResponse({"error": "Gợi ý & lời giải bị khóa trong khi đang thi."}, status=403)

    has_solved = False
    if request.user.is_authenticated and hasattr(request.user, "profile"):
        has_solved = Submission.objects.filter(
            user=request.user.profile, problem=problem, result="AC"
        ).exists()

    hint_obj = ProblemHint.objects.filter(problem=problem).first()

    if request.method == "POST":
        return JsonResponse({
            "ok": False,
            "coming_soon": True,
            "error": t(
                "Tính năng tự động tạo gợi ý bằng AI đang được hoàn thiện (Coming Soon).",
                "AI hint generation is Coming Soon.",
            ),
        }, status=503)

    if hint_obj is None:
        return JsonResponse({"exists": False, "has_solved": has_solved})

    unlock_editorial = request.GET.get("unlock") == "1" or request.method == "POST"
    has_editorial = bool(hint_obj.editorial_md or hint_obj.sample_code_cpp)

    payload = {
        "exists": True,
        "has_solved": has_solved,
        "has_editorial": has_editorial,
        "editorial_unlocked": unlock_editorial,
        "hint_1": hint_obj.hint_1,
        "hint_2": hint_obj.hint_2,
        "hint_3": hint_obj.hint_3,
        "complexity_note": hint_obj.complexity_note,
        "updated_at": hint_obj.updated_at.strftime("%Y-%m-%d %H:%M"),
    }
    if unlock_editorial:
        payload["editorial_md"] = hint_obj.editorial_md
        payload["sample_code_cpp"] = hint_obj.sample_code_cpp
    return JsonResponse(payload)


@require_POST
def problem_sensei_api(request, code):
    return JsonResponse({
        "ok": False,
        "coming_soon": True,
        "error": t(
            "AI Sensei hiện đang được hoàn thiện (Coming Soon — dự kiến sắp ra mắt).",
            "AI Sensei is Coming Soon.",
        ),
    }, status=503)

    problem = _get_accessible_problem(request, code)
    if problem is None:
        return JsonResponse({"error": "Không tìm thấy bài tập."}, status=404)


    if getattr(request, "in_contest", False):
        return JsonResponse({"error": "AI Sensei bị tắt trong thời gian thi thật."}, status=403)

    priv = getattr(request.user, "privacy_profile", None)
    if priv is None or not priv.allow_ai_processing or priv.restriction_requested:
        from django.urls import reverse
        return JsonResponse({
            "error": t(
                "Bạn chưa bật quyền xử lý AI Sensei (dữ liệu hành vi học tập theo NĐ 356/2025). Hãy kích hoạt trong Trung tâm Quyền riêng tư.",
                "AI Sensei processing consent is disabled (ND 356/2025). Enable it in Privacy Center.",
            ),
            "requires_ai_consent": True,
            "privacy_url": reverse("privacy_center"),
        }, status=403)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except ValueError:
        return JsonResponse({"error": "Dữ liệu JSON không hợp lệ."}, status=400)

    source_code = str(body.get("source_code", ""))
    language = str(body.get("language", "C++20"))
    verdict = str(body.get("verdict", ""))
    mode = str(body.get("mode", "debug"))
    question = str(body.get("question", ""))

    if mode not in ("debug", "complexity", "approach"):
        mode = "debug"

    if mode in ("debug", "complexity") and not source_code.strip():
        return JsonResponse({"error": "Hãy viết hoặc dán code của bạn vào trình soạn thảo trước khi nhờ AI Sensei phân tích."}, status=400)

    try:
        res = ask_ai_sensei(
            request.user.profile,
            problem,
            source_code=source_code,
            language=language,
            verdict=verdict,
            mode=mode,
            user_question=question,
        )
    except ArenaLLMError as exc:
        return JsonResponse({"error": f"AI Sensei tạm gián đoạn: {exc}"}, status=502)

    if not res.get("ok"):
        return JsonResponse(res, status=429)
    return JsonResponse(res)


def problem_note_api(request, code):
    problem = _get_accessible_problem(request, code)
    if problem is None:
        return JsonResponse({"error": "Problem not found"}, status=404)

    if not request.user.is_authenticated or not hasattr(request.user, "profile"):
        if request.method == "GET":
            return JsonResponse({"authenticated": False, "note_md": "", "is_bookmarked": False, "needs_review": False})
        return JsonResponse({"error": "Vui lòng đăng nhập để lưu ghi chú."}, status=401)

    profile = request.user.profile
    if request.method == "GET":
        note = UserProblemNote.objects.filter(profile=profile, problem=problem).first()
        return JsonResponse({
            "authenticated": True,
            "note_md": note.note_md if note else "",
            "is_bookmarked": note.is_bookmarked if note else False,
            "needs_review": note.needs_review if note else False,
            "updated_at": note.updated_at.strftime("%H:%M %d/%m/%Y") if note else "",
        })

    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except ValueError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    note, _ = UserProblemNote.objects.get_or_create(profile=profile, problem=problem)
    if "note_md" in body:
        note.note_md = str(body["note_md"])[:8000]
    if "is_bookmarked" in body:
        note.is_bookmarked = bool(body["is_bookmarked"])
    if "needs_review" in body:
        note.needs_review = bool(body["needs_review"])
    note.save()
    return JsonResponse({
        "ok": True,
        "note_md": note.note_md,
        "is_bookmarked": note.is_bookmarked,
        "needs_review": note.needs_review,
        "updated_at": note.updated_at.strftime("%H:%M %d/%m/%Y"),
    })


@require_GET
def problem_top_runtime_api(request, code):
    problem = _get_accessible_problem(request, code)
    if problem is None:
        return JsonResponse({"error": "Problem not found"}, status=404)

    ac_subs = (
        Submission.objects.filter(
            problem=problem,
            result="AC",
            is_archived=False,
            user__is_unlisted=False,
            user__user__is_staff=False,
            user__user__is_superuser=False,
        )
        .select_related("user__user", "language")
        .order_by("time", "memory", "id")[:100]
    )
    seen_users = set()
    rows = []
    for sub in ac_subs:
        if sub.user_id in seen_users:
            continue
        seen_users.add(sub.user_id)
        rows.append({
            "rank": len(rows) + 1,
            "username": sub.user.user.username,
            "display_name": sub.user.display_name,
            "language": sub.language.name,
            "time_ms": round((sub.time or 0.0) * 1000, 1),
            "memory_mb": round((sub.memory or 0.0) / 1024.0, 2),
            "date": timezone.localtime(sub.date).strftime("%d/%m/%Y"),
            "submission_id": sub.id,
        })
        if len(rows) >= 20:
            break
    return JsonResponse({"rows": rows})


@login_required
def user_notes_view(request):
    filter_mode = request.GET.get("filter", "all")
    all_notes = UserProblemNote.objects.filter(profile=request.profile).select_related("problem", "problem__group")
    total_notes = all_notes.count()
    review_count = all_notes.filter(needs_review=True).count()
    bookmark_count = all_notes.filter(is_bookmarked=True).count()
    written_count = all_notes.exclude(note_md="").count()

    qs = all_notes
    if filter_mode == "bookmarked":
        qs = qs.filter(is_bookmarked=True)
    elif filter_mode == "review":
        qs = qs.filter(needs_review=True)
    elif filter_mode == "notes":
        qs = qs.exclude(note_md="")

    title = "Sổ tay & Bài cần ôn tập"
    desc = "Quản lý ghi chú cá nhân, danh sách bài tập yêu thích và đánh dấu bài cần ôn lại trước kỳ thi Chuyên Tin trên VCoder Arena."
    ctx = {
        "title": title,
        "notes": list(qs[:200]),
        "filter_mode": filter_mode,
        "total_notes": total_notes,
        "review_count": review_count,
        "bookmark_count": bookmark_count,
        "written_count": written_count,
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, desc))
    return render(request, "arena/notes.html", ctx)


def exams_hub_view(request):
    cat_filter = request.GET.get("cat", "all")
    q = (request.GET.get("q") or "").strip()

    contests = (
        Contest.objects.filter(is_visible=True, is_organization_private=False)
        .prefetch_related("tags", "contest_problems__problem")
        .order_by("-start_time")
    )
    solved_ids = set()
    if request.user.is_authenticated and hasattr(request.user, "profile"):
        solved_ids = set(
            Submission.objects.filter(user=request.user.profile, result="AC").values_list("problem_id", flat=True)
        )

    part_counts = dict(
        ContestParticipation.objects.values("contest_id")
        .annotate(c=Count("user_id", distinct=True))
        .values_list("contest_id", "c")
    )

    all_cards = []
    cat_counts = Counter()
    total_problems_in_exams = 0
    for c in contests:
        cprobs = sorted(list(c.contest_problems.all()), key=lambda cp: cp.order)
        solved_cnt = sum(1 for cp in cprobs if cp.problem_id in solved_ids)
        duration_mins = int(c.time_limit.total_seconds() // 60) if c.time_limit else 0
        cat_slug, category = get_exam_category(c)

        cat_counts[cat_slug] += 1
        total_problems_in_exams += len(cprobs)
        total_points = sum(int(cp.points or 0) for cp in cprobs)
        pct = round(solved_cnt * 100 / len(cprobs)) if cprobs else 0

        all_cards.append({
            "contest": c,
            "cat_slug": cat_slug,
            "category": category,
            "problem_count": len(cprobs),
            "solved_count": solved_cnt,
            "pct": pct,
            "total_points": total_points,
            "participant_count": part_counts.get(c.id, 0) or c.user_count,
            "problems_preview": [cp.problem for cp in cprobs[:4]],
            "duration_mins": duration_mins,
        })

    filtered_cards = all_cards
    if cat_filter in ("chuyentin10", "hsg_tinh", "voi", "weekly"):
        filtered_cards = [x for x in filtered_cards if x["cat_slug"] == cat_filter]
    if q:
        ql = q.lower()
        filtered_cards = [
            x for x in filtered_cards
            if ql in x["contest"].name.lower()
            or ql in x["contest"].key.lower()
            or ql in (x["contest"].summary or "").lower()
        ]

    top_exam_learners = (
        Profile.objects.filter(
            is_unlisted=False,
            user__is_staff=False,
            user__is_superuser=False,
            problem_count__gt=0,
        )
        .select_related("user")
        .order_by("-problem_count", "-points")[:5]
    )

    title = t("Kho Đề thi Thử Chuyên Tin, HSG & Olympic", "Mock Exams & Virtual Olympiad Contests")
    desc = t("Kho đề thi thử tuyển sinh lớp 10 Chuyên Tin, HSG Tỉnh/TP, HSG Quốc gia VOI với chế độ phòng thi ảo bấm giờ chuẩn xác trên VCoder Arena.", "Realistic timed virtual contests and mock exams for Informatics Olympiads and Competitive Programming on VCoder Arena.")
    schema = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": desc,
        "url": request.build_absolute_uri(),
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(all_cards),
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": idx + 1,
                    "name": item["contest"].name,
                    "url": request.build_absolute_uri(reverse("contest_view", args=[item["contest"].key])),
                }
                for idx, item in enumerate(all_cards[:10])
            ],
        },
    }

    ctx = {
        "title": title,
        "exam_cards": filtered_cards,
        "all_exams_count": len(all_cards),
        "total_problems_in_exams": total_problems_in_exams,
        "cat_counts": cat_counts,
        "cat_filter": cat_filter,
        "q": q,
        "top_exam_learners": top_exam_learners,
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, desc, json_ld_obj=schema))
    return render(request, "arena/exams.html", ctx)


@login_required
def certificates_hub_view(request):
    tracks = evaluate_user_certificates(request.profile)
    earned_count = sum(1 for t in tracks if t.get("certificate"))
    eligible_count = sum(1 for t in tracks if t.get("eligible") and not t.get("certificate"))
    title = "Chứng chỉ Hoàn thành Lộ trình"
    desc = "Nhận chứng chỉ xác thực năng lực thuật toán và lập trình Chuyên Tin khi hoàn thành từ 80% các chặng học tập trên VCoder Arena."
    ctx = {
        "title": title,
        "tracks": tracks,
        "earned_count": earned_count,
        "eligible_count": eligible_count,
        "total_tracks": len(tracks),
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, desc))
    return render(request, "arena/certificates.html", ctx)


@login_required
@require_POST
def claim_certificate_view(request, track_key):
    cert, err = issue_certificate(request.profile, track_key, allow_staff_override=request.user.is_staff)
    if err:
        messages.error(request, err)
        return redirect("arena_certificates")
    messages.success(request, f"Đã cấp chứng chỉ {cert.cert_code} thành công!")
    return redirect("arena_certificate_detail", cert_code=cert.cert_code)


def certificate_detail_view(request, cert_code):
    cert = get_object_or_404(RoadmapCertificate.objects.select_related("profile__user"), cert_code=cert_code)
    title = t(f"Chứng chỉ {cert.cert_code} — {cert.profile.display_name}", f"Certificate {cert.cert_code} — {cert.profile.display_name}")
    desc = t(f"Chứng chỉ xác thực {cert.profile.display_name} đã hoàn thành {cert.completion_pct}% {cert.track_title} trên VCoder Arena.", f"Verified certificate for {cert.profile.display_name} achieving {cert.completion_pct}% completion in {cert.track_title} on VCoder Arena.")
    schema = {
        "@context": "https://schema.org",
        "@type": "EducationalOccupationalCredential",
        "name": cert.track_title,
        "description": desc,
        "credentialCategory": "certificate",
        "recognizedBy": {"@type": "Organization", "name": "VCoderLog Arena"},
    }
    ctx = {
        "title": title,
        "cert": cert,
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, desc, json_ld_obj=schema))
    return render(request, "arena/certificate_detail.html", ctx)


@login_required
def duels_lobby_view(request):
    waiting_duels = list(DuelRoom.objects.filter(status="waiting").select_related("creator__user")[:20])
    recent_duels = list(
        DuelRoom.objects.filter(status__in=("active", "finished"))
        .select_related("creator__user", "opponent__user", "winner__user")[:15]
    )
    active_count = DuelRoom.objects.filter(status="active").count()
    finished_count = DuelRoom.objects.filter(status="finished").count()

    top_streaks = list(
        UserStreak.objects.filter(
            profile__is_unlisted=False,
            profile__user__is_staff=False,
            profile__user__is_superuser=False,
        )
        .select_related("profile__user")
        .order_by("-battle_elo", "-total_xp")[:10]
    )
    # Build real W/L & matches stats for top duelists
    finished_all = list(DuelRoom.objects.filter(status="finished").values_list("creator_id", "opponent_id", "winner_id"))
    match_cnt = Counter()
    win_cnt = Counter()
    for cid, oid, wid in finished_all:
        if cid:
            match_cnt[cid] += 1
        if oid:
            match_cnt[oid] += 1
        if wid:
            win_cnt[wid] += 1

    top_duelists = []
    for s in top_streaks:
        pid = s.profile_id
        matches = match_cnt.get(pid, 0)
        wins = win_cnt.get(pid, 0)
        top_duelists.append({
            "streak": s,
            "profile": s.profile,
            "elo": s.battle_elo,
            "matches": matches,
            "wins": wins,
            "win_rate": round(wins * 100 / matches) if matches > 0 else 0,
            "avatar_frame": get_avatar_frame(s.profile.problem_count, s.battle_elo),
        })

    for d in waiting_duels:
        d.difficulty_label = get_duel_difficulty_label(d.difficulty)
        d.status_label = get_duel_status_label(d.status)
    for d in recent_duels:
        d.difficulty_label = get_duel_difficulty_label(d.difficulty)
        d.status_label = get_duel_status_label(d.status)

    title = t("Đấu trường 1v1 Speed Duel", "1v1 Speed Duel Arena")
    desc = t("Thách đấu lập trình 1v1 thời gian thực trên VCoder Arena: chọn đề ngẫu nhiên chưa giải, tính giờ trực tiếp và leo bảng xếp hạng Battle Elo.", "Real-time 1v1 competitive programming code battles with auto-selected unsolved problems and Battle Elo ranking on VCoder Arena.")
    schema = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title,
        "description": desc,
        "url": request.build_absolute_uri(),
    }
    ctx = {
        "title": title,
        "waiting_duels": waiting_duels,
        "recent_duels": recent_duels,
        "top_duelists": top_duelists,
        "waiting_count": len(waiting_duels),
        "active_count": active_count,
        "finished_count": finished_count,
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, desc, json_ld_obj=schema))
    return render(request, "arena/duels_lobby.html", ctx)


@login_required
@require_POST
def duel_create_view(request):
    difficulty = request.POST.get("difficulty", "basic")
    if difficulty not in ("basic", "intermediate", "advanced"):
        difficulty = "basic"
    try:
        problem_count = max(1, min(4, int(request.POST.get("problem_count", 2))))
    except ValueError:
        problem_count = 2
    try:
        duration_minutes = max(10, min(60, int(request.POST.get("duration_minutes", 20))))
    except ValueError:
        duration_minutes = 20

    duel = create_duel_room(
        request.profile,
        difficulty=difficulty,
        problem_count=problem_count,
        duration_minutes=duration_minutes,
    )
    return redirect("arena_duel_room", code=duel.code)


@login_required
def duel_room_view(request, code):
    duel = get_object_or_404(DuelRoom.objects.select_related("creator__user", "opponent__user", "winner__user"), code=code.upper())
    state = update_duel_room_state(duel)
    state["duel"].difficulty_label = get_duel_difficulty_label(state["duel"].difficulty)
    state["duel"].status_label = get_duel_status_label(state["duel"].status)
    title = t(f"Phòng Đấu 1v1 #{state['duel'].code}", f"1v1 Duel Room #{state['duel'].code}")
    desc = t(f"Theo dõi trận đấu tốc độ lập trình 1v1 #{state['duel'].code} trên VCoder Arena.", f"Live 1v1 competitive programming duel scoreboard #{state['duel'].code} on VCoder Arena.")
    ctx = {
        "title": title,
        "duel": state["duel"],
        "problems": state["problems"],
        "scoreboard": state["scoreboard"],
        "remaining_seconds": state["remaining_seconds"],
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, desc))
    return render(request, "arena/duel_room.html", ctx)


@login_required
@require_POST
def duel_join_view(request, code):
    duel = get_object_or_404(DuelRoom, code=code.upper())
    _, joined = join_duel_room(duel, request.profile)
    if not joined:
        messages.warning(request, "Không thể tham gia phòng đấu này (có thể bạn là chủ phòng hoặc phòng đã đủ người).")
    else:
        messages.success(request, "Trận đấu đã bắt đầu! Chúc bạn thi đấu tốt!")
    return redirect("arena_duel_room", code=duel.code)


@require_GET
def duel_state_api(request, code):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'login_required'}, status=401)
    duel = get_object_or_404(DuelRoom.objects.select_related("creator__user", "opponent__user", "winner__user"), code=code.upper())
    state = update_duel_room_state(duel)
    d = state["duel"]
    sb_json = {}
    for pid, data in state["scoreboard"].items():
        sb_json[str(pid)] = {
            "username": data["profile"].user.username,
            "total_solved": data["total_solved"],
            "total_penalty": data["total_penalty"],
            "solved_map": {str(k): v for k, v in data["solved_map"].items()},
        }
    return JsonResponse({
        "code": d.code,
        "status": d.status,
        "remaining_seconds": state["remaining_seconds"],
        "opponent": d.opponent.user.username if d.opponent else None,
        "winner": d.winner.user.username if d.winner else None,
        "scoreboard": sb_json,
    })


@login_required
def classrooms_list_view(request):
    taught = list(Classroom.objects.filter(teacher=request.profile).prefetch_related("members", "assignments"))
    joined = list(
        Classroom.objects.filter(members=request.profile)
        .exclude(teacher=request.profile)
        .select_related("teacher__user")
        .prefetch_related("members", "assignments")
    )
    total_students = sum(c.members.count() for c in taught)
    total_assignments = sum(c.assignments.count() for c in taught) + sum(c.assignments.count() for c in joined)
    title = "Lớp học & Đội tuyển Chuyên Tin"
    desc = "Quản lý lớp học, đội tuyển Chuyên Tin: tạo mã mời, giao bài tập theo tuần, theo dõi ma trận AC/WA và xuất báo cáo Excel CSV."
    ctx = {
        "title": title,
        "taught_classrooms": taught,
        "joined_classrooms": joined,
        "total_students": total_students,
        "total_assignments": total_assignments,
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, desc))
    return render(request, "arena/classrooms_list.html", ctx)


@login_required
@require_POST
def classroom_create_view(request):
    name = (request.POST.get("name") or "").strip()[:120]
    description = (request.POST.get("description") or "").strip()[:1000]
    if not name:
        messages.error(request, "Vui lòng nhập tên lớp học / đội tuyển.")
        return redirect("arena_classrooms")

    join_code = f"CLS{uuid.uuid4().hex[:5].upper()}"
    while Classroom.objects.filter(join_code=join_code).exists():
        join_code = f"CLS{uuid.uuid4().hex[:5].upper()}"

    cls = Classroom.objects.create(
        name=name,
        join_code=join_code,
        description=description,
        teacher=request.profile,
    )
    messages.success(request, f"Đã tạo lớp '{cls.name}' với mã tham gia {cls.join_code}.")
    return redirect("arena_classroom_detail", pk=cls.pk)


@login_required
@require_POST
def classroom_join_view(request):
    code = (request.POST.get("join_code") or "").strip().upper()
    cls = Classroom.objects.filter(join_code=code).first()
    if cls is None:
        messages.error(request, f"Không tìm thấy lớp học với mã '{code}'.")
        return redirect("arena_classrooms")
    cls.members.add(request.profile)
    messages.success(request, f"Đã tham gia lớp '{cls.name}'!")
    return redirect("arena_classroom_detail", pk=cls.pk)


def _build_classroom_matrix(classroom):
    assignments = list(classroom.assignments.prefetch_related("problems").order_by("-created_at"))
    members = list(classroom.members.select_related("user").order_by("user__username"))
    all_problems = []
    seen_pids = set()
    for a in assignments:
        for p in a.problems.all():
            if p.id not in seen_pids:
                seen_pids.add(p.id)
                all_problems.append(p)

    matrix = {}
    if members and all_problems:
        member_ids = [m.id for m in members]
        prob_ids = [p.id for p in all_problems]
        subs = (
            Submission.objects.filter(user_id__in=member_ids, problem_id__in=prob_ids)
            .exclude(result="")
            .values_list("user_id", "problem_id", "result")
        )
        status_map = defaultdict(lambda: "NONE")
        for uid, pid, res in subs:
            if res == "AC":
                status_map[(uid, pid)] = "AC"
            elif status_map[(uid, pid)] != "AC":
                status_map[(uid, pid)] = "WA"
        for m in members:
            row = []
            ac_cnt = 0
            for p in all_problems:
                st = status_map[(m.id, p.id)]
                if st == "AC":
                    ac_cnt += 1
                row.append({"problem": p, "status": st})
            matrix[m.id] = {"cells": row, "ac_count": ac_cnt}
    else:
        for m in members:
            matrix[m.id] = {"cells": [], "ac_count": 0}
    return assignments, members, all_problems, matrix


@login_required
def classroom_detail_view(request, pk):
    classroom = get_object_or_404(Classroom.objects.select_related("teacher__user"), pk=pk)
    is_teacher = classroom.teacher_id == request.profile.id or request.user.is_staff
    is_member = classroom.members.filter(id=request.profile.id).exists()
    if not is_teacher and not is_member:
        return HttpResponseForbidden("Bạn không phải thành viên của lớp học này.")

    assignments, members, all_problems, matrix = _build_classroom_matrix(classroom)
    desc = f"Lớp học {classroom.name} trên VCoder Arena ({len(members)} học viên, {len(all_problems)} bài tập)."
    ctx = {
        "title": classroom.name,
        "classroom": classroom,
        "is_teacher": is_teacher,
        "assignments": assignments,
        "members": members,
        "all_problems": all_problems,
        "matrix": matrix,
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, classroom.name, desc))
    return render(request, "arena/classroom_detail.html", ctx)


@login_required
@require_POST
def classroom_assignment_create_view(request, pk):
    classroom = get_object_or_404(Classroom, pk=pk)
    if classroom.teacher_id != request.profile.id and not request.user.is_staff:
        return HttpResponseForbidden("Chỉ giáo viên phụ trách mới có quyền giao bài tập.")

    title = (request.POST.get("title") or "").strip()[:160]
    description = (request.POST.get("description") or "").strip()[:1000]
    codes_raw = (request.POST.get("problem_codes") or "").replace(",", " ").split()
    due_raw = (request.POST.get("due_at") or "").strip()
    due_at = parse_datetime(due_raw) if due_raw else None
    if due_at and timezone.is_naive(due_at):
        due_at = timezone.make_aware(due_at)

    if not title or not codes_raw:
        messages.error(request, "Vui lòng nhập tiêu đề bài tập và ít nhất 1 mã bài.")
        return redirect("arena_classroom_detail", pk=pk)

    problems = list(Problem.objects.filter(code__in=[c.strip() for c in codes_raw], is_public=True))
    if not problems:
        messages.error(request, "Không tìm thấy mã bài tập công khai hợp lệ nào.")
        return redirect("arena_classroom_detail", pk=pk)

    assignment = ClassroomAssignment.objects.create(
        classroom=classroom,
        title=title,
        description=description,
        due_at=due_at,
    )
    assignment.problems.add(*problems)
    messages.success(request, f"Đã giao bài tập '{title}' gồm {len(problems)} bài.")
    return redirect("arena_classroom_detail", pk=pk)


@login_required
def classroom_export_csv_view(request, pk):
    classroom = get_object_or_404(Classroom, pk=pk)
    if classroom.teacher_id != request.profile.id and not request.user.is_staff:
        return HttpResponseForbidden("Chỉ giáo viên phụ trách mới có thể xuất báo cáo CSV.")

    _, members, all_problems, matrix = _build_classroom_matrix(classroom)
    resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    resp["Content-Disposition"] = f'attachment; filename="classroom_{classroom.join_code}.csv"'
    writer = csv.writer(resp)
    writer.writerow(["Học viên", "Username", "Tổng AC"] + [p.code for p in all_problems])
    for m in members:
        row_data = matrix[m.id]
        writer.writerow(
            [m.display_name, m.user.username, f"{row_data['ac_count']}/{len(all_problems)}"]
            + [c["status"] for c in row_data["cells"]]
        )
    return resp


def community_list_view(request):
    category = request.GET.get("category", "")
    sort_by = request.GET.get("sort", "newest")
    q = (request.GET.get("q") or "").strip()

    all_articles = CommunityArticle.objects.select_related("author__user").prefetch_related("likes")
    total_articles = all_articles.count()
    total_views = sum(all_articles.values_list("views_count", flat=True))

    qs = all_articles
    if category:
        qs = qs.filter(category=category)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(tags__icontains=q) | Q(content_md__icontains=q))
    if sort_by == "popular":
        qs = qs.order_by("-views_count", "-created_at")
    elif sort_by == "liked":
        qs = qs.annotate(like_cnt=Count("likes")).order_by("-like_cnt", "-views_count")
    else:
        qs = qs.order_by("-is_pinned", "-created_at")

    articles = list(qs[:60])
    tag_counter = Counter()
    for a in articles:
        a.excerpt = clean_markdown_excerpt(a.content_md, length=155)
        a.reading_mins = max(2, len((a.content_md or "").split()) // 160)
        a.tags_list = [t.strip() for t in (a.tags or "").split(",") if t.strip()][:4]
        a.likes_total = a.likes.count()
        a.category_label = get_community_category_label(a.category)
        for t_tag in a.tags_list:
            tag_counter[t_tag] += 1

    # All articles tags for sidebar if filtered
    if not tag_counter:
        for tstr in all_articles.values_list("tags", flat=True):
            for tag_item in (tstr or "").split(","):
                if tag_item.strip():
                    tag_counter[tag_item.strip()] += 1
    popular_tags = [tag_item for tag_item, _ in tag_counter.most_common(12)]

    top_contributors = list(
        Profile.objects.filter(community_articles__isnull=False)
        .annotate(art_count=Count("community_articles", distinct=True))
        .select_related("user")
        .order_by("-art_count", "-points")[:5]
    )

    title = t("Cộng đồng & Chia sẻ Thuật toán Chuyên Tin", "Algorithm Community & Editorial Hub")
    desc = t("Kho bài viết chuyên đề thuật toán, kinh nghiệm phòng thi HSG/VOI, kỹ thuật C++20 và phân tích đề thi chuẩn Chuyên Tin tại VCoder Arena.", "In-depth algorithm tutorials, C++20 optimization guides, contest strategies, and problem editorials from VCoder Arena community.")
    schema = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": title,
        "description": desc,
        "url": request.build_absolute_uri(),
    }
    ctx = {
        "title": title,
        "articles": articles,
        "total_articles": total_articles,
        "total_views": total_views,
        "category": category,
        "sort_by": sort_by,
        "q": q,
        "categories": get_community_categories(),
        "popular_tags": popular_tags,
        "top_contributors": top_contributors,
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, desc, json_ld_obj=schema))
    return render(request, "arena/community_list.html", ctx)


@login_required
def community_new_view(request):
    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()[:180]
        category = request.POST.get("category", "algorithm")
        tags = (request.POST.get("tags") or "").strip()[:180]
        content_md = (request.POST.get("content_md") or "").strip()
        if not title or not content_md:
            messages.error(request, "Vui lòng nhập đầy đủ tiêu đề và nội dung bài viết.")
        else:
            article = CommunityArticle.objects.create(
                author=request.profile,
                title=title,
                slug=make_unique_article_slug(title),
                category=category if category in dict(CommunityArticle.CATEGORY_CHOICES) else "algorithm",
                tags=tags,
                content_md=content_md,
            )
            messages.success(request, "Đã đăng bài viết chia sẻ thành công!")
            return redirect("arena_community_detail", slug=article.slug)
    title = t("Viết bài chia sẻ thuật toán", "Write Community Article")
    ctx = {
        "title": title,
        "categories": get_community_categories(),
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, title, "Đăng bài chia sẻ thuật toán, lời giải hoặc kinh nghiệm thi Chuyên Tin trên VCoder Arena."))
    return render(request, "arena/community_new.html", ctx)


def community_detail_view(request, slug):
    article = get_object_or_404(CommunityArticle.objects.select_related("author__user").prefetch_related("likes"), slug=slug)
    CommunityArticle.objects.filter(pk=article.pk).update(views_count=F("views_count") + 1)
    article.refresh_from_db()
    article.category_label = get_community_category_label(article.category)

    normalized_md, toc_items = _normalize_article_md_and_toc(article.content_md)
    from judge.jinja2.markdown import markdown as render_dmoj_markdown
    from judge.template_context import math_setting
    math_engine = math_setting(request).get("MATH_ENGINE", "jax")
    article_html = str(render_dmoj_markdown(normalized_md, "default", math_engine))
    h_levels = [int(x) for x in re.findall(r"<h([2-6])\b", article_html)]
    if h_levels and min(h_levels) > 2:
        h_shift = min(h_levels) - 2
        article_html = re.sub(
            r"<(/?)h([2-6])(\b[^>]*)>",
            lambda m: f"<{m.group(1)}h{max(2, int(m.group(2)) - h_shift)}{m.group(3)}>",
            article_html,
        )
    excerpt = clean_markdown_excerpt(article.content_md, length=155)
    reading_mins = max(2, len((article.content_md or "").split()) // 160)
    tags_list = [t.strip() for t in (article.tags or "").split(",") if t.strip()]

    liked = False
    if request.user.is_authenticated and hasattr(request.user, "profile"):
        liked = article.likes.filter(pk=request.user.profile.pk).exists()

    related_articles = list(
        CommunityArticle.objects.exclude(pk=article.pk).select_related("author__user").order_by("-views_count")[:4]
    )
    mentioned_codes = re.findall(r"`([a-zA-Z0-9_]{3,20})`", article.content_md or "")
    related_problems = list(
        Problem.get_public_problems().filter(code__in=mentioned_codes)[:5]
    ) if mentioned_codes else []

    article_url = request.build_absolute_uri()
    schema = [
        {
            "@context": "https://schema.org",
            "@type": "TechArticle",
            "headline": article.title,
            "description": excerpt,
            "datePublished": article.created_at.isoformat(),
            "dateModified": article.updated_at.isoformat(),
            "author": {"@type": "Person", "name": article.author.display_name},
            "publisher": {"@type": "Organization", "name": "VCoderLog Arena"},
            "mainEntityOfPage": article_url,
            "keywords": article.tags or "competitive programming, c++, algorithm",
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": t("Trang chủ", "Home"), "item": request.build_absolute_uri(reverse("home"))},
                {"@type": "ListItem", "position": 2, "name": t("Cộng đồng", "Community"), "item": request.build_absolute_uri(reverse("arena_community"))},
                {"@type": "ListItem", "position": 3, "name": article.title, "item": article_url},
            ],
        },
    ]

    ctx = {
        "title": article.title,
        "article": article,
        "normalized_md": normalized_md,
        "article_html": article_html,
        "toc_items": toc_items,
        "reading_mins": reading_mins,
        "tags_list": tags_list,
        "liked": liked,
        "likes_count": article.likes.count(),
        "related_articles": related_articles,
        "related_problems": related_problems,
        "nav_tab": "arena",
    }
    ctx.update(_seo_ctx(request, article.title, excerpt, og_type="article", json_ld_obj=schema))
    return render(request, "arena/community_detail.html", ctx)


@login_required
@require_POST
def community_like_view(request, slug):
    article = get_object_or_404(CommunityArticle, slug=slug)
    if article.likes.filter(pk=request.profile.pk).exists():
        article.likes.remove(request.profile)
        liked = False
    else:
        article.likes.add(request.profile)
        liked = True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"liked": liked, "likes_count": article.likes.count()})
    return redirect("arena_community_detail", slug=slug)


@require_GET
def api_quick_search(request):
    """Live database-backed global command palette search across problems, contests, articles, and users."""
    q = (request.GET.get('q') or '').strip()
    tab = (request.GET.get('type') or 'all').strip().lower()
    now = timezone.now()
    items = []

    if tab in ('all', 'problem'):
        p_qs = Problem.get_public_problems().select_related('group')
        if q:
            p_qs = p_qs.filter(Q(code__icontains=q) | Q(name__icontains=q)).order_by('points', 'code')[:6]
        else:
            p_qs = p_qs.order_by('-user_count', 'points')[:4]
        for prob in p_qs:
            pts = int(prob.points) if float(prob.points).is_integer() else round(float(prob.points), 1)
            items.append({
                'type': 'problem',
                'title': f"{prob.code.upper()} — {prob.name}",
                'url': reverse('problem_detail', args=[prob.code]),
                'badge': f"{pts} pts",
                'meta': translate_topic_name(prob.group.full_name) if prob.group else t('Luyện tập', 'Practice'),
            })

    if tab in ('all', 'contest'):
        c_qs = Contest.get_visible_contests(request.user)
        if q:
            c_qs = c_qs.filter(Q(key__icontains=q) | Q(name__icontains=q)).order_by('-start_time')[:4]
        else:
            c_qs = c_qs.order_by('-start_time')[:2]
        for c in c_qs:
            if c.start_time > now:
                status_lbl = t('Sắp diễn ra', 'Upcoming')
            elif c.end_time < now:
                status_lbl = t('Đã kết thúc', 'Ended')
            else:
                status_lbl = t('Đang diễn ra', 'Live')
            items.append({
                'type': 'contest',
                'title': c.name,
                'url': reverse('contest_view', args=[c.key]),
                'badge': status_lbl,
                'meta': c.key,
            })

    if tab in ('all', 'article'):
        a_qs = CommunityArticle.objects.select_related('author__user')
        if q:
            a_qs = a_qs.filter(Q(title__icontains=q) | Q(tags__icontains=q)).order_by('-created_at')[:4]
        else:
            a_qs = a_qs.order_by('-views_count', '-created_at')[:2]
        for art in a_qs:
            items.append({
                'type': 'article',
                'title': art.title,
                'url': reverse('arena_community_detail', args=[art.slug]),
                'badge': get_community_category_label(art.category),
                'meta': art.author.display_name if art.author else 'VCoder',
            })

    if request.user.is_authenticated and tab in ('all', 'user'):
        u_qs = Profile.objects.filter(
            is_unlisted=False,
            user__is_staff=False,
            user__is_superuser=False,
        ).select_related('user')
        if q:
            u_qs = u_qs.filter(
                Q(user__username__icontains=q) | Q(username_display_override__icontains=q)
            ).order_by('-points', '-problem_count')[:4]
        else:
            u_qs = u_qs.order_by('-points', '-problem_count')[:2]
        for prof in u_qs:
            items.append({
                'type': 'user',
                'title': f"{prof.display_name} (@{prof.user.username})",
                'url': reverse('user_page', args=[prof.user.username]),
                'badge': f"{prof.problem_count} AC",
                'meta': f"{int(round(prof.points or 0))} pts",
            })

    if not q and tab == 'all':
        items.extend([
            {'type': 'nav', 'title': t('Lộ trình Học tập 12 Chặng', '12-Stage Learning Roadmap'), 'url': reverse('roadmap'), 'badge': t('Lộ trình', 'Roadmap'), 'meta': ''},
            {'type': 'nav', 'title': t('Kho Đề Thi Thử Chuyên Tin', 'Mock Exams Hub'), 'url': reverse('arena_exams'), 'badge': 'Arena', 'meta': ''},
            {'type': 'nav', 'title': t('Đấu Trường 1v1 Speed Duel', '1v1 Speed Duel'), 'url': reverse('arena_duels'), 'badge': 'PvP', 'meta': ''},
            {'type': 'nav', 'title': t('Cộng đồng Thuật toán', 'Algorithm Community'), 'url': reverse('arena_community'), 'badge': t('Bài viết', 'Articles'), 'meta': ''},
        ])

    return JsonResponse({
        'query': q,
        'type': tab,
        'items': items[:12],
    })


@require_GET
def api_notifications(request):
    """Live bilingual notification feed backed by user submissions, contests, duels & announcements."""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'login_required', 'latest_sig': 'empty', 'items': []}, status=401)
    now = timezone.now()
    items = []

    # 1. Live or upcoming contests
    active_contests = list(
        Contest.get_visible_contests(request.user)
        .filter(end_time__gte=now)
        .order_by('start_time')[:2]
    )
    for c in active_contests:
        is_live = c.start_time <= now <= c.end_time
        items.append({
            'key': f"contest:{c.id}:{int(is_live)}",
            'dot': 'green' if is_live else 'orange',
            'title': c.name,
            'meta': t('Kỳ thi đang diễn ra — Vào thi ngay', 'Live contest active — Enter now') if is_live else t('Kỳ thi sắp mở đăng ký', 'Upcoming contest'),
            'url': reverse('contest_view', args=[c.key]),
        })

    # 2. Personalized submission & duel items for authenticated users
    if request.user.is_authenticated:
        recent_subs = list(
            Submission.objects.filter(user=request.profile, is_archived=False)
            .select_related('problem')
            .order_by('-id')[:2]
        )
        for sub in recent_subs:
            verdict = sub.result or 'Judging'
            dot = 'green' if verdict == 'AC' else 'orange'
            items.append({
                'key': f"sub:{sub.id}:{verdict}",
                'dot': dot,
                'title': f"#{sub.id} — {sub.problem.name} ({verdict})",
                'meta': t('Kết quả chấm bài gần nhất của bạn', 'Your recent submission verdict'),
                'url': reverse('submission_status', args=[sub.id]),
            })

        open_duel = DuelRoom.objects.filter(status='waiting').exclude(creator=request.profile).order_by('-created_at').first()
        if open_duel:
            items.append({
                'key': f"duel:{open_duel.id}",
                'dot': 'blue',
                'title': t('Phòng Đấu 1v1 đang chờ đối thủ:', 'Open 1v1 Speed Duel room:') + f" {open_duel.code}",
                'meta': t('Vào nhận thách đấu để tăng Elo', 'Accept challenge to climb Battle Elo'),
                'url': reverse('arena_duels'),
            })

    # 3. Published announcements
    posts = list(
        BlogPost.objects.filter(visible=True, publish_on__lte=now)
        .order_by('-sticky', '-publish_on')[:2]
    )
    for post in posts:
        items.append({
            'key': f"post:{post.id}",
            'dot': 'blue',
            'title': post.title,
            'meta': t('Thông báo từ Ban Chuyên Môn', 'Platform Announcement'),
            'url': post.get_absolute_url(),
        })

    latest_sig = items[0]['key'] if items else 'empty'
    return JsonResponse({
        'latest_sig': latest_sig,
        'items': items[:6],
    })
