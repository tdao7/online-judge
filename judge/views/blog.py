from django.conf import settings
from django.db.models import Count, Max
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.generic import ListView

from judge.comments import CommentedDetailView
from judge.models import BlogPost, Comment, Contest, Language, Problem, ProblemClarification, Profile, Submission, \
    Ticket
from judge.utils.cachedict import CacheDict
from judge.utils.diggpaginator import DiggPaginator
from judge.utils.opengraph import generate_opengraph
from judge.utils.tickets import filter_visible_tickets
from judge.utils.views import TitleMixin


class PostList(ListView):
    model = BlogPost
    paginate_by = 10
    context_object_name = 'posts'
    template_name = 'blog/list.html'
    title = None

    def get_paginator(self, queryset, per_page, orphans=0,
                      allow_empty_first_page=True, **kwargs):
        return DiggPaginator(queryset, per_page, body=6, padding=2,
                             orphans=orphans, allow_empty_first_page=allow_empty_first_page, **kwargs)

    def get_queryset(self):
        return (BlogPost.objects.filter(visible=True, publish_on__lte=timezone.now()).order_by('-sticky', '-publish_on')
                .prefetch_related('authors__user'))

    def get_context_data(self, **kwargs):
        context = super(PostList, self).get_context_data(**kwargs)
        context['title'] = self.title or _('Page %d of Posts') % context['page_obj'].number
        context['first_page_href'] = reverse('home')
        context['page_prefix'] = reverse('blog_post_list')
        context['comments'] = Comment.most_recent(self.request.user, 10)
        context['new_problems'] = Problem.get_public_problems() \
                                         .order_by('-date', 'code')[:settings.DMOJ_BLOG_NEW_PROBLEM_COUNT]
        context['page_titles'] = CacheDict(lambda page: Comment.get_page_title(page))

        context['has_clarifications'] = False
        if self.request.user.is_authenticated:
            participation = self.request.profile.current_contest
            if participation:
                clarifications = ProblemClarification.objects.filter(problem__in=participation.contest.problems.all())
                context['has_clarifications'] = clarifications.count() > 0
                context['clarifications'] = clarifications.order_by('-date')

        context['user_count'] = Profile.objects.filter(is_unlisted=False).count
        context['problem_count'] = Problem.get_public_problems().count
        context['submission_count'] = Submission.objects.count
        context['language_count'] = Language.objects.count

        context['post_comment_counts'] = {
            int(page[2:]): count for page, count in
            Comment.objects
                   .filter(page__in=['b:%d' % post.id for post in context['posts']], hidden=False)
                   .values_list('page').annotate(count=Count('page')).order_by()
        }

        now = timezone.now()

        visible_contests = Contest.get_visible_contests(self.request.user).filter(is_visible=True) \
                                  .order_by('start_time')

        context['current_contests'] = visible_contests.filter(start_time__lte=now, end_time__gt=now)
        context['future_contests'] = visible_contests.filter(start_time__gt=now)

        if self.request.user.is_authenticated:
            context['own_open_tickets'] = (
                Ticket.objects.filter(user=self.request.profile, is_open=True).order_by('-id')
                              .prefetch_related('linked_item').select_related('user__user')
            )
        else:
            context['own_open_tickets'] = []

        # Superusers better be staffs, not the spell-casting kind either.
        if self.request.user.is_staff:
            tickets = (Ticket.objects.order_by('-id').filter(is_open=True).prefetch_related('linked_item')
                             .select_related('user__user'))
            context['open_tickets'] = filter_visible_tickets(tickets, self.request.user)[:10]
        else:
            context['open_tickets'] = []

        # Dashboard additions (Mockup R4)
        context['recent_submissions'] = (
            Submission.objects.filter(problem__is_public=True)
                              .order_by('-id')
                              .select_related('user__user', 'problem', 'language')[:8]
        )
        context['top_contenders'] = (
            Profile.objects.filter(is_unlisted=False, points__gt=0)
                           .order_by('-points', '-problem_count')
                           .select_related('user')[:5]
        )
        from judge.views.roadmap import build_roadmap_data
        from arena.services import (
            clean_markdown_excerpt,
            get_avatar_frame,
            get_community_category_label,
            get_exam_category,
            get_or_create_daily_challenge,
            get_or_create_user_streak,
            t,
        )
        from arena.models import CommunityArticle, DuelRoom, UserStreak
        context['roadmap_summary'] = build_roadmap_data(self.request.user, include_problems=False)
        context['daily_challenge'] = get_or_create_daily_challenge(user=self.request.user)

        public_exams_qs = (
            Contest.objects.filter(is_visible=True, is_organization_private=False)
            .prefetch_related('contest_problems')
            .order_by('-start_time', '-id')
        )
        featured_exams = []
        for ex in public_exams_qs[:3]:
            cat_slug, cat_label = get_exam_category(ex)
            cprobs = list(ex.contest_problems.all())
            featured_exams.append({
                'contest': ex,
                'cat_slug': cat_slug,
                'category': cat_label,
                'problem_count': len(cprobs),
                'duration_mins': int(ex.time_limit.total_seconds() // 60) if ex.time_limit else 0,
            })
        context['featured_exams'] = featured_exams

        latest_articles = list(
            CommunityArticle.objects.select_related('author__user')
            .prefetch_related('likes')
            .order_by('-is_pinned', '-created_at')[:3]
        )
        for art in latest_articles:
            art.excerpt = clean_markdown_excerpt(art.content_md, length=125)
            art.reading_mins = max(2, len((art.content_md or '').split()) // 160)
            art.category_label = get_community_category_label(art.category)
            art.likes_total = art.likes.count()
        context['latest_community_articles'] = latest_articles

        top_duelists_home = []
        for st_obj in UserStreak.objects.select_related('profile__user').order_by('-battle_elo', '-total_xp')[:3]:
            top_duelists_home.append({
                'profile': st_obj.profile,
                'elo': st_obj.battle_elo,
                'xp': st_obj.total_xp,
                'avatar_frame': get_avatar_frame(st_obj.profile.problem_count, st_obj.battle_elo),
            })
        context['top_duelists_home'] = top_duelists_home

        context['arena_stats'] = {
            'exams_count': public_exams_qs.count(),
            'waiting_duels_count': DuelRoom.objects.filter(status='waiting').count(),
            'active_duels_count': DuelRoom.objects.filter(status='active').count(),
            'community_count': CommunityArticle.objects.count(),
        }
        context['meta_description'] = t(
            'VCoder Arena — Hệ thống chấm bài trực tuyến chuẩn C++20/Python với 2.100+ bài tập Chuyên Tin, Lộ trình 12 chặng, Thi thử Virtual Contest, Đấu 1v1 Duel và Trợ lý AI Sensei.',
            'VCoder Arena — High-performance competitive programming judge supporting C++20/Python with 2,100+ curated problems, 12-stage Roadmap, Virtual Contests, 1v1 Speed Duels, and AI Sensei.',
        )
        if self.request.user.is_authenticated and hasattr(self.request.user, 'profile'):
            context['user_streak'] = get_or_create_user_streak(self.request.user.profile)
        else:
            context['user_streak'] = None
        return context


class PostView(TitleMixin, CommentedDetailView):
    model = BlogPost
    pk_url_kwarg = 'id'
    context_object_name = 'post'
    template_name = 'blog/content.html'

    def get_title(self):
        return self.object.title

    def get_comment_page(self):
        return 'b:%s' % self.object.id

    def get_context_data(self, **kwargs):
        context = super(PostView, self).get_context_data(**kwargs)

        metadata = generate_opengraph('generated-meta-blog:%d' % self.object.id,
                                      self.object.summary or self.object.content, 'blog')
        context['meta_description'] = metadata[0]
        context['og_image'] = self.object.og_image or metadata[1]
        context['enable_comments'] = settings.DMOJ_ENABLE_COMMENTS
        context['enable_social'] = settings.DMOJ_ENABLE_SOCIAL

        return context

    def get_object(self, queryset=None):
        post = super(PostView, self).get_object(queryset)
        if not post.can_see(self.request.user):
            raise Http404()
        return post
