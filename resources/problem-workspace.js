/**
 * VCODER Online Judge — Problem Workspace Controller (Screen 2: Ace Editor, Split-Pane & Submission Flow)
 * Milestone 3 — Split-Pane, Language Selector, Ace Editor, Drafts, Testcases Runner
 */
(function (window, document, $) {
  'use strict';

  // Extract problem code from URL or body
  const pathParts = window.location.pathname.split('/').filter(Boolean);
  let detectedCode = 'aplusb';
  for (let i = 0; i < pathParts.length; i++) {
    if (pathParts[i] === 'problem' && pathParts[i + 1]) {
      detectedCode = pathParts[i + 1];
      break;
    }
  }

  function getProblemCode() {
    if (document.body && document.body.getAttribute('data-problem-code')) {
      return document.body.getAttribute('data-problem-code');
    }
    const pathParts = window.location.pathname.split('/').filter(Boolean);
    for (let i = 0; i < pathParts.length; i++) {
      if (pathParts[i] === 'problem' && pathParts[i + 1]) {
        return pathParts[i + 1];
      }
    }
    return 'aplusb';
  }

  const config = {
    problemCode: detectedCode,
    minLeftWidthPercent: 28,
    maxLeftWidthPercent: 68,
    defaultLeftWidthPercent: 42,
    autosaveDebounceMs: 500,
  };

  let editorInstance = null;
  let autosaveTimer = null;

  function t(key, fallback) {
    if (window.judgeI18n && window.judgeI18n[key]) return window.judgeI18n[key];
    if (window.gettext) return window.gettext(fallback);
    return fallback;
  }

  /**
   * Helper: Get active language ID and Ace mode
   */
  function getSelectedLanguage() {
    const select = document.getElementById('id_language');
    if (!select || !select.options || select.selectedIndex < 0) {
      return { id: 1, ace: 'python', name: 'Python 3', judgeInfo: '' };
    }
    const opt = select.options[select.selectedIndex];
    return {
      id: opt.value,
      key: (opt.getAttribute('data-key') || '').toUpperCase(),
      ace: opt.getAttribute('data-ace') || 'python',
      name: opt.getAttribute('data-name') || opt.text,
      judgeInfo: opt.getAttribute('data-judge-info') || opt.getAttribute('data-info') || '',
    };
  }

  /**
   * Helper: Storage keys
   */
  function getDraftKey(langId) {
    return 'dmoj_draft:' + config.problemCode + ':' + langId;
  }

  /**
   * Initialize Split-Pane Drag Resizer
   */
  function initSplitPane() {
    const container = document.getElementById('workspace-split-container');
    const divider = document.getElementById('workspace-split-divider');
    const statementPane = document.getElementById('statement-pane');
    const editorPane = document.getElementById('editor-pane');

    if (!container || !divider || !statementPane || !editorPane) return;

    // Restore saved ratio
    const savedRatio = localStorage.getItem('dmoj_split_ratio');
    if (savedRatio && window.innerWidth > 991) {
      const parsed = parseFloat(savedRatio);
      if (!isNaN(parsed) && parsed >= config.minLeftWidthPercent && parsed <= config.maxLeftWidthPercent) {
        statementPane.style.width = parsed + '%';
        statementPane.style.flex = '0 0 ' + parsed + '%';
        statementPane.style.maxWidth = parsed + '%';
        editorPane.style.width = (100 - parsed) + '%';
        editorPane.style.flex = '1 1 ' + (100 - parsed) + '%';
      }
    }

    let isDragging = false;

    divider.addEventListener('mousedown', function (e) {
      isDragging = true;
      document.body.classList.add('is-resizing-split');
      e.preventDefault();
    });

    document.addEventListener('mousemove', function (e) {
      if (!isDragging) return;
      const rect = container.getBoundingClientRect();
      const offset = e.clientX - rect.left;
      let percent = (offset / rect.width) * 100;
      percent = Math.max(config.minLeftWidthPercent, Math.min(config.maxLeftWidthPercent, percent));

      statementPane.style.width = percent + '%';
      statementPane.style.flex = '0 0 ' + percent + '%';
      statementPane.style.maxWidth = percent + '%';
      editorPane.style.width = (100 - percent) + '%';
      editorPane.style.flex = '1 1 ' + (100 - percent) + '%';

      if (editorInstance) {
        editorInstance.resize();
      }
    });

    document.addEventListener('mouseup', function () {
      if (!isDragging) return;
      isDragging = false;
      document.body.classList.remove('is-resizing-split');

      const widthPercent = parseFloat(statementPane.style.width);
      if (!isNaN(widthPercent)) {
        localStorage.setItem('dmoj_split_ratio', widthPercent.toFixed(2));
      }
      if (editorInstance) {
        editorInstance.resize();
      }
    });

    // Double click resets ratio to default 42/58
    divider.addEventListener('dblclick', function () {
      statementPane.style.width = config.defaultLeftWidthPercent + '%';
      statementPane.style.flex = '0 0 ' + config.defaultLeftWidthPercent + '%';
      statementPane.style.maxWidth = config.defaultLeftWidthPercent + '%';
      editorPane.style.width = (100 - config.defaultLeftWidthPercent) + '%';
      editorPane.style.flex = '1 1 ' + (100 - config.defaultLeftWidthPercent) + '%';
      localStorage.removeItem('dmoj_split_ratio');
      if (editorInstance) {
        editorInstance.resize();
      }
    });
  }

  /**
   * Initialize Ace Editor
   */
  function initAceEditor() {
    const aceEl = document.getElementById('ace_source');
    const sourceTextarea = document.getElementById('id_source');
    if (!aceEl || !sourceTextarea) return;

    aceEl.classList.remove('django-ace-widget');
    aceEl.classList.add('ace-workspace-editor');

    if (window.ace) {
      if (ace.config && ace.config.set) {
        ace.config.set('basePath', 'https://cdnjs.cloudflare.com/ajax/libs/ace/1.1.3');
        ace.config.set('modePath', 'https://cdnjs.cloudflare.com/ajax/libs/ace/1.1.3');
        ace.config.set('themePath', 'https://cdnjs.cloudflare.com/ajax/libs/ace/1.1.3');
      }
      editorInstance = ace.edit(aceEl);
    } else if (window.ace_source) {
      editorInstance = window.ace_source;
    }

    if (!editorInstance) return;
    window.ace_source = editorInstance;

    // Apply baseline settings
    const lang = getSelectedLanguage();
    editorInstance.getSession().setMode('ace/mode/' + lang.ace);
    editorInstance.setTheme('ace/theme/github');
    editorInstance.setFontSize(14);
    editorInstance.setShowPrintMargin(false);
    editorInstance.getSession().setUseWrapMode(true);
    editorInstance.getSession().setTabSize(4);
    editorInstance.getSession().setUseSoftTabs(true);
    if (editorInstance.container) {
      editorInstance.container.style.lineHeight = '1.5';
    }

    // Load initial code: Priority 1: localStorage draft; Priority 2: existing source; Priority 3: upstream template
    const draftKey = getDraftKey(lang.id);
    const savedDraft = localStorage.getItem(draftKey);

    if (savedDraft !== null && savedDraft.trim() !== '') {
      if (config.problemCode !== 'aplusb' && (savedDraft.includes('print(int(lines[0]) + int(lines[1]))') || savedDraft.includes('cout << a + b'))) {
        localStorage.removeItem(draftKey);
        fetchStarterTemplate(lang.id);
      } else {
        editorInstance.getSession().setValue(savedDraft);
        sourceTextarea.value = savedDraft;
      }
    } else if (sourceTextarea.value && sourceTextarea.value.trim() !== '') {
      editorInstance.getSession().setValue(sourceTextarea.value);
    } else {
      fetchStarterTemplate(lang.id);
    }

    // Sync changes to textarea and autosave to localStorage
    editorInstance.getSession().on('change', function () {
      const code = editorInstance.getSession().getValue();
      sourceTextarea.value = code;

      const indicator = document.getElementById('draft-save-status');
      if (indicator) {
        indicator.innerHTML = '<i class="fa fa-pencil"></i> ' + t('editing', 'Editing...');
        indicator.classList.add('saving');
      }

      clearTimeout(autosaveTimer);
      autosaveTimer = setTimeout(function () {
        localStorage.setItem(getDraftKey(getSelectedLanguage().id), code);
        if (indicator) {
          indicator.innerHTML = '<i class="fa fa-check"></i> ' + t('draftSaved', 'Draft saved');
          indicator.classList.remove('saving');
        }
      }, config.autosaveDebounceMs);
    });

    // Keyboard Shortcuts
    editorInstance.commands.addCommand({
      name: 'submitSolution',
      bindKey: { win: 'Ctrl-Enter', mac: 'Command-Enter' },
      exec: function () {
        triggerSubmission();
      },
    });

    editorInstance.commands.addCommand({
      name: 'runCode',
      bindKey: { win: "Ctrl-'", mac: "Command-'" },
      exec: function () {
        triggerRunCode();
      },
    });

    editorInstance.commands.addCommand({
      name: 'saveDraftImmediate',
      bindKey: { win: 'Ctrl-S', mac: 'Command-S' },
      exec: function () {
        const code = editorInstance.getSession().getValue();
        localStorage.setItem(getDraftKey(getSelectedLanguage().id), code);
        const indicator = document.getElementById('draft-save-status');
        if (indicator) {
          indicator.innerHTML = '<i class="fa fa-check"></i> ' + t('draftSaved', 'Draft saved');
          indicator.classList.remove('saving');
        }
      },
    });

    // In-editor floating buttons
    const copyBtn = document.getElementById('btn-copy-code');
    if (copyBtn) {
      copyBtn.addEventListener('click', function () {
        const code = editorInstance.getSession().getValue();
        navigator.clipboard.writeText(code).then(function () {
          copyBtn.innerHTML = '<i class="fa fa-check"></i>';
          setTimeout(function () {
            copyBtn.innerHTML = '<i class="fa fa-clone"></i>';
          }, 1500);
        });
      });
    }

    const fullscreenBtn = document.getElementById('btn-fullscreen-code');
    if (fullscreenBtn) {
      fullscreenBtn.addEventListener('click', function () {
        const card = document.getElementById('ace-editor-card');
        if (card) {
          card.classList.toggle('editor-card-fullscreen');
          editorInstance.resize();
        }
      });
    }
  }

  /**
   * Fetch starter template from backend
   */
  function fetchStarterTemplate(langId) {
    if (!editorInstance) return;
    $.get('/widgets/template', { id: langId })
      .done(function (template) {
        if (template && template.trim()) {
          editorInstance.getSession().setValue(template);
          const sourceTextarea = document.getElementById('id_source');
          if (sourceTextarea) sourceTextarea.value = template;
        } else {
          setFallbackBoilerplate();
        }
      })
      .fail(function () {
        setFallbackBoilerplate();
      });
  }

  function setFallbackBoilerplate() {
    if (!editorInstance) return;
    const lang = getSelectedLanguage();
    const cTemplate = '#include <stdio.h>\n\nint main() {\n    // Enter your code here\n    return 0;\n}\n';
    const cppTemplate = config.problemCode === 'aplusb'
      ? '#include <iostream>\nusing namespace std;\n\nint main() {\n    int a, b;\n    if (cin >> a >> b) {\n        cout << a + b << endl;\n    }\n    return 0;\n}\n'
      : '#include <iostream>\n#include <vector>\n#include <string>\n#include <algorithm>\n\nusing namespace std;\n\nint main() {\n    ios_base::sync_with_stdio(false);\n    cin.tie(NULL);\n\n    // Enter your code here\n\n    return 0;\n}\n';
    const javaTemplate = config.problemCode === 'aplusb'
      ? 'import java.util.Scanner;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        int a = sc.nextInt();\n        int b = sc.nextInt();\n        System.out.println(a + b);\n    }\n}\n'
      : 'import java.io.*;\nimport java.util.*;\n\npublic class Main {\n    public static void main(String[] args) throws IOException {\n        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in));\n        // Enter your code here\n    }\n}\n';
    const pyTemplate = config.problemCode === 'aplusb'
      ? 'import sys\n\ndef main():\n    lines = sys.stdin.read().split()\n    if lines:\n        print(int(lines[0]) + int(lines[1]))\n\nif __name__ == "__main__":\n    main()\n'
      : 'import sys\n\ndef solve():\n    input_data = sys.stdin.read().split()\n    if not input_data:\n        return\n    # Enter your code here\n    pass\n\nif __name__ == "__main__":\n    solve()\n';
    const jsTemplate = "'use strict';\nconst fs = require('fs');\nconst input = fs.readFileSync(0, 'utf8').trim().split(/\\s+/);\n";
    const v8Template = "const line = gets();\nif (line !== null) {\n    print(line);\n}\n";
    const nasmTemplate = 'section .text\nglobal _start\n\n_start:\n    mov eax, 1\n    xor ebx, ebx\n    int 0x80\n';
    const nasm64Template = 'section .text\nglobal _start\n\n_start:\n    mov rax, 60\n    xor rdi, rdi\n    syscall\n';
    const gasTemplate = '.intel_syntax noprefix\n.text\n.global _start\n\n_start:\n    mov rax, 60\n    xor rdi, rdi\n    syscall\n';

    const byKey = {
      'C': cTemplate,
      'C11': cTemplate,
      'C23': cTemplate,
      'CLANG': cTemplate,
      'CPP03': cppTemplate,
      'CPP11': cppTemplate,
      'CPP14': cppTemplate,
      'CPP17': cppTemplate,
      'CPP20': cppTemplate,
      'CPP23': cppTemplate,
      'CLPP14': cppTemplate,
      'CLPP17': cppTemplate,
      'CLPP20': cppTemplate,
      'CLPP23': cppTemplate,
      'JAVA': javaTemplate,
      'JAVA8': javaTemplate,
      'KOTLIN': 'import java.io.BufferedReader\nimport java.io.InputStreamReader\n\nfun main() {\n    val br = BufferedReader(InputStreamReader(System.`in`))\n}\n',
      'SCALA': 'import scala.io.StdIn\n\nobject Main {\n  def main(args: Array[String]): Unit = {\n    // Enter your code here\n  }\n}\n',
      'GROOVY': 'def input = System.in.newReader()\n',
      'PY2': 'import sys\n\ndef main():\n    data = sys.stdin.read().split()\n    if not data:\n        return\n\nif __name__ == "__main__":\n    main()\n',
      'PY3': pyTemplate,
      'PYPY': 'import sys\n\ndef main():\n    data = sys.stdin.read().split()\n    if not data:\n        return\n\nif __name__ == "__main__":\n    main()\n',
      'PYPY3': pyTemplate,
      'PAS': 'program Main;\nbegin\n  { Enter your code here }\nend.\n',
      'GO': 'package main\n\nimport (\n\t"bufio"\n\t"fmt"\n\t"os"\n)\n\nfunc main() {\n\tin := bufio.NewReader(os.Stdin)\n\t_ = in\n\tfmt.Print("")\n}\n',
      'RUST': 'use std::io::{self, Read};\n\nfn main() {\n    let mut input = String::new();\n    let _ = io::stdin().read_to_string(&mut input);\n    // Enter your code here\n}\n',
      'ZIG': 'const std = @import("std");\n\npub fn main() !void {\n    const stdout = std.io.getStdOut().writer();\n    try stdout.print("", .{});\n}\n',
      'SWIFT': 'import Foundation\n\nwhile let line = readLine() {\n    print(line)\n}\n',
      'DART': "import 'dart:io';\n\nvoid main() {\n  final input = stdin.readLineSync();\n  if (input != null) {\n    print(input);\n  }\n}\n",
      'MONOCS': 'using System;\n\npublic class Program {\n    public static void Main() {\n        // Enter your code here\n    }\n}\n',
      'MONOFS': 'open System\n\n[<EntryPoint>]\nlet main argv =\n    0\n',
      'MONOVB': 'Imports System\n\nModule Program\n    Sub Main()\n        \' Enter your code here\n    End Sub\nEnd Module\n',
      'NODEJS': jsTemplate,
      'V8JS': v8Template,
      'COFFEE': 'fs = require "fs"\ninput = fs.readFileSync(0, "utf8").trim()\n',
      'PHP': '<?php\n$line = trim(fgets(STDIN));\necho $line . "\\n";\n',
      'RUBY': 'input = $stdin.read.split\n',
      'RUBY18': 'input = $stdin.read.split\n',
      'PERL': 'use strict;\nuse warnings;\n\nwhile (<STDIN>) {\n    print;\n}\n',
      'LUA': 'local line = io.read("*l")\nif line then\n    print(line)\nend\n',
      'HASK': 'main :: IO ()\nmain = do\n    input <- getContents\n    putStr input\n',
      'OCAML': 'let () =\n  try\n    while true do\n      print_endline (read_line ())\n    done\n  with End_of_file -> ()\n',
      'RKT': '#lang racket\n(let ([line (read-line)])\n  (unless (eof-object? line)\n    (displayln line)))\n',
      'SCM': '(display "")\n(newline)\n',
      'SBCL': '(let ((line (read-line *standard-input* nil)))\n  (when line\n    (write-line line)))\n',
      'PRO': ':- initialization(main).\nmain :-\n    halt.\n',
      'F95': 'program main\n    implicit none\nend program main\n',
      'ADA': 'with Ada.Text_IO; use Ada.Text_IO;\n\nprocedure Main is\nbegin\n    null;\nend Main;\n',
      'D': 'import std.stdio;\n\nvoid main() {\n    // Enter your code here\n}\n',
      'CBL': '       IDENTIFICATION DIVISION.\n       PROGRAM-ID. MAIN.\n       PROCEDURE DIVISION.\n           STOP RUN.\n',
      'FORTH': 'bye\n',
      'TCL': 'gets stdin line\nputs $line\n',
      'PIKE': 'int main() {\n    return 0;\n}\n',
      'AWK': '{\n    print $0\n}\n',
      'SED': 's/^//\n',
      'BASH': '#!/usr/bin/env bash\nread -r line\necho "$line"\n',
      'BF': ',[.,]\n',
      'ICK': 'PLEASE GIVE UP\n',
      'ALGL68': 'BEGIN\n  SKIP\nEND\n',
      'GAS32': '.intel_syntax noprefix\n.text\n.global _start\n\n_start:\n    mov eax, 1\n    xor ebx, ebx\n    int 0x80\n',
      'GAS64': gasTemplate,
      'GASARM': '.text\n.global _start\n\n_start:\n    mov r7, #1\n    mov r0, #0\n    swi #0\n',
      'NASM': nasmTemplate,
      'NASM64': nasm64Template,
      'LEAN4': 'def main : IO Unit :=\n  pure ()\n',
      'LLC': 'define i32 @main() {\n  ret i32 0\n}\n',
      'OBJC': '#import <Foundation/Foundation.h>\n\nint main(int argc, const char * argv[]) {\n    @autoreleasepool {\n    }\n    return 0;\n}\n',
      'TUR': '% Enter your Turing code here\n',
      'TEXT': '',
    };

    const byAce = {
      'c_cpp': cppTemplate,
      'java': javaTemplate,
      'python': pyTemplate,
      'pascal': byKey['PAS'],
      'golang': byKey['GO'],
      'rust': byKey['RUST'],
      'assembly_x86': gasTemplate,
      'AWK': byKey['AWK'],
      'perl': byKey['PERL'],
      'javascript': jsTemplate,
      'csharp': byKey['MONOCS'],
      'fsharp': byKey['MONOFS'],
      'vbscript': byKey['MONOVB'],
      'kotlin': byKey['KOTLIN'],
      'scala': byKey['SCALA'],
      'groovy': byKey['GROOVY'],
      'dart': byKey['DART'],
      'swift': byKey['SWIFT'],
      'zig': byKey['ZIG'],
      'ruby': byKey['RUBY'],
      'php': byKey['PHP'],
      'lua': byKey['LUA'],
      'haskell': byKey['HASK'],
      'ocaml': byKey['OCAML'],
      'lisp': byKey['SBCL'],
      'scheme': byKey['SCM'],
      'prolog': byKey['PRO'],
      'fortran': byKey['F95'],
      'ada': byKey['ADA'],
      'd': byKey['D'],
      'cobol': byKey['CBL'],
      'forth': byKey['FORTH'],
      'tcl': byKey['TCL'],
      'sh': byKey['BASH'],
      'text': '',
      'plain_text': '',
    };

    let fallback = '';
    if (Object.prototype.hasOwnProperty.call(byKey, lang.key)) {
      fallback = byKey[lang.key];
    } else if (Object.prototype.hasOwnProperty.call(byAce, lang.ace)) {
      fallback = byAce[lang.ace];
    }
    editorInstance.getSession().setValue(fallback);
    const sourceTextarea = document.getElementById('id_source');
    if (sourceTextarea) sourceTextarea.value = fallback;
  }

  /**
   * Initialize Custom Language Selector Dropdown
   */
  function initLanguageSelector() {
    const trigger = document.getElementById('lang-dropdown-trigger');
    const menu = document.getElementById('lang-dropdown-menu');
    const select = document.getElementById('id_language');
    const searchInput = document.getElementById('lang-search-input');
    const currentNameSpan = document.getElementById('current-lang-name');

    if (!trigger || !menu || !select) return;

    // Synchronize initial display name and active option
    if (select.options && select.selectedIndex >= 0 && select.options[select.selectedIndex]) {
      const activeOpt = select.options[select.selectedIndex];
      const activeName = activeOpt.getAttribute('data-name') || activeOpt.text;
      if (currentNameSpan && (!currentNameSpan.textContent.trim() || currentNameSpan.textContent.includes('Select Language') || currentNameSpan.textContent.includes('Chọn ngôn ngữ'))) {
        currentNameSpan.textContent = activeName;
      }
      menu.querySelectorAll('.lang-option-item').forEach(el => {
        if (el.getAttribute('data-id') === activeOpt.value) {
          el.classList.add('selected');
        } else {
          el.classList.remove('selected');
        }
      });
    }

    trigger.addEventListener('click', function (e) {
      e.stopPropagation();
      const isVisible = menu.style.display !== 'none';
      menu.style.display = isVisible ? 'none' : 'block';
      trigger.setAttribute('aria-expanded', !isVisible);
      if (!isVisible && searchInput) {
        searchInput.value = '';
        filterLangOptions('');
        setTimeout(() => searchInput.focus(), 50);
      }
    });

    document.addEventListener('click', function (e) {
      if (!menu.contains(e.target) && !trigger.contains(e.target)) {
        menu.style.display = 'none';
        trigger.setAttribute('aria-expanded', 'false');
      }
    });

    function filterLangOptions(query) {
      const q = query.toLowerCase();
      const items = menu.querySelectorAll('.lang-option-item');
      items.forEach(function (item) {
        const text = item.textContent.toLowerCase();
        item.style.display = text.includes(q) ? 'flex' : 'none';
      });
    }

    if (searchInput) {
      searchInput.addEventListener('input', function () {
        filterLangOptions(this.value);
      });
    }

    menu.addEventListener('click', function (e) {
      const item = e.target.closest('.lang-option-item');
      if (!item) return;

      const langId = item.getAttribute('data-id');
      const langName = item.getAttribute('data-name');
      const langAce = item.getAttribute('data-ace');

      // Update select value
      select.value = langId;
      $(select).trigger('change');

      // Update UI trigger text
      if (currentNameSpan) currentNameSpan.textContent = langName;

      // Update selected state in list
      menu.querySelectorAll('.lang-option-item').forEach(el => el.classList.remove('selected'));
      item.classList.add('selected');
      menu.style.display = 'none';
      trigger.setAttribute('aria-expanded', 'false');

      // Update Ace editor mode
      if (editorInstance) {
        editorInstance.getSession().setMode('ace/mode/' + langAce);

        // Check if there is a saved draft for this language
        const savedDraft = localStorage.getItem(getDraftKey(langId));
        if (savedDraft !== null && savedDraft.trim() !== '') {
          editorInstance.getSession().setValue(savedDraft);
        } else {
          fetchStarterTemplate(langId);
        }
      }
    });
  }

  /**
   * Initialize Reset Code Action
   */
  function initResetCode() {
    const btn = document.getElementById('btn-reset-code');
    if (!btn) return;

    btn.addEventListener('click', function () {
      const lang = getSelectedLanguage();
      const msgTemplate = t('resetConfirm', 'Reset code to starter template? Any unsaved edits for %s will be discarded.');
      const msg = msgTemplate.replace('%s', lang.name);

      if (confirm(msg)) {
        localStorage.removeItem(getDraftKey(lang.id));
        fetchStarterTemplate(lang.id);
      }
    });
  }

  /**
   * Helper: Toggle Console Collapsed State
   */
  function setConsoleCollapsed(collapsed) {
    const consoleEl = document.getElementById('testcase-console');
    const collapseBtn = document.getElementById('console-collapse-toggle');
    const toggleIcon = document.getElementById('console-toggle-icon');
    if (!consoleEl) return;

    if (collapsed) {
      consoleEl.classList.add('is-collapsed');
      if (collapseBtn) collapseBtn.setAttribute('aria-expanded', 'false');
      if (toggleIcon) {
        toggleIcon.classList.remove('fa-chevron-down');
        toggleIcon.classList.add('fa-chevron-up');
      }
    } else {
      consoleEl.classList.remove('is-collapsed');
      if (collapseBtn) collapseBtn.setAttribute('aria-expanded', 'true');
      if (toggleIcon) {
        toggleIcon.classList.remove('fa-chevron-up');
        toggleIcon.classList.add('fa-chevron-down');
      }
    }
    if (editorInstance) {
      editorInstance.resize();
    }
  }

  /**
   * Initialize Testcase Console & Custom Testcases
   */
  function initTestcaseConsole() {
    const consoleEl = document.getElementById('testcase-console');
    const collapseBtn = document.getElementById('console-collapse-toggle');

    if (collapseBtn && consoleEl) {
      collapseBtn.addEventListener('click', function (e) {
        e.preventDefault();
        const isCollapsed = consoleEl.classList.contains('is-collapsed');
        setConsoleCollapsed(!isCollapsed);
      });
    }

    const consoleTabs = document.querySelectorAll('.console-tab-btn');
    consoleTabs.forEach(function (tab) {
      tab.addEventListener('click', function () {
        if (consoleEl && consoleEl.classList.contains('is-collapsed')) {
          setConsoleCollapsed(false);
        }
        consoleTabs.forEach(t => {
          t.classList.remove('active');
          t.setAttribute('aria-selected', 'false');
        });
        this.classList.add('active');
        this.setAttribute('aria-selected', 'true');

        const targetTab = this.getAttribute('data-tab');
        document.querySelectorAll('.console-tab-pane').forEach(p => (p.style.display = 'none'));
        const pane = document.getElementById('console-pane-' + targetTab);
        if (pane) pane.style.display = 'block';

        if (targetTab === 'submissions') {
          loadRecentSubmissions();
        }
      });
    });

    // Populate sample testcases into the testcase cards if window.problemSamples is populated
    function syncSamplesToTestcases(samples) {
      if (!samples || !samples.length) return;
      samples.forEach(function (s, index) {
        const row = document.querySelector('.testcase-row[data-testcase-id="' + (index + 1) + '"]');
        if (row && !row.classList.contains('is-custom-test')) {
          const inputField = row.querySelector('.input-sample-data');
          const expectedField = row.querySelector('.expected-sample-data');
          if (inputField && s.input) inputField.value = s.input.trim();
          if (expectedField && s.output) expectedField.value = s.output.trim();
        }
      });
    }

    if (window.problemSamples && window.problemSamples.length) {
      syncSamplesToTestcases(window.problemSamples);
    }
    $(document).on('problem_samples_ready', function (e, samples) {
      syncSamplesToTestcases(samples);
    });

    // Add Custom Testcase Button
    const addBtn = document.getElementById('btn-add-testcase') || document.querySelector('.btn-add-custom-test');
    const list = document.getElementById('testcases-list');

    function addCustomTestcase() {
      if (consoleEl && consoleEl.classList.contains('is-collapsed')) {
        setConsoleCollapsed(false);
      }
      if (!list) return;
      const rows = list.querySelectorAll('.testcase-row');
      const nextId = rows.length + 1;

        const row = document.createElement('div');
        row.className = 'testcase-row is-custom-test';
        row.setAttribute('data-testcase-id', nextId);
        row.innerHTML = `
          <div class="testcase-main-bar">
            <button type="button" class="testcase-toggle-btn" aria-label="Toggle details">
              <i class="fa fa-chevron-right toggle-icon"></i>
            </button>
            <span class="testcase-number">#${nextId}</span>
            <div class="testcase-field-box">
              <span class="testcase-field-label">Custom Test</span>
              <input type="text" class="testcase-field-input input-sample-data" placeholder="Input" spellcheck="false">
            </div>
            <div class="testcase-field-box">
              <span class="testcase-field-label">Expected Output</span>
              <input type="text" class="testcase-field-input expected-sample-data" placeholder="Expected" spellcheck="false">
            </div>
            <div class="testcase-verdict-slot">
              <span class="verdict-pill verdict-idle" id="verdict-pill-${nextId}">Ready</span>
            </div>
            <div class="testcase-menu-slot">
              <button type="button" class="testcase-remove-btn" title="Remove custom test">
                <i class="fa fa-times"></i>
              </button>
            </div>
          </div>
          <div class="testcase-expanded-details" style="display: none;">
            <div class="detail-row">
              <span class="detail-tag">Actual Output:</span>
              <code class="actual-output-val">—</code>
            </div>
          </div>
        `;
        list.appendChild(row);
    }

    if (addBtn) {
      addBtn.addEventListener('click', addCustomTestcase);
    }

    // Event Delegation: remove testcase, toggle details, and clear raw attrs on edit
    if (list) {
      list.addEventListener('input', function (e) {
        if (e.target.classList.contains('input-sample-data')) {
          e.target.removeAttribute('data-raw-input');
        } else if (e.target.classList.contains('expected-sample-data')) {
          e.target.removeAttribute('data-raw-output');
        }
      });

      list.addEventListener('click', function (e) {
        // Remove button
        const removeBtn = e.target.closest('.testcase-remove-btn');
        if (removeBtn) {
          const row = removeBtn.closest('.testcase-row');
          if (row && row.classList.contains('is-custom-test')) {
            row.remove();
          }
          return;
        }

        // Toggle details button
        const toggleBtn = e.target.closest('.testcase-toggle-btn');
        if (toggleBtn) {
          const row = toggleBtn.closest('.testcase-row');
          const details = row.querySelector('.testcase-expanded-details');
          const icon = toggleBtn.querySelector('.toggle-icon');
          if (details) {
            const isShown = details.style.display !== 'none';
            details.style.display = isShown ? 'none' : 'block';
            if (icon) {
              icon.classList.toggle('fa-chevron-right', isShown);
              icon.classList.toggle('fa-chevron-down', !isShown);
            }
          }
        }
      });
    }
  }

  /**
   * Read CSRF token from hidden form input or cookie
   */
  function getCsrfToken() {
    const input = document.querySelector('#problem_submit input[name="csrfmiddlewaretoken"]');
    if (input && input.value) return input.value;
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  /**
   * Render verdict pill HTML safely
   */
  function setVerdictPill(pill, status, timeMs) {
    if (!pill) return;
    const timeTag = typeof timeMs === 'number' ? ' <small style="opacity:0.8">(' + timeMs + 'ms)</small>' : '';
    if (status === 'AC') {
      pill.className = 'verdict-pill verdict-ac';
      pill.innerHTML = '<i class="fa fa-check-circle"></i> <span>AC' + timeTag + '</span>';
    } else if (status === 'OK') {
      pill.className = 'verdict-pill verdict-ac';
      pill.innerHTML = '<i class="fa fa-check"></i> <span>Ran' + timeTag + '</span>';
    } else if (status === 'TLE') {
      pill.className = 'verdict-pill verdict-wa';
      pill.innerHTML = '<i class="fa fa-clock-o"></i> <span>TLE' + timeTag + '</span>';
    } else if (status === 'CE') {
      pill.className = 'verdict-pill verdict-wa';
      pill.innerHTML = '<i class="fa fa-exclamation-triangle"></i> <span>CE</span>';
    } else if (status === 'RE') {
      pill.className = 'verdict-pill verdict-wa';
      pill.innerHTML = '<i class="fa fa-bug"></i> <span>RE' + timeTag + '</span>';
    } else {
      pill.className = 'verdict-pill verdict-wa';
      pill.innerHTML = '<i class="fa fa-times-circle"></i> <span>' + status + timeTag + '</span>';
    }
  }

  /**
   * Run Code on sample/custom testcases (or first 3 judge testcases) via backend
   */
  function triggerRunCode() {
    setConsoleCollapsed(false);
    const runBtn = document.getElementById('btn-run-code');
    const submitBtn = document.getElementById('btn-submit-code');
    if (!runBtn || !editorInstance) return;

    const code = editorInstance.getSession().getValue();
    if (!code || code.trim().length === 0) {
      alert(t('emptySource', 'Please enter source code before running.'));
      editorInstance.focus();
      return;
    }

    const langSelect = document.getElementById('id_language');
    const languageId = langSelect ? langSelect.value : '';

    const originalHtml = runBtn.innerHTML;
    runBtn.disabled = true;
    if (submitBtn) submitBtn.disabled = true;
    runBtn.innerHTML = '<i class="fa fa-spinner fa-spin"></i> <span>' + t('running', 'Running...') + '</span>';

    const rows = Array.from(document.querySelectorAll('.testcase-row'));
    const testcases = [];
    rows.forEach(function (row) {
      const inpEl = row.querySelector('.input-sample-data');
      const expEl = row.querySelector('.expected-sample-data');
      const rawInp = inpEl ? (inpEl.hasAttribute('data-raw-input') ? inpEl.getAttribute('data-raw-input') : inpEl.value.replace(/\s*↵\s*/g, '\n')) : '';
      const rawExp = expEl ? (expEl.hasAttribute('data-raw-output') ? expEl.getAttribute('data-raw-output') : expEl.value.replace(/\s*↵\s*/g, '\n')) : '';
      testcases.push({ input: rawInp, expected: rawExp });

      const pill = row.querySelector('.verdict-pill');
      if (pill) {
        pill.className = 'verdict-pill verdict-running';
        pill.innerHTML = '<i class="fa fa-circle-o-notch fa-spin"></i> Running';
      }
    });

    fetch('/problem/' + encodeURIComponent(config.problemCode) + '/run', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': getCsrfToken()
      },
      body: JSON.stringify({
        language: languageId,
        source: code,
        testcases: testcases
      })
    })
      .then(function (resp) {
        return resp.json().then(function (data) {
          return { ok: resp.ok, data: data };
        });
      })
      .then(function (res) {
        const data = res.data || {};
        if (!res.ok || data.error) {
          rows.forEach(function (row) {
            setVerdictPill(row.querySelector('.verdict-pill'), 'ERR');
            const detailCode = row.querySelector('.actual-output-val');
            if (detailCode) detailCode.textContent = data.error || 'Failed to run code.';
          });
          return;
        }

        if (data.compile_error) {
          rows.forEach(function (row, idx) {
            setVerdictPill(row.querySelector('.verdict-pill'), 'CE');
            const detailCode = row.querySelector('.actual-output-val');
            if (detailCode) detailCode.textContent = data.compile_error;
            if (idx === 0) {
              const details = row.querySelector('.testcase-expanded-details');
              if (details) details.style.display = 'block';
            }
          });
          return;
        }

        const results = data.results || [];
        const list = document.getElementById('testcases-list');
        if (data.used_judge_samples && list && results.length > 0) {
          list.innerHTML = '';
          results.forEach(function (r, idx) {
            const num = idx + 1;
            const row = document.createElement('div');
            row.className = 'testcase-row';
            row.setAttribute('data-testcase-id', num);
            row.innerHTML = `
              <div class="testcase-main-bar">
                <button type="button" class="testcase-toggle-btn" aria-label="Toggle details">
                  <i class="fa fa-chevron-right toggle-icon"></i>
                </button>
                <span class="testcase-number">#${num}</span>
                <div class="testcase-field-box">
                  <span class="testcase-field-label">Test #${num} Input</span>
                  <input type="text" class="testcase-field-input input-sample-data" spellcheck="false">
                </div>
                <div class="testcase-field-box">
                  <span class="testcase-field-label">Expected Output</span>
                  <input type="text" class="testcase-field-input expected-sample-data" spellcheck="false">
                </div>
                <div class="testcase-verdict-slot">
                  <span class="verdict-pill verdict-idle" id="verdict-pill-${num}">Ready</span>
                </div>
              </div>
              <div class="testcase-expanded-details" style="display: none;">
                <div class="detail-row">
                  <span class="detail-tag">Actual Output:</span>
                  <code class="actual-output-val">—</code>
                </div>
              </div>
            `;
            const inpEl = row.querySelector('.input-sample-data');
            const expEl = row.querySelector('.expected-sample-data');
            if (inpEl) {
              inpEl.value = (r.input || '').replace(/\r/g, '').replace(/\n/g, ' ↵ ');
              inpEl.setAttribute('data-raw-input', r.input || '');
            }
            if (expEl) {
              expEl.value = (r.expected || '').replace(/\r/g, '').replace(/\n/g, ' ↵ ');
              expEl.setAttribute('data-raw-output', r.expected || '');
            }
            setVerdictPill(row.querySelector('.verdict-pill'), r.status, r.time_ms);
            const detailCode = row.querySelector('.actual-output-val');
            if (detailCode) detailCode.textContent = r.actual !== undefined && r.actual !== '' ? r.actual : '(empty)';
            list.appendChild(row);
          });
          return;
        }

        let expandedFirstFail = false;
        rows.forEach(function (row, idx) {
          const r = results[idx];
          if (!r) return;
          setVerdictPill(row.querySelector('.verdict-pill'), r.status, r.time_ms);
          const detailCode = row.querySelector('.actual-output-val');
          if (detailCode) {
            detailCode.textContent = r.actual !== undefined && r.actual !== '' ? r.actual : '(empty)';
            const oldHint = detailCode.parentElement.querySelector('.wa-format-hint');
            if (oldHint) oldHint.remove();
            if (r.hint) {
              const hDiv = document.createElement('div');
              hDiv.className = 'wa-format-hint';
              hDiv.textContent = r.hint;
              detailCode.parentElement.appendChild(hDiv);
            }
          }
          if (r.status !== 'AC' && r.status !== 'OK' && !expandedFirstFail) {
            const details = row.querySelector('.testcase-expanded-details');
            if (details) details.style.display = 'block';
            expandedFirstFail = true;
          }
        });
      })
      .catch(function () {
        rows.forEach(function (row) {
          setVerdictPill(row.querySelector('.verdict-pill'), 'ERR');
        });
      })
      .finally(function () {
        runBtn.disabled = false;
        if (submitBtn) submitBtn.disabled = false;
        runBtn.innerHTML = originalHtml;
      });
  }

  /**
   * Submit Solution via form post
   */
  function triggerSubmission() {
    const form = document.getElementById('problem_submit');
    const sourceTextarea = document.getElementById('id_source');
    const submitBtn = document.getElementById('btn-submit-code');

    if (!form || !editorInstance || !sourceTextarea) return;

    const code = editorInstance.getSession().getValue();
    if (!code || code.trim().length === 0) {
      alert(t('emptySource', 'Please enter source code before submitting.'));
      editorInstance.focus();
      return;
    }

    if (code.length > 65536) {
      alert(t('codeLimit', 'Your source code must contain at most 65536 characters.'));
      return;
    }

    sourceTextarea.value = code;

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<i class="fa fa-spinner fa-spin"></i> <span>' + t('submitting', 'Submitting...') + '</span>';
    }

    form.submit();
  }

  /**
   * Load Recent Submissions for Submissions Tab
   */
  function loadRecentSubmissions() {
    const container = document.getElementById('submissions-history-wrap');
    if (!container) return;

    $.get('/api/v2/submissions', { problem: config.problemCode, page: 1 })
      .done(function (data) {
        const subs = data.data && data.data.objects ? data.data.objects : [];
        if (!subs || subs.length === 0) {
          container.innerHTML = '<div class="submissions-empty" style="padding: 24px; text-align: center; color: #6B7280;">' +
            t('noSubmissions', 'No submissions recorded yet.') + '</div>';
          return;
        }

        let html = '<table class="console-subs-table"><thead><tr><th>Verdict</th><th>Language</th><th>Time</th><th>Submission</th></tr></thead><tbody>';
        subs.slice(0, 5).forEach(function (sub) {
          const isAC = sub.result === 'AC';
          const badgeClass = isAC ? 'verdict-ac' : 'verdict-wa';
          html += `<tr>
            <td><span class="verdict-pill ${badgeClass}">${sub.result}</span></td>
            <td>${sub.language || 'Python 3'}</td>
            <td>${sub.time ? sub.time.toFixed(2) + 's' : '—'}</td>
            <td><a href="/submission/${sub.id}" class="sub-link">#${sub.id}</a></td>
          </tr>`;
        });
        html += '</tbody></table>';
        container.innerHTML = html;
      })
      .fail(function () {
        container.innerHTML = '<div class="submissions-empty" style="padding: 24px; text-align: center; color: #6B7280;">' +
          'Sign in to view your recent submissions for this problem.</div>';
      });
  }

  // Initialize on DOM Ready
  $(function () {
    config.problemCode = getProblemCode();
    initSplitPane();
    initAceEditor();
    initLanguageSelector();
    initResetCode();
    initTestcaseConsole();

    // Attach click handler to Run & Submit buttons
    const runBtn = document.getElementById('btn-run-code');
    if (runBtn) runBtn.addEventListener('click', triggerRunCode);

    const submitBtn = document.getElementById('btn-submit-code');
    if (submitBtn && submitBtn.tagName === 'BUTTON') {
      submitBtn.addEventListener('click', triggerSubmission);
    }
  });

})(window, document, window.jQuery || window.$);
