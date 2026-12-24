#!/usr/bin/env python3
"""error-topics-guard.py 단위 테스트."""

import atexit
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

# Windows cp949 콘솔에서 '—'·'✅' 등 출력 시 UnicodeEncodeError 방지 (Python 3.7+)
sys.stdout.reconfigure(encoding="utf-8")

SCRIPT = os.path.join(os.path.dirname(__file__), "error-topics-guard.py")
MAX_BLOCKS = 3  # error-topics-guard.py 와 동일해야 함


# 자식 훅의 상태 폴더(`HARNESS_STATE_DIR`)와 임시 폴더(`TMPDIR`) — SEC-FIX-4-b-1. 모듈을 불러올 때 만들고 끝나면 지운다.
# test_hook_output_contract.py 가 이 모듈의 run_hook·clear_counter 를 불러 쓰므로 그 시험도 실제 홈·/tmp 에 쓰지 않는다.
STATE_DIR = tempfile.mkdtemp(prefix="error-topics-guard-state-")
CHILD_TMP = tempfile.mkdtemp(prefix="error-topics-guard-tmp-")
atexit.register(shutil.rmtree, STATE_DIR, True)
atexit.register(shutil.rmtree, CHILD_TMP, True)


def _name(session_id):
    safe = re.sub(r"[^\w\-]", "_", session_id or "nosession")
    return f".error-topics-guard-{safe}.count"


def counter_file(session_id):
    return os.path.join(STATE_DIR, _name(session_id))


def old_counter_file(session_id):
    """예전 자리 — 자식이 보는 공유 임시 폴더. 상태 폴더를 쓸 수 없을 때의 폴백 자리이고, 알림 표시(`.skipped`)의 자리다."""
    return os.path.join(CHILD_TMP, _name(session_id))


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return None


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def clear_counter(session_id):
    try:
        os.remove(counter_file(session_id))
    except OSError:
        pass


def run_hook(current_session_content, session_id="test-sess",
             index_content="", topics=None, write_current=True,
             stop_hook_active=False, code_repos=None,
             base_topics=None, answers_yml=None, with_stdout=False, extra_env=None, cwd=None):
    """
    error-topics-guard.py 를 서브프로세스로 실행, (returncode, stderr) 반환.

    topics: { repo_name: { topic_file: content } } — error_topics/*.md 픽스처.
    base_topics: { topic_file: content } — error_topics_path(.claude/error_topics)
               픽스처. 주면 ERROR_TOPICS_PATH env 로 가리킨다.
    code_repos: 검사 대상 저장소 목록 (None → topics 키에서 자동 추론).
               ERROR_TOPICS_CODE_REPOS env 로 주입 (harness-answers.yml 대체).
    answers_yml: 주면 base_dir/.claude/harness-answers.yml 에 그대로 쓴다.
    with_stdout: True 면 (returncode, stderr, stdout) 을 반환한다.
    extra_env: 자식 환경에 더할 값 — 값이 None 이면 그 변수를 뺀다. cwd: 자식의 작업 폴더(기본은 부모와 같다).
    """
    with tempfile.TemporaryDirectory() as base_dir, \
            tempfile.TemporaryDirectory() as repo_root:
        if write_current:
            with open(os.path.join(base_dir, "CURRENT_SESSION.md"), "w",
                      encoding="utf-8") as f:
                f.write(current_session_content)
        with open(os.path.join(base_dir, "SESSION_INDEX.md"), "w",
                  encoding="utf-8") as f:
            f.write(index_content)

        # error_topics 픽스처 생성
        for repo, files in (topics or {}).items():
            tdir = os.path.join(repo_root, repo, "docs", "rules", "error_topics")
            os.makedirs(tdir, exist_ok=True)
            for fname, content in files.items():
                with open(os.path.join(tdir, fname), "w", encoding="utf-8") as f:
                    f.write(content)

        if answers_yml is not None:
            os.makedirs(os.path.join(base_dir, ".claude"), exist_ok=True)
            with open(os.path.join(base_dir, ".claude", "harness-answers.yml"), "w",
                      encoding="utf-8") as f:
                f.write(answers_yml)

        env = os.environ.copy()
        env.pop("ERROR_TOPICS_PATH", None)
        env["HARNESS_STATE_DIR"] = STATE_DIR
        env["TMPDIR"] = CHILD_TMP
        if base_topics is not None:
            bdir = os.path.join(base_dir, ".claude", "error_topics")
            os.makedirs(bdir, exist_ok=True)
            for fname, content in base_topics.items():
                with open(os.path.join(bdir, fname), "w", encoding="utf-8") as f:
                    f.write(content)
            env["ERROR_TOPICS_PATH"] = ".claude/error_topics"
        env["ERROR_TOPICS_GUARD_BASE"] = base_dir
        env["ERROR_TOPICS_GUARD_REPO_ROOT"] = repo_root

        # code_repos 주입: 명시 시 우선, 없으면 topics 키 자동 추론
        repos = code_repos or (list((topics or {}).keys()) or [])
        if repos:
            env["ERROR_TOPICS_CODE_REPOS"] = ",".join(repos)
        else:
            env.pop("ERROR_TOPICS_CODE_REPOS", None)
        for key, value in (extra_env or {}).items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value

        payload = {"session_id": session_id}
        if stop_hook_active:
            payload["stop_hook_active"] = True
        proc = subprocess.run(
            [sys.executable, SCRIPT],
            input=json.dumps(payload),
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=cwd,
        )
        if with_stdout:
            return proc.returncode, proc.stderr.strip(), proc.stdout.strip()
        return proc.returncode, proc.stderr.strip()


# --- 픽스처 ---

def current_md(session_id, done=True, repos="my-api", trace="self-debug 1회"):
    """CURRENT_SESSION.md 픽스처."""
    state = "✅E 완료 (2026-05-22)" if done else "B (확인 대기)"
    gate_cell = "**✅E 완료**" if done else "**B (확인 대기)**"
    return (
        "# 현재 세션 상태\n\n"
        f"> **세션 ID**: {session_id}\n"
        f"> **현재 상태**: {state}\n\n"
        "## 대시보드\n\n"
        "| 항목 | 값 |\n"
        "|------|-----|\n"
        f"| 현재 Gate | {gate_cell} |\n"
        f"| 저장소 | {repos} |\n"
        f"| 비고 | {trace} · FIX-B/DEP 0 |\n"
    )


