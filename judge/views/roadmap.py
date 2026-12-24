import json
from collections import defaultdict

from django.http import JsonResponse
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.generic import TemplateView, View

from judge.models import Problem, ProblemGroup
from judge.utils.problems import user_attempted_ids, user_completed_ids
from judge.utils.views import TitleMixin

# ============================================================================
# Curated 12-Category VCoder Arena Learning Roadmap (Basic & Advanced Tracks)
# ============================================================================

ROADMAP_CATEGORIES = [
    # ------------------------------------------------------------------------
    # TRACK 1: BASIC LEVEL (Chặng 1 – 6: Tư Duy Nền Tảng & Kỹ Thuật Cốt Lõi)
    # ------------------------------------------------------------------------
    {
        'step': 1,
        'slug': 'basic',
        'level': 'basic',
        'level_label': 'Basic • Nền Tảng',
        'title': 'Cơ bản & Nhập xuất',
        'short_title': 'Nhập xuất & Cú pháp',
        'subtitle': 'Làm quen cấu trúc chương trình, biến, kiểu dữ liệu nguyên thủy, phép toán số học và luồng vào/ra chuẩn (Standard I/O).',
        'icon': 'fa-terminal',
        'accent': 'blue',
        'estimated_hours': '8 giờ',
        'skills': [
            'Biến & Kiểu dữ liệu',
            'Toán tử số học',
            'Standard Input / Output',
            'Ép kiểu & Định dạng số',
        ],
    },
    {
        'step': 2,
        'slug': 'condition',
        'level': 'basic',
        'level_label': 'Basic • Nền Tảng',
        'title': 'Cấu trúc rẽ nhánh',
        'short_title': 'Rẽ nhánh & Điều kiện',
        'subtitle': 'Phân tích điều kiện logic, xử lý các tình huống phân nhánh thực tế với if/else lồng nhau và biểu thức Boolean.',
        'icon': 'fa-code-fork',
        'accent': 'indigo',
        'estimated_hours': '10 giờ',
        'skills': [
            'Biểu thức Logic (AND/OR)',
            'If / Else đa tầng',
            'Kiểm tra tính hợp lệ',
            'Biện luận trường hợp biên',
        ],
    },
    {
        'step': 3,
        'slug': 'loop',
        'level': 'basic',
        'level_label': 'Basic • Nền Tảng',
        'title': 'Vòng lặp & Dãy số',
        'short_title': 'Vòng lặp & Dãy số',
        'subtitle': 'Tự động hóa thao tác lặp với for/while, tính tổng dãy số theo quy luật, tách chữ số và tối ưu bước nhảy.',
        'icon': 'fa-refresh',
        'accent': 'teal',
        'estimated_hours': '12 giờ',
        'skills': [
            'Vòng lặp For / While',
            'Tích lũy tổng & Tích',
            'Phân tích chữ số',
            'Quy luật dãy số',
        ],
    },
    {
        'step': 4,
        'slug': 'array1d',
        'level': 'basic',
        'level_label': 'Basic • Nền Tảng',
        'title': 'Mảng một chiều',
        'short_title': 'Mảng một chiều',
        'subtitle': 'Lưu trữ và truy xuất danh sách phần tử, tìm cực trị, thống kê tần suất, mảng đánh dấu và mảng cộng dồn (Prefix Sum).',
        'icon': 'fa-bars',
        'accent': 'emerald',
        'estimated_hours': '14 giờ',
        'skills': [
            'Duyệt & Biến đổi mảng',
            'Cực trị (Min / Max)',
            'Mảng đánh dấu tần suất',
            'Mảng cộng dồn (Prefix Sum)',
        ],
    },
    {
        'step': 5,
        'slug': 'string',
        'level': 'basic',
        'level_label': 'Basic • Nền Tảng',
        'title': 'Xử lý chuỗi ký tự',
        'short_title': 'Xử lý chuỗi (String)',
        'subtitle': 'Thao tác văn bản, bảng mã ASCII, chuẩn hóa họ tên, tách từ, kiểm tra xâu đối xứng (Palindrome) và mật mã hóa.',
        'icon': 'fa-font',
        'accent': 'orange',
        'estimated_hours': '14 giờ',
        'skills': [
            'Ký tự & Bảng mã ASCII',
            'Chuẩn hóa & Tách từ',
            'Xâu đối xứng (Palindrome)',
            'So khớp & Mã hóa chuỗi',
        ],
    },
    {
        'step': 6,
        'slug': 'matrix',
        'level': 'basic',
        'level_label': 'Basic • Nền Tảng',
        'title': 'Mảng hai chiều',
        'short_title': 'Ma trận & Lưới 2D',
        'subtitle': 'Làm chủ bảng số 2 chiều, duyệt hàng/cột, đường chéo chính/phụ, xoay ma trận và duyệt lân cận trên lưới tọa độ.',
        'icon': 'fa-th',
        'accent': 'amber',
        'estimated_hours': '16 giờ',
        'skills': [
            'Duyệt ma trận Hàng / Cột',
            'Đường chéo chính & phụ',
            'Biên & Xoắn ốc 2D',
            'Duyệt 4/8 hướng lân cận',
        ],
    },

    # ------------------------------------------------------------------------
    # TRACK 2: ADVANCED LEVEL (Chặng 7 – 12: Thuật Toán & Cấu Trúc Dữ Liệu)
    # ------------------------------------------------------------------------
    {
        'step': 7,
        'slug': 'recursion',
        'level': 'advanced',
        'level_label': 'Advanced • Nâng Cao',
        'title': 'Hàm & Đệ quy',
        'short_title': 'Hàm & Đệ quy',
        'subtitle': 'Tư duy mô-đun hóa chương trình, thiết kế hàm đệ quy, quay lui (Backtracking) vét cạn cấu hình và chia để trị.',
        'icon': 'fa-sitemap',
        'accent': 'purple',
        'estimated_hours': '18 giờ',
        'skills': [
            'Tư duy Chia nhỏ bài toán',
            'Đệ quy & Điều kiện dừng',
            'Quay lui (Backtracking)',
            'Nhánh cận & Chia để trị',
        ],
    },
    {
        'step': 8,
        'slug': 'sortsearch',
        'level': 'advanced',
        'level_label': 'Advanced • Nâng Cao',
        'title': 'Sắp xếp & Tìm kiếm',
        'short_title': 'Sắp xếp & Nhị phân',
        'subtitle': 'Tối ưu độ phức tạp từ O(N²) xuống O(N log N) với thuật toán sắp xếp, tìm kiếm nhị phân (Binary Search) và hai con trỏ.',
        'icon': 'fa-search',
        'accent': 'cyan',
        'estimated_hours': '18 giờ',
        'skills': [
            'Sắp xếp đa tiêu chí',
            'Tìm kiếm nhị phân (Binary Search)',
            'Chặt nhị phân trên kết quả',
            'Kỹ thuật Hai con trỏ',
        ],
    },
    {
        'step': 9,
        'slug': 'number',
        'level': 'advanced',
        'level_label': 'Advanced • Nâng Cao',
        'title': 'Số học & Toán rời rạc',
        'short_title': 'Số học & Tổ hợp',
        'subtitle': 'Thuật toán số học nền tảng cho thi học sinh giỏi: sàng nguyên tố Eratosthenes, Euclid (GCD/LCM), đồng dư và tổ hợp.',
        'icon': 'fa-calculator',
        'accent': 'pink',
        'estimated_hours': '20 giờ',
        'skills': [
            'Sàng nguyên tố Eratosthenes',
            'Thuật toán Euclid (GCD/LCM)',
            'Lũy thừa nhanh & Đồng dư',
            'Tổ hợp & Nguyên lý bù trừ',
        ],
    },
    {
        'step': 10,
        'slug': 'ds',
        'level': 'advanced',
        'level_label': 'Advanced • Nâng Cao',
        'title': 'Cấu trúc dữ liệu',
        'short_title': 'Cấu trúc dữ liệu',
        'subtitle': 'Tổ chức dữ liệu thông minh để truy vấn cực nhanh: Ngăn xếp (Stack), Hàng đợi (Queue/Deque), Heap và Bảng băm (Hash/Map).',
        'icon': 'fa-database',
        'accent': 'violet',
        'estimated_hours': '22 giờ',
        'skills': [
            'Stack & Monotonic Stack',
            'Queue & Sliding Window Deque',
            'Hàng đợi ưu tiên (Heap)',
            'Set / Map & Disjoint Set (DSU)',
        ],
    },
    {
        'step': 11,
        'slug': 'graph',
        'level': 'advanced',
        'level_label': 'Advanced • Nâng Cao',
        'title': 'Đồ thị & Cây',
        'short_title': 'Đồ thị & Cây',
        'subtitle': 'Mô hình hóa bài toán mạng lưới, duyệt chiều rộng (BFS), chiều sâu (DFS), thành phần liên thông và đường đi ngắn nhất.',
        'icon': 'fa-share-alt',
        'accent': 'green',
        'estimated_hours': '24 giờ',
        'skills': [
            'Danh sách kề & Ma trận kề',
            'Duyệt đồ thị BFS & DFS',
            'Đường đi ngắn nhất (Dijkstra)',
            'Cây khung & Chu trình',
        ],
    },
    {
        'step': 12,
        'slug': 'dp',
        'level': 'advanced',
        'level_label': 'Advanced • Nâng Cao',
        'title': 'Quy hoạch động',
        'short_title': 'Quy hoạch động (DP)',
        'subtitle': 'Đỉnh cao lập trình thi đấu: xây dựng công thức truy hồi, ghi nhớ trạng thái, bài toán cái túi, dãy con và QHĐ trên lưới.',
        'icon': 'fa-bolt',
        'accent': 'rose',
        'estimated_hours': '28 giờ',
        'skills': [
            'Xác định trạng thái & Truy hồi',
            'Dãy con tăng dài nhất (LIS)',
            'Bài toán Cái túi (Knapsack)',
            'QHĐ trên lưới & Xâu chung',
        ],
    },
]


