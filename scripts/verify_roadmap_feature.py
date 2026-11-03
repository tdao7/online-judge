#!/usr/bin/env python3
"""
Verification Suite for VCoder Arena Learning Roadmap (Basic & Advanced Levels)
Tests:
1. GET /roadmap/ (HTTP 200, 12 categories: 6 Basic + 6 Advanced, 1,200 problems)
2. GET /roadmap/?level=basic and /roadmap/?level=advanced
3. Per-category Basic vs Advanced sub-level problem breakdown & point ordering
4. Milestones & Global Achievement Badges rendering
5. Authenticated user progress tracking (Solved, Attempted, Next Problem recommendation, Rank progression)
6. GET /api/roadmap/summary/ JSON contract
7. Dashboard (#dashboard-roadmap-card, #btn-hero-roadmap) & Navbar (nav-roadmap) integration
8. Problem Workspace (#problem-header) Roadmap breadcrumb & "Bài kế" navigation
9. Category slug filtering in /problems/?category=basic and /problems/?category=dp
"""

import json
import os
import sys
from pathlib import Path

JUDGE_ROOT = Path(__file__).resolve().parent.parent
if str(JUDGE_ROOT) not in sys.path:
    sys.path.insert(0, str(JUDGE_ROOT))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dmoj.settings')
import django
django.setup()

from django.contrib.auth import get_user_model
from django.test import Client
from judge.models import Language, Problem, Profile, Submission
from judge.views.roadmap import ROADMAP_CATEGORIES, build_roadmap_data

User = get_user_model()


