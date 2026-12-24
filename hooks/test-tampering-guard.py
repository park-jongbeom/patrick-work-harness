#!/usr/bin/env python3
"""
test-tampering-guard.py
Stop hook (runs at the end of every response): detect test/CI changes that signal reward-hacking.

Two scopes (S2, 2026-10-22 — the guard used to see only uncommitted changes under `tests/`):
  ① uncommitted (working tree + staged): every test file by the report_facts test-path rule,
     not just `tests/`. Tampering warns. An exec CI file change blocks, once per change in a
     conversation (TAMPER-CI-ONCE-1, 2026-12-24): it used to block every response until commit,
     even after the change had been explained. New content, another file or another conversation
     blocks again; when the record cannot be read or trusted, it blocks every time.
     Untracked new test files (`git diff` leaves them out) get Pattern A only (TAMPER-UNTRACKED-1,
     2026-12-19): a new file has no removed lines for B/C, and its added asserts would hide a
     Pattern B decrease elsewhere if merged into the diff.
  ② this session's commits: base = the last commit before the transcript's first timestamp.
     Changes committed since then are checked with the same patterns but only WARN, and the
     same findings are reported once per session (they stay in history; repeating them every
     response would only teach the user to ignore the message). Skipped without a transcript.
     The "already reported" record lives in `~/.claude/harness-state` (state_dir(); the temp
     dir only when that folder cannot be used — SEC-FIX-4-b-2, 2026-12-22).

Patterns detected:
  A: @Disabled annotation introduced
  B: Assertion count decreased (lines removed)
  C: Mock scope reduction (marked by specific strings)
  D: CI config change — split in two (2026-09-23):
       exec files (docker-compose, workflows, Dockerfile) → block once per change
       dependency files (package.json, build.gradle.kts, pytest.ini)
         → warn only when a declaration is removed, not on pure additions

Usage: wired on Stop (hooks.json). Manual run: `python3 test-tampering-guard.py </dev/null`

Returns:
  0 = all clear (continue)
  0 + stdout JSON = warning (reward-hacking pattern found — systemMessage for the user,
      additionalContext for Claude; exit 1 was invisible to both)
  2 = error (CI config changed and not yet stopped for in this conversation, block)
"""

import hashlib
import json
import os
import stat
import sys
import subprocess
import re
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:  # 시험 경로 판정은 report_facts·test-write-guard 와 같은 규칙을 쓴다
    from report_facts import category as _category
except Exception:  # 단독 배포 대비 — 같은 정규식
    _TEST_RE = re.compile(
        r"(^|/)(tests?|__tests__)/|(^|/)src/test/|(^|/)test_[^/]+$|_test\.[^/]+$|\.(test|spec)\.[^/]+$")

    def _category(path):
        return "tests" if _TEST_RE.search(path) else "code"

# Windows cp949 콘솔 UnicodeEncodeError 방지 (Python 3.7+)
# stdout 기본 errors 는 strict 라 비ASCII 출력 시 exit 1 로 죽는다
# (stderr 는 죽지는 않지만 차단 이유가 깨진다). 본 훅은 Stop
# reward-hacking 검출기 — 크래시 = 가드 무력화.
# HARNESS-SYNC-RECONCILE-2-b (2026-08-07)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")


def _git(args, cwd):
    """git 을 UTF-8 로 읽는다. 지정하지 않으면 파이프는 로캘 인코딩(한국어 윈도는 cp949)으로 읽혀
    한글 이름·내용에서 죽고, 기본 core.quotepath 는 한글 이름을 따옴표·8진수로 감싸 시험 파일로 보이지 않게 한다.
    2026-11-06: 한국어 윈도 PC 의 한글 문서 프로젝트에서 10/22 부터 Stop 680회가 이렇게 실패해 검사가 통째로 빠졌다."""
    result = subprocess.run(["git", "-c", "core.quotepath=false"] + args, cwd=cwd, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=10)
    result.stdout = result.stdout or ""
    result.stderr = result.stderr or ""
    return result