# --- 테스트 ---

def test_missing_current_allows():
    """CURRENT_SESSION.md 부재 → fail-open 허용."""
    clear_counter("t-nocur")
    code, _ = run_hook("", session_id="t-nocur", write_current=False)
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: CURRENT_SESSION 부재 → fail-open")


def test_not_done_allows():
    """진행 중(✅E 아님) 세션 → 검사 제외 허용."""
    clear_counter("t-inprog")
    code, _ = run_hook(
        current_md("FIX-B-SAMPLE-1", done=False),
        session_id="t-inprog",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 진행 중 세션 → 검사 제외 허용")


def test_doc_only_repo_allows():
    """문서 전용 저장소(코드 저장소 없음) → 검사 제외 허용."""
    clear_counter("t-doconly")
    code, _ = run_hook(
        current_md("FIX-B-DOC-1", repos="plans + docs-repo"),
        session_id="t-doconly",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 문서 전용 저장소 → 검사 제외 허용")


def test_no_error_trace_allows():
    """오류 흔적 없음(self-debug 0 + FIX-B/DEP 0) → 허용."""
    clear_counter("t-clean")
    code, _ = run_hook(
        current_md("GA-REVAMP-9-x", trace="self-debug 0"),
        session_id="t-clean",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 오류 흔적 없음 → 허용")


def test_other_session_trace_in_index_allows():
    """SESSION_INDEX에 타 세션 self-debug N회 + 현재 세션 self-debug 0 → 허용.

    회귀(HARNESS-ERRTOPICS-SCOPE-1): idx_text 전역 스캔이 직전 완료 세션들의
    "self-debug N회"를 현재 세션(self-debug 0) 것으로 오인해 차단하던 오탐.
    """
    clear_counter("t-crosssess")
    index = (
        "| **SEC-ADMIN-ROLE-1** | ... · self-debug 1회 · ... | ✅E |\n"
        "| **SEC-SECRET-PURGE-1** | ... · self-debug 2회 · ... | ✅E |\n"
        "| **GA-CLEAN-2** | ... · self-debug 0 · FIX-B/DEP 0 | ✅E |\n"
    )
    code, _ = run_hook(
        current_md("GA-CLEAN-2", trace="self-debug 0"),
        session_id="t-crosssess",
        index_content=index,
    )
    assert code == 0, f"expected 0 (타 세션 흔적 무시), got {code}"
    clear_counter("t-crosssess")
    print("  PASS: 타 세션 흔적 in index + 현재 self-debug 0 → 허용")


def test_megaline_history_trace_allows():
    """메가라인(한 줄에 현재+이력 혼재) + 현재 self-debug 0 → 허용.

    회귀(HARNESS-ERRTOPICS-SCOPE-2): priority_note/next_action 는 현재 세션
    (self-debug 0)과 "이전: … self-debug N회" 과거 이력을 한 줄에 담는다.
    SCOPE-1 라인 스코핑은 라인 전체를 보므로 이력의 self-debug 를 현재 것으로
    오인해 차단(오탐 3회 재발). strip_history head 절단으로 허용되어야 한다.
    """
    clear_counter("t-megaline")
    index = (
        "priority_note: \"**GA-MEGA-1 ✅E 완료** — 작업 요약 self-debug 0 · "
        "FIX-B/DEP 0. 이전: **PREV-X ✅E** — 수정 self-debug 2회 처리.\"\n"
    )
    code, _ = run_hook(
        current_md("GA-MEGA-1", trace="self-debug 0"),
        session_id="t-megaline",
        index_content=index,
    )
    assert code == 0, f"expected 0 (메가라인 이력 흔적 무시), got {code}"
    clear_counter("t-megaline")
    print("  PASS: 메가라인 이력 흔적 + 현재 self-debug 0 → 허용")


def test_megaline_current_trace_blocks():
    """메가라인 현재 세션 head 에 진짜 흔적(self-debug 3회) + 미적재 → 차단.

    과잉 억제 회귀 방지: strip_history 가 head 를 잘라내도 현재 세션 부분은
    여전히 스캔되어야 한다(이력만 제외).
    """
    clear_counter("t-megacur")
    index = (
        "priority_note: \"**GA-MEGACUR-1 ✅E 완료** — 구현 self-debug 3회 발생. "
        "이전: **PREV-Y ✅E** — 무관 self-debug 0 처리.\"\n"
    )
    code, err = run_hook(
        current_md("GA-MEGACUR-1", trace="self-debug 0"),
        session_id="t-megacur",
        index_content=index,
        topics={"my-api": {"testing.md": "무관 내용\n"}},
    )
    assert code == 2, f"expected 2 (현재 head 흔적 차단), got {code}"
    assert "GA-MEGACUR-1" in err
    clear_counter("t-megacur")
    print("  PASS: 메가라인 현재 head 흔적 + 미적재 → 차단(exit 2)")


def full_entry(sid, title="spotless 위반"):
    """gate-e Step 3 형식의 완성된 항목 (필수 칸 적용 조건·근거 포함)."""
    return (
        f"## [2026-05-22] {sid} — {title}\n"
        f"- **발생 Gate**: D\n"
        f"- **적용 조건**: 포맷터가 CI 에서만 도는 저장소를 고칠 때\n"
        f"- **증상**: spotlessCheck 실패\n"
        f"- **재발 방지 규칙**: 커밋 전 spotlessApply\n"
        f"- **근거**: {sid} · `./gradlew spotlessCheck` exit 1\n"
    )


def test_logged_allows():
    """오류 흔적 有 + error_topics 에 필수 칸이 찬 항목 → 허용."""
    clear_counter("t-logged")
    code, _ = run_hook(
        current_md("FIX-B-SPOTLESS-9"),
        session_id="t-logged",
        topics={"my-api": {"testing.md": full_entry("FIX-B-SPOTLESS-9")}},
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 오류 흔적 有 + 적재됨 → 허용")


def test_title_only_entry_blocks():
    """제목 한 줄짜리 항목은 적재로 인정하지 않는다 — 필수 칸 누락으로 차단 (HARNESS-LESSON-1)."""
    clear_counter("t-titleonly")
    code, err = run_hook(
        current_md("FIX-B-TITLE-1"),
        session_id="t-titleonly",
        topics={"my-api": {"testing.md": "## [2026-05-22] FIX-B-TITLE-1 — 제목만\n"}},
    )
    assert code == 2, f"expected 2, got {code}"
    assert "적용 조건" in err and "근거" in err, err
    clear_counter("t-titleonly")
    print("  PASS: 제목만 있는 항목 → 필수 칸 누락 차단(exit 2)")


def test_entry_missing_evidence_blocks():
    """적용 조건은 있으나 근거 칸이 비면 차단하고, 누락 칸만 알린다."""
    clear_counter("t-noevid")
    body = full_entry("FIX-B-EVID-1").replace("- **근거**: FIX-B-EVID-1 · `./gradlew spotlessCheck` exit 1\n",
                                              "- **근거**: \n")
    code, err = run_hook(
        current_md("FIX-B-EVID-1"),
        session_id="t-noevid",
        topics={"my-api": {"testing.md": body}},
    )
    assert code == 2, f"expected 2, got {code}"
    assert "**근거**" in err and "**적용 조건**" not in err, err
    clear_counter("t-noevid")
    print("  PASS: 근거 칸이 빈 항목 → 근거만 누락으로 차단(exit 2)")


def test_sid_only_in_body_blocks():
    """세션 ID 가 다른 항목 본문에만 나오면 이 세션의 항목이 아니다 → 미적재 차단."""
    clear_counter("t-bodyonly")
    code, err = run_hook(
        current_md("FIX-B-BODY-1"),
        session_id="t-bodyonly",
        topics={"my-api": {"testing.md": full_entry("OTHER-SESS-1").replace(
            "spotlessCheck 실패", "spotlessCheck 실패 (FIX-B-BODY-1 에서도 봄)")}},
    )
    assert code == 2, f"expected 2, got {code}"
    assert "제목에 단 항목이 없습니다" in err, err
    clear_counter("t-bodyonly")
    print("  PASS: 본문에만 등장한 세션 ID → 미적재 차단(exit 2)")


def test_complete_entry_among_incomplete_allows():
    """같은 세션 항목이 여럿이면 하나라도 완성돼 있으면 허용."""
    clear_counter("t-mixed")
    code, _ = run_hook(
        current_md("FIX-B-MIX-1"),
        session_id="t-mixed",
        topics={"my-api": {
            "testing.md": "## [2026-05-22] FIX-B-MIX-1 — 첫 시도\n- **증상**: x\n",
            "runtime_env.md": full_entry("FIX-B-MIX-1", "권한"),
        }},
    )
    assert code == 0, f"expected 0, got {code}"
    clear_counter("t-mixed")
    print("  PASS: 완성 항목 1건 이상 → 허용")


def test_recurrence_line_allows():
    """같은 원인이면 기존 항목에 「재발」 줄만 단다(gate-e Step 3) — 그 줄도 이 세션의 기록이다 (#8)."""
    clear_counter("t-recur")
    body = full_entry("OLD-SESS-1") + "- **재발**: [2026-11-18] FIX-B-RECUR-1 — 같은 원인, 다른 파일\n"
    code, err = run_hook(
        current_md("FIX-B-RECUR-1"),
        session_id="t-recur",
        topics={"my-api": {"testing.md": body}},
    )
    assert code == 0, (code, err)
    clear_counter("t-recur")
    print("  PASS: 기존 항목의 재발 줄 → 허용")


def test_recurrence_in_incomplete_entry_blocks():
    """재발 줄을 단 항목도 필수 칸이 차야 한다 — 빈 칸만 알린다."""
    clear_counter("t-recur-noevid")
    body = full_entry("OLD-SESS-2").replace("- **근거**: OLD-SESS-2 · `./gradlew spotlessCheck` exit 1\n", "")
    body += "- **재발**: [2026-11-18] FIX-B-RECUR-2 — 같은 원인\n"
    code, err = run_hook(
        current_md("FIX-B-RECUR-2"),
        session_id="t-recur-noevid",
        topics={"my-api": {"testing.md": body}},
    )
    assert code == 2, f"expected 2, got {code}"
    assert "**근거**" in err and "**적용 조건**" not in err, err
    clear_counter("t-recur-noevid")
    print("  PASS: 근거 칸이 빈 항목의 재발 줄 → 근거만 누락으로 차단(exit 2)")


def test_undated_recurrence_line_blocks():
    """날짜 없는 재발 줄은 사용 요약도 세지 않는다 — 미적재로 막고, 안내문이 재발 줄 꼴을 알려 준다."""
    clear_counter("t-recur-nodate")
    body = full_entry("OLD-SESS-3") + "- **재발**: FIX-B-RECUR-3 — 날짜 없음\n"
    code, err = run_hook(
        current_md("FIX-B-RECUR-3"),
        session_id="t-recur-nodate",
        topics={"my-api": {"testing.md": body}},
    )
    assert code == 2, f"expected 2, got {code}"
    assert "제목에 단 항목이 없습니다" in err and "**재발**: [YYYY-MM-DD] FIX-B-RECUR-3" in err, err
    clear_counter("t-recur-nodate")
    print("  PASS: 날짜 없는 재발 줄 → 미적재 차단, 안내문에 재발 줄 꼴(exit 2)")


def test_unlogged_fixb_prefix_blocks():
    """오류 흔적(세션ID FIX-B prefix) + 미적재 → 차단(exit 2)."""
    clear_counter("t-unlogged")
    code, err = run_hook(
        current_md("FIX-B-SPOTLESS-3"),
        session_id="t-unlogged",
        topics={"my-api": {
            "testing.md": "## [2026-05-21] LSE-CLEANUP-1-d — 무관 항목\n",
        }},
    )
    assert code == 2, f"expected 2, got {code}"
    assert "ERROR-TOPICS" in err, f"expected guard message, got: {err}"
    assert "FIX-B-SPOTLESS-3" in err, "expected session id in message"
    clear_counter("t-unlogged")
    print("  PASS: FIX-B prefix 미적재 → 차단(exit 2)")


def test_unlogged_selfdebug_blocks():
    """오류 흔적(self-debug 1회 본문) + 미적재 → 차단(exit 2)."""
    clear_counter("t-sd")
    code, err = run_hook(
        current_md("DETEKT-CI-FIX-9", trace="self-debug 1회"),
        session_id="t-sd",
        topics={"my-api": {"testing.md": "무관 내용\n"}},
    )
    assert code == 2, f"expected 2, got {code}"
    assert "DETEKT-CI-FIX-9" in err
    clear_counter("t-sd")
    print("  PASS: self-debug 1회 미적재 → 차단(exit 2)")


def test_emphasized_done_status_still_checked():
    """완료 표시를 굵게 써도(헤더 `**✅E 완료**`·대시보드 칸 굵게 없음) 완료 세션으로 읽는다 — #5 와 같은 부류.
    못 읽으면 「진행 중」으로 보고 검사를 조용히 건너뛴다."""
    clear_counter("t-bold")
    doc = (current_md("DETEKT-CI-FIX-9", trace="self-debug 1회")
           .replace("> **현재 상태**: ✅E", "> **현재 상태**: **✅E").replace("(2026-05-22)", "(2026-05-22)**")
           .replace("| **✅E 완료** |", "| ✅E 완료 |"))
    code, err = run_hook(doc, session_id="t-bold", topics={"my-api": {"testing.md": "무관 내용\n"}})
    assert code == 2, f"expected 2, got {code}"
    clear_counter("t-bold")
    print("  PASS: 굵게 쓴 완료 표시 → 완료로 읽고 차단(exit 2)")


def test_loop_guard_stays_released_after_max():
    clear_counter("t-cycle")
    cur = current_md("FIX-B-LOOP-1")
    topics = {"my-api": {"testing.md": "무관\n"}}
    codes = [run_hook(cur, session_id="t-cycle", topics=topics)[0] for _ in range(MAX_BLOCKS + 5)]
    assert codes == [2] * MAX_BLOCKS + [0] * 5, codes
    clear_counter("t-cycle")
    print("  PASS: 한도 뒤 다시 막지 않는다")


def test_loop_guard_releases_after_max():
    """연속 차단 한도 초과 시 fail-open (무한 루프 방지)."""
    clear_counter("t-loop")
    cur = current_md("FIX-B-LOOP-1")
    topics = {"my-api": {"testing.md": "무관\n"}}
    for i in range(MAX_BLOCKS):
        code, _ = run_hook(cur, session_id="t-loop", topics=topics)
        assert code == 2, f"call {i + 1}: expected 2, got {code}"
    code, _ = run_hook(cur, session_id="t-loop", topics=topics)
    assert code == 0, f"after MAX: expected 0, got {code}"
    clear_counter("t-loop")
    print("  PASS: 연속 차단 한도 초과 → fail-open 탈출")


def test_stop_hook_active_allows():
    """stop_hook_active=True → 미적재(차단 조건)여도 즉시 허용 (무한 루프 1차 방어)."""
    clear_counter("t-active3")
    code, _ = run_hook(
        current_md("FIX-B-ACTIVE-1"),  # FIX-B prefix + 미적재 = 원래라면 차단
        session_id="t-active3",
        topics={"my-api": {"testing.md": "무관 내용\n"}},
        stop_hook_active=True,
    )
    assert code == 0, f"expected 0, got {code}"
    clear_counter("t-active3")
    print("  PASS: stop_hook_active → 차단 조건 성립해도 즉시 허용")


def test_custom_path_blocks_without_code_repos():
    """error_topics_path 가 있으면 code_repos·저장소 행 없이도 검사한다."""
    clear_counter("t-cust1")
    code, err = run_hook(
        current_md("FIX-B-CUST-1", repos="없음"),
        session_id="t-cust1", base_topics={"a.md": "무관\n"},
    )
    assert code == 2, f"expected 2, got {code}"
    assert ".claude" in err and "error_topics" in err, err
    clear_counter("t-cust1")
    print("  PASS: error_topics_path 지정 → code_repos 없이 미적재 차단")


def test_custom_path_logged_allows():
    clear_counter("t-cust2")
    code, _ = run_hook(
        current_md("FIX-B-CUST-2", repos="없음"),
        session_id="t-cust2", base_topics={"a.md": full_entry("FIX-B-CUST-2", "적재")},
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: error_topics_path 에 적재됨 → 허용")


def test_unchecked_notice_once():
    """검사 위치를 몰라 건너뛸 때 세션당 한 번 알린다(조용한 통과 금지)."""
    sid = "t-notice"
    clear_counter(sid)
    notice = old_counter_file("FIX-B-NOTICE-1") + ".skipped"
    try:
        os.remove(notice)
    except OSError:
        pass
    # exit 0 훅의 stderr 는 아무에게도 안 보이므로 stdout systemMessage 로 알려야 한다
    code, err, out = run_hook(current_md("FIX-B-NOTICE-1", repos="없음"), session_id=sid,
                              with_stdout=True)
    assert code == 0, (code, err)
    assert "검사하지 않았습니다" in json.loads(out)["systemMessage"], out
    code, err, out = run_hook(current_md("FIX-B-NOTICE-1", repos="없음"), session_id=sid,
                              with_stdout=True)
    assert code == 0 and out == "", (code, out)
    os.remove(notice)
    print("  PASS: 검사 위치 불명 → systemMessage 로 한 번만 알리고 통과")


def test_non_mapping_answers_yml_fails_open():
    """harness-answers.yml 최상위가 목록이어도 가드가 죽지 않는다(fail-open)."""
    sid = "t-listyml"
    clear_counter(sid)
    notice = old_counter_file("FIX-B-LISTYML-1") + ".skipped"
    try:
        os.remove(notice)
    except OSError:
        pass
    code, err = run_hook(current_md("FIX-B-LISTYML-1", repos="없음"), session_id=sid,
                         answers_yml="- a\n- b\n")
    assert code == 0, (code, err)
    assert "Traceback" not in err, err
    try:
        os.remove(notice)
    except OSError:
        pass
    print("  PASS: 목록 형태 harness-answers.yml → 예외 없이 통과")


# --- 횟수 파일 자리 (SEC-FIX-4-b-1, 2026-12-22) ---
# 공유 임시 폴더에 세션 ID 로 지은 이름을 두면 같은 PC 의 다른 계정이 그 자리에 파일을 먼저 둘 수 있었다.
# 막는 상황은 test_unlogged_fixb_prefix_blocks 와 같다 — 오류 흔적 있음 · 적재 없음.

def _codes(sid, bodies, **kw):
    """교훈 파일 본문마다 새 대화로 한 번씩 돌린 종료 코드."""
    out = []
    for body in bodies:
        clear_counter("t-names")
        out.append(run_hook(current_md(sid), session_id="t-names", topics={"my-api": {"testing.md": body}}, **kw)[0])
    clear_counter("t-names")
    return out


def _answer_line(err):
    """막는 글이 보여 준 「없음」 줄 — 글에서 그대로 뽑는다."""
    m = re.search(r"^\s*(- 오류 기록: 다시 봐도 없음.*)$", err, re.M)
    assert m, err
    return m.group(1)


def test_date_first_id_without_entry_blocks():
    """날짜로 시작하는 이름을 못 읽어 검사 없이 통과했다 — 이름 전체로 막는다 (LESSON-GUARD-NONE-1)."""
    clear_counter("t-datefirst")
    code, err = run_hook(current_md("2026-12-24_ROLE-1"), session_id="t-datefirst",
                         topics={"my-api": {"testing.md": "무관\n"}})
    assert code == 2, f"expected 2, got {code}"
    assert "세션 '2026-12-24_ROLE-1' 는" in err, err
    clear_counter("t-datefirst")
    print("  PASS: 날짜로 시작하는 이름 + 미적재 → 차단(exit 2)")


def test_date_first_fixb_name_blocks():
    """「FIX-B 로 시작하는 이름」은 날짜를 떼고 본다."""
    clear_counter("t-datefixb")
    code, _ = run_hook(current_md("2026-12-24_FIX-B-ROLE-1", trace="self-debug 0회"), session_id="t-datefixb",
                       topics={"my-api": {"testing.md": "무관\n"}})
    assert code == 2, f"expected 2, got {code}"
    clear_counter("t-datefixb")
    print("  PASS: 날짜 뒤가 FIX-B 인 이름 → 차단(exit 2)")


def test_date_first_entry_allows():
    """이름 전체로 적었든 날짜를 떼고 적었든(같은 날·뒷날), 재발 줄이든 이 회차의 기록이다."""
    day = "## [2026-12-24]"
    bodies = [full_entry("2026-12-24_ROLE-1"),
              full_entry("ROLE-1").replace("## [2026-05-22]", day),
              full_entry("ROLE-1").replace("## [2026-05-22]", "## [2026-12-25]"),
              full_entry("OLD-1") + "- **재발**: [2026-12-24] ROLE-1 — 같은 원인\n"]
    codes = _codes("2026-12-24_ROLE-1", bodies)
    assert codes == [0] * 4, codes
    print("  PASS: 날짜로 시작하는 이름의 항목 → 허용")


def test_plain_id_with_dated_heading_allows():
    """보통 이름의 항목 제목에 날짜가 앞에 붙어 있어도 이 회차의 기록이다 — 실제 기록에 있다."""
    codes = _codes("ROLE-1", [full_entry("ROLE-1"), full_entry("2026-05-21_ROLE-1")])
    assert codes == [0, 0], codes
    print("  PASS: 제목에 날짜가 붙은 보통 이름 → 허용")


def test_similar_names_are_not_this_sessions_entry():
    """이름 앞뒤에 글자가 붙으면 다른 회차다 — 부분 문자열로 찾으면 그 교훈을 이 회차의 것으로 친다."""
    others = ["STAFF-ROLE-1", "ROLE-10", "ROLE-1-b", "ROLE-1_2"]
    plain = _codes("ROLE-1", [full_entry(o) for o in others])
    dated = _codes("2026-12-24_ROLE-1", [full_entry(o).replace("[2026-05-22]", "[2026-12-24]") for o in others]
                   + [full_entry("2026-12-24_ROLE-10")])
    assert (plain, dated) == ([2] * 4, [2] * 5), (plain, dated)
    print("  PASS: 비슷한 이름의 항목 → 이 회차의 기록이 아니다(exit 2)")


def test_korean_names_keep_their_edges():
    """한글로 된 이름도 앞뒤에 글자가 붙으면 다른 회차다. 영문 이름 뒤의 조사는 이름이 아니다."""
    others = ["로그인화면", "사용자로그인", "로그인-2"]
    codes = _codes("2026-12-24_로그인", [full_entry("2026-12-24_" + o).replace("[2026-05-22]", "[2026-12-24]") for o in others]
                   + [full_entry("로그인").replace("[2026-05-22]", "[2026-12-24]")])
    assert codes == [2, 2, 2, 0], codes
    codes = _codes("ROLE-1", [full_entry("ROLE-1의 뒤처리"), full_entry("가ROLE-1")])
    assert codes == [0, 2], codes
    print("  PASS: 한글 이름의 앞뒤 → 비슷한 이름은 이 회차의 기록이 아니다")


def test_bare_date_is_not_a_name():
    """머리 줄에 날짜뿐이면 이름을 못 읽은 것이다 — 그날의 아무 항목이나 이 회차의 것으로 치거나 그 칸을 채우라고 막지 않는다."""
    codes = _codes("2026-12-24 (회원 화면)", ["무관\n", "## [2026-12-24] OTHER-1 — 제목만\n"])
    assert codes == [0, 0], codes
    print("  PASS: 날짜뿐인 머리 줄 → 검사하지 않는다")


def test_same_name_on_an_earlier_day_is_not_this_sessions_entry():
    """날짜를 떼면 같은 이름의 앞선 회차와 겹친다 — 그 줄의 날짜가 회차보다 앞이거나 없으면 받지 않는다."""
    codes = _codes("2026-12-24_ROLE-1", [
        full_entry("ROLE-1").replace("[2026-05-22]", "[2026-12-20]"),
        full_entry("2026-12-20_ROLE-1").replace("[2026-05-22]", "[2026-12-24]"),
        full_entry("ROLE-1").replace("[2026-05-22] ", ""),
        full_entry("OLD-1") + "- **재발**: [2026-12-20] ROLE-1 — 앞선 회차\n"])
    assert codes == [2] * 4, codes
    print("  PASS: 앞선 날의 같은 이름 → 이 회차의 기록이 아니다(exit 2)")


def test_next_step_text_is_not_a_trace():
    """앞으로 할 일에 적힌 「FIX-B N건」은 이번 회차의 오류가 아니다 — 앞 회차가 남긴 할 일 때문에 두 회차가 세 번씩 막혔다."""
    clear_counter("t-next")
    doc = current_md("ROLE-2", trace="self-debug 0회") + "| 다음 행동 | 회원 화면 · FIX-B 1건(내보내기 시험) |\n"
    index = 'next_action: "회원 화면(ROLE-2 뒤). FIX-B 1건: (ROLE-0) 내보내기 시험을 고친다"\n'
    code, err = run_hook(doc, session_id="t-next", index_content=index, topics={"my-api": {"testing.md": "무관\n"}})
    assert code == 0, (code, err)
    code, _ = run_hook(doc + "- FIX-B 1건 · DEP 0건\n", session_id="t-next", index_content=index,
                       topics={"my-api": {"testing.md": "무관\n"}})
    assert code == 2, "이번 회차의 표지까지 지웠다"
    clear_counter("t-next")
    print("  PASS: 다음 할 일의 FIX-B → 오류 흔적이 아니다")


def test_answer_line_from_the_message_passes():
    """막는 글이 보여 준 줄에 이유를 채워 넣으면 그 뒤의 응답도, 새 대화도 다시 막지 않는다."""
    for sid in ("ROLE-1", "2026-12-24_ROLE-1"):
        clear_counter("t-answer")
        topics = {"my-api": {"testing.md": "무관\n"}}
        code, err = run_hook(current_md(sid), session_id="t-answer", topics=topics)
        assert code == 2, f"{sid}: expected 2, got {code}"
        line = _answer_line(err)
        assert f"({sid})" in line and "<이유>" in line, line
        doc = current_md(sid) + "\n## Gate E\n" + line.replace("<이유>", "시험 입력의 오타였다") + "\n"
        for conversation in ("t-answer", "t-answer-new"):
            code, err = run_hook(doc, session_id=conversation, topics=topics)
            assert code == 0, (sid, conversation, code, err)
        assert _read(counter_file("t-answer")) is None, "통과했는데 횟수가 남았다"
    print("  PASS: 막는 글의 줄에 이유를 채움 → 허용")


def test_answer_line_shapes_pass():
    """굵은 글씨·날짜를 뗀 이름·다른 줄표로 적어도 읽는다."""
    for line in ("- **오류 기록**: 다시 봐도 없음(2026-12-24_ROLE-1) — 오타",
                 "- **오류 기록:** 다시 봐도 없음(`2026-12-24_ROLE-1`) – 오타",
                 "오류 기록: **다시 봐도 없음**(ROLE-1) - 오타",
                 "- 오류 기록: 다시 봐도 없음(2026-12-24_ROLE-1) — <시험 입력의 오타>"):
        clear_counter("t-shape")
        code, err = run_hook(current_md("2026-12-24_ROLE-1") + line + "\n", session_id="t-shape",
                             topics={"my-api": {"testing.md": "무관\n"}})
        assert code == 0, (line, code, err)
        clear_counter("t-shape")
        code, err = run_hook(current_md("ROLE-1") + line.replace("2026-12-24_", "") + "\n", session_id="t-shape",
                             topics={"my-api": {"testing.md": "무관\n"}})
        assert code == 0, (line, code, err)
    clear_counter("t-shape")
    print("  PASS: 「없음」 줄의 여러 꼴 → 허용")


def test_answer_line_without_reason_or_name_blocks():
    """이유가 없거나, 안내 글 그대로거나, 다른 회차의 줄이거나, 되묻기 전에 적는 「대상 없음」이면 받지 않는다."""
    for sid in ("ROLE-1", "FEAT-LOGIN-2"):
        for line in (f"- 오류 기록: 다시 봐도 없음({sid})", f"- 오류 기록: 다시 봐도 없음({sid}) — ",
                     f"- 오류 기록: 다시 봐도 없음({sid}) — <이유>", f"- 오류 기록: 다시 봐도 없음({sid}) — **<이유>**",
                     f"- 오류 기록: 다시 봐도 없음({sid}) —\n- 다음 줄의 글", "- 오류 기록: 다시 봐도 없음(OTHER-1) — 오타",
                     f"- 오류 기록: 다시 봐도 없음({sid}0) — 오타", "- 오류 기록: 다시 봐도 없음 — 오타",
                     "- 오류 기록 대상 없음 — 생략(오타)", "- 오류 기록: 대상 없음 — 오타"):
            clear_counter("t-noreason")
            code, _ = run_hook(current_md(sid) + line + "\n", session_id="t-noreason",
                               topics={"my-api": {"testing.md": "무관\n"}})
            assert code == 2, (line, code)
    clear_counter("t-noreason")
    print("  PASS: 이유·이름이 맞지 않는 「없음」 줄 → 차단(exit 2)")


def test_answer_line_does_not_cover_an_empty_entry():
    """항목을 적어 놓고 필수 칸을 비웠으면 「없음」이 아니다 — 칸을 채우라고 막는다."""
    clear_counter("t-empty")
    code, err = run_hook(current_md("ROLE-1") + "- 오류 기록: 다시 봐도 없음(ROLE-1) — 오타\n", session_id="t-empty",
                         topics={"my-api": {"testing.md": "## [2026-05-22] ROLE-1 — 제목만\n"}})
    assert code == 2 and "필수 칸" in err, (code, err)
    clear_counter("t-empty")
    print("  PASS: 칸이 빈 항목 + 「없음」 줄 → 필수 칸 차단(exit 2)")


def test_next_response_asks_again_until_answered():
    """막힌 뒤 이어진 응답은 지나가고, 적지 않으면 다음 응답에서 다시 묻는다(2/3)."""
    clear_counter("t-again")
    topics = {"my-api": {"testing.md": "무관\n"}}
    doc = current_md("ROLE-1")
    first = run_hook(doc, session_id="t-again", topics=topics)
    held = run_hook(doc, session_id="t-again", topics=topics, stop_hook_active=True)
    again = run_hook(doc, session_id="t-again", topics=topics)
    assert (first[0], held[0], again[0]) == (2, 0, 2), (first[0], held[0], again[0])
    assert "(1/3)" in first[1] and "(2/3)" in again[1], again[1]
    clear_counter("t-again")
    print("  PASS: 적지 않으면 다음 응답에서 다시 묻는다")


def test_message_asks_to_look_again_first():
    """막는 글은 다시 보게 하고, 없을 때 적을 파일을 말한다. 「적재 후에도 무관」은 아무거나 적게 한다."""
    clear_counter("t-msg")
    _, err = run_hook(current_md("ROLE-1"), session_id="t-msg", topics={"my-api": {"testing.md": "무관\n"}})
    assert "무관" not in err, err
    assert "한 번 더 본다" in err and "CURRENT_SESSION.md 의 Gate E" in err, err
    assert err.index("**재발**") < err.index("다시 봐도 없음"), "교훈보다 「없음」이 먼저 보인다"
    clear_counter("t-msg")
    print("  PASS: 막는 글 — 다시 보기 → 교훈 → 없음 순서")


def _block(sid, **kw):
    return run_hook(current_md("FIX-B-SPOTLESS-3"), session_id=sid,
                    topics={"my-api": {"testing.md": "## [2026-05-21] LSE-CLEANUP-1-d — 무관 항목\n"}}, **kw)


def test_counter_lives_in_state_dir():
    """막으면 횟수 파일이 상태 폴더에 생기고, 공유 임시 폴더에는 생기지 않는다."""
    sid = "t-state-where"
    clear_counter(sid)
    _remove(old_counter_file(sid))
    code, _ = _block(sid)
    assert code == 2, f"expected 2, got {code}"
    assert _read(counter_file(sid)) == "1", f"상태 폴더 횟수: {_read(counter_file(sid))!r}"
    assert not os.path.exists(old_counter_file(sid)), "공유 임시 폴더에 횟수 파일이 생겼다"
    clear_counter(sid)
    print("  PASS: 횟수 파일은 상태 폴더에만 생긴다")


def test_planted_counter_in_shared_temp_is_ignored():
    """공유 임시 폴더의 옛 이름에 큰 숫자를 둔 파일이 있어도 막는다."""
    sid = "t-state-planted"
    clear_counter(sid)
    with open(old_counter_file(sid), "w", encoding="utf-8") as f:
        f.write("99")
    try:
        code, _ = _block(sid)
        assert code == 2, f"심어 둔 파일을 읽고 통과시켰다: exit {code}"
    finally:
        _remove(old_counter_file(sid))
        clear_counter(sid)
    print("  PASS: 공유 임시 폴더에 심어 둔 횟수 파일은 읽지 않는다")


def test_default_state_dir_under_claude_config():
    """HARNESS_STATE_DIR 이 없으면 CLAUDE_CONFIG_DIR/harness-state 에 만들고, 본인만 연다(0700)."""
    sid = "t-state-default"
    with tempfile.TemporaryDirectory() as cfg:
        code, _ = _block(sid, extra_env={"HARNESS_STATE_DIR": None, "CLAUDE_CONFIG_DIR": cfg})
        folder = os.path.join(cfg, "harness-state")
        assert code == 2, f"expected 2, got {code}"
        assert _read(os.path.join(folder, _name(sid))) == "1", os.listdir(cfg)
        if os.name != "nt":
            mode = stat.S_IMODE(os.stat(folder).st_mode)
            assert mode == 0o700, f"폴더 권한 {oct(mode)}"
    assert not os.path.exists(old_counter_file(sid)), "공유 임시 폴더에 횟수 파일이 생겼다"
    print("  PASS: 기본 상태 폴더 = 설정 폴더 아래 harness-state (0700)")


def test_uncreatable_state_dir_falls_back_and_limit_holds():
    """상태 폴더를 만들 수 없으면(부모가 일반 파일) 임시 폴더를 써서 세 번 막은 뒤 통과한다."""
    sid = "t-state-nomake"
    _remove(old_counter_file(sid))
    with tempfile.TemporaryDirectory() as d:
        blocker = os.path.join(d, "file")
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("x")
        env = {"HARNESS_STATE_DIR": os.path.join(blocker, "sub")}
        codes = [_block(sid, extra_env=env)[0] for _ in range(MAX_BLOCKS + 1)]
    assert codes == [2] * MAX_BLOCKS + [0], codes
    _remove(old_counter_file(sid))
    print("  PASS: 만들 수 없는 상태 폴더 → 임시 폴더로, 한도 그대로")


def test_skipped_notice_stays_in_temp():
    """「검사 위치 모름」 알림 표시는 임시 폴더에 생기고 상태 폴더에는 없다 — 이름이 작업 세션 ID 라 홈에 두면 영원히 남는다."""
    sid = "t-state-notice"
    clear_counter(sid)
    notice_tmp = old_counter_file("FIX-B-NOTICE-2") + ".skipped"
    notice_state = counter_file("FIX-B-NOTICE-2") + ".skipped"
    _remove(notice_tmp)
    try:
        code, err, out = run_hook(current_md("FIX-B-NOTICE-2", repos="없음"), session_id=sid, with_stdout=True)
        assert code == 0, (code, err)
        assert "검사하지 않았습니다" in out, out
        assert os.path.exists(notice_tmp), "임시 폴더에 알림 표시가 없다"
        assert not os.path.exists(notice_state), "상태 폴더에 알림 표시가 생겼다"
    finally:
        _remove(notice_tmp)
        _remove(notice_state)
    print("  PASS: 알림 표시는 임시 폴더에 남는다")


# --- 알림 표시를 여는 방식 (SEC-FIX-4-b-3, 2026-12-22) ---
# 「없으면 연다」로 쓰면 그 자리에 남이 둔 링크를 따라가 링크 너머에 내 권한으로 파일을 만들었다.

def test_skipped_notice_does_not_follow_a_planted_link():
    """알림 표시 자리에 가리키는 곳이 없는 링크가 먼저 있으면 링크 너머를 만들지 않는다(알림은 빠진다)."""
    if os.name == "nt":
        print("  SKIP: 윈도 — 링크를 만들 권한이 없을 수 있다")
        return
    sid = "t-notice-link"
    clear_counter(sid)
    notice = old_counter_file("FIX-B-NOTICE-3") + ".skipped"
    victim = os.path.join(CHILD_TMP, "victim")
    _remove(notice)
    _remove(victim)
    os.symlink(victim, notice)
    try:
        code, err, out = run_hook(current_md("FIX-B-NOTICE-3", repos="없음"), session_id=sid, with_stdout=True)
        assert code == 0, (code, err)
        assert "Traceback" not in err, err
        assert not os.path.lexists(victim), "심어 둔 링크를 따라가 링크 너머에 파일을 만들었다"
        assert os.path.islink(notice), "알림 표시 자리의 링크가 바뀌었다"
    finally:
        _remove(notice)
        _remove(victim)
    print("  PASS: 심어 둔 링크는 따라가지 않는다")


def test_skipped_notice_is_private():
    """새로 만든 알림 표시는 본인만 읽는다(0600)."""
    sid = "t-notice-mode"
    clear_counter(sid)
    notice = old_counter_file("FIX-B-NOTICE-4") + ".skipped"
    _remove(notice)
    try:
        code, err, out = run_hook(current_md("FIX-B-NOTICE-4", repos="없음"), session_id=sid, with_stdout=True)
        assert code == 0, (code, err)
        assert "검사하지 않았습니다" in out, out
        if os.name != "nt":
            mode = stat.S_IMODE(os.lstat(notice).st_mode)
            assert mode == 0o600, f"알림 표시 권한 {oct(mode)}"
    finally:
        _remove(notice)
    print("  PASS: 알림 표시는 0600 으로 만든다")


def test_relative_state_dir_is_not_used():
    """상대 경로 상태 폴더는 쓰지 않는다 — 작업 폴더에 아무것도 생기지 않고, 한도는 그대로다."""
    sid = "t-state-relative"
    _remove(old_counter_file(sid))
    with tempfile.TemporaryDirectory() as work:
        env = {"HARNESS_STATE_DIR": "rel-state"}
        codes = [_block(sid, extra_env=env, cwd=work)[0] for _ in range(MAX_BLOCKS + 1)]
        left = os.listdir(work)
    assert codes == [2] * MAX_BLOCKS + [0], codes
    assert left == [], f"작업 폴더에 생김: {left}"
    _remove(old_counter_file(sid))
    print("  PASS: 상대 경로 상태 폴더 → 쓰지 않음, 한도 그대로")


def test_unwritable_state_dir_falls_back_and_limit_holds():
    """이미 있는 상태 폴더에 쓸 수 없으면 임시 폴더를 써서 세 번 막은 뒤 통과한다(root 는 권한을 무시한다)."""
    sid = "t-state-readonly"
    _remove(old_counter_file(sid))
    with tempfile.TemporaryDirectory() as d:
        ro = os.path.join(d, "ro")
        os.mkdir(ro)
        os.chmod(ro, 0o500)
        try:
            codes = [_block(sid, extra_env={"HARNESS_STATE_DIR": ro})[0] for _ in range(MAX_BLOCKS + 1)]
        finally:
            os.chmod(ro, 0o700)
    assert codes == [2] * MAX_BLOCKS + [0], codes
    _remove(old_counter_file(sid))
    print("  PASS: 쓸 수 없는 상태 폴더 → 임시 폴더로, 한도 그대로")


if __name__ == "__main__":
    tests = [
        test_missing_current_allows,
        test_not_done_allows,
        test_doc_only_repo_allows,
        test_no_error_trace_allows,
        test_other_session_trace_in_index_allows,
        test_megaline_history_trace_allows,
        test_megaline_current_trace_blocks,
        test_logged_allows,
        test_title_only_entry_blocks,
        test_entry_missing_evidence_blocks,
        test_sid_only_in_body_blocks,
        test_complete_entry_among_incomplete_allows,
        test_recurrence_line_allows,
        test_recurrence_in_incomplete_entry_blocks,
        test_undated_recurrence_line_blocks,
        test_unlogged_fixb_prefix_blocks,
        test_unlogged_selfdebug_blocks,
        test_emphasized_done_status_still_checked,
        test_loop_guard_releases_after_max,
        test_loop_guard_stays_released_after_max,
        test_stop_hook_active_allows,
        test_custom_path_blocks_without_code_repos,
        test_custom_path_logged_allows,
        test_unchecked_notice_once,
        test_non_mapping_answers_yml_fails_open,
        # 날짜로 시작하는 이름 · 「다시 봐도 없음」 (LESSON-GUARD-NONE-1)
        test_date_first_id_without_entry_blocks,
        test_date_first_fixb_name_blocks,
        test_date_first_entry_allows,
        test_plain_id_with_dated_heading_allows,
        test_similar_names_are_not_this_sessions_entry,
        test_korean_names_keep_their_edges,
        test_bare_date_is_not_a_name,
        test_same_name_on_an_earlier_day_is_not_this_sessions_entry,
        test_next_step_text_is_not_a_trace,
        test_answer_line_from_the_message_passes,
        test_answer_line_shapes_pass,
        test_answer_line_without_reason_or_name_blocks,
        test_answer_line_does_not_cover_an_empty_entry,
        test_next_response_asks_again_until_answered,
        test_message_asks_to_look_again_first,
        # 횟수 파일 자리 (SEC-FIX-4-b-1)
        test_counter_lives_in_state_dir,
        test_planted_counter_in_shared_temp_is_ignored,
        test_default_state_dir_under_claude_config,
        test_uncreatable_state_dir_falls_back_and_limit_holds,
        test_skipped_notice_stays_in_temp,
        # 알림 표시를 여는 방식 (SEC-FIX-4-b-3)
        test_skipped_notice_does_not_follow_a_planted_link,
        test_skipped_notice_is_private,
        test_relative_state_dir_is_not_used,
        test_unwritable_state_dir_falls_back_and_limit_holds,
    ]
    print(f"error-topics-guard.py 테스트 ({len(tests)}건)")
    print("=" * 55)
    passed = failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except AssertionError as e:
            print(f"  FAIL: {t.__name__} — {e}")
            failed += 1
        except Exception as e:
            print(f"  ERROR: {t.__name__} — {e}")
            failed += 1
    print("=" * 55)
    print(f"결과: {passed} passed, {failed} failed / {len(tests)} total")
    sys.exit(1 if failed else 0)
