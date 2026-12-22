#!/usr/bin/env python3
"""gate-a-sync-guard.py 단위 테스트.

HARNESS-GATE-A-GUARD-1(2026-06-03). test_gate_e_sync_guard.py 하네스 복제.
가드는 CURRENT_SESSION.md 만 읽으므로 SESSION_INDEX 픽스처 불필요.
"""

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

SCRIPT = os.path.join(os.path.dirname(__file__), "gate-a-sync-guard.py")
MAX_BLOCKS = 3  # gate-a-sync-guard.py 와 동일해야 함

# 자식 훅의 상태 폴더(`HARNESS_STATE_DIR`)와 임시 폴더(`TMPDIR`) — SEC-FIX-4-a. 모듈을 불러올 때 만들고 끝나면 지운다.
# test_hook_output_contract.py 가 이 모듈의 run_hook·clear_counter 를 불러 쓰므로 그 시험도 실제 홈·/tmp 에 쓰지 않는다.
STATE_DIR = tempfile.mkdtemp(prefix="gate-a-guard-state-")
CHILD_TMP = tempfile.mkdtemp(prefix="gate-a-guard-tmp-")
atexit.register(shutil.rmtree, STATE_DIR, True)
atexit.register(shutil.rmtree, CHILD_TMP, True)


def _name(session_id):
    safe = re.sub(r"[^\w\-]", "_", session_id or "nosession")
    return f".gate-a-sync-guard-{safe}.count"


def counter_file(session_id):
    return os.path.join(STATE_DIR, _name(session_id))


def old_counter_file(session_id):
    """예전 자리 — 자식이 보는 공유 임시 폴더. 상태 폴더를 쓸 수 없을 때의 폴백 자리이기도 하다."""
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