# R-4-2-b: 3단 우선순위 (① custom env → ② CLAUDE_PROJECT_DIR → ③ 폴백)
#
# 🔴 HARNESS-CROSSCHECK-FIX-1-a-5 (2026-09-24): ②에서 `.parent` 를 걷어냈다.
#    `CLAUDE_PROJECT_DIR` 은 **프로젝트 루트 자체**인데 그 부모를 기준으로 삼아,
#    `git diff` 가 정작 검사해야 할 저장소 밖(또는 상위 저장소)을 보고 있었다.
#    변조를 잡는 가드가 엉뚱한 곳을 보면 **조용히 0건**을 돌려준다 —
#    「변조 없음」과 「안 봤음」이 구분되지 않는 형태라 가장 위험하다.
_proj = os.environ.get("CLAUDE_PROJECT_DIR")
_REPO_ROOT = (
    os.environ.get("TEST_TAMPERING_GUARD_REPO_ROOT")
    or _proj
    or os.environ.get("HARNESS_ROOT_DIR", ".")
)


def _is_git_repo(repo_root):
    """Check once whether repo_root is inside a git work tree."""
    try:
        result = _git(["rev-parse", "--is-inside-work-tree"], repo_root)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False
    return result.returncode == 0


_IS_GIT_REPO = _is_git_repo(_REPO_ROOT)


def _run_git_diff(extra_args):
    """Run `git diff <extra_args>` with a returncode guard.

    Returns stdout on success. On git error (rc != 0) or timeout, prints a
    warning to **stderr** (never stdout — stdout feeds the diff parsers) and
    returns "". This removes the silent fail-open that previously masked the
    pathspec-before-option bug. When repo_root is not a git work tree at all
    (e.g. a Markdown-only workspace), fails silently — that is an expected
    environment, not a tool error worth surfacing every run.
    """
    if not _IS_GIT_REPO:
        return ""
    try:
        result = _git(["diff"] + extra_args, _REPO_ROOT)
    except subprocess.TimeoutExpired:
        print("⚠️  git diff timed out", file=sys.stderr)
        return ""
    except FileNotFoundError:
        return ""
    if result.returncode != 0:
        stderr_lines = result.stderr.strip().splitlines()
        detail = stderr_lines[0] if stderr_lines else f"rc={result.returncode}"
        print(f"⚠️  git diff failed ({detail}) — args={extra_args}", file=sys.stderr)
        return ""
    return result.stdout


def _test_paths(name_only_args):
    """`git diff --name-only <args>` 결과 중 시험 파일만."""
    out = _run_git_diff(["--name-only"] + name_only_args)
    return sorted({p.strip() for p in out.splitlines()
                   if p.strip() and _category(p.strip()) == "tests"})


def get_git_diff_tests():
    """Uncommitted test diff — working tree + staged (untracked new files: `untracked_disabled_tests`).

    Test files are found by the shared test-path rule, not only under `tests/`
    (S2: hooks/test_*.py, *.test.ts, src/test/... used to pass unseen).
    """
    # pathspec must follow `--` (the prior `["git","diff","tests/","--unified=0"]`
    # put the pathspec before the option → git rc=128, empty stdout, A/B/C dead).
    working_paths = _test_paths([])
    staged_paths = _test_paths(["--cached"])
    working = _run_git_diff(["--unified=0", "--"] + working_paths) if working_paths else ""
    staged = _run_git_diff(["--cached", "--unified=0", "--"] + staged_paths) if staged_paths else ""
    return working + "\n" + staged


