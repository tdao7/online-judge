/**
 * VCODER Design System — Live Contest Workspace Controller
 * Handles Ace editor, editor settings, countdown timer, real sample runner, console tabs, and submission.
 */

(function () {
    'use strict';

    let editor = null;

    document.addEventListener('DOMContentLoaded', function () {
        initContestCountdown();
        initAceEditor();
        initConsoleTabs();
        initClarificationsToggle();
        initBookmarkStar();
    });

    function getCookie(name) {
        const value = '; ' + document.cookie;
        const parts = value.split('; ' + name + '=');
        if (parts.length === 2) return parts.pop().split(';').shift();
        return '';
    }

    function escapeHtml(str) {
        return String(str || '').replace(/[&<>"']/g, function (m) {
            return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[m];
        });
    }

    function isEnLocale() {
        return (document.documentElement.lang || '').toLowerCase().indexOf('en') === 0;
    }

    function activateConsoleTab(tabName) {
        const drawer = document.getElementById('editor-console-drawer');
        if (!drawer) return;
        if (drawer.classList.contains('is-collapsed')) {
            drawer.classList.remove('is-collapsed');
            const toggleBtn = document.getElementById('btn-contest-console-toggle');
            if (toggleBtn) toggleBtn.setAttribute('aria-expanded', 'true');
            if (editor && typeof editor.resize === 'function') {
                setTimeout(function () { editor.resize(); }, 0);
            }
        }
        drawer.querySelectorAll('.console-tab-item').forEach(function (b) {
            b.classList.toggle('active', b.getAttribute('data-tab') === tabName);
        });
        drawer.querySelectorAll('.console-panel').forEach(function (p) {
            const match = p.id === 'panel-' + tabName;
            p.style.display = match ? '' : 'none';
            p.classList.toggle('active', match);
        });
    }

    /**
     * 1. Top Bar Contest Countdown Timer
     */
    function initContestCountdown() {
        const timerEl = document.getElementById('contest-countdown-display');
        if (!timerEl) return;

        const targetTimeStr = timerEl.getAttribute('data-target-time');
        if (!targetTimeStr) return;

        const targetDate = new Date(targetTimeStr).getTime();

        function updateCountdown() {
            const now = new Date().getTime();
            const diff = targetDate - now;

            if (diff <= 0) {
                timerEl.textContent = '00:00:00';
                return;
            }

            const totalHours = Math.floor(diff / (1000 * 60 * 60));
            const mins = Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60));
            const secs = Math.floor((diff % (1000 * 60)) / 1000);

            timerEl.textContent =
                String(totalHours).padStart(2, '0') + ':' +
                String(mins).padStart(2, '0') + ':' +
                String(secs).padStart(2, '0');
        }

        updateCountdown();
        setInterval(updateCountdown, 1000);
    }

    /**
     * 2. Ace Code Editor Setup, Settings & Real Sample Runner
     */
    function initAceEditor() {
        const editorContainer = document.getElementById('contest-ace-editor');
        if (!editorContainer || typeof ace === 'undefined') return;

        if (ace.config && ace.config.set) {
            ace.config.set('basePath', 'https://cdnjs.cloudflare.com/ajax/libs/ace/1.1.3');
            ace.config.set('modePath', 'https://cdnjs.cloudflare.com/ajax/libs/ace/1.1.3');
            ace.config.set('themePath', 'https://cdnjs.cloudflare.com/ajax/libs/ace/1.1.3');
        }

        editor = ace.edit('contest-ace-editor');
        const savedTheme = localStorage.getItem('vcoder_contest_editor_theme') || 'ace/theme/github';
        const savedFont = parseInt(localStorage.getItem('vcoder_contest_editor_fontsize') || '14', 10) || 14;
        editor.setTheme(savedTheme);
        editor.setFontSize(savedFont);
        editor.setShowPrintMargin(false);
        editor.session.setTabSize(4);
        editor.session.setUseSoftTabs(true);

        initEditorSettingsMenu(savedTheme, savedFont);

        const langSelect = document.getElementById('contest-language-select');
        const langInput = document.getElementById('form-language-input');
        const sourceTextarea = document.getElementById('form-source-textarea');
        const submitBtn = document.getElementById('btn-contest-submit');
        const submitForm = document.getElementById('contest-submit-form');
        const runBtn = document.getElementById('btn-contest-run');

        const cTemplate = `#include <stdio.h>

int main() {
    return 0;
}`;
        const cppTemplate = `#include <bits/stdc++.h>
using namespace std;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    return 0;
}`;
        const pyTemplate = `import sys

def main():
    data = sys.stdin.read().split()
    if not data:
        return

if __name__ == '__main__':
    main()`;
        const javaTemplate = `import java.util.*;
import java.io.*;

public class Main {
    public static void main(String[] args) throws Exception {
        BufferedReader br = new BufferedReader(new InputStreamReader(System.in));
    }
}`;
        const starterTemplates = {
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
            'c_cpp': cppTemplate,
            'python': pyTemplate,
            'PY2': pyTemplate,
            'PY3': pyTemplate,
            'PYPY': pyTemplate,
            'PYPY3': pyTemplate,
            'java': javaTemplate,
            'JAVA': javaTemplate,
            'JAVA8': javaTemplate,
            'KOTLIN': `import java.io.BufferedReader
import java.io.InputStreamReader

fun main() {
    val br = BufferedReader(InputStreamReader(System.\`in\`))
}`,
            'SCALA': `import scala.io.StdIn

object Main {
  def main(args: Array[String]): Unit = {
  }
}`,
            'GROOVY': `def input = System.in.newReader()`,
            'PAS': `program Main;
begin
  { Enter your code here }
end.`,
            'GO': `package main

import (
\t"bufio"
\t"fmt"
\t"os"
)

func main() {
\tin := bufio.NewReader(os.Stdin)
\t_ = in
\tfmt.Print("")
}`,
            'RUST': `use std::io::{self, Read};

fn main() {
    let mut input = String::new();
    let _ = io::stdin().read_to_string(&mut input);
}`,
            'ZIG': `const std = @import("std");

pub fn main() !void {
    const stdout = std.io.getStdOut().writer();
    try stdout.print("", .{});
}`,
            'SWIFT': `import Foundation

while let line = readLine() {
    print(line)
}`,
            'DART': `import 'dart:io';

void main() {
  final input = stdin.readLineSync();
  if (input != null) {
    print(input);
  }
}`,
            'MONOCS': `using System;

public class Program {
    public static void Main() {
    }
}`,
            'MONOFS': `open System

[<EntryPoint>]
let main argv =
    0`,
            'MONOVB': `Imports System

Module Program
    Sub Main()
    End Sub
End Module`,
            'NODEJS': `'use strict';
const fs = require('fs');
const input = fs.readFileSync(0, 'utf8').trim().split(/\\s+/);`,
            'V8JS': `const line = gets();
if (line !== null) {
    print(line);
}`,
            'javascript': `'use strict';
const fs = require('fs');
const input = fs.readFileSync(0, 'utf8').trim().split(/\\s+/);`,
            'COFFEE': `fs = require "fs"
input = fs.readFileSync(0, "utf8").trim()`,
            'PHP': `<?php
$line = trim(fgets(STDIN));
echo $line . "\\n";`,
            'RUBY': `input = $stdin.read.split`,
            'RUBY18': `input = $stdin.read.split`,
            'PERL': `use strict;
use warnings;

while (<STDIN>) {
    print;
}`,
            'LUA': `local line = io.read("*l")
if line then
    print(line)
end`,
            'HASK': `main :: IO ()
main = do
    input <- getContents
    putStr input`,
            'OCAML': `let () =
  try
    while true do
      print_endline (read_line ())
    done
  with End_of_file -> ()`,
            'RKT': `#lang racket
(let ([line (read-line)])
  (unless (eof-object? line)
    (displayln line)))`,
            'SCM': `(display "")
(newline)`,
            'SBCL': `(let ((line (read-line *standard-input* nil)))
  (when line
    (write-line line)))`,
            'PRO': `:- initialization(main).
main :-
    halt.`,
            'F95': `program main
    implicit none
end program main`,
            'ADA': `with Ada.Text_IO; use Ada.Text_IO;

procedure Main is
begin
    null;
end Main;`,
            'D': `import std.stdio;

void main() {
}`,
            'CBL': `       IDENTIFICATION DIVISION.
       PROGRAM-ID. MAIN.
       PROCEDURE DIVISION.
           STOP RUN.`,
            'FORTH': `bye`,
            'TCL': `gets stdin line
puts $line`,
            'PIKE': `int main() {
    return 0;
}`,
            'AWK': `{
    print $0
}`,
            'SED': `s/^//`,
            'BASH': `#!/usr/bin/env bash
read -r line
echo "$line"`,
            'BF': `,[.,]`,
            'ICK': `PLEASE GIVE UP`,
            'ALGL68': `BEGIN
  SKIP
END`,
            'GAS32': `.intel_syntax noprefix
.text
.global _start

_start:
    mov eax, 1
    xor ebx, ebx
    int 0x80`,
            'GAS64': `.intel_syntax noprefix
.text
.global _start

_start:
    mov rax, 60
    xor rdi, rdi
    syscall`,
            'GASARM': `.text
.global _start

_start:
    mov r7, #1
    mov r0, #0
    swi #0`,
            'NASM': `section .text
global _start

_start:
    mov eax, 1
    xor ebx, ebx
    int 0x80`,
            'NASM64': `section .text
global _start

_start:
    mov rax, 60
    xor rdi, rdi
    syscall`,
            'LEAN4': `def main : IO Unit :=
  pure ()`,
            'LLC': `define i32 @main() {
  ret i32 0
}`,
            'OBJC': `#import <Foundation/Foundation.h>

int main(int argc, const char * argv[]) {
    @autoreleasepool {
    }
    return 0;
}`,
            'TUR': `% Enter your Turing code here`,
            'TEXT': ``
        };

        function getStorageKey(opt) {
            return 'contest_code_' + window.location.pathname + '_' + window.location.search + '_' + (opt ? opt.value : 'default');
        }

        function updateEditorMode() {
            if (!langSelect) return;
            const selectedOpt = langSelect.options[langSelect.selectedIndex];
            const aceMode = selectedOpt ? (selectedOpt.getAttribute('data-ace') || 'python') : 'python';
            editor.session.setMode('ace/mode/' + aceMode);

            if (langInput && selectedOpt) {
                langInput.value = selectedOpt.value;
            }

            const saved = localStorage.getItem(getStorageKey(selectedOpt));
            if (saved) {
                editor.setValue(saved, -1);
            } else {
                const langKey = selectedOpt ? (selectedOpt.getAttribute('data-key') || '').toUpperCase() : '';
                const template = Object.prototype.hasOwnProperty.call(starterTemplates, langKey)
                    ? starterTemplates[langKey]
                    : (Object.prototype.hasOwnProperty.call(starterTemplates, aceMode) ? starterTemplates[aceMode] : starterTemplates['c_cpp']);
                editor.setValue(template, -1);
            }
        }

        if (langSelect) {
            updateEditorMode();
            langSelect.addEventListener('change', updateEditorMode);
        }

        editor.on('change', function () {
            if (!langSelect) return;
            const selectedOpt = langSelect.options[langSelect.selectedIndex];
            localStorage.setItem(getStorageKey(selectedOpt), editor.getValue());
        });

        window.addEventListener('resize', function () {
            if (editor && typeof editor.resize === 'function') {
                editor.resize();
            }
        });

        if (typeof ResizeObserver !== 'undefined' && editorContainer.parentElement) {
            const ro = new ResizeObserver(function () {
                if (editor && typeof editor.resize === 'function') {
                    editor.resize();
                }
            });
            ro.observe(editorContainer.parentElement);
        }

        async function doRunCode() {
            if (!editor || !runBtn) return;
            const runUrl = runBtn.getAttribute('data-run-url');
            if (!runUrl) return;

            const code = editor.getValue();
            if (!code.trim()) {
                activateConsoleTab('output');
                const outPre = document.getElementById('contest-output-pre');
                if (outPre) outPre.textContent = isEnLocale() ? 'Please write code before running.' : 'Vui lòng nhập code trước khi chạy thử.';
                return;
            }

            const selectedOpt = langSelect && langSelect.options[langSelect.selectedIndex];
            const langId = selectedOpt ? selectedOpt.value : (langInput ? langInput.value : '');

            const cards = Array.from(document.querySelectorAll('.contest-test-card'));
            const testcases = cards.map(function (card) {
                const inpEl = card.querySelector('.contest-sample-input');
                const expEl = card.querySelector('.contest-sample-expected');
                return {
                    input: inpEl ? inpEl.value : '',
                    expected: expEl ? expEl.value : ''
                };
            });

            const csrfInput = document.querySelector('#contest-submit-form input[name="csrfmiddlewaretoken"]');
            const csrfToken = (csrfInput && csrfInput.value) || getCookie('csrftoken');
            const outPre = document.getElementById('contest-output-pre');
            const origHtml = runBtn.innerHTML;

            runBtn.disabled = true;
            runBtn.innerHTML = '<i class="fa fa-spinner fa-spin"></i> <span>' + (isEnLocale() ? 'Running...' : 'Đang chạy...') + '</span>';

            cards.forEach(function (card) {
                const idx = card.getAttribute('data-sample-idx');
                const badge = card.querySelector('[data-sample-verdict="' + idx + '"]');
                if (badge) {
                    badge.className = 'test-verdict-badge verdict-running';
                    badge.textContent = '...';
                }
            });

            try {
                const resp = await fetch(runUrl, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': csrfToken
                    },
                    body: JSON.stringify({
                        language: langId,
                        source: code,
                        testcases: testcases
                    })
                });
                const data = await resp.json().catch(function () { return {}; });

                if (!resp.ok || data.error) {
                    if (outPre) outPre.textContent = data.error || ('HTTP ' + resp.status);
                    activateConsoleTab('output');
                    cards.forEach(function (card) {
                        const idx = card.getAttribute('data-sample-idx');
                        const badge = card.querySelector('[data-sample-verdict="' + idx + '"]');
                        if (badge) {
                            badge.className = 'test-verdict-badge verdict-idle';
                            badge.textContent = isEnLocale() ? 'Ready' : 'Chưa chạy';
                        }
                    });
                    return;
                }

                if (data.compile_error) {
                    if (outPre) outPre.textContent = '[Compile Error]\n' + data.compile_error;
                    activateConsoleTab('output');
                    cards.forEach(function (card) {
                        const idx = card.getAttribute('data-sample-idx');
                        const badge = card.querySelector('[data-sample-verdict="' + idx + '"]');
                        if (badge) {
                            badge.className = 'test-verdict-badge verdict-wa';
                            badge.textContent = 'CE';
                        }
                    });
                    return;
                }

                const results = data.results || [];
                const logLines = [];
                results.forEach(function (res, i) {
                    const status = res.status || 'OK';
                    const cls = (status === 'AC' || status === 'OK') ? 'verdict-ac' : (status === 'WA' ? 'verdict-wa' : 'verdict-warn');
                    const card = document.querySelector('.contest-test-card[data-sample-idx="' + i + '"]');
                    if (card) {
                        const badge = card.querySelector('[data-sample-verdict="' + i + '"]');
                        const timeEl = card.querySelector('[data-sample-time="' + i + '"]');
                        const actEl = card.querySelector('[data-sample-actual="' + i + '"]');
                        if (badge) {
                            badge.className = 'test-verdict-badge ' + cls;
                            badge.textContent = status;
                        }
                        if (timeEl) {
                            timeEl.textContent = (typeof res.time_ms === 'number' ? res.time_ms : 0) + ' ms';
                        }
                        if (actEl) {
                            actEl.style.display = 'block';
                            actEl.innerHTML = '<strong>Output:</strong> <code>' + escapeHtml((res.actual || '(empty)').slice(0, 400)) + '</code>';
                        }
                    }
                    logLines.push('Test #' + (i + 1) + ': ' + status + ' (' + (res.time_ms || 0) + ' ms)');
                    if (res.input) logLines.push('  Input: ' + res.input.trim());
                    logLines.push('  Output: ' + (res.actual || '').trim());
                    if (res.expected) logLines.push('  Expected: ' + res.expected.trim());
                });

                if (outPre) outPre.textContent = logLines.join('\n') || 'Done.';
                if (data.used_judge_samples) {
                    activateConsoleTab('output');
                } else {
                    activateConsoleTab('testcases');
                }
            } catch (err) {
                if (outPre) outPre.textContent = (isEnLocale() ? 'Run failed: ' : 'Lỗi chạy thử: ') + (err && err.message ? err.message : String(err));
                activateConsoleTab('output');
            } finally {
                runBtn.disabled = false;
                runBtn.innerHTML = origHtml;
            }
        }

        function doSubmit() {
            if (!editor || !submitForm) return;
            const code = editor.getValue().trim();
            if (!code) {
                activateConsoleTab('output');
                const outPre = document.getElementById('contest-output-pre');
                if (outPre) outPre.textContent = isEnLocale() ? 'Please write code before submitting.' : 'Vui lòng nhập code trước khi nộp.';
                return;
            }
            if (langSelect && langInput && langSelect.options[langSelect.selectedIndex]) {
                langInput.value = langSelect.options[langSelect.selectedIndex].value;
            }
            if (sourceTextarea) {
                sourceTextarea.value = code;
            }
            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.innerHTML = '<i class="fa fa-spinner fa-spin"></i> <span>' + (isEnLocale() ? 'Submitting...' : 'Đang nộp...') + '</span>';
            }
            submitForm.submit();
        }

        if (runBtn) {
            runBtn.addEventListener('click', doRunCode);
        }
        if (submitBtn) {
            submitBtn.addEventListener('click', doSubmit);
        }

        editor.commands.addCommand({
            name: 'runSampleCode',
            bindKey: { win: 'Ctrl-Shift-Enter', mac: 'Command-Shift-Enter' },
            exec: function () { doRunCode(); }
        });

        editor.commands.addCommand({
            name: 'submitCode',
            bindKey: { win: 'Ctrl-Enter', mac: 'Command-Enter' },
            exec: function () { doSubmit(); }
        });
    }

    function initEditorSettingsMenu(initialTheme, initialFont) {
        const btn = document.getElementById('btn-editor-settings');
        const menu = document.getElementById('contest-editor-settings-menu');
        const fontSelect = document.getElementById('contest-editor-fontsize');
        const themeSelect = document.getElementById('contest-editor-theme');
        if (!btn || !menu) return;

        if (fontSelect) fontSelect.value = String(initialFont || 14);
        if (themeSelect) themeSelect.value = initialTheme || 'ace/theme/github';

        btn.addEventListener('click', function (e) {
            e.stopPropagation();
            menu.style.display = menu.style.display === 'none' || !menu.style.display ? 'flex' : 'none';
        });

        document.addEventListener('click', function (e) {
            if (!menu.contains(e.target) && !btn.contains(e.target)) {
                menu.style.display = 'none';
            }
        });

        if (fontSelect) {
            fontSelect.addEventListener('change', function () {
                const sz = parseInt(this.value, 10) || 14;
                if (editor) editor.setFontSize(sz);
                localStorage.setItem('vcoder_contest_editor_fontsize', String(sz));
            });
        }

        if (themeSelect) {
            themeSelect.addEventListener('change', function () {
                const th = this.value || 'ace/theme/github';
                if (editor) editor.setTheme(th);
                localStorage.setItem('vcoder_contest_editor_theme', th);
            });
        }
    }

    /**
     * 3. Console Tabs Switching
     */
    function initConsoleTabs() {
        const drawer = document.getElementById('editor-console-drawer');
        if (!drawer) return;

        drawer.querySelectorAll('.console-tab-item').forEach(function (btn) {
            btn.addEventListener('click', function () {
                activateConsoleTab(this.getAttribute('data-tab'));
            });
        });

        const toggleBtn = document.getElementById('btn-contest-console-toggle');
        if (toggleBtn) {
            toggleBtn.addEventListener('click', function () {
                const collapsed = drawer.classList.toggle('is-collapsed');
                toggleBtn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
                if (editor && typeof editor.resize === 'function') {
                    setTimeout(function () { editor.resize(); }, 0);
                }
            });
        }
    }

    /**
     * 4. Clarifications & Discussion Panel Toggle
     */
    function initClarificationsToggle() {
        const btnClarifications = document.getElementById('btn-tab-clarifications');
        const btnProblems = document.getElementById('btn-tab-problems');
        const panel = document.getElementById('contest-clarifications-panel');
        const workspaceMain = document.getElementById('contest-workspace-main');
        const btnClose = document.getElementById('btn-close-clarifications');

        if (!btnClarifications || !panel) return;

        btnClarifications.addEventListener('click', function () {
            panel.style.display = '';
            if (workspaceMain) workspaceMain.style.display = 'none';
            btnClarifications.classList.add('active');
            if (btnProblems) btnProblems.classList.remove('active');
        });

        function showWorkspace() {
            panel.style.display = 'none';
            if (workspaceMain) workspaceMain.style.display = '';
            if (btnProblems) btnProblems.classList.add('active');
            btnClarifications.classList.remove('active');
            if (editor && typeof editor.resize === 'function') {
                setTimeout(function () { editor.resize(); }, 0);
            }
        }

        if (btnProblems) btnProblems.addEventListener('click', showWorkspace);
        if (btnClose) btnClose.addEventListener('click', showWorkspace);
    }

    /**
     * 5. Problem Bookmark Star Button
     */
    function initBookmarkStar() {
        const starBtn = document.getElementById('btn-star-bookmark');
        if (!starBtn) return;

        const storageKey = 'contest_bookmark_' + window.location.pathname + window.location.search;
        if (localStorage.getItem(storageKey) === 'true') {
            starBtn.classList.add('bookmarked');
            const icon = starBtn.querySelector('i');
            if (icon) {
                icon.classList.remove('fa-star-o');
                icon.classList.add('fa-star');
            }
        }

        starBtn.addEventListener('click', function () {
            const isBookmarked = this.classList.toggle('bookmarked');
            localStorage.setItem(storageKey, isBookmarked ? 'true' : 'false');
            const icon = this.querySelector('i');
            if (icon) {
                icon.classList.toggle('fa-star-o', !isBookmarked);
                icon.classList.toggle('fa-star', isBookmarked);
            }
        });
    }
})();