def run_hook(current_session, session_id="test-sess",
             write_current=True, stop_hook_active=False, extra_env=None, cwd=None):
    """gate-a-sync-guard.py 를 서브프로세스로 실행, (returncode, stderr) 반환.

    extra_env: 자식 환경에 더할 값 — 값이 None 이면 그 변수를 뺀다. cwd: 자식의 작업 폴더(기본은 부모와 같다).
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        if write_current:
            with open(os.path.join(tmpdir, "CURRENT_SESSION.md"), "w",
                      encoding="utf-8") as f:
                f.write(current_session)

        env = os.environ.copy()
        env["GATE_A_GUARD_BASE"] = tmpdir
        # 자식 출력을 부모 디코드(utf-8)와 일치 — 미지정 시 Windows locale(cp949)
        env["PYTHONIOENCODING"] = "utf-8"
        env["HARNESS_STATE_DIR"] = STATE_DIR
        env["TMPDIR"] = CHILD_TMP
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
        return proc.returncode, proc.stderr.strip()


# --- 픽스처 ---

def current_md(session_id, status, gate_cell,
               topic="테스트 세션 주제", intent="테스트 작업 의도 1~2문장.",
               gate_progress="A⏳ → B☐ → C☐ → E☐", start_date="2026-06-03"):
    """CURRENT_SESSION.md 픽스처. 의도 2줄·Gate 진행·착수일 기본 채움."""
    topic_line = f"> **세션 주제**: {topic}\n" if topic is not None else ""
    intent_line = f"> **작업 의도**: {intent}\n" if intent is not None else ""
    gp_row = (
        f"| Gate 진행 | {gate_progress} |\n" if gate_progress is not None else ""
    )
    sd_row = f"| 착수일 | {start_date} |\n" if start_date is not None else ""
    return (
        "# 현재 세션 상태\n\n"
        f"> **세션 ID**: {session_id} (테스트)\n"
        f"{topic_line}"
        f"{intent_line}"
        f"> **현재 상태**: {status}\n\n"
        "## 대시보드\n\n"
        "| 항목 | 값 |\n"
        "|------|-----|\n"
        f"| 현재 Gate | **{gate_cell}** |\n"
        f"{gp_row}"
        f"{sd_row}"
    )


# --- 테스트 ---

def test_gate_a_complete_allows():
    """Gate A 진행 중 + 필수 필드 전부 채움 → 허용."""
    clear_counter("t-a-ok")
    code, _ = run_hook(
        current_md("SESS-1", "A (승인 대기)", "A (승인 대기)"),
        session_id="t-a-ok",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: Gate A + 필드 완비 → 허용")


def test_gate_a_missing_intent_blocks():
    """Gate A 진행 중인데 '작업 의도' 누락 → 차단(exit 2)."""
    clear_counter("t-a-noint")
    code, err = run_hook(
        current_md("SESS-1", "A (승인 대기)", "A (승인 대기)", intent=None),
        session_id="t-a-noint",
    )
    assert code == 2, f"expected 2, got {code}"
    assert "GATE-A-SYNC" in err, f"expected guard message, got: {err}"
    assert "작업 의도" in err, f"expected 누락 필드 명시, got: {err}"
    clear_counter("t-a-noint")
    print("  PASS: Gate A + 작업 의도 누락 → 차단(exit 2)")


def test_gate_a_missing_topic_blocks():
    """Gate A 진행 중인데 '세션 주제' 누락 → 차단."""
    clear_counter("t-a-notop")
    code, err = run_hook(
        current_md("SESS-1", "A (승인 대기)", "A (승인 대기)", topic=None),
        session_id="t-a-notop",
    )
    assert code == 2, f"expected 2, got {code}"
    assert "세션 주제" in err, f"expected 누락 필드 명시, got: {err}"
    clear_counter("t-a-notop")
    print("  PASS: Gate A + 세션 주제 누락 → 차단")


def test_gate_a_missing_gate_progress_blocks():
    """Gate A 진행 중인데 'Gate 진행' 행 누락 → 차단."""
    clear_counter("t-a-nogp")
    code, err = run_hook(
        current_md("SESS-1", "A (승인 대기)", "A (승인 대기)", gate_progress=None),
        session_id="t-a-nogp",
    )
    assert code == 2, f"expected 2, got {code}"
    assert "Gate 진행" in err, f"expected 누락 필드 명시, got: {err}"
    clear_counter("t-a-nogp")
    print("  PASS: Gate A + Gate 진행 누락 → 차단")


def test_gate_b_phase_allows():
    """Gate B 단계(A 아님) → 의도 누락이어도 발동 안 함(허용)."""
    clear_counter("t-b")
    code, _ = run_hook(
        current_md("SESS-1", "B (확인 대기)", "B (확인 대기)", intent=None),
        session_id="t-b",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: Gate B 단계 → 발동 안 함(허용)")


def test_gate_e_done_allows():
    """✅E 완료 → 발동 안 함(허용)."""
    clear_counter("t-e")
    code, _ = run_hook(
        current_md("SESS-1", "✅E 완료 (2026-06-03)", "✅E 완료", intent=None),
        session_id="t-e",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: ✅E 완료 → 발동 안 함(허용)")


def test_missing_file_allows():
    """CURRENT_SESSION.md 부재 → fail-open 허용."""
    clear_counter("t-nofile")
    code, _ = run_hook("", session_id="t-nofile", write_current=False)
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: CURRENT_SESSION 부재 → fail-open")


def test_malformed_allows():
    """구조 미탐지(세션 ID·Gate 없음) → 판정 불가 → 허용."""
    clear_counter("t-mal")
    code, _ = run_hook("# 빈 문서\n구조 없음\n", session_id="t-mal")
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 구조 미탐지 → fail-open")


def test_loop_guard_stays_released_after_max():
    clear_counter("t-cycle")
    cur = current_md("SESS-1", "A (승인 대기)", "A (승인 대기)", intent=None)
    codes = [run_hook(cur, session_id="t-cycle")[0] for _ in range(MAX_BLOCKS + 5)]
    assert codes == [2] * MAX_BLOCKS + [0] * 5, codes
    clear_counter("t-cycle")
    print("  PASS: 한도 뒤 다시 막지 않는다")


def test_loop_guard_releases_after_max():
    """연속 차단 한도 초과 시 fail-open (무한 루프 방지)."""
    clear_counter("t-loop")
    cur = current_md("SESS-1", "A (승인 대기)", "A (승인 대기)", intent=None)
    for i in range(MAX_BLOCKS):
        code, _ = run_hook(cur, session_id="t-loop")
        assert code == 2, f"call {i + 1}: expected 2, got {code}"
    code, _ = run_hook(cur, session_id="t-loop")
    assert code == 0, f"after MAX: expected 0, got {code}"
    clear_counter("t-loop")
    print("  PASS: 연속 차단 한도 초과 → fail-open 탈출")


def test_stop_hook_active_allows():
    """stop_hook_active=True → 차단 조건 성립해도 즉시 허용 (무한 루프 1차 방어)."""
    clear_counter("t-sha")
    code, _ = run_hook(
        current_md("SESS-1", "A (승인 대기)", "A (승인 대기)", intent=None),
        session_id="t-sha",
        stop_hook_active=True,
    )
    assert code == 0, f"expected 0, got {code}"
    clear_counter("t-sha")
    print("  PASS: stop_hook_active → 차단 조건 성립해도 즉시 허용")


# --- 횟수 파일 자리 (SEC-FIX-4-a, 2026-12-22) ---
# 공유 임시 폴더에 세션 ID 로 지은 이름을 두면 같은 PC 의 다른 계정이 그 자리에 파일을 먼저 둘 수 있었다.

BLOCKING = current_md("SESS-1", "A (승인 대기)", "A (승인 대기)", intent=None)


def test_counter_lives_in_state_dir():
    """막으면 횟수 파일이 상태 폴더에 생기고, 공유 임시 폴더에는 생기지 않는다."""
    sid = "t-state-where"
    clear_counter(sid)
    _remove(old_counter_file(sid))
    code, _ = run_hook(BLOCKING, session_id=sid)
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
        code, _ = run_hook(BLOCKING, session_id=sid)
        assert code == 2, f"심어 둔 파일을 읽고 통과시켰다: exit {code}"
    finally:
        _remove(old_counter_file(sid))
        clear_counter(sid)
    print("  PASS: 공유 임시 폴더에 심어 둔 횟수 파일은 읽지 않는다")


def test_default_state_dir_under_claude_config():
    """HARNESS_STATE_DIR 이 없으면 CLAUDE_CONFIG_DIR/harness-state 에 만들고, 본인만 연다(0700)."""
    sid = "t-state-default"
    with tempfile.TemporaryDirectory() as cfg:
        code, _ = run_hook(BLOCKING, session_id=sid,
                           extra_env={"HARNESS_STATE_DIR": None, "CLAUDE_CONFIG_DIR": cfg})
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
        codes = [run_hook(BLOCKING, session_id=sid, extra_env=env)[0] for _ in range(MAX_BLOCKS + 1)]
    assert codes == [2] * MAX_BLOCKS + [0], codes
    _remove(old_counter_file(sid))
    print("  PASS: 만들 수 없는 상태 폴더 → 임시 폴더로, 한도 그대로")


def test_relative_state_dir_is_not_used():
    """상대 경로 상태 폴더는 쓰지 않는다 — 작업 폴더에 아무것도 생기지 않고, 한도는 그대로다."""
    sid = "t-state-relative"
    _remove(old_counter_file(sid))
    with tempfile.TemporaryDirectory() as work:
        env = {"HARNESS_STATE_DIR": "rel-state"}
        codes = [run_hook(BLOCKING, session_id=sid, extra_env=env, cwd=work)[0]
                 for _ in range(MAX_BLOCKS + 1)]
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
            codes = [run_hook(BLOCKING, session_id=sid, extra_env={"HARNESS_STATE_DIR": ro})[0]
                     for _ in range(MAX_BLOCKS + 1)]
        finally:
            os.chmod(ro, 0o700)
    assert codes == [2] * MAX_BLOCKS + [0], codes
    _remove(old_counter_file(sid))
    print("  PASS: 쓸 수 없는 상태 폴더 → 임시 폴더로, 한도 그대로")


if __name__ == "__main__":
    tests = [
        test_gate_a_complete_allows,
        test_gate_a_missing_intent_blocks,
        test_gate_a_missing_topic_blocks,
        test_gate_a_missing_gate_progress_blocks,
        test_gate_b_phase_allows,
        test_gate_e_done_allows,
        test_missing_file_allows,
        test_malformed_allows,
        test_loop_guard_releases_after_max,
        test_loop_guard_stays_released_after_max,
        test_stop_hook_active_allows,
        # 횟수 파일 자리 (SEC-FIX-4-a)
        test_counter_lives_in_state_dir,
        test_planted_counter_in_shared_temp_is_ignored,
        test_default_state_dir_under_claude_config,
        test_uncreatable_state_dir_falls_back_and_limit_holds,
        test_relative_state_dir_is_not_used,
        test_unwritable_state_dir_falls_back_and_limit_holds,
    ]
    print(f"gate-a-sync-guard.py 테스트 ({len(tests)}건)")
    print("=" * 50)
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
    print("=" * 50)
    print(f"결과: {passed} passed, {failed} failed / {len(tests)} total")
    sys.exit(1 if failed else 0)