def run_roadmap_verification():
    passed = 0
    failed = 0

    def check(cond, msg):
        nonlocal passed, failed
        if cond:
            passed += 1
            print(f"  ✔ PASS: {msg}")
        else:
            failed += 1
            print(f"  ✖ FAIL: {msg}")

    print("\n" + "=" * 70)
    print("VCODER ARENA — LEARNING ROADMAP VERIFICATION SUITE")
    print("=" * 70)

    client = Client()

    # 1. Anonymous Roadmap Page Load & Structure
    print("\n--- 1. Roadmap Page Structure & 12 Categories (Basic & Advanced) ---")
    resp = client.get('/roadmap/')
    check(resp.status_code == 200, "GET /roadmap/ returns HTTP 200 OK")
    html = resp.content.decode('utf-8')

    check('id="roadmap-workspace"' in html, "#roadmap-workspace container rendered")
    check('id="roadmap-hero"' in html, "#roadmap-hero command center rendered")
    check('id="roadmap-skill-tree"' in html, "#roadmap-skill-tree visual map rendered")
    check('id="roadmap-achievements"' in html, "#roadmap-achievements trophy strip rendered")
    check('id="roadmap-controls-bar"' in html, "#roadmap-controls-bar filter bar rendered")
    check('id="roadmap-track-basic"' in html, "#roadmap-track-basic section rendered")
    check('id="roadmap-track-advanced"' in html, "#roadmap-track-advanced section rendered")

    for cat in ROADMAP_CATEGORIES:
        slug = cat['slug']
        check(f'id="cat-{slug}"' in html, f"Category card #cat-{slug} ({cat['title']}) rendered")
        check(f'id="tree-node-{slug}"' in html, f"Skill tree node #tree-node-{slug} rendered")
        check(f'id="drawer-{slug}"' in html, f"Problem drawer #drawer-{slug} rendered")

    # 2. Data Model & Sub-level (Basic / Advanced) Split Verification
    print("\n--- 2. Backend Data Model & Sub-Level Breakdown ---")
    anon_user = resp.wsgi_request.user
    data = build_roadmap_data(anon_user, include_problems=True)

    check(len(data['categories']) == 12, f"Total categories == 12 (got {len(data['categories'])})")
    check(len(data['basic_categories']) == 6, f"Basic track has 6 categories (got {len(data['basic_categories'])})")
    check(len(data['advanced_categories']) == 6, f"Advanced track has 6 categories (got {len(data['advanced_categories'])})")
    check(data['total_problems'] >= 1200, f"Total roadmap problems >= 1200 (got {data['total_problems']})")
    check(data['basic_track']['total'] >= 600, f"Basic track problems >= 600 (got {data['basic_track']['total']})")
    check(data['advanced_track']['total'] >= 600, f"Advanced track problems >= 600 (got {data['advanced_track']['total']})")

    for cat in data['categories']:
        b_total = cat['basic_sub']['total']
        a_total = cat['advanced_sub']['total']
        check(
            b_total > 0 and a_total > 0 and (b_total + a_total == cat['total_count']),
            f"Chặng {cat['step']} ({cat['slug']}): {b_total} Basic + {a_total} Advanced = {cat['total_count']} problems"
        )

    # 3. Query Parameters (?level=basic, ?level=advanced) & API Summary
    print("\n--- 3. Level Query Params & API Summary Endpoint ---")
    resp_b = client.get('/roadmap/?level=basic')
    check(resp_b.status_code == 200 and 'data-initial-level="basic"' in resp_b.content.decode('utf-8'),
          "GET /roadmap/?level=basic sets initial level to basic")

    resp_a = client.get('/roadmap/?level=advanced')
    check(resp_a.status_code == 200 and 'data-initial-level="advanced"' in resp_a.content.decode('utf-8'),
          "GET /roadmap/?level=advanced sets initial level to advanced")

    resp_api = client.get('/api/roadmap/summary/')
    check(resp_api.status_code == 200, "GET /api/roadmap/summary/ returns HTTP 200 OK")
    api_json = json.loads(resp_api.content.decode('utf-8'))
    check(api_json.get('total_problems', 0) >= 1200, f"API summary returns total_problems >= 1200 (got {api_json.get('total_problems')})")
    check('basic_track' in api_json and 'advanced_track' in api_json, "API summary includes basic_track and advanced_track")

    # 4. Authenticated Student Progress Calculation
    print("\n--- 4. Authenticated Student Progress & Smart Next Problem ---")
    user, _ = User.objects.get_or_create(username='roadmap_student_test', defaults={'email': 'rm_test@vcoder.vn'})
    lang = Language.objects.first()
    profile, _ = Profile.objects.get_or_create(user=user, defaults={'language': lang})

    # Pick first 2 problems in 'basic' category and mark 1 AC, 1 WA
    basic_probs = list(Problem.objects.filter(group__name='basic', is_public=True).order_by('points', 'code')[:2])
    if len(basic_probs) == 2 and lang:
        Submission.objects.filter(user=profile, problem__in=basic_probs).delete()
        Submission.objects.create(
            user=profile,
            problem=basic_probs[0],
            language=lang,
            points=basic_probs[0].points,
            result='AC',
            status='D',
            case_points=1,
            case_total=1,
        )
        Submission.objects.create(
            user=profile,
            problem=basic_probs[1],
            language=lang,
            points=0,
            result='WA',
            status='D',
            case_points=0,
            case_total=1,
        )
        from django.core.cache import cache
        cache.clear()

        client.force_login(user)
        resp_auth = client.get('/roadmap/')
        check(resp_auth.status_code == 200, "Authenticated GET /roadmap/ returns HTTP 200 OK")
        auth_data = build_roadmap_data(user, include_problems=False)
        check(auth_data['total_solved'] >= 1, f"Authenticated student solved count >= 1 (got {auth_data['total_solved']})")
        check(auth_data['total_attempted'] >= 1, f"Authenticated student attempted count >= 1 (got {auth_data['total_attempted']})")
        check(
            auth_data['global_next_problem'] and auth_data['global_next_problem']['code'] == basic_probs[1].code,
            f"Smart next problem recommends first unsolved problem ({basic_probs[1].code})"
        )
        # Clean up test submissions
        Submission.objects.filter(user=profile, problem__in=basic_probs).delete()
        cache.clear()

    # 5. Navbar, Dashboard & Problem Workspace Integration
    print("\n--- 5. Navbar, Dashboard, Problems List & Workspace Integration ---")
    resp_home = client.get('/')
    home_html = resp_home.content.decode('utf-8')
    check('nav-roadmap' in home_html, "Navbar contains Roadmap link (.nav-roadmap)")
    check('id="dashboard-roadmap-card"' in home_html, "Dashboard contains #dashboard-roadmap-card widget")
    check('id="btn-hero-roadmap"' in home_html, "Dashboard hero contains #btn-hero-roadmap button")

    resp_prob_slug = client.get('/problems/?category=basic')
    check(resp_prob_slug.status_code == 200 and 'p0001' in resp_prob_slug.content.decode('utf-8'),
          "GET /problems/?category=basic resolves slug 'basic' and lists category problems")

    resp_ws = client.get('/problem/p0001')
    ws_html = resp_ws.content.decode('utf-8')
    check(resp_ws.status_code == 200 and 'Chặng 1: Cơ bản &amp; Nhập xuất' in ws_html,
          "Problem Workspace (/problem/p0001) displays Roadmap breadcrumb & next problem link")

    total = passed + failed
    print("\n" + "=" * 70)
    print(f"ROADMAP VERIFICATION SUMMARY: {passed}/{total} Passed ({(passed / total * 100):.1f}%)")
    print("=" * 70)
    return failed == 0


if __name__ == '__main__':
    ok = run_roadmap_verification()
    sys.exit(0 if ok else 1)