ROADMAP_EN_META = {
    'basic': {
        'level_label': 'Basic • Foundation',
        'title': 'Basics & Standard I/O',
        'short_title': 'I/O & Syntax',
        'subtitle': 'Learn program structure, variables, primitive types, arithmetic operations, and Standard I/O.',
        'estimated_hours': '8 hrs',
        'skills': ['Variables & Data Types', 'Arithmetic Operators', 'Standard Input / Output', 'Type Casting & Formatting'],
    },
    'condition': {
        'level_label': 'Basic • Foundation',
        'title': 'Conditional Branching',
        'short_title': 'Conditionals',
        'subtitle': 'Analyze logical conditions, handle real-world branching scenarios with nested if/else and Boolean expressions.',
        'estimated_hours': '10 hrs',
        'skills': ['Boolean Logic (AND/OR)', 'Nested If / Else', 'Input Validation', 'Edge Case Analysis'],
    },
    'loop': {
        'level_label': 'Basic • Foundation',
        'title': 'Loops & Number Sequences',
        'short_title': 'Loops & Sequences',
        'subtitle': 'Automate iterative tasks with for/while loops, compute series sums, extract digits, and optimize iterations.',
        'estimated_hours': '12 hrs',
        'skills': ['For / While Loops', 'Sum & Product Accumulators', 'Digit Extraction', 'Sequence Patterns'],
    },
    'array1d': {
        'level_label': 'Basic • Foundation',
        'title': '1D Arrays',
        'short_title': '1D Arrays',
        'subtitle': 'Store and query linear collections, find extrema, count frequencies, and master Prefix Sums.',
        'estimated_hours': '14 hrs',
        'skills': ['Array Traversal', 'Extrema (Min / Max)', 'Frequency Counting', 'Prefix Sum Arrays'],
    },
    'string': {
        'level_label': 'Basic • Foundation',
        'title': 'String Processing',
        'short_title': 'Strings',
        'subtitle': 'Manipulate text, ASCII encoding, name normalization, tokenization, palindromes, and basic ciphers.',
        'estimated_hours': '14 hrs',
        'skills': ['Characters & ASCII Table', 'Normalization & Splitting', 'Palindromes', 'Pattern Matching & Ciphers'],
    },
    'matrix': {
        'level_label': 'Basic • Foundation',
        'title': '2D Arrays & Matrices',
        'short_title': '2D Matrices',
        'subtitle': 'Master 2D tables, row/column scans, main/anti-diagonals, matrix rotation, and grid neighbors.',
        'estimated_hours': '16 hrs',
        'skills': ['Row / Column Traversal', 'Main & Anti-Diagonals', 'Borders & Spiral 2D', '4/8-Direction Grid BFS'],
    },
    'recursion': {
        'level_label': 'Advanced • Algorithms',
        'title': 'Functions & Recursion',
        'short_title': 'Functions & Recursion',
        'subtitle': 'Modularize programs, design recursive calls, exhaustive Backtracking, and Divide & Conquer.',
        'estimated_hours': '18 hrs',
        'skills': ['Problem Decomposition', 'Recursion & Base Cases', 'Backtracking', 'Branch & Bound / D&C'],
    },
    'sortsearch': {
        'level_label': 'Advanced • Algorithms',
        'title': 'Sorting & Binary Search',
        'short_title': 'Sort & Binary Search',
        'subtitle': 'Optimize complexity from O(N²) to O(N log N) using custom sorting, Binary Search, and Two Pointers.',
        'estimated_hours': '18 hrs',
        'skills': ['Multi-Key Sorting', 'Binary Search', 'Binary Search on Answer', 'Two Pointers Technique'],
    },
    'number': {
        'level_label': 'Advanced • Algorithms',
        'title': 'Number Theory & Combinatorics',
        'short_title': 'Number Theory',
        'subtitle': 'Core olympiad math algorithms: Sieve of Eratosthenes, Euclidean GCD/LCM, modular arithmetic, and combinatorics.',
        'estimated_hours': '20 hrs',
        'skills': ['Sieve of Eratosthenes', 'Euclid GCD / LCM', 'Fast Exponentiation & Mod', 'Combinatorics & Inclusion'],
    },
    'ds': {
        'level_label': 'Advanced • Algorithms',
        'title': 'Data Structures',
        'short_title': 'Data Structures',
        'subtitle': 'Organize data for fast queries: Stack, Queue/Deque, Priority Queue (Heap), Hash Map, and DSU.',
        'estimated_hours': '22 hrs',
        'skills': ['Stack & Monotonic Stack', 'Queue & Sliding Deque', 'Priority Queue (Heap)', 'Set / Map & DSU'],
    },
    'graph': {
        'level_label': 'Advanced • Algorithms',
        'title': 'Graphs & Trees',
        'short_title': 'Graphs & Trees',
        'subtitle': 'Model network problems using adjacency lists, BFS, DFS, connected components, and Dijkstra shortest paths.',
        'estimated_hours': '24 hrs',
        'skills': ['Adjacency Lists & Matrices', 'BFS & DFS Traversal', 'Shortest Paths (Dijkstra)', 'Spanning Trees & Cycles'],
    },
    'dp': {
        'level_label': 'Advanced • Algorithms',
        'title': 'Dynamic Programming',
        'short_title': 'Dynamic Programming',
        'subtitle': 'Master competitive programming DP: state formulation, transitions, LIS, Knapsack, and grid DP.',
        'estimated_hours': '28 hrs',
        'skills': ['State & Recurrence Design', 'Longest Increasing Subsequence', '0/1 & Unbounded Knapsack', 'Grid & String LCS DP'],
    },
}


