from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
import logging
import os
import re
from datetime import timedelta
from operator import itemgetter
from random import randrange
from statistics import mean, median

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db import transaction
from django.db.models import BooleanField, Case, CharField, Count, F, FilteredRelation, Prefetch, Q, When
from django.db.models.functions import Coalesce
from django.db.utils import ProgrammingError
from django.http import Http404, HttpResponse, HttpResponseForbidden, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.template.loader import get_template
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.functional import cached_property
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _, gettext_lazy
from django.views.generic import DetailView, ListView, View
from django.views.generic.detail import SingleObjectMixin
from reversion import revisions

from judge.comments import CommentedDetailView
from judge.forms import ProblemCloneForm, ProblemPointsVoteForm, ProblemSubmitForm
from judge.models import ContestSubmission, Judge, Language, Problem, ProblemGroup, ProblemPointsVote, \
    ProblemTranslation, ProblemType, RuntimeVersion, Solution, Submission, SubmissionSource
from judge.utils.diggpaginator import DiggPaginator
from judge.utils.opengraph import generate_opengraph
from judge.utils.pdfoid import PDF_RENDERING_ENABLED, render_pdf
from judge.utils.problems import contest_attempted_ids, contest_completed_ids, hot_problems, user_attempted_ids, \
    user_completed_ids
from judge.utils.strings import safe_float_or_none, safe_int_or_none
from judge.utils.tickets import own_ticket_filter
from judge.utils.views import QueryStringSortMixin, SingleObjectFormView, TitleMixin, add_file_response, generic_message

recjk = re.compile(r'[\u2E80-\u2E99\u2E9B-\u2EF3\u2F00-\u2FD5\u3005\u3007\u3021-\u3029\u3038-\u303A\u303B\u3400-\u4DB5'
                   r'\u4E00-\u9FC3\uF900-\uFA2D\uFA30-\uFA6A\uFA70-\uFAD9\U00020000-\U0002A6D6\U0002F800-\U0002FA1D]')


def get_contest_problem(problem, profile):
    try:
        return problem.contests.get(contest_id=profile.current_contest.contest_id)
    except ObjectDoesNotExist:
        return None


def get_contest_submission_count(problem, profile, virtual):
    return profile.current_contest.submissions.exclude(submission__status__in=['IE']) \
                  .filter(problem__problem=problem, participation__virtual=virtual).count()


def load_judge_sample_testcases(problem_code, limit=3, max_bytes=4096):
    """Load up to `limit` small sample testcases from a problem's judge directory or zip archive."""
    import os
    import zipfile
    import yaml

    if not problem_code:
        return []
    prob_dir = os.path.join('/home/tdao7/dmoj-judge/problems', str(problem_code))
    init_yml = os.path.join(prob_dir, 'init.yml')
    if not os.path.exists(init_yml):
        return []

    try:
        with open(init_yml, 'r', encoding='utf-8') as yf:
            ydata = yaml.safe_load(yf) or {}
    except Exception:
        return []

    cases = [tc for tc in (ydata.get('test_cases') or []) if isinstance(tc, dict) and tc.get('in') and tc.get('out')]
    if not cases:
        return []

    sample_named = [tc for tc in cases if 'sample' in str(tc.get('in', '')).lower()]
    ordered_cases = sample_named + [tc for tc in cases if tc not in sample_named]

    archive_name = ydata.get('archive')
    results = []

    if archive_name:
        zip_path = os.path.join(prob_dir, str(archive_name))
        if os.path.exists(zip_path):
            try:
                with zipfile.ZipFile(zip_path, 'r') as zf:
                    names = set(zf.namelist())
                    for tc in ordered_cases:
                        in_name = str(tc['in'])
                        out_name = str(tc['out'])
                        if in_name in names and out_name in names:
                            if zf.getinfo(in_name).file_size <= max_bytes and zf.getinfo(out_name).file_size <= max_bytes:
                                inp = zf.read(in_name).decode('utf-8', errors='replace').strip()
                                out = zf.read(out_name).decode('utf-8', errors='replace').strip()
                                if inp or out:
                                    results.append({'input': inp, 'output': out})
                                    if len(results) >= limit:
                                        break
            except Exception:
                results = []
    else:
        for tc in ordered_cases:
            in_f = os.path.join(prob_dir, str(tc['in']))
            out_f = os.path.join(prob_dir, str(tc['out']))
            try:
                if os.path.isfile(in_f) and os.path.isfile(out_f):
                    if os.path.getsize(in_f) <= max_bytes and os.path.getsize(out_f) <= max_bytes:
                        with open(in_f, 'r', encoding='utf-8', errors='replace') as fi:
                            inp = fi.read().strip()
                        with open(out_f, 'r', encoding='utf-8', errors='replace') as fo:
                            out = fo.read().strip()
                        if inp or out:
                            results.append({'input': inp, 'output': out})
                            if len(results) >= limit:
                                break
            except Exception:
                continue

    return results


def extract_sample_testcases(description, problem_code=None):
    """
    Extract sample testcases (input & expected output) from problem markdown description.
    Supports markdown fenced blocks (```), numbered/unadorned headings, DMOJ 4-space blocks,
    and bilingual Vietnamese/English headings.
    """
    samples = []
    if not description:
        return samples

    # Pattern 1: Sample Input [N] ... ``` ... ``` and Sample Output [N] ... ``` ... ```
    p1 = re.compile(
        r'#{1,4}\s*(?:Sample\s+Input|Input|Ví\s+dụ\s+đầu\s+vào)[^\n\d]*(\d*)[^\n]*\n+```[^\n]*\n(.*?)\n```\s*\n+'
        r'#{1,4}\s*(?:Sample\s+Output|Output|Ví\s+dụ\s+đầu\s+ra)[^\n\d]*(\d*)[^\n]*\n+```[^\n]*\n(.*?)\n```',
        re.DOTALL | re.IGNORECASE
    )
    for m in p1.finditer(description):
        inp = m.group(2).strip()
        out = m.group(4).strip()
        if inp or out:
            samples.append({'input': inp, 'output': out})

    # Pattern 2: DMOJ 4-space indented blocks
    if not samples:
        p2 = re.compile(
            r'#{1,4}\s*Sample\s+Input[^\n]*\n+((?:(?: {4}|\t)[^\n]*\n*)+)\n+'
            r'#{1,4}\s*Sample\s+Output[^\n]*\n+((?:(?: {4}|\t)[^\n]*\n*)+)',
            re.DOTALL | re.IGNORECASE
        )
        for m in p2.finditer(description):
            raw_inp = m.group(1)
            raw_out = m.group(2)
            inp = '\n'.join(line[4:] if line.startswith('    ') else line.lstrip('\t') for line in raw_inp.splitlines()).strip()
            out = '\n'.join(line[4:] if line.startswith('    ') else line.lstrip('\t') for line in raw_out.splitlines()).strip()
            if inp or out:
                samples.append({'input': inp, 'output': out})

    # Pattern 3: Example / Examples followed by two consecutive code blocks
    if not samples:
        p3 = re.compile(
            r'#{1,4}\s*(?:Example|Examples|Ví\s+dụ)[^\n]*\n+```[^\n]*\n(.*?)\n```\s*\n+```[^\n]*\n(.*?)\n```',
            re.DOTALL | re.IGNORECASE
        )
        for m in p3.finditer(description):
            inp = m.group(1).strip()
            out = m.group(2).strip()
            if inp or out:
                samples.append({'input': inp, 'output': out})

    # Pattern 4: Markdown table (| Input | Output |)
    if not samples:
        p4 = re.compile(
            r'\|\s*Input\s*\|\s*Output\s*\|[^\n]*\n\|\s*[-:]+\s*\|\s*[-:]+\s*\|[^\n]*\n((?:\|[^\n]*\n?)+)',
            re.IGNORECASE
        )
        m4 = p4.search(description)
        if m4:
            import html as _html
            for line in m4.group(1).strip().splitlines():
                line = line.strip()
                if not line.startswith('|'):
                    continue
                cols = [c.strip() for c in line.strip('|').split('|')]
                if len(cols) >= 2:
                    def _clean_cell(c):
                        c = re.sub(r'<br\s*/?>', '\n', c, flags=re.IGNORECASE)
                        c = _html.unescape(c).strip('`').strip()
                        c = c.replace('\\r\\n', '\n').replace('\\n', '\n')
                        return c.strip()
                    inp = _clean_cell(cols[0])
                    out = _clean_cell(cols[1])
                    if inp or out:
                        samples.append({'input': inp, 'output': out})

    # Pattern 5: Bold **Input** / **Output** followed by fenced code blocks
    if not samples:
        p5 = re.compile(
            r'\*\*\s*(?:Sample\s+Input|Input|Ví\s+dụ\s+đầu\s+vào|Đầu\s+vào)[^\n*]*\*\*[^\n]*\n+```[^\n]*\n(.*?)\n```\s*\n+'
            r'\*\*\s*(?:Sample\s+Output|Output|Ví\s+dụ\s+đầu\s+ra|Đầu\s+ra)[^\n*]*\*\*[^\n]*\n+```[^\n]*\n(.*?)\n```',
            re.DOTALL | re.IGNORECASE
        )
        for m in p5.finditer(description):
            inp = m.group(1).strip()
            out = m.group(2).strip()
            if inp or out:
                samples.append({'input': inp, 'output': out})

    if not samples and problem_code:
        samples = load_judge_sample_testcases(problem_code, limit=3, max_bytes=4096)

    return samples


