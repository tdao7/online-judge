(function (window, document, $) {
  "use strict";

  var isVi = (document.documentElement.lang || "vi").toLowerCase().indexOf("vi") === 0;
  function tr(vi, en) { return isVi ? vi : en; }

  var CPP_SNIPPETS = {
    fastio: {
      label: "Fast I/O C++20",
      code: "#include <bits/stdc++.h>\nusing namespace std;\n\nint main() {\n    ios::sync_with_stdio(false);\n    cin.tie(nullptr);\n    \n    return 0;\n}\n"
    },
    dsu: {
      label: "DSU (Disjoint Set)",
      code: "struct DSU {\n    vector<int> p, sz;\n    DSU(int n = 0) { init(n); }\n    void init(int n) {\n        p.resize(n + 1); sz.assign(n + 1, 1);\n        iota(p.begin(), p.end(), 0);\n    }\n    int find(int u) { return p[u] == u ? u : p[u] = find(p[u]); }\n    bool unite(int u, int v) {\n        u = find(u); v = find(v);\n        if (u == v) return false;\n        if (sz[u] < sz[v]) swap(u, v);\n        p[v] = u; sz[u] += sz[v];\n        return true;\n    }\n};\n"
    },
    segtree: {
      label: "Segment Tree (Sum/Lazy-ready)",
      code: "struct SegTree {\n    int n;\n    vector<long long> st;\n    SegTree(int n = 0) : n(n), st(4 * n + 5, 0) {}\n    void update(int id, int l, int r, int pos, long long val) {\n        if (l == r) { st[id] = val; return; }\n        int mid = (l + r) >> 1;\n        if (pos <= mid) update(id << 1, l, mid, pos, val);\n        else update(id << 1 | 1, mid + 1, r, pos, val);\n        st[id] = st[id << 1] + st[id << 1 | 1];\n    }\n    long long query(int id, int l, int r, int u, int v) {\n        if (v < l || r < u) return 0;\n        if (u <= l && r <= v) return st[id];\n        int mid = (l + r) >> 1;\n        return query(id << 1, l, mid, u, v) + query(id << 1 | 1, mid + 1, r, u, v);\n    }\n};\n"
    },
    fenwick: {
      label: "Fenwick Tree (BIT)",
      code: "struct Fenwick {\n    int n;\n    vector<long long> bit;\n    Fenwick(int n = 0) : n(n), bit(n + 1, 0) {}\n    void add(int idx, long long delta) {\n        for (; idx <= n; idx += idx & -idx) bit[idx] += delta;\n    }\n    long long sum(int idx) {\n        long long res = 0;\n        for (; idx > 0; idx -= idx & -idx) res += bit[idx];\n        return res;\n    }\n    long long range(int l, int r) { return l > r ? 0 : sum(r) - sum(l - 1); }\n};\n"
    },
    dijkstra: {
      label: "Dijkstra Shortest Path",
      code: "vector<long long> dijkstra(int s, int n, const vector<vector<pair<int, long long>>>& adj) {\n    const long long INF = 4e18;\n    vector<long long> dist(n + 1, INF);\n    priority_queue<pair<long long, int>, vector<pair<long long, int>>, greater<>> pq;\n    dist[s] = 0;\n    pq.push({0, s});\n    while (!pq.empty()) {\n        auto [d, u] = pq.top(); pq.pop();\n        if (d > dist[u]) continue;\n        for (auto [v, w] : adj[u]) {\n            if (dist[u] + w < dist[v]) {\n                dist[v] = dist[u] + w;\n                pq.push({dist[v], v});\n            }\n        }\n    }\n    return dist;\n}\n"
    },
    sieve: {
      label: "Sieve of Eratosthenes",
      code: "vector<bool> sieve(int maxn) {\n    vector<bool> is_prime(maxn + 1, true);\n    if (maxn >= 0) is_prime[0] = false;\n    if (maxn >= 1) is_prime[1] = false;\n    for (int i = 2; 1LL * i * i <= maxn; ++i) {\n        if (is_prime[i]) {\n            for (long long j = 1LL * i * i; j <= maxn; j += i) is_prime[j] = false;\n        }\n    }\n    return is_prime;\n}\n"
    },
    powmod: {
      label: "Modular Exponentiation (PowMod)",
      code: "long long modpow(long long a, long long b, long long mod = 1000000007LL) {\n    long long res = 1;\n    a %= mod;\n    while (b > 0) {\n        if (b & 1) res = (__int128)res * a % mod;\n        a = (__int128)a * a % mod;\n        b >>= 1;\n    }\n    return res;\n}\n"
    }
  };

  function getProblemCode() {
    var m = window.location.pathname.match(/\/problem\/([^\/]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  function getCsrfToken() {
    var inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (inp && inp.value) return inp.value;
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderSimpleMarkdown(md) {
    var text = escapeHtml(md || "");
    text = text.replace(/```([a-zA-Z0-9_+]*)[\r\n]+([\s\S]*?)```/g, function (_, lang, code) {
      return '<pre class="arena-md-pre"><code>' + code + '</code></pre>';
    });
    text = text.replace(/`([^`]+)`/g, '<code class="arena-md-code">$1</code>');
    text = text.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    text = text.replace(/^### (.+)$/gm, '<h4>$1</h4>');
    text = text.replace(/^## (.+)$/gm, '<h3>$1</h3>');
    text = text.replace(/^- (.+)$/gm, '<li>$1</li>');
    text = text.replace(/(<li>.*<\/li>)/gs, '<ul>$1</ul>');
    text = text.replace(/\n{2,}/g, '</p><p>');
    text = text.replace(/\n/g, '<br>');
    return '<div class="arena-md-body"><p>' + text + '</p></div>';
  }

  function getEditorCode() {
    if (window.ace_source && typeof window.ace_source.getValue === "function") {
      return window.ace_source.getValue();
    }
    var ta = document.getElementById("id_source");
    return ta ? ta.value : "";
  }

  function getSelectedLangName() {
    var el = document.getElementById("current-lang-name");
    return el ? el.textContent.trim() : "C++20";
  }

  function getLatestVerdict() {
    var pill = document.querySelector("#testcases-list .tc-status-badge, #submissions-history-body .verdict-pill");
    return pill ? pill.textContent.trim() : "";
  }

  function switchToAddonTab(tabId, panelId) {
    $(".statement-tab-item").removeClass("active").attr("aria-selected", "false");
    $("#" + tabId).addClass("active").attr("aria-selected", "true");
    $("#panel-statement").hide();
    $("#panel-comments").hide();
    $(".arena-addon-panel").hide();
    $("#" + panelId).show();
  }

  function initAddonTabs(problemCode) {
    $(document).on("click", "#tab-statement, #tab-comments", function () {
      $(".arena-addon-panel").hide();
    });

    $("#tab-arena-hints").on("click", function () {
      switchToAddonTab("tab-arena-hints", "panel-arena-hints");
      loadHints(problemCode, false);
    });

    $("#tab-arena-sensei").on("click", function () {
      if (this.disabled || this.getAttribute("aria-disabled") === "true") return;
      switchToAddonTab("tab-arena-sensei", "panel-arena-sensei");
    });

    $("#tab-arena-runtime").on("click", function () {
      switchToAddonTab("tab-arena-runtime", "panel-arena-runtime");
      loadTopRuntime(problemCode);
    });

    $("#tab-arena-note").on("click", function () {
      switchToAddonTab("tab-arena-note", "panel-arena-note");
      loadNote(problemCode);
    });
  }

  var hintsLoaded = false;
  function loadHints(problemCode, generateIfMissing) {
    var box = document.getElementById("arena-hints-content");
    if (!box) return;
    if (hintsLoaded && !generateIfMissing) return;

    box.innerHTML = '<div class="arena-loading-row"><i class="fa fa-spinner fa-spin"></i> ' + tr('Đang tải gợi ý từ hệ thống...', 'Loading progressive hints...') + '</div>';
    var url = "/arena/api/problem/" + encodeURIComponent(problemCode) + "/hints/";
    var opts = generateIfMissing
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": getCsrfToken() },
          body: JSON.stringify({})
        }
      : { method: "GET" };

    fetch(url, opts)
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, status: r.status, data: d }; }); })
      .then(function (res) {
        if (!res.ok) {
          box.innerHTML = '<div class="arena-alert-warn">' + escapeHtml(res.data.error || tr("Không thể tải gợi ý.", "Unable to load hints.")) + "</div>";
          return;
        }
        var d = res.data;
        if (!d.exists) {
          box.innerHTML =
            '<div class="arena-empty-hints">' +
            '<p>' + tr("Bài tập này chưa có bộ gợi ý chi tiết trong bộ nhớ đệm.", "No cached hints available for this problem yet.") + '</p>' +
            '<button type="button" class="arena-btn-primary is-coming-soon" id="btn-generate-ai-hints" disabled aria-disabled="true" style="opacity:0.62;cursor:not-allowed;"><i class="fa fa-magic"></i> ' + tr("Tạo gợi ý bằng AI (Coming Soon)", "Generate AI Hints (Coming Soon)") + '</button>' +
            "</div>";
          return;
        }
        hintsLoaded = true;
        var html = "";
        html += '<div class="arena-hint-tier"><button type="button" class="arena-hint-toggle" data-target="h1"><span><i class="fa fa-lightbulb-o"></i> ' + tr("Gợi ý tầng 1: Hướng tư duy chính", "Tier 1 Hint: Core Intuition") + '</span><i class="fa fa-chevron-down"></i></button><div class="arena-hint-body" id="h1" style="display:block;">' + renderSimpleMarkdown(d.hint_1) + "</div></div>";
        html += '<div class="arena-hint-tier"><button type="button" class="arena-hint-toggle" data-target="h2"><span><i class="fa fa-puzzle-piece"></i> ' + tr("Gợi ý tầng 2: Cấu trúc &amp; Bẫy biên", "Tier 2 Hint: Data Structures &amp; Edge Cases") + '</span><i class="fa fa-chevron-down"></i></button><div class="arena-hint-body" id="h2" style="display:none;">' + renderSimpleMarkdown(d.hint_2) + "</div></div>";
        html += '<div class="arena-hint-tier"><button type="button" class="arena-hint-toggle" data-target="h3"><span><i class="fa fa-list-ol"></i> ' + tr("Gợi ý tầng 3: Thuật toán từng bước", "Tier 3 Hint: Step-by-Step Pseudocode") + '</span><i class="fa fa-chevron-down"></i></button><div class="arena-hint-body" id="h3" style="display:none;">' + renderSimpleMarkdown(d.hint_3) + "</div></div>";
        if (d.complexity_note) {
          html += '<div class="arena-complexity-pill"><i class="fa fa-clock-o"></i> ' + tr("Độ phức tạp chuẩn:", "Target Complexity:") + ' <strong>' + escapeHtml(d.complexity_note) + "</strong></div>";
        }
        if (d.has_editorial || d.editorial_md || d.sample_code_cpp) {
          html += '<div class="arena-editorial-box">';
          if (d.editorial_unlocked && (d.editorial_md || d.sample_code_cpp)) {
            html += '<div class="arena-editorial-body" id="arena-editorial-body">';
            html += renderSimpleMarkdown(d.editorial_md || "");
            if (d.sample_code_cpp) {
              html += '<h4>' + tr("Code mẫu C++20", "C++20 Sample Code") + '</h4><pre class="arena-md-pre"><code>' + escapeHtml(d.sample_code_cpp) + "</code></pre>";
            }
            html += "</div>";
          } else {
            html += '<div class="arena-editorial-lock" id="arena-editorial-lock">' +
              '<span><i class="fa fa-lock"></i> ' + tr("Lời giải chi tiết &amp; Code mẫu C++20 ", "Detailed Editorial &amp; C++20 Code ") + (d.has_solved ? tr("(Bạn đã AC bài này)", "(Accepted)") : tr("(Khuyên tự nghĩ &ge; 15 phút trước khi mở)", "(Think for &ge; 15m before unlocking)")) + '</span>' +
              '<button type="button" class="arena-btn-outline" id="btn-unlock-editorial"><i class="fa fa-unlock"></i> ' + tr("Mở xem lời giải", "Unlock Editorial") + '</button>' +
              "</div>";
            html += '<div class="arena-editorial-body" id="arena-editorial-body" style="display:none;"></div>';
          }
          html += "</div>";
        }
        box.innerHTML = html;
        if (window.renderMathInElement) {
          window.renderMathInElement(box, {
            delimiters: [{left: "$$", right: "$$", display: true}, {left: "$", right: "$", display: false}],
            ignoredTags: ["script", "noscript", "style", "textarea", "pre", "code"],
            throwOnError: false
          });
        }

        $(".arena-hint-toggle").on("click", function () {
          var t = $(this).data("target");
          $("#" + t).slideToggle(150);
        });
        $("#btn-unlock-editorial").on("click", function () {
          var btn = $(this);
          btn.prop("disabled", true).html('<i class="fa fa-spinner fa-spin"></i> ' + tr("Đang tải...", "Loading..."));
          fetch("/arena/api/problem/" + encodeURIComponent(problemCode) + "/hints/?unlock=1")
            .then(function (r) { return r.json(); })
            .then(function (ed) {
              var edBody = document.getElementById("arena-editorial-body");
              var htmlOut = renderSimpleMarkdown(ed.editorial_md || "");
              if (ed.sample_code_cpp) {
                htmlOut += '<h4>' + tr("Code mẫu C++20", "C++20 Sample Code") + '</h4><pre class="arena-md-pre"><code>' + escapeHtml(ed.sample_code_cpp) + "</code></pre>";
              }
              edBody.innerHTML = htmlOut;
              if (window.renderMathInElement) {
                window.renderMathInElement(edBody, {
                  delimiters: [{left: "$$", right: "$$", display: true}, {left: "$", right: "$", display: false}],
                  ignoredTags: ["script", "noscript", "style", "textarea", "pre", "code"],
                  throwOnError: false
                });
              }
              $(edBody).slideDown(180);
              $("#arena-editorial-lock").hide();
            })
            .catch(function () {
              btn.prop("disabled", false).html('<i class="fa fa-unlock"></i> ' + tr("Thử mở lại", "Retry"));
            });
        });
      })
      .catch(function () {
        box.innerHTML = '<div class="arena-alert-warn">' + tr("Lỗi kết nối khi tải gợi ý.", "Network error loading hints.") + "</div>";
      });
  }

  function initSensei(problemCode) {
    // AI Sensei is temporarily disabled (Coming Soon)
  }

  function runSensei(problemCode, mode) {
    var outBox = document.getElementById("arena-sensei-output");
    if (outBox) {
      outBox.innerHTML = '<div class="arena-alert-warn">' + tr("AI Sensei hiện đang được hoàn thiện (Coming Soon — dự kiến sắp ra mắt).", "AI Sensei is Coming Soon.") + "</div>";
    }
    return;
    var qEl = document.getElementById("arena-sensei-question");
    if (!outBox) return;

    var code = getEditorCode();
    var q = qEl ? qEl.value.trim() : "";
    if ((mode === "debug" || mode === "complexity") && !code.trim()) {
      outBox.innerHTML = '<div class="arena-alert-warn">' + tr("Hãy nhập code vào trình soạn thảo bên phải trước để AI Sensei phân tích nhé!", "Please write some code in the editor first so AI Sensei can inspect it.") + "</div>";
      return;
    }

    outBox.innerHTML = '<div class="arena-loading-row"><i class="fa fa-spinner fa-spin"></i> ' + tr("AI Sensei đang đọc đề bài và phân tích code của bạn...", "AI Sensei is analyzing the problem and your code...") + "</div>";
    $(".btn-sensei-mode, #btn-sensei-ask").prop("disabled", true);

    fetch("/arena/api/problem/" + encodeURIComponent(problemCode) + "/sensei/", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": getCsrfToken() },
      body: JSON.stringify({
        mode: mode,
        source_code: code,
        language: getSelectedLangName(),
        verdict: getLatestVerdict(),
        question: q
      })
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
      .then(function (res) {
        if (!res.ok || !res.data.ok) {
          outBox.innerHTML = '<div class="arena-alert-warn">' + escapeHtml(res.data.error || tr("AI Sensei không phản hồi.", "AI Sensei failed to respond.")) + "</div>";
          return;
        }
        var rem = res.data.remaining !== undefined ? '<div class="sensei-quota">' + tr("Còn lại hôm nay:", "Remaining today:") + " <strong>" + res.data.remaining + "</strong> " + tr("lượt", "calls") + "</div>" : "";
        outBox.innerHTML = rem + '<div class="sensei-reply-card">' + renderSimpleMarkdown(res.data.response_md) + "</div>";
      })
      .catch(function () {
        outBox.innerHTML = '<div class="arena-alert-warn">' + tr("Mất kết nối tới máy chủ AI Sensei.", "Lost connection to AI Sensei server.") + "</div>";
      })
      .finally(function () {
        $(".btn-sensei-mode, #btn-sensei-ask").prop("disabled", false);
      });
  }

  function loadTopRuntime(problemCode) {
    var box = document.getElementById("arena-runtime-content");
    if (!box) return;
    box.innerHTML = '<div class="arena-loading-row"><i class="fa fa-spinner fa-spin"></i> ' + tr("Đang tải bảng xếp hạng tốc độ...", "Loading top runtime leaderboard...") + "</div>";
    fetch("/arena/api/problem/" + encodeURIComponent(problemCode) + "/top-runtime/")
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var rows = d.rows || [];
        if (!rows.length) {
          box.innerHTML = '<div class="arena-empty-hints"><p>' + tr("Chưa có lượt nộp AC nào cho bài này. Hãy là người đầu tiên lập kỷ lục tốc độ!", "No accepted submissions yet. Be the first to set the runtime record!") + "</p></div>";
          return;
        }
        var html = '<table class="arena-mini-table"><thead><tr><th>#</th><th>' + tr("Thành viên", "Competitor") + "</th><th>" + tr("Ngôn ngữ", "Language") + "</th><th>" + tr("Thời gian", "Runtime") + "</th><th>" + tr("RAM", "Memory") + "</th><th>" + tr("Ngày", "Date") + "</th></tr></thead><tbody>";
        rows.forEach(function (r) {
          html += '<tr><td><strong>' + r.rank + '</strong></td><td><a href="/user/' + encodeURIComponent(r.username) + '">' + escapeHtml(r.display_name) + '</a></td><td>' + escapeHtml(r.language) + '</td><td><span class="arena-time-badge">' + r.time_ms + ' ms</span></td><td>' + r.memory_mb + ' MB</td><td>' + escapeHtml(r.date) + '</td></tr>';
        });
        html += "</tbody></table>";
        box.innerHTML = html;
      })
      .catch(function () {
        box.innerHTML = '<div class="arena-alert-warn">' + tr("Không tải được dữ liệu Top Tối ưu.", "Failed to load runtime leaderboard.") + "</div>";
      });
  }

  function loadNote(problemCode) {
    var ta = document.getElementById("arena-note-textarea");
    var revCb = document.getElementById("arena-note-review");
    var bmCb = document.getElementById("arena-note-bookmark");
    var statusEl = document.getElementById("arena-note-status");
    if (!ta) return;

    fetch("/arena/api/problem/" + encodeURIComponent(problemCode) + "/note/")
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d.authenticated) {
          if (statusEl) statusEl.textContent = tr("Đăng nhập để lưu ghi chú đồng bộ vào tài khoản.", "Sign in to sync notes to your account.");
          return;
        }
        ta.value = d.note_md || "";
        if (revCb) revCb.checked = !!d.needs_review;
        if (bmCb) bmCb.checked = !!d.is_bookmarked;
        syncHeaderStar(!!d.is_bookmarked);
        if (statusEl && d.updated_at) statusEl.textContent = tr("Đã lưu lúc ", "Saved at ") + d.updated_at;
      });
  }

  function saveNote(problemCode, payload) {
    var statusEl = document.getElementById("arena-note-status");
    if (statusEl) statusEl.textContent = tr("Đang lưu...", "Saving...");
    fetch("/arena/api/problem/" + encodeURIComponent(problemCode) + "/note/", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": getCsrfToken() },
      body: JSON.stringify(payload)
    })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, data: d }; }); })
      .then(function (res) {
        if (!res.ok) {
          if (statusEl) statusEl.textContent = res.data.error || tr("Lỗi lưu ghi chú", "Error saving note");
          return;
        }
        if (statusEl) statusEl.textContent = tr("Đã lưu lúc ", "Saved at ") + res.data.updated_at;
        syncHeaderStar(!!res.data.is_bookmarked);
      })
      .catch(function () {
        if (statusEl) statusEl.textContent = tr("Không lưu được (kiểm tra mạng)", "Unable to save (check connection)");
      });
  }

  function syncHeaderStar(isBookmarked) {
    var star = document.getElementById("problem-bookmark-star");
    if (!star) return;
    var icon = star.querySelector("i");
    if (isBookmarked) {
      star.classList.add("active");
      if (icon) { icon.classList.remove("fa-star-o"); icon.classList.add("fa-star"); }
    } else {
      star.classList.remove("active");
      if (icon) { icon.classList.remove("fa-star"); icon.classList.add("fa-star-o"); }
    }
  }

  function initNotes(problemCode) {
    $("#btn-save-arena-note").on("click", function () {
      saveNote(problemCode, {
        note_md: ($("#arena-note-textarea").val() || ""),
        needs_review: $("#arena-note-review").is(":checked"),
        is_bookmarked: $("#arena-note-bookmark").is(":checked")
      });
    });

    $("#problem-bookmark-star").on("click", function () {
      var willBookmark = !$(this).hasClass("active");
      if ($("#arena-note-bookmark").length) {
        $("#arena-note-bookmark").prop("checked", willBookmark);
      }
      saveNote(problemCode, { is_bookmarked: willBookmark });
    });

    if (window.user && window.user.id) {
      loadNote(problemCode);
    }
  }

  function initSnippets() {
    var trigger = document.getElementById("btn-cpp-snippets");
    var menu = document.getElementById("arena-snippets-menu");
    if (!trigger || !menu) return;

    trigger.addEventListener("click", function (e) {
      e.stopPropagation();
      var isOpen = menu.style.display === "block";
      menu.style.display = isOpen ? "none" : "block";
    });

    document.addEventListener("click", function () {
      menu.style.display = "none";
    });

    $(menu).on("click", ".snippet-option-btn", function () {
      var key = $(this).data("snippet");
      var snip = CPP_SNIPPETS[key];
      if (!snip || !window.ace_source) return;
      if (key === "fastio" && (!window.ace_source.getValue().trim() || window.ace_source.getValue().trim().length < 95)) {
        window.ace_source.setValue(snip.code, 1);
      } else {
        window.ace_source.insert(snip.code);
      }
      window.ace_source.focus();
      menu.style.display = "none";
    });
  }

  $(function () {
    var code = getProblemCode();
    if (!code) return;
    initAddonTabs(code);
    initSensei(code);
    initNotes(code);
    initSnippets();
  });
})(window, document, window.jQuery || window.$);