def _localize_cat_meta(meta):
    from arena.services import t
    en = ROADMAP_EN_META.get(meta['slug'])
    if not en:
        return dict(meta)
    out = dict(meta)
    out['level_label'] = t(meta['level_label'], en['level_label'])
    out['title'] = t(meta['title'], en['title'])
    out['short_title'] = t(meta['short_title'], en['short_title'])
    out['subtitle'] = t(meta['subtitle'], en['subtitle'])
    out['estimated_hours'] = t(meta['estimated_hours'], en['estimated_hours'])
    out['skills'] = t(meta['skills'], en['skills'])
    return out

ROADMAP_SLUGS = [c['slug'] for c in ROADMAP_CATEGORIES]
ROADMAP_QUERY_SLUGS = list({s.lower() for s in ROADMAP_SLUGS} | {s.upper() for s in ROADMAP_SLUGS})
ROADMAP_BY_SLUG = {c['slug'].lower(): c for c in ROADMAP_CATEGORIES}
ADVANCED_ROADMAP_SLUGS = frozenset(c['slug'].lower() for c in ROADMAP_CATEGORIES if c['level'] == 'advanced')
VCODERLOG_STUDENT_GROUP = 'VCoderLog Student'
ROADMAP_FREE_ADVANCED_PREVIEW_COUNT = 3