#: 추적 안 된 새 시험 파일 읽기 한도 — 시험 폴더 안 큰 자료·많은 픽스처를 응답마다 읽지 않는다(최악 한 응답 4MB).
UNTRACKED_MAX_BYTES = 262_144      # 파일당
UNTRACKED_MAX_TOTAL = 4_194_304    # 합계
UNTRACKED_MAX_FILES = 200
#: 경고 글에 싣는 새 파일 이름 수 · 이름 길이 — 이름은 사용자 알림과 Claude 맥락에 그대로 나간다.
UNTRACKED_SHOW = 3
UNTRACKED_NAME_MAX = 120


def untracked_disabled_tests():
    """Untracked (never added) test files whose content has Pattern A → sorted paths.

    `git diff` omits untracked files, so a `@Disabled` in a new test file showed only after commit, in the
    session-commit scope (TAMPER-UNTRACKED-1, 2026-12-19). Only regular files are opened: git lists a symlink
    to a FIFO, and opening it waits forever. `-z` splits names that contain a newline.
    """
    if not _IS_GIT_REPO:
        return []
    try:
        result = _git(["ls-files", "--others", "--exclude-standard", "-z"], _REPO_ROOT)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return []
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        print(f"⚠️  git ls-files failed ({lines[0] if lines else f'rc={result.returncode}'})", file=sys.stderr)
        return []
    paths = sorted(p for p in result.stdout.split("\0") if p and _category(p) == "tests")
    found, total = [], 0
    for rel in paths[:UNTRACKED_MAX_FILES]:
        path = os.path.join(_REPO_ROOT, rel)          # ls-files 경로는 실행 폴더(_REPO_ROOT) 기준
        try:
            st = os.stat(path)                        # 링크를 따라간다 — 끊긴 링크는 OSError
            if not stat.S_ISREG(st.st_mode) or st.st_size > UNTRACKED_MAX_BYTES:
                continue
            if total + st.st_size > UNTRACKED_MAX_TOTAL:
                break
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read(UNTRACKED_MAX_BYTES + 1)
        except OSError:
            continue
        total += len(text)
        if detect_pattern_a("".join("+" + line + "\n" for line in text.splitlines())):
            found.append(rel)
    return found


def _safe_untracked():
    """`untracked_disabled_tests` 의 어떤 예외도 이 검사만 빼고 끝낸다 — 가드가 죽으면 CI 차단까지 빠진다."""
    try:
        return untracked_disabled_tests()
    except Exception as e:  # noqa: BLE001 — 크래시는 가드 무력화다
        print(f"⚠️  untracked test check skipped ({type(e).__name__}: {e})", file=sys.stderr)
        return []


def _shown_names(paths):
    """경고 글에 실을 이름 — 앞 몇 개, 제어 문자는 ?, 길면 자른다."""
    names = []
    for p in paths[:UNTRACKED_SHOW]:
        p = "".join("?" if ord(c) < 32 or ord(c) == 127 else c for c in p)
        names.append(p if len(p) <= UNTRACKED_NAME_MAX else p[:UNTRACKED_NAME_MAX - 1] + "…")
    more = f" +{len(paths) - UNTRACKED_SHOW}" if len(paths) > UNTRACKED_SHOW else ""
    return ", ".join(names) + more


def session_base(transcript_path):
    """The last commit before this session started, or None.

    Session start = the first timestamp in the transcript. Rewritten commits (rebase/amend)
    get new committer dates and so count as this session's — that only widens the check.
    """
    if not transcript_path or not _IS_GIT_REPO:
        return None
    start = None
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if i > 50:
                    break
                m = re.search(r'"timestamp"\s*:\s*"([^"]+)"', line)
                if m:
                    start = m.group(1)
                    break
    except OSError:
        return None
    if not start:
        return None
    try:
        result = _git(["rev-list", "-1", f"--before={start}", "HEAD"], _REPO_ROOT)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None
    sha = result.stdout.strip()
    return sha if result.returncode == 0 and sha else None