def _render_advanced_locked(request, problem, lock_reason=None):
    """Render the 403 access-restricted page for locked Roadmap problems (Basic login gate or Advanced student gate)."""
    from django.shortcuts import render
    from judge.views.roadmap import get_problem_roadmap_context, get_roadmap_problem_lock_reason
    if lock_reason is None:
        lock_reason = get_roadmap_problem_lock_reason(request.user, problem, request) or 'student'
    roadmap_ctx = get_problem_roadmap_context(problem, request.user)
    return render(
        request,
        'problem/advanced_locked.html',
        {'problem': problem, 'roadmap_context': roadmap_ctx, 'lock_reason': lock_reason},
        status=403,
    )


def _roadmap_lock_error_msg(lock_reason):
    if lock_reason == 'login':
        return 'Vui lòng đăng nhập/đăng ký tài khoản để làm bài tập Cơ bản trên Roadmap.'
    return 'Bài tập mức Nâng cao trên Roadmap chỉ dành cho học viên đã đăng ký VCoderLog.'


class ProblemMixin(object):
    model = Problem
    slug_url_kwarg = 'problem'
    slug_field = 'code'

    def get_object(self, queryset=None):
        problem = super(ProblemMixin, self).get_object(queryset)
        if not problem.is_accessible_by(self.request.user):
            raise Http404()
        return problem

    def no_such_problem(self):
        code = self.kwargs.get(self.slug_url_kwarg, None)
        return generic_message(self.request, _('No such problem'),
                               _('Could not find a problem with the code "%s".') % code, status=404)

    def get(self, request, *args, **kwargs):
        try:
            return super(ProblemMixin, self).get(request, *args, **kwargs)
        except Http404:
            return self.no_such_problem()


class SolvedProblemMixin(object):
    def get_completed_problems(self):
        if self.in_contest:
            return contest_completed_ids(self.profile.current_contest)
        else:
            return user_completed_ids(self.profile) if self.profile is not None else ()

    def get_attempted_problems(self):
        if self.in_contest:
            return contest_attempted_ids(self.profile.current_contest)
        else:
            return user_attempted_ids(self.profile) if self.profile is not None else ()

    @cached_property
    def in_contest(self):
        return self.profile is not None and self.profile.current_contest is not None

    @cached_property
    def contest(self):
        return self.request.profile.current_contest.contest

    @cached_property
    def profile(self):
        if not self.request.user.is_authenticated:
            return None
        return self.request.profile


class ProblemSolution(SolvedProblemMixin, ProblemMixin, TitleMixin, CommentedDetailView):
    context_object_name = 'problem'
    template_name = 'problem/editorial.html'

    def get(self, request, *args, **kwargs):
        try:
            problem = self.get_object()
        except Http404:
            return self.no_such_problem()
        return super(ProblemSolution, self).get(request, *args, **kwargs)

    def get_title(self):
        return _('Editorial for {0}').format(self.object.name)

    def get_content_title(self):
        return mark_safe(escape(_('Editorial for {0}')).format(
            format_html('<a href="{1}">{0}</a>', self.object.name, reverse('problem_detail', args=[self.object.code])),
        ))

    def get_context_data(self, **kwargs):
        context = super(ProblemSolution, self).get_context_data(**kwargs)

        solution = get_object_or_404(Solution, problem=self.object)

        if not solution.is_accessible_by(self.request.user) or self.request.in_contest:
            raise Http404()
        context['solution'] = solution
        context['has_solved_problem'] = self.object.id in self.get_completed_problems()
        context['enable_comments'] = settings.DMOJ_ENABLE_COMMENTS
        return context

    def get_comment_page(self):
        return 's:' + self.object.code

    def no_such_problem(self):
        code = self.kwargs.get(self.slug_url_kwarg, None)
        return generic_message(self.request, _('No such editorial'),
                               _('Could not find an editorial with the code "%s".') % code, status=404)