def is_vcoderlog_student(user):
    """Return True if user has active Roadmap Pro/Legend membership, VCoderLog Student group, staff, or superuser."""
    from arena.billing import has_roadmap_pro_access
    return has_roadmap_pro_access(user)


def get_roadmap_problem_sublevel(problem):
    """Return 'basic' or 'advanced' for problems inside any of the 12 Roadmap chapters, else None."""
    if not problem:
        return None
    group = getattr(problem, 'group', None)
    if not group or not getattr(group, 'name', None):
        return None
    if group.name.lower() not in ROADMAP_BY_SLUG:
        return None
    pts = list(
        Problem.objects.filter(is_public=True, group=group)
        .order_by('points', 'code')
        .values_list('points', flat=True)
    )
    if not pts:
        return None
    cutoff_points = pts[max(0, (len(pts) // 2) - 1)]
    return 'basic' if problem.points <= cutoff_points else 'advanced'


def is_advanced_roadmap_problem(problem):
    """Return True if problem is an Advanced-tier problem within any Roadmap chapter."""
    return get_roadmap_problem_sublevel(problem) == 'advanced'


def get_roadmap_problem_lock_reason(user, problem, request=None):
    """Direct access via /problem/<code> or /problems/ is open to all users; Roadmap view handles curating/hiding."""
    return None


def can_access_roadmap_problem(user, problem, request=None):
    """Return True if user can access this roadmap problem."""
    return get_roadmap_problem_lock_reason(user, problem, request) is None


def _compute_learner_rank(total_solved, total_problems):
    from arena.services import t
    if total_solved >= 600 or (total_problems and total_solved >= total_problems * 0.5):
        return {
            'title': t('Kiện Tướng Thuật Toán', 'Algorithm Grandmaster'),
            'tier': 'grandmaster',
            'icon': 'fa-crown',
            'next_title': t('Đỉnh Cao VCoder (1200 bài)', 'VCoder Apex (1200 problems)'),
            'next_target': total_problems or 1200,
        }
    if total_solved >= 300:
        return {
            'title': t('Chuyên Gia Giải Thuật', 'Algorithm Expert'),
            'tier': 'master',
            'icon': 'fa-diamond',
            'next_title': t('Kiện Tướng Thuật Toán', 'Algorithm Grandmaster'),
            'next_target': 600,
        }
    if total_solved >= 100:
        return {
            'title': t('Chiến Binh Lập Trình', 'Code Warrior'),
            'tier': 'expert',
            'icon': 'fa-shield',
            'next_title': t('Chuyên Gia Giải Thuật', 'Algorithm Expert'),
            'next_target': 300,
        }
    if total_solved >= 20:
        return {
            'title': t('Học Viên Tinh Nhuệ', 'Elite Apprentice'),
            'tier': 'specialist',
            'icon': 'fa-rocket',
            'next_title': t('Chiến Binh Lập Trình', 'Code Warrior'),
            'next_target': 100,
        }
    if total_solved >= 1:
        return {
            'title': t('Tân Binh Khởi Hành', 'Rising Novice'),
            'tier': 'apprentice',
            'icon': 'fa-compass',
            'next_title': t('Học Viên Tinh Nhuệ', 'Elite Apprentice'),
            'next_target': 20,
        }
    return {
        'title': t('Người Mới Bắt Đầu', 'Getting Started'),
        'tier': 'starter',
        'icon': 'fa-flag-checkered',
        'next_title': t('Tân Binh Khởi Hành', 'Rising Novice'),
        'next_target': 1,
    }


def build_roadmap_data(user, include_problems=True):
    """
    Build structured roadmap data for the 12 learning categories across Basic & Advanced levels,
    including per-category Basic vs Advanced sub-level breakdowns, next recommended problems,
    and achievement milestones.
    """
    from arena.services import t
    is_authed = bool(getattr(user, 'is_authenticated', False))
    profile = getattr(user, 'profile', None) if is_authed else None
    can_access_advanced = is_vcoderlog_student(user)
    completed_ids = set(user_completed_ids(profile)) if profile is not None else set()
    attempted_ids = set(user_attempted_ids(profile)) if profile is not None else set()

    groups = {
        g.name.lower(): g
        for g in ProblemGroup.objects.filter(name__in=ROADMAP_QUERY_SLUGS)
    }

    raw_problems = (
        Problem.objects.filter(is_public=True, group__name__in=ROADMAP_QUERY_SLUGS)
        .select_related('group')
        .only('id', 'code', 'name', 'points', 'ac_rate', 'user_count', 'group__id', 'group__name', 'group__full_name')
        .order_by('points', 'code')
    )

    problems_by_slug = defaultdict(list)
    for prob in raw_problems:
        problems_by_slug[prob.group.name.lower()].append(prob)

    categories_data = []
    basic_track_categories = []
    advanced_track_categories = []

    total_problems = 0
    total_solved = 0
    total_attempted = 0
    total_points = 0.0
    earned_points = 0.0

    basic_track_stats = {
        'level': 'basic',
        'title': t('Level 1: Lộ Trình Cơ Bản (Foundation)', 'Level 1: Foundation Track (6 Stages)'),
        'subtitle': t('Nắm vững tư duy lập trình, cú pháp cốt lõi và xử lý dữ liệu nền tảng qua 6 chuyên đề.', 'Master programming fundamentals, core syntax, and essential data manipulation across 6 structured stages.'),
        'total': 0,
        'solved': 0,
        'attempted': 0,
        'pct': 0,
        'categories_completed': 0,
        'categories_total': 6,
        'next_problem': None,
    }
    advanced_track_stats = {
        'level': 'advanced',
        'title': t('Level 2: Lộ Trình Nâng Cao (Algorithms & DS)', 'Level 2: Advanced Track (Algorithms & DS)'),
        'subtitle': t('Chinh phục cấu trúc dữ liệu, đệ quy, đồ thị và quy hoạch động dành cho học sinh giỏi & thi đấu.', 'Conquer recursion, data structures, graphs, and dynamic programming for competitive contests.'),
        'total': 0,
        'solved': 0,
        'attempted': 0,
        'pct': 0,
        'categories_completed': 0,
        'categories_total': 6,
        'next_problem': None,
    }

    global_next_problem = None
    recommended_marked = False

    for raw_meta in ROADMAP_CATEGORIES:
        meta = _localize_cat_meta(raw_meta)
        slug = meta['slug']
        cat_is_locked = False
        group_obj = groups.get(slug)
        prob_list = problems_by_slug.get(slug, [])
        count = len(prob_list)

        # Determine median point threshold to split category into Basic sub-level and Advanced sub-level
        if count > 0:
            cutoff_idx = max(0, (count // 2) - 1)
            cutoff_points = prob_list[cutoff_idx].points
            min_pts = prob_list[0].points
            max_pts = prob_list[-1].points
        else:
            cutoff_points = 0.0
            min_pts = 0.0
            max_pts = 0.0

        cat_solved = 0
        cat_attempted = 0
        cat_points_total = 0.0
        cat_points_earned = 0.0

        basic_sub_total = 0
        basic_sub_solved = 0
        basic_sub_min = None
        basic_sub_max = None

        adv_sub_total = 0
        adv_sub_solved = 0
        adv_sub_min = None
        adv_sub_max = None

        next_problem = None
        next_basic_problem = None
        next_advanced_problem = None

        adv_seen_in_cat = 0
        hidden_advanced_count = 0
        serialized_problems = []

        for idx, p in enumerate(prob_list, start=1):
            is_solved = p.id in completed_ids
            is_attempted = (not is_solved) and (p.id in attempted_ids)
            status = 'solved' if is_solved else ('attempted' if is_attempted else 'unsolved')

            # Classify problem within category into Basic or Advanced sub-level
            if p.points <= cutoff_points:
                sub_level = 'basic'
                sub_level_label = 'Cơ bản'
                basic_sub_total += 1
                if is_solved:
                    basic_sub_solved += 1
                if basic_sub_min is None or p.points < basic_sub_min:
                    basic_sub_min = p.points
                if basic_sub_max is None or p.points > basic_sub_max:
                    basic_sub_max = p.points
            else:
                sub_level = 'advanced'
                sub_level_label = 'Nâng cao'
                adv_sub_total += 1
                adv_seen_in_cat += 1
                if is_solved:
                    adv_sub_solved += 1
                if adv_sub_min is None or p.points < adv_sub_min:
                    adv_sub_min = p.points
                if adv_sub_max is None or p.points > adv_sub_max:
                    adv_sub_max = p.points

            cat_points_total += p.points
            if is_solved:
                cat_solved += 1
                cat_points_earned += p.points
            elif is_attempted:
                cat_attempted += 1

            is_hidden_on_roadmap = (
                sub_level == 'advanced'
                and not can_access_advanced
                and adv_seen_in_cat > ROADMAP_FREE_ADVANCED_PREVIEW_COUNT
            )
            if is_hidden_on_roadmap:
                hidden_advanced_count += 1
                continue

            if can_access_advanced:
                prob_lock_reason = None
            elif sub_level == 'basic':
                prob_lock_reason = None if is_authed else 'login'
            else:
                # First 3 preview Advanced problems in each stage are open on the Roadmap
                prob_lock_reason = None

            prob_entry = {
                'index': idx,
                'id': p.id,
                'code': p.code,
                'name': p.name,
                'points': int(p.points) if p.points == int(p.points) else p.points,
                'ac_rate': round(p.ac_rate or 0.0, 1),
                'user_count': p.user_count or 0,
                'status': status,
                'sub_level': sub_level,
                'sub_level_label': sub_level_label,
                'lock_reason': prob_lock_reason,
                'is_locked': prob_lock_reason is not None,
                'url': reverse('problem_detail', args=[p.code]),
            }

            if not is_solved:
                if next_problem is None:
                    next_problem = prob_entry
                if sub_level == 'basic' and next_basic_problem is None:
                    next_basic_problem = prob_entry
                elif sub_level == 'advanced' and next_advanced_problem is None:
                    next_advanced_problem = prob_entry

            if include_problems:
                serialized_problems.append(prob_entry)

        progress_pct = round((cat_solved / count) * 100) if count > 0 else 0
        basic_sub_pct = round((basic_sub_solved / basic_sub_total) * 100) if basic_sub_total > 0 else 0
        adv_sub_pct = round((adv_sub_solved / adv_sub_total) * 100) if adv_sub_total > 0 else 0

        if count > 0 and cat_solved == count:
            cat_status = 'completed'
        elif cat_solved > 0 or cat_attempted > 0:
            cat_status = 'in_progress'
            if not recommended_marked:
                recommended_marked = True
        elif not recommended_marked:
            cat_status = 'recommended'
            recommended_marked = True
        else:
            cat_status = 'ready'

        # Category milestones
        milestones = [
            {
                'key': 'starter',
                'label': t('Khởi Động (10 bài)', 'Warm-up (10 AC)'),
                'icon': 'fa-bolt',
                'unlocked': cat_solved >= min(10, max(1, count // 10)),
            },
            {
                'key': 'basic_master',
                'label': t('Vững Cơ Bản (50%)', 'Halfway Mastery (50%)'),
                'icon': 'fa-shield',
                'unlocked': (basic_sub_total > 0 and basic_sub_solved == basic_sub_total) or progress_pct >= 50,
            },
            {
                'key': 'category_master',
                'label': t('Làm Chủ Chuyên Đề (100%)', 'Track Complete (100%)'),
                'icon': 'fa-trophy',
                'unlocked': count > 0 and cat_solved == count,
            },
        ]

        cat_dict = {
            **meta,
            'group_id': group_obj.id if group_obj else None,
            'catalog_url': f"{reverse('problem_list')}?category={group_obj.id}" if group_obj else reverse('problem_list'),
            'total_count': count,
            'solved_count': cat_solved,
            'attempted_count': cat_attempted,
            'unsolved_count': max(0, count - cat_solved - cat_attempted),
            'progress_pct': progress_pct,
            'min_points': int(min_pts) if min_pts == int(min_pts) else min_pts,
            'max_points': int(max_pts) if max_pts == int(max_pts) else max_pts,
            'cutoff_points': int(cutoff_points) if cutoff_points == int(cutoff_points) else cutoff_points,
            'total_points': int(cat_points_total),
            'earned_points': int(cat_points_earned),
            'basic_sub': {
                'total': basic_sub_total,
                'solved': basic_sub_solved,
                'pct': basic_sub_pct,
                'min_pts': int(basic_sub_min or 0),
                'max_pts': int(basic_sub_max or 0),
                'next_problem': next_basic_problem,
            },
            'advanced_sub': {
                'total': adv_sub_total,
                'solved': adv_sub_solved,
                'pct': adv_sub_pct,
                'min_pts': int(adv_sub_min or 0),
                'max_pts': int(adv_sub_max or 0),
                'next_problem': next_advanced_problem,
            },
            'status': cat_status,
            'is_locked': False,
            'basic_all_solved': (basic_sub_total > 0 and basic_sub_solved == basic_sub_total),
            'cta_problem': (next_problem or (serialized_problems[0] if serialized_problems else None)) if can_access_advanced else (next_basic_problem or next_advanced_problem or (serialized_problems[0] if serialized_problems else None)),
            'next_problem': next_problem or (serialized_problems[0] if serialized_problems else None),
            'visible_problem_count': len(serialized_problems),
            'hidden_advanced_count': hidden_advanced_count,
            'preview_advanced_count': adv_sub_total if can_access_advanced else min(adv_sub_total, ROADMAP_FREE_ADVANCED_PREVIEW_COUNT),
            'milestones': milestones,
            'milestones_unlocked': sum(1 for m in milestones if m['unlocked']),
            'problems': serialized_problems,
        }

        categories_data.append(cat_dict)

        total_problems += count
        total_solved += cat_solved
        total_attempted += cat_attempted
        total_points += cat_points_total
        earned_points += cat_points_earned

        if global_next_problem is None and next_problem is not None:
            global_next_problem = {
                **next_problem,
                'category_step': meta['step'],
                'category_title': meta['title'],
                'category_slug': meta['slug'],
                'category_level': meta['level'],
            }

        if meta['level'] == 'basic':
            basic_track_categories.append(cat_dict)
            basic_track_stats['total'] += count
            basic_track_stats['solved'] += cat_solved
            basic_track_stats['attempted'] += cat_attempted
            if count > 0 and cat_solved == count:
                basic_track_stats['categories_completed'] += 1
            if basic_track_stats['next_problem'] is None and next_problem is not None:
                basic_track_stats['next_problem'] = {
                    **next_problem,
                    'category_step': meta['step'],
                    'category_title': meta['title'],
                    'category_slug': meta['slug'],
                }
        else:
            advanced_track_categories.append(cat_dict)
            advanced_track_stats['total'] += count
            advanced_track_stats['solved'] += cat_solved
            advanced_track_stats['attempted'] += cat_attempted
            if count > 0 and cat_solved == count:
                advanced_track_stats['categories_completed'] += 1
            if advanced_track_stats['next_problem'] is None and next_problem is not None:
                advanced_track_stats['next_problem'] = {
                    **next_problem,
                    'category_step': meta['step'],
                    'category_title': meta['title'],
                    'category_slug': meta['slug'],
                }

    if basic_track_stats['total'] > 0:
        basic_track_stats['pct'] = round((basic_track_stats['solved'] / basic_track_stats['total']) * 100)
    if advanced_track_stats['total'] > 0:
        advanced_track_stats['pct'] = round((advanced_track_stats['solved'] / advanced_track_stats['total']) * 100)

    overall_pct = round((total_solved / total_problems) * 100) if total_problems > 0 else 0
    learner_rank = _compute_learner_rank(total_solved, total_problems)

    # Global Achievement Badges
    global_badges = [
        {
            'id': 'first_step',
            'title': t('Bước Chân Đầu Tiên', 'First Step'),
            'desc': t('Giải thành công bài tập đầu tiên trên lộ trình.', 'Solve your first roadmap problem.'),
            'icon': 'fa-flag',
            'unlocked': total_solved >= 1,
            'current': min(total_solved, 1),
            'target': 1,
        },
        {
            'id': 'basic_starter',
            'title': t('Khởi Đầu Vững Chắc', 'Solid Foundation'),
            'desc': t('Hoàn thành ít nhất 10 bài tập thuộc Lộ trình Cơ bản.', 'Complete at least 10 problems in the Basic Track.'),
            'icon': 'fa-terminal',
            'unlocked': basic_track_stats['solved'] >= 10,
            'current': min(basic_track_stats['solved'], 10),
            'target': 10,
        },
        {
            'id': 'basic_half',
            'title': t('Tinh Thông Cơ Bản', 'Basic Specialist'),
            'desc': t('Chinh phục 50 bài tập trong 6 chuyên đề Cơ bản.', 'Solve 50 problems across the 6 Basic stages.'),
            'icon': 'fa-compass',
            'unlocked': basic_track_stats['solved'] >= 50,
            'current': min(basic_track_stats['solved'], 50),
            'target': 50,
        },
        {
            'id': 'basic_graduate',
            'title': t('Tốt Nghiệp Lộ Trình Basic', 'Basic Graduate'),
            'desc': t('Hoàn thành ít nhất 1 chuyên đề trong Lộ trình Cơ bản (100%).', 'Reach 100% completion on any Basic stage.'),
            'icon': 'fa-graduation-cap',
            'unlocked': basic_track_stats['categories_completed'] >= 1,
            'current': min(basic_track_stats['categories_completed'], 1),
            'target': 1,
        },
        {
            'id': 'algo_explorer',
            'title': t('Khai Phá Thuật Toán', 'Algorithm Explorer'),
            'desc': t('Giải thành công 10 bài tập thuộc Lộ trình Nâng cao.', 'Complete 10 problems in the Advanced Track.'),
            'icon': 'fa-rocket',
            'unlocked': advanced_track_stats['solved'] >= 10,
            'current': min(advanced_track_stats['solved'], 10),
            'target': 10,
        },
        {
            'id': 'algo_warrior',
            'title': t('Chiến Binh Giải Thuật', 'Algorithm Warrior'),
            'desc': t('Giải thành công 50 bài tập thuộc Lộ trình Nâng cao.', 'Solve 50 problems in the Advanced Track.'),
            'icon': 'fa-shield',
            'unlocked': advanced_track_stats['solved'] >= 50,
            'current': min(advanced_track_stats['solved'], 50),
            'target': 50,
        },
        {
            'id': 'all_rounder',
            'title': t('Toàn Diện 12 Chuyên Đề', '12-Stage All-Rounder'),
            'desc': t('Có ít nhất 1 bài AC ở cả 12 chuyên đề học tập.', 'Solve at least 1 problem in all 12 curriculum stages.'),
            'icon': 'fa-globe',
            'unlocked': sum(1 for c in categories_data if c['solved_count'] > 0) == len(categories_data),
            'current': sum(1 for c in categories_data if c['solved_count'] > 0),
            'target': len(categories_data),
        },
        {
            'id': 'grandmaster',
            'title': t('Bậc Thầy Đấu Trường VCoder', 'VCoder Arena Grandmaster'),
            'desc': t('Đạt mốc 300 bài tập hoàn thành trên toàn lộ trình.', 'Reach 300 solved problems across the roadmap.'),
            'icon': 'fa-trophy',
            'unlocked': total_solved >= 300,
            'current': min(total_solved, 300),
            'target': 300,
        },
    ]

    badges_unlocked_count = sum(1 for b in global_badges if b['unlocked'])

    return {
        'categories': categories_data,
        'basic_categories': basic_track_categories,
        'advanced_categories': advanced_track_categories,
        'basic_track': basic_track_stats,
        'advanced_track': advanced_track_stats,
        'total_problems': total_problems,
        'total_solved': total_solved,
        'total_attempted': total_attempted,
        'total_unsolved': max(0, total_problems - total_solved - total_attempted),
        'overall_pct': overall_pct,
        'total_points': int(total_points),
        'earned_points': int(earned_points),
        'global_next_problem': global_next_problem,
        'learner_rank': learner_rank,
        'global_badges': global_badges,
        'badges_unlocked_count': badges_unlocked_count,
        'badges_total_count': len(global_badges),
        'is_authenticated_user': is_authed,
        'is_vcoderlog_student': can_access_advanced,
        'can_access_advanced_roadmap': can_access_advanced,
    }


def get_problem_roadmap_context(problem, user):
    """
    Return lightweight roadmap context for a single problem on the ProblemDetail workspace,
    showing which Roadmap Step and sub-level (Basic / Advanced) it belongs to, plus the next
    problem in the same category.
    """
    if not getattr(problem, 'group', None):
        return None
    slug = problem.group.name.lower()
    from arena.services import t
    raw_meta = ROADMAP_BY_SLUG.get(slug)
    if not raw_meta:
        return None
    meta = _localize_cat_meta(raw_meta)

    prob_list = list(
        Problem.objects.filter(is_public=True, group=problem.group)
        .only('id', 'code', 'name', 'points')
        .order_by('points', 'code')
    )
    count = len(prob_list)
    if count == 0:
        return None

    cutoff_points = prob_list[max(0, (count // 2) - 1)].points
    sub_level = 'basic' if problem.points <= cutoff_points else 'advanced'
    sub_level_label = t('Mức Cơ Bản', 'Basic Level') if sub_level == 'basic' else t('Mức Nâng Cao', 'Advanced Level')

    profile = getattr(user, 'profile', None) if getattr(user, 'is_authenticated', False) else None
    completed_ids = set(user_completed_ids(profile)) if profile is not None else set()

    can_access_advanced = is_vcoderlog_student(user)
    hidden_adv_ids = set()
    if not can_access_advanced:
        _adv_seen = 0
        for p in prob_list:
            if p.points > cutoff_points:
                _adv_seen += 1
                if _adv_seen > ROADMAP_FREE_ADVANCED_PREVIEW_COUNT:
                    hidden_adv_ids.add(p.id)

    current_index = 1
    next_prob = None
    prev_prob = None
    solved_count = 0

    for idx, p in enumerate(prob_list):
        if p.id in completed_ids:
            solved_count += 1
        if p.id == problem.id:
            current_index = idx + 1
            for before_p in reversed(prob_list[:idx]):
                if before_p.id not in hidden_adv_ids:
                    prev_prob = before_p
                    break
            # Find next visible unsolved problem after current, or next visible problem
            for after_p in prob_list[idx + 1:]:
                if after_p.id not in hidden_adv_ids and after_p.id not in completed_ids:
                    next_prob = after_p
                    break
            if next_prob is None:
                for after_p in prob_list[idx + 1:]:
                    if after_p.id not in hidden_adv_ids:
                        next_prob = after_p
                        break

    return {
        'step': meta['step'],
        'slug': slug,
        'category_title': meta['title'],
        'track_level': meta['level'],
        'track_level_label': meta['level_label'],
        'sub_level': sub_level,
        'sub_level_label': sub_level_label,
        'index': current_index,
        'total_count': count,
        'solved_count': solved_count,
        'progress_pct': round((solved_count / count) * 100) if count else 0,
        'roadmap_url': f"{reverse('roadmap')}#cat-{slug}",
        'prev_problem': {
            'code': prev_prob.code,
            'name': prev_prob.name,
            'url': reverse('problem_detail', args=[prev_prob.code]),
        } if prev_prob else None,
        'next_problem': {
            'code': next_prob.code,
            'name': next_prob.name,
            'url': reverse('problem_detail', args=[next_prob.code]),
        } if next_prob else None,
    }


class RoadmapView(TitleMixin, TemplateView):
    template_name = 'roadmap/roadmap.html'
    title = _('Learning Roadmap')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        roadmap_data = build_roadmap_data(self.request.user, include_problems=True)
        context.update(roadmap_data)
        from arena.billing import get_active_plans, get_user_active_membership, get_user_badge_info
        lang_code = getattr(self.request, 'LANGUAGE_CODE', 'vi')
        context['active_membership'] = get_user_active_membership(self.request.user)
        context['user_badge'] = get_user_badge_info(self.request.user, lang=lang_code)
        context['roadmap_plans'] = get_active_plans(lang=lang_code)
        context['nav_tab'] = 'roadmap'
        from arena.services import t
        import json
        from django.templatetags.static import static as static_url
        context['title'] = t(
            'Lộ Trình 12 Chặng Luyện Thi Chuyên Tin & Thuật Toán',
            '12-Stage Competitive Programming Roadmap',
        )
        context['og_title'] = t(
            'Lộ Trình 12 Chặng Luyện Thi Chuyên Tin & Thuật Toán — VCoderLog Arena',
            '12-Stage Competitive Programming Roadmap — VCoderLog Arena',
        )
        context['meta_description'] = t(
            'Lộ trình 12 chặng luyện thi Chuyên Tin & HSG Tin học trên VCoderLog Arena: hơn 1.900 bài tập chọn lọc từ cơ bản đến nâng cao, theo dõi tiến độ từng chuyên đề, chấm bài tự động 61 ngôn ngữ.',
            'Structured 12-stage competitive programming roadmap on VCoderLog Arena with 1,900+ curated problems from basics to advanced algorithms and real-time judging in 61 languages.',
        )
        context['og_image'] = static_url('icons/og-roadmap.png') + '?v=20261224'
        stage_items = []
        all_cats = list(roadmap_data.get('basic_track', {}).get('categories', [])) + list(
            roadmap_data.get('advanced_track', {}).get('categories', [])
        )
        for idx, cat in enumerate(all_cats, start=1):
            stage_items.append({
                '@type': 'ListItem',
                'position': idx,
                'name': f"Chặng {cat.get('step', idx)}: {cat.get('title', '')}",
                'url': f"https://arena.vcoderlog.com/roadmap/?category={cat.get('slug', '')}",
            })
        context['roadmap_json_ld'] = json.dumps({
            '@context': 'https://schema.org',
            '@graph': [
                {
                    '@type': 'Course',
                    'name': 'Lộ Trình 12 Chặng Luyện Thi Chuyên Tin & Thuật Toán',
                    'description': context['meta_description'],
                    'provider': {
                        '@type': 'EducationalOrganization',
                        'name': 'VCoderLog Arena',
                        'url': 'https://arena.vcoderlog.com/',
                    },
                    'inLanguage': 'vi',
                    'url': 'https://arena.vcoderlog.com/roadmap/',
                },
                {
                    '@type': 'ItemList',
                    'name': '12 Chặng Học Tập VCoderLog Arena',
                    'itemListElement': stage_items,
                },
                {
                    '@type': 'BreadcrumbList',
                    'itemListElement': [
                        {'@type': 'ListItem', 'position': 1, 'name': 'Trang chủ', 'item': 'https://arena.vcoderlog.com/'},
                        {'@type': 'ListItem', 'position': 2, 'name': 'Roadmap 12 Chặng', 'item': 'https://arena.vcoderlog.com/roadmap/'},
                    ],
                },
            ],
        }, ensure_ascii=False)
        context['active_level_filter'] = self.request.GET.get('level', 'all')
        if context['active_level_filter'] not in ('all', 'basic', 'advanced'):
            context['active_level_filter'] = 'all'
        context['active_category_slug'] = self.request.GET.get('category', '')
        return context


class RoadmapApiSummaryView(View):
    def get(self, request, *args, **kwargs):
        data = build_roadmap_data(request.user, include_problems=False)
        return JsonResponse({
            'total_problems': data['total_problems'],
            'total_solved': data['total_solved'],
            'total_attempted': data['total_attempted'],
            'total_unsolved': data['total_unsolved'],
            'overall_pct': data['overall_pct'],
            'basic_track': data['basic_track'],
            'advanced_track': data['advanced_track'],
            'learner_rank': data['learner_rank'],
            'global_next_problem': data['global_next_problem'],
            'can_access_advanced_roadmap': data['can_access_advanced_roadmap'],
        })