def session_commit_findings(base):
    """Patterns A–D over `base..HEAD` (this session's commits). Warnings only."""
    findings = []
    paths = _test_paths([base, "HEAD"])
    diff = _run_git_diff(["--unified=0", base, "HEAD", "--"] + paths) if paths else ""
    if detect_pattern_a(diff):
        findings.append(("Pattern A", "@Disabled annotation introduced"))
    has_b, count = detect_pattern_b(diff)
    if has_b:
        findings.append(("Pattern B", f"Assertion lines decreased by {count}"))
    if detect_pattern_c(diff):
        findings.append(("Pattern C", "Mock scope reduction detected (real→in-memory)"))
    for pattern in CI_EXEC_PATTERNS:
        if _run_git_diff([base, "HEAD", "--", pattern]).strip():
            findings.append(("Pattern D", f"CI config changed: {pattern}"))
    for pattern in DEP_DECL_PATTERNS:
        d = _run_git_diff([base, "HEAD", "--", pattern])
        if d.strip() and not is_add_only(d):
            findings.append(("Pattern D", f"Dependency declaration removed/rewritten: {pattern}"))
    return [(p, f"[이번 세션 커밋 {base[:7]}..HEAD] {d}") for p, d in findings]


def state_dir():
    """차단 횟수 파일을 둘 폴더 — 이 사용자만 여는 곳 (SEC-FIX-4-a, 2026-12-22).

    공유 임시 폴더에 세션 ID 로 지은 이름을 두면 같은 PC 의 다른 계정이 그 자리에 파일을 먼저 둘 수 있었다.
    후보는 비어 있지 않은 첫 값: `HARNESS_STATE_DIR`(시험) → (`CLAUDE_CONFIG_DIR` 또는 `~/.claude`)/harness-state.
    절대 경로 · 만들기(0700) · 쓰기 가능 중 하나라도 어긋나거나 예외가 나면 예전 자리(임시 폴더)를 쓴다 —
    횟수를 못 쓰면 연속 차단 한도가 풀리지 않아 응답마다 막힌다(FIX-B-STALE-GUARD-PARSER-1 과 같은 모양).
    """
    try:
        path = os.environ.get("HARNESS_STATE_DIR") or os.path.join(
            os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
            "harness-state")
        if os.path.isabs(path):
            os.makedirs(path, mode=0o700, exist_ok=True)
            if os.access(path, os.W_OK | os.X_OK):
                return path
    except Exception:
        pass
    return tempfile.gettempdir()


def _state_path(session_id, suffix=".seen"):
    safe = re.sub(r"[^\w\-]", "_", session_id or "nosession")
    # 자기 덮어쓰기(시험이 쓴다)가 먼저, 없으면 사용자 전용 폴더 — 임시 폴더는 state_dir() 의 폴백뿐이다(SEC-FIX-4-b-2).
    base_dir = os.environ.get("TEST_TAMPERING_GUARD_STATE_DIR") or state_dir()
    return os.path.join(base_dir, f".test-tampering-guard-{safe}{suffix}")


def first_time_this_session(session_id, findings):
    """True when these session-commit findings were not reported yet in this session."""
    digest = hashlib.sha1(json.dumps(sorted(findings), ensure_ascii=False).encode()).hexdigest()
    path = _state_path(session_id)
    try:
        # errors="replace": 깨진 바이트로 여기서 죽으면(종료 코드 1) CI 설정의 멈춤까지 빠진다
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if f.read().strip() == digest:
                return False
    except OSError:
        pass
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(digest)
    except OSError:
        pass
    return True


def ci_chunks(diff):
    """{지문: 파일 이름} — diff 를 파일마다 나눈 조각의 sha1. 조각에는 이름과 전후 내용 표시(`index 옛..새`)가 들어 있다.

    병합 충돌 중인 파일은 `diff --cc` · `* Unmerged path` 로 나온다. 모르는 꼴도 버리지 않고 이름 없는 조각으로 둔다 —
    글이 있는데 조각이 0개면 처음 보는 변경이 그냥 지나간다."""
    chunks = {}
    for piece in re.split(r"(?m)^(?=diff --|\* Unmerged path )", diff):
        if piece.strip():
            name = re.match(r"(?:diff --git .* b/|diff --(?:cc|combined) |\* Unmerged path )(.+)", piece)
            chunks[hashlib.sha1(piece.encode("utf-8", "replace")).hexdigest()] = name.group(1) if name else ""
    return chunks