class ProblemDetail(ProblemMixin, SolvedProblemMixin, CommentedDetailView):
    context_object_name = 'problem'
    template_name = 'problem/problem.html'

    def get(self, request, *args, **kwargs):
        try:
            problem = self.get_object()
        except Http404:
            return self.no_such_problem()
        return super(ProblemDetail, self).get(request, *args, **kwargs)

    def get_comment_page(self):
        return 'p:%s' % self.object.code

    def get_context_data(self, **kwargs):
        context = super(ProblemDetail, self).get_context_data(**kwargs)
        user = self.request.user
        authed = user.is_authenticated
        context['has_submissions'] = authed and Submission.objects.filter(user=user.profile,
                                                                          problem=self.object).exists()
        contest_problem = (None if not authed or user.profile.current_contest is None else
                           get_contest_problem(self.object, user.profile))
        context['contest_problem'] = contest_problem
        if contest_problem:
            clarifications = self.object.clarifications
            context['has_clarifications'] = clarifications.count() > 0
            context['clarifications'] = clarifications.order_by('-date')
            context['submission_limit'] = contest_problem.max_submissions
            if contest_problem.max_submissions:
                context['submissions_left'] = max(contest_problem.max_submissions -
                                                  get_contest_submission_count(self.object, user.profile,
                                                                               user.profile.current_contest.virtual), 0)

        context['available_judges'] = Judge.objects.filter(online=True, problems=self.object)
        context['show_languages'] = self.object.allowed_languages.count() != Language.objects.count()
        context['has_pdf_render'] = PDF_RENDERING_ENABLED
        context['completed_problem_ids'] = self.get_completed_problems()
        context['attempted_problems'] = self.get_attempted_problems()

        can_edit = self.object.is_editable_by(user)
        context['can_edit_problem'] = can_edit
        if user.is_authenticated:
            tickets = self.object.tickets
            if not can_edit:
                tickets = tickets.filter(own_ticket_filter(user.profile.id))
            context['has_tickets'] = tickets.exists()
            context['num_open_tickets'] = tickets.filter(is_open=True).values('id').distinct().count()

        try:
            context['editorial'] = Solution.objects.get(problem=self.object)
        except ObjectDoesNotExist:
            pass

        # Multi-language localizes functional UI menus/controls, not problem statement content.
        # Problem statement and title always retain their canonical content.
        context['title'] = self.object.name
        context['language'] = self.request.LANGUAGE_CODE
        context['description'] = self.object.description
        context['translated'] = False

        if not self.object.og_image or not self.object.summary:
            metadata = generate_opengraph('generated-meta-problem:%s:%d' % (context['language'], self.object.id),
                                          context['description'], 'problem')
        context['meta_description'] = self.object.summary or metadata[0]
        context['og_image'] = self.object.og_image or metadata[1]
        context['enable_comments'] = settings.DMOJ_ENABLE_COMMENTS

        context['vote_perm'] = self.object.vote_permission_for_user(user)
        if context['vote_perm'].can_vote():
            try:
                context['vote'] = ProblemPointsVote.objects.get(voter=user.profile, problem=self.object)
            except ObjectDoesNotExist:
                context['vote'] = None
        else:
            context['vote'] = None

        if not self.object.usable_languages.exists():
            if not self.object.allowed_languages.exists():
                self.object.allowed_languages.set(Language.objects.all())
            online_judges = Judge.objects.filter(online=True)
            if online_judges.exists() and not online_judges.filter(problems=self.object).exists():
                for j in online_judges:
                    j.problems.add(self.object)
        usable = (
            self.object.usable_languages.order_by('name', 'key')
            .prefetch_related(Prefetch('runtimeversion_set', RuntimeVersion.objects.order_by('priority')))
        )
        if not usable.exists():
            usable = (
                self.object.allowed_languages.order_by('name', 'key')
                .prefetch_related(Prefetch('runtimeversion_set', RuntimeVersion.objects.order_by('priority')))
            )
        if not usable.exists():
            usable = (
                Language.objects.all().order_by('name', 'key')
                .prefetch_related(Prefetch('runtimeversion_set', RuntimeVersion.objects.order_by('priority')))
            )
        context['usable_languages'] = usable
        if authed and user.profile.language and usable.filter(id=user.profile.language_id).exists():
            context['default_lang'] = user.profile.language
        elif usable.filter(key__in=['PY3', 'PYTHON3', 'CPP17', 'CPP20', 'JAVA17']).exists():
            context['default_lang'] = usable.filter(key__in=['PY3', 'PYTHON3', 'CPP17', 'CPP20', 'JAVA17']).first()
        elif usable.exists():
            context['default_lang'] = usable.first()
        else:
            context['default_lang'] = None
        context['ACE_URL'] = settings.ACE_URL

        sample_testcases = extract_sample_testcases(context.get('description', ''), problem_code=self.object.code)
        context['sample_testcases'] = sample_testcases
        import json
        context['sample_testcases_json'] = json.dumps(sample_testcases)

        from judge.views.roadmap import get_problem_roadmap_context
        context['roadmap_context'] = get_problem_roadmap_context(self.object, user)

        return context


class ProblemVote(ProblemMixin, DetailView):
    context_object_name = 'problem'
    template_name = 'problem/vote-ajax.html'

    def get_context_data(self, **kwargs):
        if not self.object.vote_permission_for_user(self.request.user).can_vote():
            raise Http404()

        context = super().get_context_data(**kwargs)

        try:
            context['vote'] = ProblemPointsVote.objects.get(voter=self.request.profile, problem=self.object)
        except ObjectDoesNotExist:
            context['vote'] = None

        context['max_possible_vote'] = settings.DMOJ_PROBLEM_MAX_USER_POINTS_VOTE
        context['min_possible_vote'] = settings.DMOJ_PROBLEM_MIN_USER_POINTS_VOTE
        return context

    def post(self, request, *args, **kwargs):
        problem = Problem.objects.filter(code=kwargs.get('problem')).first()
        if not problem or not problem.is_accessible_by(request.user):
            return JsonResponse({'error': 'Không tìm thấy bài tập.'}, status=404)
        if not problem.vote_permission_for_user(request.user).can_vote():
            return JsonResponse({'message': _('Not allowed to vote on this problem.')}, status=403)

        form = ProblemPointsVoteForm(request.POST)
        if not form.is_valid():
            return JsonResponse(form.errors, status=400)

        with transaction.atomic():
            # Delete any pre-existing votes.
            ProblemPointsVote.objects.filter(voter=request.profile, problem=problem).delete()
            vote = form.save(commit=False)
            vote.voter = request.profile
            vote.problem = problem
            vote.save()

        return JsonResponse({'points': vote.points})


class DeleteProblemVote(ProblemMixin, SingleObjectMixin, View):
    http_method_names = ['options', 'post']  # This disables GET requests, even though ProblemMixin.get exists.

    def post(self, request, *args, **kwargs):
        problem = self.get_object()
        if not problem.vote_permission_for_user(request.user).can_vote():
            return JsonResponse({'message': _('Not allowed to delete votes on this problem.')}, status=403)

        ProblemPointsVote.objects.filter(voter=request.profile, problem=problem).delete()
        return JsonResponse({'message': _('success')})


class ProblemVoteStats(ProblemMixin, DetailView):
    context_object_name = 'problem'
    template_name = 'problem/vote-stats-ajax.html'

    def get_context_data(self, **kwargs):
        if not self.object.vote_permission_for_user(self.request.user).can_view():
            raise Http404()

        context = super().get_context_data(**kwargs)

        votes = list(self.object.problem_points_votes.order_by('points').values_list('points', flat=True))
        context['votes'] = votes

        if votes:
            context['mean'] = mean(votes)
            context['median'] = median(votes)

        context['max_possible_vote'] = settings.DMOJ_PROBLEM_MAX_USER_POINTS_VOTE
        context['min_possible_vote'] = settings.DMOJ_PROBLEM_MIN_USER_POINTS_VOTE
        return context


class LatexError(Exception):
    pass


class ProblemPdfView(ProblemMixin, SingleObjectMixin, View):
    logger = logging.getLogger('judge.problem.pdf')
    languages = set(map(itemgetter(0), settings.LANGUAGES))

    def get(self, request, *args, **kwargs):
        if not PDF_RENDERING_ENABLED:
            raise Http404()

        language = kwargs.get('language', self.request.LANGUAGE_CODE)
        if language not in self.languages:
            raise Http404()

        problem = self.get_object()
        pdf_basename = '%s.%s.pdf' % (problem.code, language)

        def render_problem_pdf():
            self.logger.info('Rendering PDF in %s: %s', language, problem.code)

            with translation.override(language):
                problem_name = problem.name
                return render_pdf(
                    html=get_template('problem/raw.html').render({
                        'problem': problem,
                        'problem_name': problem_name,
                        'description': problem.description,
                        'url': request.build_absolute_uri(),
                    }).replace('"//', '"https://').replace("'//", "'https://"),
                    title=problem_name,
                )

        response = HttpResponse()
        response['Content-Type'] = 'application/pdf'
        response['Content-Disposition'] = f'inline; filename={pdf_basename}'

        if settings.DMOJ_PDF_PROBLEM_CACHE:
            pdf_filename = os.path.join(settings.DMOJ_PDF_PROBLEM_CACHE, pdf_basename)
            if not os.path.exists(pdf_filename):
                with open(pdf_filename, 'wb') as f:
                    f.write(render_problem_pdf())

            if settings.DMOJ_PDF_PROBLEM_INTERNAL:
                url_path = f'{settings.DMOJ_PDF_PROBLEM_INTERNAL}/{pdf_basename}'
            else:
                url_path = None

            add_file_response(request, response, url_path, pdf_filename)
        else:
            response.content = render_problem_pdf()

        return response


