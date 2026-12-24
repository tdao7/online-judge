/**
 * VCoder Arena — Interactive Learning Roadmap Controller (Basic & Advanced Tracks)
 * Handles track level switching, visual skill tree navigation, per-category
 * Basic/Advanced sub-level filtering, live problem search, and drawer pagination.
 */
(function () {
    'use strict';

    function initRoadmap() {
        var workspace = document.getElementById('roadmap-workspace');
        if (!workspace) {
            return;
        }

        // State
        var state = {
            trackFilter: workspace.getAttribute('data-initial-level') || 'all',
            globalSublevel: 'all',
            globalStatus: 'all',
            searchQuery: '',
            expandedAllLimits: {} // catSlug -> boolean (true if all 100 problems revealed)
        };

        // Per-category local filter overrides
        var categoryFilterState = {};

        // Elements
        var trackTabs = document.querySelectorAll('.track-tab-btn[data-track-filter]');
        var trackSections = document.querySelectorAll('.roadmap-track-section[data-track-section]');
        var tierBasic = document.getElementById('skill-tree-tier-basic');
        var tierAdvanced = document.getElementById('skill-tree-tier-advanced');
        var bridgeEl = document.querySelector('.skill-tree-bridge');

        var sublevelSelect = document.getElementById('global-sublevel-select');
        var statusSelect = document.getElementById('global-status-select');
        var searchInput = document.getElementById('roadmap-search-input');
        var clearSearchBtn = document.getElementById('btn-clear-roadmap-search');
        var toggleAllBtn = document.getElementById('btn-toggle-all-drawers');
        var toggleAchBtn = document.getElementById('btn-toggle-achievements');
        var achGrid = document.getElementById('achievements-grid');

        // Initialize per-category state
        var categoryCards = document.querySelectorAll('.roadmap-category-card[data-cat-slug]');
        Array.prototype.forEach.call(categoryCards, function (card) {
            var slug = card.getAttribute('data-cat-slug');
            categoryFilterState[slug] = {
                sublevel: 'all',
                status: 'all'
            };
        });

        /**
         * 1. Track Filter (All / Basic / Advanced)
         */
        function applyTrackFilter(level) {
            state.trackFilter = level;

            Array.prototype.forEach.call(trackTabs, function (btn) {
                var btnLevel = btn.getAttribute('data-track-filter');
                var isActive = (btnLevel === level);
                btn.classList.toggle('active', isActive);
                btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
            });

            Array.prototype.forEach.call(trackSections, function (sec) {
                var secLevel = sec.getAttribute('data-track-section');
                if (level === 'all' || secLevel === level) {
                    sec.style.display = '';
                } else {
                    sec.style.display = 'none';
                }
            });

            if (tierBasic && tierAdvanced) {
                tierBasic.style.display = (level === 'all' || level === 'basic') ? '' : 'none';
                tierAdvanced.style.display = (level === 'all' || level === 'advanced') ? '' : 'none';
                if (bridgeEl) {
                    bridgeEl.style.display = (level === 'all') ? '' : 'none';
                }
            }

            // Update URL query string cleanly
            if (window.history && window.history.replaceState) {
                var url = new URL(window.location.href);
                if (level === 'all') {
                    url.searchParams.delete('level');
                } else {
                    url.searchParams.set('level', level);
                }
                window.history.replaceState({}, '', url.toString());
            }
        }

        Array.prototype.forEach.call(trackTabs, function (btn) {
            btn.addEventListener('click', function () {
                var level = btn.getAttribute('data-track-filter') || 'all';
                applyTrackFilter(level);
            });
        });

        // Mini track summary cards in Hero jump to Basic or Advanced track
        var miniTrackCards = document.querySelectorAll('.track-mini-card[data-jump-track]');
        Array.prototype.forEach.call(miniTrackCards, function (card) {
            card.addEventListener('click', function () {
                var targetTrack = card.getAttribute('data-jump-track');
                applyTrackFilter(targetTrack);
                var targetSec = document.getElementById('roadmap-track-' + targetTrack);
                if (targetSec) {
                    targetSec.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }
            });
        });

        /**
         * 2. Open / Close Category Problem Drawer
         */
        function setCategoryDrawerOpen(slug, isOpen) {
            var card = document.getElementById('cat-' + slug);
            var drawer = document.getElementById('drawer-' + slug);
            if (!card || !drawer) {
                return;
            }
            var toggleBtn = card.querySelector('.js-toggle-cat-drawer');
            card.classList.toggle('is-drawer-open', isOpen);
            drawer.style.display = isOpen ? '' : 'none';
            if (toggleBtn) {
                toggleBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
            }
        }

        var drawerToggleBtns = document.querySelectorAll('.js-toggle-cat-drawer');
        Array.prototype.forEach.call(drawerToggleBtns, function (btn) {
            btn.addEventListener('click', function () {
                var slug = btn.getAttribute('data-cat-slug');
                var card = document.getElementById('cat-' + slug);
                var currentlyOpen = card && card.classList.contains('is-drawer-open');
                setCategoryDrawerOpen(slug, !currentlyOpen);
            });
        });

        if (toggleAllBtn) {
            toggleAllBtn.addEventListener('click', function () {
                var isExpanded = toggleAllBtn.getAttribute('data-expanded') === 'true';
                var nextState = !isExpanded;
                toggleAllBtn.setAttribute('data-expanded', nextState ? 'true' : 'false');
                var span = toggleAllBtn.querySelector('span');
                var icon = toggleAllBtn.querySelector('i');
                if (span) {
                    var collapseLbl = toggleAllBtn.getAttribute('data-label-collapse') || 'Thu gọn tất cả';
                    var expandLbl = toggleAllBtn.getAttribute('data-label-expand') || 'Mở tất cả';
                    span.textContent = nextState ? collapseLbl : expandLbl;
                }
                if (icon) {
                    icon.className = nextState ? 'fa fa-angle-double-up' : 'fa fa-angle-double-down';
                }
                Array.prototype.forEach.call(categoryCards, function (card) {
                    var slug = card.getAttribute('data-cat-slug');
                    setCategoryDrawerOpen(slug, nextState);
                });
            });
        }

        /**
         * 3. Filter Problem Rows Inside a Category Drawer
         */
        function filterCategoryProblems(slug) {
            var card = document.getElementById('cat-' + slug);
            if (!card) {
                return 0;
            }
            var localState = categoryFilterState[slug] || { sublevel: 'all', status: 'all' };
            var effectiveSublevel = state.globalSublevel !== 'all' ? state.globalSublevel : localState.sublevel;
            var effectiveStatus = state.globalStatus !== 'all' ? state.globalStatus : localState.status;
            var query = state.searchQuery.trim().toLowerCase();

            var tbody = card.querySelector('.js-problems-tbody');
            if (!tbody) {
                return 0;
            }
            var rows = tbody.querySelectorAll('.roadmap-problem-row');
            var pageLimit = parseInt(tbody.getAttribute('data-page-limit') || '12', 10);
            var showAllUnlocked = Boolean(state.expandedAllLimits[slug]) || query.length > 0 || effectiveSublevel !== 'all' || effectiveStatus !== 'all';

            var matchedCount = 0;
            var visibleCount = 0;

            Array.prototype.forEach.call(rows, function (row) {
                var rowSublevel = row.getAttribute('data-sublevel');
                var rowStatus = row.getAttribute('data-status');
                var rowSearch = row.getAttribute('data-search') || '';

                var matchSub = (effectiveSublevel === 'all' || rowSublevel === effectiveSublevel);
                var matchStatus = (effectiveStatus === 'all' || rowStatus === effectiveStatus);
                var matchQuery = (!query || rowSearch.indexOf(query) !== -1);

                if (matchSub && matchStatus && matchQuery) {
                    matchedCount += 1;
                    if (showAllUnlocked || matchedCount <= pageLimit) {
                        row.style.display = '';
                        row.classList.remove('is-paginated-hidden');
                        visibleCount += 1;
                    } else {
                        row.style.display = 'none';
                        row.classList.add('is-paginated-hidden');
                    }
                } else {
                    row.style.display = 'none';
                }
            });

            var emptyState = card.querySelector('.js-drawer-empty');
            if (emptyState) {
                emptyState.style.display = (matchedCount === 0) ? '' : 'none';
            }

            var showMoreBar = document.getElementById('show-more-bar-' + slug);
            if (showMoreBar) {
                if (showAllUnlocked || matchedCount <= pageLimit) {
                    showMoreBar.style.display = 'none';
                } else {
                    showMoreBar.style.display = '';
                }
            }

            var paywallGate = card.querySelector('.js-advanced-paywall-gate');
            if (paywallGate) {
                var showPaywall = !query && (effectiveSublevel === 'all' || effectiveSublevel === 'advanced');
                paywallGate.style.display = showPaywall ? 'flex' : 'none';
            }

            return matchedCount;
        }

        function filterAllCategories() {
            var query = state.searchQuery.trim().toLowerCase();
            Array.prototype.forEach.call(categoryCards, function (card) {
                var slug = card.getAttribute('data-cat-slug');
                var catSkills = card.getAttribute('data-cat-skills') || '';
                var matchedProblems = filterCategoryProblems(slug);

                if (query) {
                    var catMatches = catSkills.indexOf(query) !== -1 || matchedProblems > 0;
                    card.style.display = catMatches ? '' : 'none';
                    if (matchedProblems > 0) {
                        setCategoryDrawerOpen(slug, true);
                    }
                } else {
                    card.style.display = '';
                }
            });
        }

        // Local drawer filter tab clicks
        var drawerFilterBtns = document.querySelectorAll('.js-drawer-filter');
        Array.prototype.forEach.call(drawerFilterBtns, function (btn) {
            btn.addEventListener('click', function () {
                var slug = btn.getAttribute('data-cat-slug');
                var sublevel = btn.getAttribute('data-filter-sublevel') || 'all';
                var status = btn.getAttribute('data-filter-status') || 'all';

                categoryFilterState[slug] = {
                    sublevel: sublevel,
                    status: status
                };

                // Update active class on sibling tabs in this drawer
                var drawer = document.getElementById('drawer-' + slug);
                if (drawer) {
                    var tabs = drawer.querySelectorAll('.js-drawer-filter');
                    Array.prototype.forEach.call(tabs, function (t) {
                        t.classList.toggle('active', t === btn);
                    });
                }

                filterCategoryProblems(slug);
            });
        });

        // Sub-level box "Xem bài Basic / Advanced" buttons inside Category Card
        var openSublevelBtns = document.querySelectorAll('.js-open-sublevel');
        Array.prototype.forEach.call(openSublevelBtns, function (btn) {
            btn.addEventListener('click', function () {
                var slug = btn.getAttribute('data-cat-slug');
                var sublevel = btn.getAttribute('data-sublevel') || 'basic';

                setCategoryDrawerOpen(slug, true);

                var drawer = document.getElementById('drawer-' + slug);
                if (drawer) {
                    var targetTab = drawer.querySelector('.js-drawer-filter[data-filter-sublevel="' + sublevel + '"]');
                    if (targetTab) {
                        targetTab.click();
                    }
                    drawer.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }
            });
        });

        // Show all problems button in each category drawer
        var showAllBtns = document.querySelectorAll('.js-show-all-problems');
        Array.prototype.forEach.call(showAllBtns, function (btn) {
            btn.addEventListener('click', function () {
                var slug = btn.getAttribute('data-cat-slug');
                state.expandedAllLimits[slug] = true;
                filterCategoryProblems(slug);
            });
        });

        /**
         * 4. Global Sub-Level, Status, and Search Filters
         */
        if (sublevelSelect) {
            sublevelSelect.addEventListener('change', function () {
                state.globalSublevel = sublevelSelect.value || 'all';
                filterAllCategories();
            });
        }

        if (statusSelect) {
            statusSelect.addEventListener('change', function () {
                state.globalStatus = statusSelect.value || 'all';
                filterAllCategories();
            });
        }

        if (searchInput) {
            searchInput.addEventListener('input', function () {
                state.searchQuery = searchInput.value || '';
                if (clearSearchBtn) {
                    clearSearchBtn.style.display = state.searchQuery ? 'inline-flex' : 'none';
                }
                filterAllCategories();
            });
        }

        if (clearSearchBtn && searchInput) {
            clearSearchBtn.addEventListener('click', function () {
                searchInput.value = '';
                state.searchQuery = '';
                clearSearchBtn.style.display = 'none';
                filterAllCategories();
            });
        }

        /**
         * 5. Skill Tree Nodes & Smooth Jump to Category
         */
        function focusCategoryStation(slug) {
            if (!slug) {
                return;
            }
            var card = document.getElementById('cat-' + slug);
            if (!card) {
                return;
            }
            var cardLevel = card.getAttribute('data-cat-level');
            if (state.trackFilter !== 'all' && state.trackFilter !== cardLevel) {
                applyTrackFilter('all');
            }
            setCategoryDrawerOpen(slug, true);
            card.classList.remove('is-highlighted');
            void card.offsetWidth; // trigger reflow for animation
            card.classList.add('is-highlighted');
            card.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }

        var skillNodes = document.querySelectorAll('.js-skill-node, .js-scroll-to-cat');
        Array.prototype.forEach.call(skillNodes, function (node) {
            node.addEventListener('click', function (e) {
                var slug = node.getAttribute('data-cat-slug');
                if (slug) {
                    e.preventDefault();
                    focusCategoryStation(slug);
                }
            });
        });

        /**
         * 6. Achievements Collapse / Expand
         */
        if (toggleAchBtn && achGrid) {
            toggleAchBtn.addEventListener('click', function () {
                var expanded = toggleAchBtn.getAttribute('aria-expanded') === 'true';
                var next = !expanded;
                toggleAchBtn.setAttribute('aria-expanded', next ? 'true' : 'false');
                achGrid.style.display = next ? '' : 'none';
                var achSpan = toggleAchBtn.querySelector('span');
                if (achSpan) {
                    var achCollapseLbl = toggleAchBtn.getAttribute('data-label-collapse') || 'Thu gọn';
                    var achExpandLbl = toggleAchBtn.getAttribute('data-label-expand') || 'Xem huy hiệu';
                    achSpan.textContent = next ? achCollapseLbl : achExpandLbl;
                }
                var icon = toggleAchBtn.querySelector('i');
                if (icon) {
                    icon.className = next ? 'fa fa-chevron-up' : 'fa fa-chevron-down';
                }
            });
        }

        /**
         * 7. Initial State & URL Hash / Query Parameter Handling
         */
        if (state.trackFilter && state.trackFilter !== 'all') {
            applyTrackFilter(state.trackFilter);
        }

        var initialCat = workspace.getAttribute('data-initial-category');
        if (!initialCat && window.location.hash && window.location.hash.indexOf('#cat-') === 0) {
            initialCat = window.location.hash.replace('#cat-', '');
        }
        if (initialCat) {
            setTimeout(function () {
                focusCategoryStation(initialCat);
            }, 120);
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initRoadmap);
    } else {
        initRoadmap();
    }
})();