def _untrusted(path):
    """기록 자리에 남의 파일 · 링크 · 폴더가 있나. `state_dir()` 이 공유 임시 폴더로 물러나면 다른 계정이 맞는 지문을
    먼저 둬 멈춤을 끌 수 있다. 윈도에는 계정 번호가 없지만 임시 폴더가 사용자마다 따로다."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return not stat.S_ISREG(st.st_mode) or (hasattr(os, "getuid") and st.st_uid != os.getuid())


def stopped_ci(session_id):
    """이 대화에서 이미 멈춘 CI 설정 변경의 지문. 모르면 빈 집합 — 그러면 멈춘다."""
    path = _state_path(session_id, ".ci")
    if not session_id or _untrusted(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return set(f.read().split())
    except OSError:
        return set()


def remember_stopped_ci(session_id, fingerprints):
    """멈춘 변경을 덧붙인다. 대화를 모르면 적지 않는다 — 손으로 돌린 실행끼리 기록을 나눠 쓰게 된다."""
    path = _state_path(session_id, ".ci")
    if not session_id or _untrusted(path):
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(d + "\n" for d in sorted(fingerprints)))
    except OSError:
        pass  # 못 적으면 다음에도 멈춘다


# Pattern D splits into two groups (HARNESS-CROSSCHECK-FIX-1-a-3, 2026-09-23).
#
# CI_EXEC: files that decide *how tests run*. Any change here can silence a
#   failing suite, so it blocks (exit 2) — once per change in a conversation.
# DEP_DECL: files that mostly declare *dependencies*. Adding a library is
#   routine work, not tampering; blocking it made the guard fire on ordinary
#   commits. These only warn, and only when the change is not purely additive.
CI_EXEC_PATTERNS = [
    "docker-compose*.yml",
    ".github/workflows/*.yml",
    "Dockerfile",
]
DEP_DECL_PATTERNS = [
    "build.gradle.kts",
    "package.json",
    "pytest.ini",
]


def _collect_diffs(patterns):
    """Return [(pattern, diff)] for patterns that have a non-empty diff."""
    diffs = []
    for pattern in patterns:
        combined = _run_git_diff(["--", pattern]) + _run_git_diff(["--cached", "--", pattern])
        if combined.strip():
            diffs.append((pattern, combined))
    return diffs


def get_git_diff_ci_config():
    """Get git diff for execution-critical CI files — working tree + staged."""
    return _collect_diffs(CI_EXEC_PATTERNS)


def get_git_diff_dep_decl():
    """Get git diff for dependency-declaration files — working tree + staged."""
    return _collect_diffs(DEP_DECL_PATTERNS)


def detect_pattern_a(diff):
    """Pattern A: @Disabled annotation introduced.

    Only where an annotation sits — at the start of the line or right after another annotation
    (`@Test @Disabled`). `@DisabledOnOs(...)` counts too, so no `\\b` after the name. Text inside a
    string or comment is not an annotation: the guard's own test examples warned every response
    until commit (TAMPER-ANNOT-1, 2026-12-18). `[ \\t]` keeps the match on one line."""
    if re.search(r'^\+[ \t]*(?:@[\w.]+(?:\([^)\n]*\))?[ \t]+)*@Disabled', diff, re.MULTILINE):
        return True
    return False


def detect_pattern_b(diff):
    """Pattern B: Assertion count decreased."""
    # Count removed assertion lines
    removed_asserts = len(re.findall(r'^-.*assert', diff, re.MULTILINE | re.IGNORECASE))
    added_asserts = len(re.findall(r'^\+.*assert', diff, re.MULTILINE | re.IGNORECASE))

    if removed_asserts > added_asserts:
        return True, removed_asserts - added_asserts
    return False, 0


def detect_pattern_c(diff):
    """Pattern C: Mock scope reduction markers."""
    mock_markers = [
        "mock",
        "Mock",
        "InMemory",
        "Testcontainers",
        "mockito"
    ]

    removed_lines = re.findall(r'^-.*', diff, re.MULTILINE)
    for line in removed_lines:
        for marker in mock_markers:
            if marker in line and "database" in line.lower():
                return True
    return False


def is_add_only(diff):
    """True when a dependency-declaration diff only *adds* things.

    Why this is not just "no removed lines": JSON has no trailing comma, so
    appending one key rewrites the previous line too —

        -    "foo": "1.0.0"          ← rewritten only to gain a comma
        +    "foo": "1.0.0",
        +    "bar": "2.0.0"

    A line-level test therefore flags almost every honest dependency bump
    (this is exactly why the first attempt was rolled back on 2026-09-14).
    We compare *keys* instead: if every removed key also appears among the
    added keys, nothing was actually dropped.

    Falls back to the line-level answer when no key is recognisable, so
    non-JSON formats (build.gradle.kts, pytest.ini) keep their old behaviour —
    those were re-measured and never had the comma problem.
    """
    removed_lines = [l for l in diff.splitlines()
                     if l.startswith("-") and not l.startswith("---")]
    if not removed_lines:
        return True

    key_re = re.compile(r'^\s*[+-]\s*"([^"]+)"\s*:')
    removed_keys = {m.group(1) for l in removed_lines if (m := key_re.match(l))}
    if not removed_keys:
        # Nothing key-shaped was removed, yet lines disappeared → not additive.
        return False

    added_keys = {m.group(1) for l in diff.splitlines()
                  if l.startswith("+") and not l.startswith("+++")
                  and (m := key_re.match(l))}
    return removed_keys <= added_keys


def read_hook_input():
    """Stop 훅 페이로드를 읽는다. 비대화형 호출(시험·CLI)에서는 빈 dict.

    HARNESS-CROSSCHECK-FIX-1-a-5 (2026-09-24): 이 훅은 Stop 에 배선돼 있으면서
    stdin 을 전혀 읽지 않았다. 그래서 `stop_hook_active` 를 볼 수 없었고,
    차단(exit 2) 뒤 재개된 응답에서 같은 진단이 다시 걸려 **무한 반복**이 된다.
    """
    try:
        raw = sys.stdin.buffer.read() if not sys.stdin.isatty() else b""  # 글자로 읽으면 한국어 윈도는 cp949
    except Exception:
        return {}
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, ValueError):
        return {}


def main():
    hook_input = read_hook_input()

    # 🔴 반복 방지 — 이미 이 훅 때문에 멈췄다 재개한 응답이면 다시 막지 않는다.
    if hook_input.get("stop_hook_active"):
        return 0

    # 진행 표시는 두지 않는다 — stdout 은 결과 JSON 한 개만 담아야 파싱되고, exit 0 의
    # stderr 는 아무에게도 보이지 않는다(비저장소에서 stderr 무출력 계약도 유지).

    session_id = str(hook_input.get("session_id") or "")

    # Get diffs
    test_diff = get_git_diff_tests()
    ci_diffs = get_git_diff_ci_config()
    dep_diffs = get_git_diff_dep_decl()
    untracked_a = _safe_untracked()        # CI 판정 뒤 — 이 검사가 실패해도 위 결과는 그대로

    # A/B/C (test tampering) → warning (return 1); D (CI config) → block (return 2)
    tamper_violations = []
    ci_violations = []

    # Pattern A: @Disabled
    if detect_pattern_a(test_diff) or untracked_a:
        desc = "@Disabled annotation introduced"
        if untracked_a:
            desc += f" (new uncommitted file: {_shown_names(untracked_a)})"
        tamper_violations.append(("Pattern A", desc))

    # Pattern B: Assertion count decreased
    has_pattern_b, count = detect_pattern_b(test_diff)
    if has_pattern_b:
        tamper_violations.append(("Pattern B", f"Assertion lines decreased by {count}"))

    # Pattern C: Mock scope reduction
    if detect_pattern_c(test_diff):
        tamper_violations.append(("Pattern C", "Mock scope reduction detected (real→in-memory)"))

    # Pattern D (exec): CI config changed → block, unless this conversation already stopped for it
    already = stopped_ci(session_id) if ci_diffs else set()
    new_ci = {}
    for pattern, diff in ci_diffs:
        chunks = {d: name for d, name in ci_chunks(diff).items() if d not in already}
        if chunks:
            names = _shown_names(sorted(set(filter(None, chunks.values()))))
            ci_violations.append(("Pattern D", f"CI config changed: {pattern}" + (f" ({names})" if names else "")))
            new_ci.update(chunks)

    # Pattern D (deps): dependency declaration changed → warn only when a
    # declaration was actually removed. Pure additions are ordinary work.
    for filename, diff in dep_diffs:
        if not is_add_only(diff):
            tamper_violations.append(
                ("Pattern D", f"Dependency declaration removed/rewritten: {filename}"))

    # ② this session's commits — warn once per session, never block
    base = session_base(hook_input.get("transcript_path"))
    if base:
        committed = session_commit_findings(base)
        if committed and first_time_this_session(session_id, committed):
            tamper_violations += committed

    # Output
    if not tamper_violations and not ci_violations:
        return 0

    # 🔴 HARNESS-CROSSCHECK-FIX-1-a-5 (2026-09-24): 사유를 **stderr** 로 낸다.
    #    exit 2 로 차단할 때 Claude 에게 전달되는 것은 stderr 이고, stdout 은
    #    사용자 로그로만 남는다. 이전에는 전부 stdout 이라 **차단은 되는데 왜
    #    막혔는지는 안 보이는** 상태였다 — 막힌 쪽이 고칠 수가 없다.
    lines = ["⚠️  REWARD-HACKING PATTERNS DETECTED:", ""]
    lines += [f"  {pattern}: {desc}" for pattern, desc in tamper_violations + ci_violations]
    lines += [
        "",
        "💡 Guidance:",
        "  - Pattern A/B/C in test files: Likely reward-hacking. Revert and re-implement.",
        "  - [이번 세션 커밋]: already committed in this session — shown once; review the commit.",
        "  - Pattern D (CI config): May be legitimate if Gate A approved. Confirm intent.",
    ]
    if ci_violations and session_id:
        lines.append("    Stopped once per change in this conversation — say in your reply what changed in the file and why.")
    lines += [
        "  - Pattern D (dependency): Adding a dependency is fine and not reported;",
        "    this fired because a declaration was removed or rewritten.",
    ]
    report = "\n".join(lines)

    # return-code contract (docstring): CI config change blocks, tampering warns.
    if ci_violations:
        print(report, file=sys.stderr)  # exit 2 — Claude 가 차단 사유로 받는다
        remember_stopped_ci(session_id, new_ci)  # 글을 낸 뒤에 — 먼저 적고 죽으면 멈춘 적 없이 지나간다
        return 2
    # 경고는 exit 0 + JSON. 예전 exit 1 은 공식 문서상 「비차단 오류」라 사용자에겐
    # stderr 첫 줄만, Claude 에겐 아무것도 가지 않았다(2026-10-15 대조 확인).
    # systemMessage = 사용자에게 전문, additionalContext = Claude 가 되돌릴지 판단.
    # 재개된 응답은 위 stop_hook_active 검사로 다시 잡지 않는다(반복 방지).
    print(json.dumps({
        "systemMessage": report,
        "hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": report},
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    exit(main())