class ProblemList(QueryStringSortMixin, TitleMixin, SolvedProblemMixin, ListView):
    model = Problem
    title = gettext_lazy('Problems')
    context_object_name = 'problems'
    template_name = 'problem/list.html'
    paginate_by = 50
    sql_sort = frozenset(('points', 'ac_rate', 'user_count', 'code'))
    manual_sort = frozenset(('name', 'group', 'solved', 'type', 'editorial'))
    all_sorts = sql_sort | manual_sort
    default_desc = frozenset(('points', 'ac_rate', 'user_count'))
    default_sort = 'code'

    def get_paginator(self, queryset, per_page, orphans=0,
                      allow_empty_first_page=True, **kwargs):
        paginator = DiggPaginator(queryset, per_page, body=6, padding=2, orphans=orphans,
                                  count=queryset.values('pk').count() if not self.in_contest else None,
                                  allow_empty_first_page=allow_empty_first_page, **kwargs)
        if not self.in_contest:
            queryset = queryset.add_i18n_name(self.request.LANGUAGE_CODE)
            sort_key = self.order.lstrip('-')
            if sort_key in self.sql_sort or sort_key == 'name':
                queryset = queryset.order_by(self.order, 'id')
            elif sort_key == 'group':
                queryset = queryset.order_by(self.order + '__name', 'id')
            elif sort_key == 'editorial':
                queryset = queryset.order_by(self.order.replace('editorial', 'has_public_editorial'), 'id')
            elif sort_key == 'solved':
                if self.request.user.is_authenticated:
                    profile = self.request.profile
                    solved = user_completed_ids(profile)
                    attempted = user_attempted_ids(profile)

                    def _solved_sort_order(problem):
                        if problem.id in solved:
                            return 1
                        if problem.id in attempted:
                            return 0
                        return -1

                    queryset = list(queryset)
                    queryset.sort(key=_solved_sort_order, reverse=self.order.startswith('-'))
            elif sort_key == 'type':
                if self.show_types:
                    queryset = list(queryset)
                    queryset.sort(key=lambda problem: problem.types_list[0] if problem.types_list else '',
                                  reverse=self.order.startswith('-'))
            paginator.object_list = queryset
        return paginator

    @cached_property
    def profile(self):
        if not self.request.user.is_authenticated:
            return None
        return self.request.profile

    def get_contest_queryset(self):
        queryset = self.profile.current_contest.contest.contest_problems.select_related('problem__group') \
            .defer('problem__description').order_by('problem__code') \
            .annotate(user_count=Count('submission__participation', distinct=True)) \
            .annotate(i18n_name=F('problem__name')).order_by('order')
        return [{
            'id': p['problem_id'],
            'code': p['problem__code'],
            'name': p['problem__name'],
            'i18n_name': p['i18n_name'],
            'group': {'full_name': p['problem__group__full_name']},
            'points': p['points'],
            'partial': p['partial'],
            'user_count': p['user_count'],
        } for p in queryset.values('problem_id', 'problem__code', 'problem__name', 'i18n_name',
                                   'problem__group__full_name', 'points', 'partial', 'user_count')]

    @staticmethod
    def apply_full_text(queryset, query):
        if recjk.search(query):
            # MariaDB can't tokenize CJK properly, fallback to LIKE '%term%' for each term.
            for term in query.split():
                queryset = queryset.filter(Q(code__icontains=term) | Q(name__icontains=term) |
                                           Q(description__icontains=term))
            return queryset
        return queryset.search(query, queryset.BOOLEAN).extra(order_by=['-relevance'])

    def get_normal_queryset(self):
        filter = Q(is_public=True)
        if not self.request.user.has_perm('see_organization_problem'):
            org_filter = Q(is_organization_private=False)
            if self.profile is not None:
                org_filter |= Q(organizations__in=self.profile.organizations.all())
            filter &= org_filter
        if self.profile is not None:
            filter = Problem.q_add_author_curator_tester(filter, self.profile)
        queryset = Problem.objects.filter(filter).select_related('group').defer('description', 'summary')
        # Status filtering (all, solved, unsolved, bookmarked)
        if self.profile is not None:
            if self.status_filter == 'solved':
                queryset = queryset.filter(id__in=user_completed_ids(self.profile))
            elif self.status_filter == 'unsolved' or self.hide_solved:
                queryset = queryset.exclude(id__in=user_completed_ids(self.profile))
            elif self.status_filter == 'bookmarked':
                b_codes = self.request.GET.get('bookmarks', '')
                if b_codes:
                    codes_list = [c.strip() for c in b_codes.split(',') if c.strip()]
                    queryset = queryset.filter(code__in=codes_list)
        elif self.status_filter == 'bookmarked':
            b_codes = self.request.GET.get('bookmarks', '')
            if b_codes:
                codes_list = [c.strip() for c in b_codes.split(',') if c.strip()]
                queryset = queryset.filter(code__in=codes_list)
        elif self.status_filter == 'solved':
            queryset = queryset.none()

        if self.show_types:
            queryset = queryset.prefetch_related('types')
        queryset = queryset.annotate(has_public_editorial=Case(
            When(solution__is_public=True, solution__publish_on__lte=timezone.now(), then=True),
            default=False,
            output_field=BooleanField(),
        ))
        if self.has_public_editorial:
            queryset = queryset.filter(has_public_editorial=True)
        if self.category is not None:
            queryset = queryset.filter(group__id=self.category)
        if self.selected_types:
            queryset = queryset.filter(types__in=self.selected_types)

        # Difficulty preset filtering
        if self.difficulty == 'easy':
            queryset = queryset.filter(points__lte=10)
        elif self.difficulty == 'medium':
            queryset = queryset.filter(points__gt=10, points__lte=30)
        elif self.difficulty == 'hard':
            queryset = queryset.filter(points__gt=30)

        # Points preset filtering
        if self.points_preset == '1-10':
            queryset = queryset.filter(points__gte=1, points__lte=10)
        elif self.points_preset == '11-25':
            queryset = queryset.filter(points__gte=11, points__lte=25)
        elif self.points_preset == '26-50':
            queryset = queryset.filter(points__gte=26, points__lte=50)
        elif self.points_preset in ('50+', '50 '):
            queryset = queryset.filter(points__gt=50)
        search_terms = self.request.GET.getlist('search') or self.request.GET.getlist('q')
        if search_terms:
            self.search_query = query = ' '.join(search_terms).strip()
            if query:
                if settings.ENABLE_FTS and self.full_text:
                    queryset = self.apply_full_text(queryset, query)
                else:
                    queryset = queryset.filter(
                        Q(code__icontains=query) | Q(name__icontains=query) |
                        Q(translations__name__icontains=query, translations__language=self.request.LANGUAGE_CODE))
        self.prepoint_queryset = queryset
        if self.point_start is not None:
            queryset = queryset.filter(points__gte=self.point_start)
        if self.point_end is not None:
            queryset = queryset.filter(points__lte=self.point_end)
        return queryset.distinct()

    def get_queryset(self):
        if self.in_contest:
            return self.get_contest_queryset()
        else:
            return self.get_normal_queryset()

    def get_context_data(self, **kwargs):
        context = super(ProblemList, self).get_context_data(**kwargs)
        context['hide_solved'] = 0 if self.in_contest else int(self.hide_solved)
        context['show_types'] = 0 if self.in_contest else int(self.show_types)
        context['has_public_editorial'] = 0 if self.in_contest else int(self.has_public_editorial)
        context['full_text'] = 0 if self.in_contest else int(self.full_text)
        context['category'] = self.category
        context['categories'] = ProblemGroup.objects.all()
        context['problem_types'] = ProblemType.objects.all()
        context['selected_types'] = self.selected_types
        context['status_filter'] = getattr(self, 'status_filter', 'all')
        context['difficulty'] = getattr(self, 'difficulty', '')
        context['points_preset'] = getattr(self, 'points_preset', '')
        context['current_sort'] = self.order.lstrip('-')
        context['is_desc'] = self.order.startswith('-')
        context['order'] = self.order
        context['has_fts'] = settings.ENABLE_FTS
        context['search_query'] = self.search_query
        context['completed_problem_ids'] = self.get_completed_problems()
        context['attempted_problems'] = self.get_attempted_problems()

        context.update(self.get_sort_paginate_context())
        if not self.in_contest:
            context.update(self.get_sort_context())
            context['hot_problems'] = hot_problems(timedelta(days=1), settings.DMOJ_PROBLEM_HOT_PROBLEM_COUNT)
            context['point_start'], context['point_end'], context['point_values'] = self.get_noui_slider_points()
        else:
            context['hot_problems'] = None
            context['point_start'], context['point_end'], context['point_values'] = 0, 0, {}
            context['hide_contest_scoreboard'] = self.contest.scoreboard_visibility in (
                self.contest.SCOREBOARD_AFTER_CONTEST,
                self.contest.SCOREBOARD_AFTER_PARTICIPATION,
                self.contest.SCOREBOARD_HIDDEN,
            )
        return context

    def get_noui_slider_points(self):
        points = sorted(self.prepoint_queryset.values_list('points', flat=True).distinct())
        if not points:
            return 0, 0, {}
        if len(points) == 1:
            return points[0] - 1, points[0] + 1, {
                'min': points[0] - 1,
                '50%': points[0],
                'max': points[0] + 1,
            }

        start, end = points[0], points[-1]
        if self.point_start is not None:
            start = self.point_start
        if self.point_end is not None:
            end = self.point_end
        points_map = {0.0: 'min', 1.0: 'max'}
        size = len(points) - 1
        return start, end, {points_map.get(i / size, '%.2f%%' % (100 * i / size,)): j for i, j in enumerate(points)}

    def GET_with_session(self, request, key):
        if not request.GET:
            return request.session.get(key, False)
        return request.GET.get(key, None) == '1'

    def setup_problem_list(self, request):
        self.hide_solved = self.GET_with_session(request, 'hide_solved')
        if 'show_types' in request.GET:
            self.show_types = request.GET.get('show_types') == '1'
        elif 'show_types' in request.session:
            self.show_types = request.session.get('show_types')
        else:
            self.show_types = True
        self.full_text = self.GET_with_session(request, 'full_text')
        self.has_public_editorial = self.GET_with_session(request, 'has_public_editorial')

        self.search_query = None
        self.category = None
        self.selected_types = []

        # This actually copies into the instance dictionary...
        self.all_sorts = set(self.all_sorts)
        if not self.show_types:
            self.all_sorts.discard('type')

        group_param = request.GET.get('category') if 'category' in request.GET else request.GET.get('group')
        self.category = safe_int_or_none(group_param)
        if self.category is None and group_param:
            matched_group_id = (
                ProblemGroup.objects.filter(name__iexact=group_param.strip())
                .values_list('id', flat=True)
                .first()
            )
            if matched_group_id is not None:
                self.category = matched_group_id
        if 'type' in request.GET:
            try:
                self.selected_types = list(map(int, request.GET.getlist('type')))
            except ValueError:
                pass

        # Screen 1 filters: status, difficulty, points_preset
        self.difficulty = request.GET.get('difficulty', '')
        self.points_preset = request.GET.get('points_preset', '').replace(' ', '+')
        self.status_filter = request.GET.get('status', 'all')
        if self.status_filter == 'unsolved':
            self.hide_solved = True

        self.point_start = safe_float_or_none(request.GET.get('point_start'))
        self.point_end = safe_float_or_none(request.GET.get('point_end'))

    def get(self, request, *args, **kwargs):
        self.setup_problem_list(request)

        try:
            return super(ProblemList, self).get(request, *args, **kwargs)
        except ProgrammingError as e:
            return generic_message(request, 'FTS syntax error', e.args[1], status=400)

    def post(self, request, *args, **kwargs):
        to_update = ('hide_solved', 'show_types', 'has_public_editorial', 'full_text')
        for key in to_update:
            if key in request.GET:
                val = request.GET.get(key) == '1'
                request.session[key] = val
            else:
                request.session.pop(key, None)
        return HttpResponseRedirect(request.get_full_path())


class LanguageTemplateAjax(View):
    def get(self, request, *args, **kwargs):
        try:
            language = get_object_or_404(Language, id=int(request.GET.get('id', 0)))
        except ValueError:
            raise Http404()
        return HttpResponse(language.template, content_type='text/plain')


class RandomProblem(ProblemList):
    def get(self, request, *args, **kwargs):
        self.setup_problem_list(request)
        if self.in_contest:
            raise Http404()

        queryset = self.get_normal_queryset()
        count = queryset.count()
        if not count:
            return HttpResponseRedirect('%s%s%s' % (reverse('problem_list'), request.META['QUERY_STRING'] and '?',
                                                    request.META['QUERY_STRING']))
        return HttpResponseRedirect(queryset[randrange(count)].get_absolute_url())


user_logger = logging.getLogger('judge.user')


class ProblemSubmit(LoginRequiredMixin, ProblemMixin, TitleMixin, SingleObjectFormView):
    template_name = 'problem/submit.html'
    form_class = ProblemSubmitForm

    @cached_property
    def contest_problem(self):
        if self.request.profile.current_contest is None:
            return None
        return get_contest_problem(self.object, self.request.profile)

    @cached_property
    def remaining_submission_count(self):
        max_subs = self.contest_problem and self.contest_problem.max_submissions
        if max_subs is None:
            return None
        # When an IE submission is rejudged into a non-IE status, it will count towards the
        # submission limit. We max with 0 to ensure that `remaining_submission_count` returns
        # a non-negative integer, which is required for future checks in this view.
        return max(
            0,
            max_subs - get_contest_submission_count(
                self.object, self.request.profile, self.request.profile.current_contest.virtual,
            ),
        )

    def get_usable_languages(self):
        usable = self.object.usable_languages
        if not usable.exists():
            if not self.object.allowed_languages.exists():
                self.object.allowed_languages.set(Language.objects.all())
            online_judges = Judge.objects.filter(online=True)
            if online_judges.exists() and not online_judges.filter(problems=self.object).exists():
                for j in online_judges:
                    j.problems.add(self.object)
            usable = self.object.usable_languages
        if not usable.exists():
            usable = Language.objects.filter(judges__online=True).distinct()
        if not usable.exists():
            usable = self.object.allowed_languages.all()
        if not usable.exists():
            usable = Language.objects.all()
        return (
            usable.order_by('name', 'key')
            .prefetch_related(Prefetch('runtimeversion_set', RuntimeVersion.objects.order_by('priority')))
        )

    @cached_property
    def default_language(self):
        # If the old submission exists, use its language, otherwise use the user's default language.
        if self.old_submission is not None:
            return self.old_submission.language
        usable = self.get_usable_languages()
        if self.request.profile.language and usable.filter(id=self.request.profile.language_id).exists():
            return self.request.profile.language
        return (
            usable.filter(key__in=['CPP20', 'CPP17', 'CPP14', 'PY3', 'PYTHON3', 'C']).first() or
            usable.first() or
            self.request.profile.language
        )

    def get_content_title(self):
        return mark_safe(
            escape(_('Submit to %s')) % format_html(
                '<a href="{0}">{1}</a>',
                reverse('problem_detail', args=[self.object.code]),
                self.object.name,
            ),
        )

    def get_title(self):
        return _('Submit to %s') % self.object.name

    def get_initial(self):
        initial = {'language': self.default_language}
        if self.old_submission is not None:
            initial['source'] = self.old_submission.source.source
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['instance'] = Submission(user=self.request.profile, problem=self.object)

        if self.object.is_editable_by(self.request.user):
            kwargs['judge_choices'] = tuple(
                Judge.objects.filter(online=True, problems=self.object).values_list('name', 'name'),
            )
        else:
            kwargs['judge_choices'] = ()

        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)

        form.fields['language'].queryset = self.get_usable_languages()

        form_data = getattr(form, 'cleaned_data', form.initial)
        if 'language' in form_data and form_data['language']:
            form.fields['source'].widget.mode = form_data['language'].ace
        form.fields['source'].widget.theme = self.request.profile.resolved_ace_theme

        return form

    def get_success_url(self):
        return reverse('submission_status', args=(self.new_submission.id,))

    def form_valid(self, form):
        if not self.request.user.has_perm('judge.spam_submission'):
            if (
                Submission.objects.filter(user=self.request.profile, rejudged_date__isnull=True)
                    .exclude(status__in=['D', 'IE', 'CE', 'AB']).count() >= settings.DMOJ_SUBMISSION_LIMIT
            ) or (
                Submission.objects.filter(user=self.request.profile,
                                          date__gte=timezone.now() - settings.DMOJ_SUBMISSION_RATELIMIT_TIMEFRAME)
                    .exclude(status__in=['IE', 'CE']).count() >= settings.DMOJ_SUBMISSION_RATELIMIT
            ):
                return HttpResponse(format_html('<h1>{0}</h1>', _('You submitted too many submissions.')), status=429)
        if not self.object.allowed_languages.filter(id=form.cleaned_data['language'].id).exists():
            self.object.allowed_languages.add(form.cleaned_data['language'])
        if not self.request.user.is_superuser and self.object.banned_users.filter(id=self.request.profile.id).exists():
            return generic_message(self.request, _('Banned from submitting'),
                                   _('You have been declared persona non grata for this problem. '
                                     'You are permanently barred from submitting to this problem.'))
        # Must check for zero and not None. None means infinite submissions remaining.
        if self.remaining_submission_count == 0:
            return generic_message(self.request, _('Too many submissions'),
                                   _('You have exceeded the submission limit for this problem.'))

        with transaction.atomic():
            self.new_submission = form.save(commit=False)

            contest_problem = self.contest_problem
            if contest_problem is not None:
                # Use the contest object from current_contest.contest because we already use it
                # in profile.update_contest().
                self.new_submission.contest_object = self.request.profile.current_contest.contest
                if self.request.profile.current_contest.live:
                    self.new_submission.locked_after = self.new_submission.contest_object.locked_after
                self.new_submission.save()
                ContestSubmission(
                    submission=self.new_submission,
                    problem=contest_problem,
                    participation=self.request.profile.current_contest,
                ).save()
            else:
                self.new_submission.save()

            source = SubmissionSource(submission=self.new_submission, source=form.cleaned_data['source'])
            source.save()

        # Save a query.
        self.new_submission.source = source
        self.new_submission.judge(force_judge=True, judge_id=form.cleaned_data['judge'])

        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['langs'] = Language.objects.all()
        context['usable_languages'] = context['form'].fields['language'].queryset
        context['no_judges'] = not context['form'].fields['language'].queryset
        context['submission_limit'] = self.contest_problem and self.contest_problem.max_submissions
        context['submissions_left'] = self.remaining_submission_count
        context['ACE_URL'] = settings.ACE_URL
        context['default_lang'] = self.default_language
        context['problem'] = self.object
        # Multi-language localizes functional UI menus/controls, not problem statement content.
        context['title'] = self.object.name
        context['language'] = self.request.LANGUAGE_CODE
        context['description'] = self.object.description
        context['translated'] = False
        context['enable_comments'] = settings.DMOJ_ENABLE_COMMENTS
        context['initial_source'] = (
            self.request.POST.get('source') or
            (self.old_submission.source.source if self.old_submission is not None else '')
        )
        sample_testcases = extract_sample_testcases(context.get('description', ''), problem_code=self.object.code)
        context['sample_testcases'] = sample_testcases
        import json
        context['sample_testcases_json'] = json.dumps(sample_testcases)
        return context

    def get(self, request, *args, **kwargs):
        try:
            problem = self.get_object()
        except Http404:
            return self.no_such_problem()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        try:
            self.get_object()
            return super().post(request, *args, **kwargs)
        except Http404:
            # Is this really necessary? This entire post() method could be removed if we don't log this.
            user_logger.info(
                'Naughty user %s wants to submit to %s without permission',
                request.user.username,
                kwargs.get(self.slug_url_kwarg),
            )
            return HttpResponseForbidden(format_html('<h1>{0}</h1>', _('Do you want me to ban you?')))

    def dispatch(self, request, *args, **kwargs):
        submission_id = kwargs.get('submission')
        if submission_id is not None:
            self.old_submission = get_object_or_404(
                Submission.objects.select_related('source', 'language'),
                id=submission_id,
            )
            if not request.user.has_perm('judge.resubmit_other') and self.old_submission.user != request.profile:
                raise PermissionDenied()
        else:
            self.old_submission = None

        return super().dispatch(request, *args, **kwargs)


class ProblemClone(ProblemMixin, PermissionRequiredMixin, TitleMixin, SingleObjectFormView):
    title = gettext_lazy('Clone Problem')
    template_name = 'problem/clone.html'
    form_class = ProblemCloneForm
    permission_required = 'judge.clone_problem'

    def form_valid(self, form):
        problem = self.object

        languages = problem.allowed_languages.all()
        language_limits = problem.language_limits.all()
        organizations = problem.organizations.all()
        types = problem.types.all()
        old_code = problem.code

        problem.pk = None
        problem.is_public = False
        problem.ac_rate = 0
        problem.user_count = 0
        problem.code = form.cleaned_data['code']
        with revisions.create_revision(atomic=True):
            problem.save()
            problem.authors.add(self.request.profile)
            problem.allowed_languages.set(languages)
            problem.language_limits.set(language_limits)
            problem.organizations.set(organizations)
            problem.types.set(types)
            revisions.set_user(self.request.user)
            revisions.set_comment(_('Cloned problem from %s') % old_code)

        return HttpResponseRedirect(reverse('admin:judge_problem_change', args=(problem.id,)))


@method_decorator(csrf_exempt, name='dispatch')
class ProblemRunView(View):
    """Compile and run user code on sample/custom testcases or first 3 judge testcases."""

    @staticmethod
    def _norm(s):
        lines = (s or '').replace('\r\n', '\n').replace('\r', '\n').split('\n')
        return [' '.join(line.split()) for line in lines if line.strip()]

    def post(self, request, *args, **kwargs):
        import json, os, subprocess, time, uuid, yaml
        from django.http import JsonResponse

        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Vui lòng đăng nhập để chạy thử code.'}, status=401)

        problem = Problem.objects.filter(code=kwargs.get('problem')).first()
        if not problem or not problem.is_accessible_by(request.user):
            return JsonResponse({'error': 'Không tìm thấy bài tập.'}, status=404)
        try:
            body = json.loads(request.body.decode('utf-8'))
        except Exception:
            return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

        source = body.get('source', '')
        lang_id = body.get('language')
        testcases = body.get('testcases') or []

        if not source or not source.strip():
            return JsonResponse({'error': 'Vui lòng nhập code trước khi chạy.'}, status=400)
        if len(source) > 65536:
            return JsonResponse({'error': 'Code vượt quá giới hạn 65536 ký tự.'}, status=400)

        lang = Language.objects.filter(id=lang_id).first() if lang_id else Language.objects.filter(key='CPP17').first()
        lang_key = (lang.key if lang else 'CPP17').upper()

        has_non_empty = any((tc.get('input') or '').strip() or (tc.get('expected') or '').strip() for tc in testcases)
        used_judge_samples = False
        if not has_non_empty:
            loaded = [
                {'input': tc['input'], 'expected': tc['output']}
                for tc in load_judge_sample_testcases(problem.code, limit=3, max_bytes=8192)
            ]
            if loaded:
                testcases = loaded
                used_judge_samples = True

        testcases = testcases[:5]
        if not testcases:
            return JsonResponse({'error': 'Không có testcase nào để chạy.'}, status=400)

        import math
        run_id = uuid.uuid4().hex[:12]
        work_dir = f'/tmp/run_{run_id}'
        signal_notes = {
            132: 'Runtime Error (SIGILL — Lệnh CPU không hợp lệ).',
            134: 'Runtime Error (SIGABRT — Chương trình tự hủy / tràn bộ nhớ std::bad_alloc hoặc assert).',
            135: 'Runtime Error (SIGBUS — Lỗi truy cập bộ nhớ).',
            136: 'Runtime Error (SIGFPE — Chia cho 0 hoặc lỗi số học).',
            137: 'Runtime Error (SIGKILL — Vượt quá giới hạn bộ nhớ / bị hệ thống dừng).',
            139: 'Runtime Error (SIGSEGV — Truy cập ngoài vùng nhớ mảng/con trỏ hoặc tràn stack).',
            143: 'Runtime Error (SIGTERM — Chương trình bị kết thúc).',
        }
        try:
            subprocess.run(['docker', 'exec', 'dmoj-judge-runner', 'mkdir', '-p', work_dir], check=True, timeout=5)

            if lang_key.startswith('PY'):
                src_file = f'{work_dir}/main.py'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                if lang_key == 'PYPY3':
                    run_cmd = ['/opt/pypy3/bin/pypy3', src_file]
                elif lang_key == 'PY2':
                    run_cmd = ['/usr/bin/python2.7', src_file]
                else:
                    run_cmd = ['/usr/bin/python3', src_file]
            elif lang_key in ('C', 'C11'):
                src_file = f'{work_dir}/main.c'
                bin_file = f'{work_dir}/main'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                std_c = '-std=c11' if lang_key == 'C11' else '-std=gnu11'
                comp = subprocess.run(
                    ['docker', 'exec', 'dmoj-judge-runner', 'bash', '-c',
                     'ulimit -c 0; exec timeout -k 1 30 "$@"', '_',
                     '/usr/bin/gcc', '-Wall', '-DONLINE_JUDGE', '-O2', std_c, src_file, '-o', bin_file, '-lm'],
                    capture_output=True, text=True, timeout=35
                )
                if comp.returncode == 124:
                    return JsonResponse({'compile_error': 'Biên dịch quá thời gian cho phép (Compile Time Limit Exceeded > 30s).'})
                if comp.returncode != 0:
                    return JsonResponse({'compile_error': (comp.stderr or comp.stdout or 'Compile Error')[:2000]})
                run_cmd = [bin_file]
            elif lang_key.startswith('CPP'):
                std_flag = '-std=c++20' if '20' in lang_key else ('-std=c++14' if '14' in lang_key else ('-std=c++11' if '11' in lang_key else ('-std=c++03' if '03' in lang_key else '-std=c++17')))
                src_file = f'{work_dir}/main.cpp'
                bin_file = f'{work_dir}/main'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                comp = subprocess.run(
                    ['docker', 'exec', 'dmoj-judge-runner', 'bash', '-c',
                     'ulimit -c 0; exec timeout -k 1 30 "$@"', '_',
                     '/usr/bin/g++', '-Wall', '-DONLINE_JUDGE', '-O2', std_flag, src_file, '-o', bin_file, '-lm'],
                    capture_output=True, text=True, timeout=35
                )
                if comp.returncode == 124:
                    return JsonResponse({'compile_error': 'Biên dịch quá thời gian cho phép (Compile Time Limit Exceeded > 30s).'})
                if comp.returncode != 0:
                    return JsonResponse({'compile_error': (comp.stderr or comp.stdout or 'Compile Error')[:2000]})
                run_cmd = [bin_file]
            elif lang_key.startswith('JAVA'):
                cls_match = re.search(r'public\s+class\s+([A-Za-z_][A-Za-z0-9_]*)', source)
                cls_name = cls_match.group(1) if cls_match else 'Main'
                src_file = f'{work_dir}/{cls_name}.java'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                comp = subprocess.run(
                    ['docker', 'exec', 'dmoj-judge-runner', 'bash', '-c',
                     'ulimit -c 0; exec timeout -k 1 30 "$@"', '_',
                     '/usr/lib/jvm/java-8-openjdk-amd64/bin/javac', '-encoding', 'UTF-8', '-d', work_dir, src_file],
                    capture_output=True, text=True, timeout=35
                )
                if comp.returncode == 124:
                    return JsonResponse({'compile_error': 'Biên dịch quá thời gian cho phép (Compile Time Limit Exceeded > 30s).'})
                if comp.returncode != 0:
                    return JsonResponse({'compile_error': (comp.stderr or comp.stdout or 'Compile Error')[:2000]})
                run_cmd = ['/usr/lib/jvm/java-8-openjdk-amd64/bin/java', '-Xmx256m', '-XX:CompressedClassSpaceSize=64m', '-XX:MaxMetaspaceSize=128m', '-cp', work_dir, cls_name]
            elif lang_key == 'PAS':
                src_file = f'{work_dir}/main.pas'
                bin_file = f'{work_dir}/main'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                comp = subprocess.run(
                    ['docker', 'exec', 'dmoj-judge-runner', 'bash', '-c',
                     'ulimit -c 0; exec timeout -k 1 30 "$@"', '_',
                     '/usr/bin/fpc', '-Fe/dev/stderr', '-O2', f'-o{bin_file}', src_file],
                    capture_output=True, text=True, timeout=35
                )
                if comp.returncode == 124:
                    return JsonResponse({'compile_error': 'Biên dịch quá thời gian cho phép (Compile Time Limit Exceeded > 30s).'})
                if comp.returncode != 0:
                    return JsonResponse({'compile_error': (comp.stderr or comp.stdout or 'Compile Error')[:2000]})
                run_cmd = [bin_file]
            elif lang_key == 'GO':
                src_file = f'{work_dir}/main.go'
                bin_file = f'{work_dir}/main'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                comp = subprocess.run(
                    ['docker', 'exec', 'dmoj-judge-runner', 'bash', '-c',
                     'ulimit -c 0; mkdir -p /home/judge/.cache/go-build; '
                     'export CGO_ENABLED=0 GOCACHE=/home/judge/.cache/go-build GOPATH=/tmp/gopath_nonexistent; '
                     'exec timeout -k 1 45 "$@"', '_',
                     '/usr/bin/go', 'build', '-o', bin_file, src_file],
                    capture_output=True, text=True, timeout=50
                )
                if comp.returncode == 124:
                    return JsonResponse({'compile_error': 'Biên dịch quá thời gian cho phép (Compile Time Limit Exceeded > 45s).'})
                if comp.returncode != 0:
                    return JsonResponse({'compile_error': (comp.stderr or comp.stdout or 'Compile Error')[:2000]})
                run_cmd = [bin_file]
            elif lang_key == 'RUST':
                src_file = f'{work_dir}/main.rs'
                bin_file = f'{work_dir}/main'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                comp = subprocess.run(
                    ['docker', 'exec', 'dmoj-judge-runner', 'bash', '-c',
                     'ulimit -c 0; exec timeout -k 1 45 "$@"', '_',
                     '/usr/bin/rustc', '-O', src_file, '-o', bin_file],
                    capture_output=True, text=True, timeout=50
                )
                if comp.returncode == 124:
                    return JsonResponse({'compile_error': 'Biên dịch quá thời gian cho phép (Compile Time Limit Exceeded > 45s).'})
                if comp.returncode != 0:
                    return JsonResponse({'compile_error': (comp.stderr or comp.stdout or 'Compile Error')[:2000]})
                run_cmd = [bin_file]
            elif lang_key == 'GAS64':
                src_file = f'{work_dir}/main.asm'
                obj_file = f'{work_dir}/main.o'
                bin_file = f'{work_dir}/main'
                asm_src = source if source.endswith('\n') else source + '\n'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=asm_src.encode('utf-8'), check=True, timeout=5)
                asm = subprocess.run(
                    ['docker', 'exec', 'dmoj-judge-runner', 'bash', '-c',
                     'ulimit -c 0; exec timeout -k 1 30 "$@"', '_',
                     '/usr/bin/x86_64-linux-gnu-as', '-o', obj_file, src_file],
                    capture_output=True, text=True, timeout=35
                )
                if asm.returncode == 124:
                    return JsonResponse({'compile_error': 'Hợp dịch quá thời gian cho phép (Compile Time Limit Exceeded > 30s).'})
                if asm.returncode != 0:
                    return JsonResponse({'compile_error': (asm.stderr or asm.stdout or 'Assemble Error')[:2000]})
                uses_libc = bool(re.search(r'^[#;@|!]\s*features:\s*.*\blibc\b', asm_src, re.M))
                link_cmd = (
                    ['/usr/bin/gcc', '-no-pie', '-o', bin_file, obj_file]
                    if uses_libc
                    else ['/usr/bin/x86_64-linux-gnu-ld', '-s', '-o', bin_file, '-m', 'elf_x86_64', obj_file]
                )
                lnk = subprocess.run(
                    ['docker', 'exec', 'dmoj-judge-runner', 'bash', '-c',
                     'ulimit -c 0; exec timeout -k 1 30 "$@"', '_'] + link_cmd,
                    capture_output=True, text=True, timeout=35
                )
                if lnk.returncode != 0:
                    return JsonResponse({'compile_error': (lnk.stderr or lnk.stdout or 'Link Error')[:2000]})
                run_cmd = [bin_file]
            elif lang_key == 'AWK':
                src_file = f'{work_dir}/main.awk'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                run_cmd = ['/usr/bin/mawk', '-f', src_file]
            elif lang_key == 'PERL':
                src_file = f'{work_dir}/main.pl'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                run_cmd = ['/usr/bin/perl', '-Mre=eval', src_file]
            elif lang_key == 'SED':
                src_file = f'{work_dir}/main.sed'
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=source.encode('utf-8'), check=True, timeout=5)
                run_cmd = ['/usr/bin/sed', '-f', src_file]
            elif lang_key == 'TEXT':
                src_file = f'{work_dir}/main.txt'
                norm_text = source.replace('\r\n', '\n').replace('\r', '\n')
                subprocess.run(['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', f'cat > {src_file}'],
                               input=norm_text.encode('utf-8'), check=True, timeout=5)
                run_cmd = ['/usr/bin/cat', src_file]
            else:
                return JsonResponse({
                    'error': f'Ngôn ngữ {lang_key} hiện chưa được bật trên máy chấm chạy thử. Vui lòng chọn ngôn ngữ khác hoặc dùng nút Nộp bài.'
                }, status=400)

            run_tl = max(2, min(5, int(math.ceil(problem.time_limit or 2))))
            mem_kb = max(524288, min(1048576, int((problem.memory_limit or 262144) * 2)))
            if lang_key.startswith('JAVA'):
                wrapper_cmd = f'ulimit -c 0; exec timeout -k 1 {run_tl} "$@"'
            elif lang_key == 'GO':
                wrapper_cmd = f'ulimit -c 0; export GOMEMLIMIT=256MiB; exec timeout -k 1 {run_tl} "$@"'
            else:
                if lang_key == 'PYPY3':
                    mem_kb = 1572864
                wrapper_cmd = (
                    f'ulimit -c 0; ulimit -s 65536 2>/dev/null || true; '
                    f'ulimit -v {mem_kb} 2>/dev/null || true; '
                    f'exec timeout -k 1 {run_tl} "$@"'
                )

            results = []
            for tc in testcases:
                inp = re.sub(r'\s*↵\s*', '\n', tc.get('input', '') or '')
                exp = re.sub(r'\s*↵\s*', '\n', tc.get('expected', '') or '')
                hint = None
                t0 = time.monotonic()
                try:
                    proc = subprocess.run(
                        ['docker', 'exec', '-i', 'dmoj-judge-runner', 'bash', '-c', wrapper_cmd, '_'] + run_cmd,
                        input=inp.encode('utf-8'),
                        capture_output=True,
                        timeout=run_tl + 4
                    )
                    elapsed_ms = int((time.monotonic() - t0) * 1000)
                    actual = proc.stdout.decode('utf-8', errors='replace')[:8192]
                    stderr_raw = proc.stderr.decode('utf-8', errors='replace')[:2000]
                    stderr_clean = '\n'.join(
                        ln for ln in stderr_raw.splitlines()
                        if not ln.startswith('timeout: the monitored command') and not ln.startswith('timeout: sending signal')
                    ).strip()

                    if proc.returncode in (124, 137) and elapsed_ms >= run_tl * 950:
                        status = 'TLE'
                    elif proc.returncode != 0:
                        status = 'RE'
                        sig_msg = signal_notes.get(proc.returncode)
                        if sig_msg:
                            actual = f'{sig_msg}\n{stderr_clean}'.strip() if stderr_clean else sig_msg
                        elif stderr_clean:
                            actual = stderr_clean[:1000]
                        elif not actual:
                            actual = f'Runtime Error (exit code {proc.returncode}).'
                    elif exp.strip() == '' and not used_judge_samples:
                        status = 'OK'
                    elif self._norm(actual) == self._norm(exp):
                        status = 'AC'
                    else:
                        status = 'WA'
                        if ' '.join(actual.split()) == ' '.join(exp.split()):
                            hint = 'Sai định dạng xuống dòng (kiểm tra in trên 1 dòng hay nhiều dòng theo yêu cầu đề bài).'
                except subprocess.TimeoutExpired:
                    elapsed_ms = run_tl * 1000
                    status = 'TLE'
                    actual = ''

                item = {'status': status, 'actual': actual.rstrip('\n'), 'time_ms': elapsed_ms}
                if hint:
                    item['hint'] = hint
                if used_judge_samples:
                    item['input'] = inp[:500]
                    item['expected'] = exp.rstrip('\n')[:500]
                results.append(item)

            return JsonResponse({'results': results, 'used_judge_samples': used_judge_samples})
        finally:
            subprocess.run(['docker', 'exec', 'dmoj-judge-runner', 'rm', '-rf', work_dir], capture_output=True, timeout=5)
