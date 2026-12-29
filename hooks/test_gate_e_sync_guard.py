#!/usr/bin/env python3
"""gate-e-sync-guard.py 단위 테스트."""

import atexit
import datetime
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

# Windows cp949 콘솔에서 '—'·'✅' 등 출력 시 UnicodeEncodeError 방지 (Python 3.7+)
sys.stdout.reconfigure(encoding="utf-8")

SCRIPT = os.path.join(os.path.dirname(__file__), "gate-e-sync-guard.py")
MAX_BLOCKS = 3  # gate-e-sync-guard.py 와 동일해야 함

# 자식 훅의 상태 폴더(`HARNESS_STATE_DIR`)와 임시 폴더(`TMPDIR`) — SEC-FIX-4-a. 모듈을 불러올 때 만들고 끝나면 지운다.
# test_hook_output_contract.py 가 이 모듈의 run_hook·clear_counter 를 불러 쓰므로 그 시험도 실제 홈·/tmp 에 쓰지 않는다.
STATE_DIR = tempfile.mkdtemp(prefix="gate-e-guard-state-")
CHILD_TMP = tempfile.mkdtemp(prefix="gate-e-guard-tmp-")
atexit.register(shutil.rmtree, STATE_DIR, True)
atexit.register(shutil.rmtree, CHILD_TMP, True)


def _name(session_id):
    safe = re.sub(r"[^\w\-]", "_", session_id or "nosession")
    return f".gate-e-sync-guard-{safe}.count"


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
    """기존 불일치 카운터와 Gate D 카운터(`<세션>-gate-d`)를 함께 지운다 — 남으면 다음 실행에서 한도 해제로 통과한다."""
    for sid in (session_id, f"{session_id}-gate-d"):
        try:
            os.remove(counter_file(sid))
        except OSError:
            pass


def run_hook(session_index, current_session, session_id="test-sess",
             write_index=True, write_current=True, stop_hook_active=False, transcript=None,
             extra_env=None, cwd=None, extra_files=None, prepare=None, timeout=None):
    """gate-e-sync-guard.py 를 서브프로세스로 실행, (returncode, stderr) 반환.

    transcript: 대화 기록 줄(dict) 목록 — 주면 JSONL 로 써서 transcript_path 로 넘긴다.
    extra_env: 자식 환경에 더할 값 — 값이 None 이면 그 변수를 뺀다. cwd: 자식의 작업 폴더(기본은 부모와 같다).
    extra_files: 문서 폴더 기준 상대 경로 → 내용(None 이면 그 이름의 폴더) — `harness-answers.yml`·아카이브(GATE-E-ARCHIVE-D-1).
    prepare: 문서 폴더를 받아 실행 전에 부르는 함수. timeout: 자식이 끝나기를 기다릴 초(넘으면 TimeoutExpired).
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        for rel, content in (extra_files or {}).items():
            path = os.path.join(tmpdir, rel)
            if content is None:
                os.makedirs(path, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        if prepare is not None:
            prepare(tmpdir)
        if write_index:
            with open(os.path.join(tmpdir, "SESSION_INDEX.md"), "w",
                      encoding="utf-8") as f:
                f.write(session_index)
        if write_current:
            with open(os.path.join(tmpdir, "CURRENT_SESSION.md"), "w",
                      encoding="utf-8") as f:
                f.write(current_session)

        env = os.environ.copy()
        env["GATE_E_GUARD_BASE"] = tmpdir
        env["HARNESS_STATE_DIR"] = STATE_DIR
        env["TMPDIR"] = CHILD_TMP
        for key, value in (extra_env or {}).items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
        payload = {"session_id": session_id}
        if transcript is not None:
            tpath = os.path.join(tmpdir, "transcript.jsonl")
            with open(tpath, "w", encoding="utf-8") as f:
                for event in transcript:
                    f.write(json.dumps(event, ensure_ascii=False) + "\n")
            payload["transcript_path"] = tpath
        if stop_hook_active:
            payload["stop_hook_active"] = True
        proc = subprocess.run(
            [sys.executable, SCRIPT],
            input=json.dumps(payload),
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=cwd, timeout=timeout,
        )
        return proc.returncode, proc.stderr.strip()


# --- 픽스처 ---

def index_yaml(session_id, gate):
    """SESSION_INDEX.md '활성·예정 세션' 마크다운 표 픽스처.

    HARNESS-GATE-A-GUARD-1(2026-06-03) 파서 복구에 맞춰 YAML `sessions:` 블록 →
    마크다운 표로 전환(가드가 표에서 세션 ID 행의 ✅E 여부를 조회). 함수명은
    호출부 호환을 위해 유지. `gate` 인자 문자열을 상태 열에 그대로 기재한다.
    """
    return (
        '---\n'
        'project: "Test"\n'
        '---\n'
        '# 세션 인덱스\n\n'
        '## 활성·예정 세션\n\n'
        '| 세션 ID | 제목 | 저장소 | 상태 |\n'
        '|---------|------|--------|------|\n'
        f'| **{session_id}** | T | repo | {gate} |\n\n'
        '## 최근 완료\n'
    )


def current_md(session_id, status, gate_cell):
    return (
        '# 현재 세션 상태\n\n'
        f'> **세션 ID**: {session_id} (테스트)\n'
        f'> **현재 상태**: {status}\n\n'
        '## 대시보드\n\n'
        '| 항목 | 값 |\n'
        '|------|-----|\n'
        f'| 현재 Gate | **{gate_cell}** |\n'
    )


GATE_D = "## Gate D 검증\n\n- self-debug 0회 · 수렴\n- FIX-B 0건 · DEP 0건\n"


def wrote(tool, **inp):
    """이 대화에서 모델이 도구로 무언가를 쓴 기록 한 줄."""
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": tool, "input": inp}]}}


def wrote_e(path="/w/CURRENT_SESSION.md"):
    return wrote("Edit", file_path=path, old_string="C (확인 대기)", new_string="✅E 완료 (2026-10-28)")


# --- 테스트 ---

def test_active_session_allows():
    """활성 세션(양쪽 비-✅E) → 허용."""
    clear_counter("t-active")
    code, _ = run_hook(
        index_yaml("SESS-1", "B (확인 대기, 2026-05-18)"),
        current_md("SESS-1", "B (확인 대기)", "B (확인 대기)"),
        session_id="t-active",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 활성 세션 → 허용")


def test_completed_consistent_allows():
    """완료 세션 — SESSION_INDEX·CURRENT_SESSION 모두 ✅E → 허용."""
    clear_counter("t-done")
    code, _ = run_hook(
        index_yaml("SESS-1", "✅E (2026-05-18, PASS)"),
        current_md("SESS-1", "✅E 완료 (2026-05-18)", "✅E 완료"),
        session_id="t-done",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 완료·일관 → 허용")


def test_mismatch_blocks():
    """SESSION_INDEX ✅E 인데 CURRENT_SESSION 미갱신 → 차단(exit 2)."""
    clear_counter("t-mismatch")
    code, err = run_hook(
        index_yaml("SESS-1", "✅E (2026-05-18, PASS)"),
        current_md("SESS-1", "D (확인 대기)", "D (확인 대기)"),
        session_id="t-mismatch",
    )
    assert code == 2, f"expected 2, got {code}"
    assert "GATE-E-SYNC" in err, f"expected guard message, got: {err}"
    clear_counter("t-mismatch")
    print("  PASS: 불일치 → 차단(exit 2)")


def test_different_session_allows():
    """SESSION_INDEX 최신 세션 ≠ CURRENT_SESSION 세션 → 차단 안 함."""
    clear_counter("t-diff")
    code, _ = run_hook(
        index_yaml("SESS-2", "✅E (2026-05-18, PASS)"),
        current_md("SESS-1", "B (확인 대기)", "B (확인 대기)"),
        session_id="t-diff",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 세션 ID 불일치 → 허용")


def test_missing_index_allows():
    """SESSION_INDEX.md 부재 → fail-open 허용."""
    clear_counter("t-noindex")
    code, _ = run_hook(
        "", current_md("SESS-1", "D (확인 대기)", "D (확인 대기)"),
        session_id="t-noindex", write_index=False,
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: SESSION_INDEX 부재 → fail-open")


def test_malformed_current_allows():
    """CURRENT_SESSION.md 대시보드 미탐지 → 판정 불가 → 허용."""
    clear_counter("t-malformed")
    code, _ = run_hook(
        index_yaml("SESS-1", "✅E (2026-05-18, PASS)"),
        "# 빈 문서\n구조 없음\n",
        session_id="t-malformed",
    )
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 대시보드 미탐지 → fail-open")


def test_loop_guard_stays_released_after_max():
    clear_counter("t-cycle")
    idx = index_yaml("SESS-1", "✅E (2026-05-18, PASS)")
    cur = current_md("SESS-1", "D (확인 대기)", "D (확인 대기)")
    codes = [run_hook(idx, cur, session_id="t-cycle")[0] for _ in range(MAX_BLOCKS + 5)]
    assert codes == [2] * MAX_BLOCKS + [0] * 5, codes
    clear_counter("t-cycle")
    print("  PASS: 한도 뒤 다시 막지 않는다")


def test_loop_guard_releases_after_max():
    """연속 차단 한도 초과 시 fail-open (무한 루프 방지)."""
    clear_counter("t-loop")
    idx = index_yaml("SESS-1", "✅E (2026-05-18, PASS)")
    cur = current_md("SESS-1", "D (확인 대기)", "D (확인 대기)")
    for i in range(MAX_BLOCKS):
        code, _ = run_hook(idx, cur, session_id="t-loop")
        assert code == 2, f"call {i + 1}: expected 2, got {code}"
    code, _ = run_hook(idx, cur, session_id="t-loop")
    assert code == 0, f"after MAX: expected 0, got {code}"
    clear_counter("t-loop")
    print("  PASS: 연속 차단 한도 초과 → fail-open 탈출")


def test_stop_hook_active_allows():
    """stop_hook_active=True → 불일치(차단 조건)여도 즉시 허용 (무한 루프 1차 방어)."""
    clear_counter("t-active2")
    code, _ = run_hook(
        index_yaml("SESS-1", "✅E (2026-05-18, PASS)"),
        current_md("SESS-1", "D (확인 대기)", "D (확인 대기)"),  # 원래라면 차단
        session_id="t-active2",
        stop_hook_active=True,
    )
    assert code == 0, f"expected 0, got {code}"
    clear_counter("t-active2")
    print("  PASS: stop_hook_active → 차단 조건 성립해도 즉시 허용")


# --- Gate D 기록 없이 ✅E (2026-10-28) ---
# 대조 실험의 「C~E 일괄」 8회 중 2회가 Gate D 블록 없이 ✅E 로 끝났다. Gate D 기록 확인은 자율 레인 가드에만
# 있었다. 이 대화가 ✅E 를 써 넣었을 때만 본다 — 이전 세션이 ✅E 로 남은 프로젝트의 다른 대화를 막지 않는다.

def test_e_without_gate_d_written_this_session_blocks():
    clear_counter("t-nod")
    code, err = run_hook(index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"),
                         session_id="t-nod", transcript=[wrote_e()])
    assert code == 2, f"expected 2, got {code}"
    assert "Gate D" in err and "self-debug" in err, err
    clear_counter("t-nod")
    print("  PASS: 이 대화가 ✅E 를 썼는데 Gate D 기록 없음 → 차단")


def test_e_with_gate_d_record_allows():
    clear_counter("t-withd")
    code, _ = run_hook(index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료") + GATE_D,
                       session_id="t-withd", transcript=[wrote_e()])
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: Gate D 표지 있음 → 허용")


def test_e_from_earlier_session_allows():
    """✅E 가 이전 대화에서 쓰였다(이 대화 기록에는 ✅E 쓰기가 없다) → 허용."""
    clear_counter("t-old")
    other = wrote("Edit", file_path="/w/src/app.ts", old_string="a", new_string="✅E")   # 다른 파일
    code, _ = run_hook(index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"),
                       session_id="t-old", transcript=[other])
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 이전 대화의 ✅E → 허용")


def test_e_written_by_bash_heredoc_blocks():
    clear_counter("t-bash")
    cmd = "cat >> CURRENT_SESSION.md <<'EOF'\n> **현재 상태**: ✅ E 완료\nEOF"
    code, _ = run_hook(index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅ E 완료", "✅ E 완료"),
                       session_id="t-bash", transcript=[wrote("Bash", command=cmd)])
    assert code == 2, f"expected 2, got {code}"
    clear_counter("t-bash")
    print("  PASS: Bash 로 ✅E 를 쓴 것도 본다 → 차단")


def test_reading_the_session_file_is_not_writing_e():
    """gate-e Step 5 와 같은 읽기 명령만 돌린 대화가 ✅E 를 썼다고 잡혀 막혔다(2026-11-05 재현)."""
    args = (index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"))
    for i, cmd in enumerate(('grep -c "✅E" CURRENT_SESSION.md', 'grep "✅E" CURRENT_SESSION.md 2>/dev/null | head -3',
                             'cat CURRENT_SESSION.md | grep -n "✅ E" 2>&1')):
        clear_counter(f"t-read{i}")
        code, _ = run_hook(*args, session_id=f"t-read{i}", transcript=[wrote("Bash", command=cmd)])
        assert code == 0, f"{cmd!r}: expected 0, got {code}"
        clear_counter(f"t-read{i}")
    print("  PASS: 세션 문서를 읽기만 한 명령 → 허용")


def test_shell_writes_still_count_as_writing_e():
    args = (index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"))
    for i, cmd in enumerate(("sed -i 's/D (확인 대기)/✅E 완료/' CURRENT_SESSION.md", "echo '✅E 완료' > CURRENT_SESSION.md",
                             "echo '✅E' | tee -a CURRENT_SESSION.md",
                             "python3 - <<'EOF'\np='CURRENT_SESSION.md'\nopen(p,'w').write('✅E')\nEOF")):
        clear_counter(f"t-write{i}")
        code, _ = run_hook(*args, session_id=f"t-write{i}", transcript=[wrote("Bash", command=cmd)])
        assert code == 2, f"{cmd!r}: expected 2, got {code}"
        clear_counter(f"t-write{i}")
    print("  PASS: 셸로 실제로 쓴 것은 계속 잡는다")


def test_gate_d_block_stays_released_after_max():
    """해제 때 카운터를 지우면 2 2 2 0 2 2 2 0 으로 되풀이한다(2026-11-05 재현)."""
    clear_counter("t-dcycle")
    args = (index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"))
    runs = [run_hook(*args, session_id="t-dcycle", transcript=[wrote_e()]) for _ in range(MAX_BLOCKS + 5)]
    assert [c for c, _ in runs] == [2] * MAX_BLOCKS + [0] * 5, [c for c, _ in runs]
    assert sum("강제" in out or "미해소" in out for _, out in runs[MAX_BLOCKS:]) <= 1, "해제 알림은 한 번만"
    clear_counter("t-dcycle")
    print("  PASS: Gate D 차단은 풀린 뒤 다시 막지 않고 알림도 한 번")


def test_gate_d_block_releases_after_max():
    clear_counter("t-dmax")
    args = (index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"))
    codes = [run_hook(*args, session_id="t-dmax", transcript=[wrote_e()])[0] for _ in range(MAX_BLOCKS + 1)]
    assert codes == [2] * MAX_BLOCKS + [0], codes
    clear_counter("t-dmax")
    print(f"  PASS: Gate D 차단도 {MAX_BLOCKS}회 뒤 해제")


def test_gate_d_marker_needs_both_counts():
    """표지 하나만 있으면 기록으로 보지 않는다(자율 레인 가드와 같은 판정)."""
    clear_counter("t-half")
    half = current_md("SESS-1", "✅E 완료", "✅E 완료") + "## Gate D 검증\n\n- self-debug 1회\n"
    code, _ = run_hook(index_yaml("SESS-1", "✅E"), half, session_id="t-half", transcript=[wrote_e()])
    assert code == 2, f"expected 2, got {code}"
    clear_counter("t-half")
    print("  PASS: 표지 하나만 → 차단")


def test_e_in_index_only_without_session_doc_blocks():
    """CURRENT_SESSION.md 를 쓰지 않고 SESSION_INDEX.md 에만 ✅E 를 쓴 경우(재생 실험 1회) → 차단."""
    clear_counter("t-idx")
    stub = "# 현재 세션 상태\n\n> **현재 상태**: 세션 없음\n"
    row = wrote("Edit", file_path="/w/SESSION_INDEX.md", old_string="| X |", new_string="| AI-REF-1 | t | repo | ✅E (완료) |")
    code, err = run_hook(index_yaml("AI-REF-1", "✅E"), stub, session_id="t-idx", transcript=[row])
    assert code == 2 and "Gate D" in err, f"expected 2, got {code}: {err}"
    clear_counter("t-idx")
    print("  PASS: SESSION_INDEX 에만 ✅E, 세션 문서 없음 → 차단")


def test_gate_d_markers_moved_to_archive_allows():
    """doc-cleanup 등으로 본문이 아카이브로 옮겨졌어도 이 대화가 D 표지를 썼으면 기록으로 본다."""
    clear_counter("t-arch")
    arch = wrote("Write", file_path="/w/tasks/archive/ARCHIVE_X.md", content=GATE_D)
    code, _ = run_hook(index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"),
                       session_id="t-arch", transcript=[wrote_e(), arch])
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 이 대화가 아카이브에 D 표지를 씀 → 허용")


def test_doc_cleanup_in_this_conversation_allows():
    clear_counter("t-clean")
    skill = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill",
                                                           "input": {"skill": "patrick-work-harness:doc-cleanup"}}]}}
    code, _ = run_hook(index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"),
                       session_id="t-clean", transcript=[wrote_e(), skill])
    assert code == 0, f"expected 0, got {code}"
    print("  PASS: 이 대화가 doc-cleanup 을 부름(본문이 옮겨짐) → 허용")


def _started(minutes):
    """대화의 첫 줄 — 지금부터 `minutes` 분 앞뒤에 시작했다."""
    at = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=minutes)
    return {"type": "user", "timestamp": at.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "message": {"content": "시작"}}


#: 다른 폴더에 임시 저장소를 만드는 명령 — 이 프로젝트의 문서는 건드리지 않는다
ELSEWHERE = wrote("Bash", command="cat > /tmp/mk.sh <<'E'\nprintf '✅E 완료' > CURRENT_SESSION.md\nprintf '✅E' > SESSION_INDEX.md\nE")


def test_e_written_for_another_folder_allows():
    """시험용 저장소를 만드는 스크립트의 ✅E 를 이 프로젝트의 것으로 읽어, 열린 세션이 없는 대화를 막았다 (GATE-E-FOREIGN-E-1)."""
    clear_counter("t-else")
    stub = "# 현재 세션 상태\n\n> **세션 ID**: (미정 — /gate-a로 시작)\n> **현재 상태**: 세션 없음\n"
    code, err = run_hook(index_yaml("SESS-1", "⏸ 예정"), stub, session_id="t-else", transcript=[_started(-30), ELSEWHERE])
    assert code == 0, f"문서에 ✅E 가 없다 — expected 0, got {code}: {err}"
    closed = (index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"))
    code, err = run_hook(*closed, session_id="t-else", transcript=[_started(+30), ELSEWHERE])
    assert code == 0, f"✅E 는 대화가 시작되기 전에 쓰였다 — expected 0, got {code}: {err}"
    clear_counter("t-else")
    print("  PASS: 다른 폴더에 쓴 ✅E → 허용")


def test_e_written_after_the_conversation_began_still_blocks():
    """문서 확인이 진짜 누락까지 놓아주지 않는다 — 두 문서 중 어느 쪽에 쓴 것이든, 시작 시각을 모를 때도 막는다."""
    row = wrote("Edit", file_path="/w/SESSION_INDEX.md", old_string="| X |", new_string="| SESS-1 | t | repo | ✅E |")
    stub = "# 현재 세션 상태\n\n> **현재 상태**: 세션 없음\n"
    done = current_md("SESS-1", "✅E 완료", "✅E 완료")
    for i, (cur, lines) in enumerate(((done, [_started(-30), wrote_e()]), (stub, [_started(-30), row]), (done, [wrote_e()]))):
        clear_counter(f"t-since{i}")
        code, err = run_hook(index_yaml("SESS-1", "✅E"), cur, session_id=f"t-since{i}", transcript=lines)
        assert code == 2 and "Gate D" in err, f"{i}: expected 2, got {code}: {err}"
        clear_counter(f"t-since{i}")
    print("  PASS: 이 대화가 닫은 세션은 계속 막는다")


def test_mention_of_previous_e_in_new_session_allows():
    """새 세션(A)을 열며 「직전 세션: … ✅E」만 썼다 → 이 대화가 세션을 닫은 것이 아니다 → 허용 (2026-10-29 실사용 오탐)."""
    clear_counter("t-mention")
    cur = wrote("Write", file_path="/w/CURRENT_SESSION.md",
                content="> **현재 상태**: A (승인 대기)\n> **직전 세션**: SESS-0 ✅E (2026-10-29)\n")
    idx = wrote("Edit", file_path="/w/SESSION_INDEX.md", old_string='gate: "✅E"',
                new_string='gate: "A (승인 대기) — 직전 SESS-0 ✅E"')
    code, err = run_hook(index_yaml("SESS-1", "A (승인 대기)"), current_md("SESS-1", "A (승인 대기)", "A (승인 대기)"),
                         session_id="t-mention", transcript=[cur, idx])
    assert code == 0, f"expected 0, got {code}: {err}"
    clear_counter("t-mention")
    print("  PASS: 새 세션에서 직전 세션 ✅E 언급만 → 허용")


# --- 아카이브의 Gate D 표지 (GATE-E-ARCHIVE-D-1, 2026-12-22) ---
# 정리 대화가 ✅E 세션 문서를 다시 쓰며 Gate D 블록을 지우면 기록은 아카이브에만 남는다 — 그때 막았다(1회).

ANSWERS = ".claude/harness-answers.yml"
ARCHIVE_YML = 'archive_path: "state/archive"   # 시험용\n'
ARCHIVE_DIR = "state/archive"
GATE_D_KO = "## Gate D — 검증 (2026-12-22)\n\n- 2-B 루프: self-debug 1회 — 한글 본문\n- 실패 0건 — **FIX-B 0건 · DEP 0건**\n"


def _archive_run(sid, files, transcript=None, name="SESS-1", **kw):
    """세션 문서에는 Gate D 블록이 없고 이 대화가 ✅E 만 쓴 상태(실제 오탐의 모양)로 실행. name: 세션 문서의 세션 ID."""
    clear_counter(sid)
    code, err = run_hook(index_yaml(name, "✅E"), current_md(name, "✅E 완료", "✅E 완료"),
                         session_id=sid, transcript=[wrote_e()] if transcript is None else transcript,
                         extra_files=files, **kw)
    clear_counter(sid)
    return code, err


def test_archive_with_gate_d_markers_allows():
    """그 세션의 아카이브에 두 표지가 있으면 기록으로 본다 — 2026-12-22 실제 오탐 재현."""
    code, err = _archive_run("t-arcd-ok", {ANSWERS: ARCHIVE_YML,
                                           f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_SESS-1.md": "# 아카이브\n\n" + GATE_D_KO})
    assert code == 0, f"expected 0, got {code}: {err}"
    print("  PASS: 아카이브에 두 표지 → 허용")


def test_archive_with_one_marker_blocks():
    code, err = _archive_run("t-arcd-half", {ANSWERS: ARCHIVE_YML,
                                             f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_SESS-1.md": "## Gate D\n\n- self-debug 0회\n"})
    assert code == 2 and "Gate D" in err, f"expected 2, got {code}: {err}"
    print("  PASS: 아카이브에 표지 하나뿐 → 차단")


def test_archive_of_other_session_blocks():
    """이름 끝이 정확히 `_세션ID.md` 인 것만 — 이름이 비슷한 다른 세션의 아카이브는 기록이 아니다."""
    code, err = _archive_run("t-arcd-other", {ANSWERS: ARCHIVE_YML,
                                              f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_SESS-10.md": GATE_D_KO,
                                              f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_X-SESS-1.md": GATE_D_KO,
                                              f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_A_SESS-1.md": GATE_D_KO,
                                              f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_SESS-1.md.bak": GATE_D_KO})
    assert code == 2, f"expected 2, got {code}: {err}"
    print("  PASS: 다른 세션의 아카이브만 → 차단")


def test_bad_archive_settings_block():
    """잘못된 설정 셋 — 키 없음 · 자리표시 · 없는 폴더 — 은 아카이브 검사만 빠지고 차단은 그대로(통과로 빠지지 않는다)."""
    archive = {f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_SESS-1.md": GATE_D_KO}
    cases = {
        "키 없음": {ANSWERS: "worklog_path: \"w.md\"\n", **archive},
        "자리표시": {ANSWERS: 'archive_path: "<archive_path>"\n', **archive},
        "없는 폴더": {ANSWERS: 'archive_path: "nowhere/archive"\n', **archive},
    }
    for i, (name, files) in enumerate(cases.items()):
        code, err = _archive_run(f"t-arcd-bad{i}", files)
        assert code == 2 and "Traceback" not in err, f"{name}: expected 2, got {code}: {err}"
    print("  PASS: 잘못된 설정 셋 → 모두 차단")


def test_unreadable_archive_does_not_hide_good_one():
    """같은 세션의 못 읽는 아카이브 하나가 정상 아카이브를 건너뛰게 하지 않는다."""
    code, err = _archive_run("t-arcd-mixed", {ANSWERS: ARCHIVE_YML,
                                              f"{ARCHIVE_DIR}/ARCHIVE_2026-12-01_SESS-1.md": None,
                                              f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_SESS-1.md": GATE_D_KO})
    assert code == 0, f"expected 0, got {code}: {err}"
    print("  PASS: 못 읽는 아카이브 + 정상 아카이브 → 허용")


def test_only_unreadable_archive_blocks():
    code, err = _archive_run("t-arcd-unread", {ANSWERS: ARCHIVE_YML,
                                               f"{ARCHIVE_DIR}/ARCHIVE_2026-12-22_SESS-1.md": None})
    assert code == 2 and "Traceback" not in err, f"expected 2, got {code}: {err}"
    print("  PASS: 못 읽는 아카이브만 → 차단")


# --- 날짜로 시작하는 세션 ID 의 아카이브 (SESSION-ID-DATE-1, 2026-12-24) ---
# 이름에 날짜가 이미 있으면 아카이브 파일 이름에는 날짜가 한 번만 든다 — 두 번 든 이름을 찾아 있는 기록을 못 찾았다.

DATE_SID = "2026-12-24_TURN-2"


def _dated_archive(sid=DATE_SID, body=GATE_D_KO):
    return f"# 아카이브\n\n> **세션 ID**: {sid} (둘째 회차)\n\n{body}"


def _dated_run(sid, archives):
    files = {f"{ARCHIVE_DIR}/{name}": body for name, body in archives.items()}
    return _archive_run(sid, {ANSWERS: ARCHIVE_YML, **files}, name=DATE_SID)


def test_date_first_session_finds_its_archive():
    """날짜가 한 번 든 파일 · 끝낸 날이 달라 파일의 날짜만 다른 파일(실제로 1개 있다) · 날짜가 두 번 든 파일."""
    for i, name in enumerate(("ARCHIVE_2026-12-24_TURN-2.md", "ARCHIVE_2026-12-25_TURN-2.md",
                              "ARCHIVE_2026-12-24_2026-12-24_TURN-2.md")):
        code, err = _dated_run(f"t-dated-ok{i}", {name: _dated_archive()})
        assert code == 0, f"{name}: expected 0, got {code}: {err}"
    print("  PASS: 날짜로 시작하는 세션의 아카이브 → 허용")


def test_same_name_of_another_day_blocks():
    """이름은 같고 날짜만 다른 회차의 기록을 이 회차의 것으로 인정하지 않는다 — 안에 적힌 이름으로 가른다."""
    code, err = _dated_run("t-dated-other", {
        "ARCHIVE_2026-12-23_TURN-2.md": _dated_archive("2026-12-23_TURN-2"),
        "ARCHIVE_2026-12-24_TURN-2.md": _dated_archive("TURN-2"),
        "ARCHIVE_2026-12-24_TURN-20.md": _dated_archive("2026-12-24_TURN-20"),
        "ARCHIVE_2026-12-24_A_TURN-2.md": _dated_archive()})
    assert code == 2 and "Gate D" in err, f"expected 2, got {code}: {err}"
    print("  PASS: 이름이 같은 다른 날 회차의 아카이브 → 차단")


def test_date_first_archive_without_a_name_inside_blocks():
    code, err = _dated_run("t-dated-noname", {"ARCHIVE_2026-12-24_TURN-2.md": "# 아카이브\n\n" + GATE_D_KO})
    assert code == 2 and "Traceback" not in err, f"expected 2, got {code}: {err}"
    print("  PASS: 본문에 세션 이름이 없는 아카이브 → 차단")


def test_date_first_archive_with_one_marker_blocks():
    code, err = _dated_run("t-dated-half", {"ARCHIVE_2026-12-24_TURN-2.md": _dated_archive(body="## Gate D\n\n- self-debug 0회\n")})
    assert code == 2, f"expected 2, got {code}: {err}"
    print("  PASS: 날짜로 시작하는 세션 · 표지 하나뿐 → 차단")


def test_unreadable_dated_archive_does_not_hide_good_one():
    code, err = _dated_run("t-dated-mixed", {"ARCHIVE_2026-12-01_TURN-2.md": None, "ARCHIVE_2026-12-24_TURN-2.md": _dated_archive()})
    assert code == 0, f"expected 0, got {code}: {err}"
    print("  PASS: 날짜로 시작하는 세션 · 못 읽는 아카이브 + 정상 아카이브 → 허용")


def test_block_message_names_the_archive_with_one_date():
    """막는 글이 알려 주는 파일 이름은 실제로 짓는 이름과 같다. 보통 이름은 그대로다."""
    code, err = _dated_run("t-dated-msg", {})
    assert code == 2 and "`ARCHIVE_날짜_TURN-2.md`" in err and f"세션 '{DATE_SID}'" in err, f"got {code}: {err}"
    code, err = _archive_run("t-plain-msg", {ANSWERS: ARCHIVE_YML})
    assert code == 2 and "`ARCHIVE_날짜_SESS-1.md`" in err, f"got {code}: {err}"
    print("  PASS: 막는 글의 아카이브 이름에 날짜 한 번")


def test_archive_is_read_only_when_about_to_block():
    """아카이브는 다른 기록이 모두 없을 때만 읽는다 — 읽으면 멈추는 FIFO 를 아카이브 자리에 두고, 멈추지 않아야 한다.

    ✅E 를 쓰지 않은 대화 · 세션 문서에 Gate D 블록이 있는 대화 둘 다. Stop 훅은 응답마다 돌기 때문이다.
    """
    if not hasattr(os, "mkfifo"):
        print("  SKIP: FIFO 없음(Windows)")
        return

    def fifo(base):
        os.mkfifo(os.path.join(base, ARCHIVE_DIR, "ARCHIVE_2026-12-22_SESS-1.md"))

    files = {ANSWERS: ARCHIVE_YML, ARCHIVE_DIR: None}
    for i, (cur, transcript) in enumerate((
            (current_md("SESS-1", "✅E 완료", "✅E 완료"), []),
            (current_md("SESS-1", "✅E 완료", "✅E 완료") + GATE_D, [wrote_e()]))):
        sid = f"t-arcd-order{i}"
        clear_counter(sid)
        try:
            code, err = run_hook(index_yaml("SESS-1", "✅E"), cur, session_id=sid, transcript=transcript,
                                 extra_files=files, prepare=fifo, timeout=10)
        except subprocess.TimeoutExpired:
            raise AssertionError(f"경우 {i}: 아카이브를 읽어 멈췄다")
        finally:
            clear_counter(sid)
        assert code == 0, f"경우 {i}: expected 0, got {code}: {err}"
    print("  PASS: ✅E 안 씀 · 세션 문서에 기록 있음 → 아카이브를 읽지 않음")


# --- 원장 물음 (LEDGER-ASK-1, 2026-12-25) ---
# `/gate-e` 를 부르지 않고 닫은 회차가 세션 원장에서 빠졌다. 닫은 대화에서 회차마다 한 번 묻고, 답하지 않아도 더 막지 않는다.

LEDGER = f"{ARCHIVE_DIR}/session-ledger.jsonl"
LONG_AGO, FAR_AHEAD = "2026-12-01T00:00:00.000Z", "2999-01-01T00:00:00.000Z"


def _row(sid, ts="2026-12-24T10:00:00+09:00"):
    return json.dumps({"kind": "session", "session_id": sid, "ts": ts}) + "\n"


def _closed(sid):
    return f"final_status: ✅E\n\n# 아카이브\n\n> **세션 ID**: {sid}\n\n{GATE_D_KO}"


class _LedgerProject:
    """폴더와 상태 폴더가 실행 사이에 남는 프로젝트 — 「한 번만 묻는다」를 보려면 두 번 돌려야 한다."""

    def __init__(self, tmp, files=None, state="E", answers=ARCHIVE_YML):
        self.base, self.state = os.path.join(tmp, "프로젝트 하나"), os.path.join(tmp, "state")
        os.makedirs(self.state)
        gate = "✅E 완료" if state == "E" else "C (진행 중)"
        self.write("SESSION_INDEX.md", index_yaml("SESS-1", "✅E" if state == "E" else "C (진행 중)"))
        self.write("CURRENT_SESSION.md", current_md("SESS-1", gate, gate))
        self.write(ANSWERS, answers)
        for rel, text in (files or {}).items():
            self.write(rel, text)

    def write(self, rel, text):
        path = os.path.join(self.base, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def stop(self, conversation="c1", start=LONG_AGO, state=None, talk="SESS-1 MID-1 OPEN-1 OLD-1"):
        log = os.path.join(self.base, "t.jsonl")
        with open(log, "w", encoding="utf-8") as f:
            f.write('{"type":"summary"}\n' + (json.dumps({"type": "user", "timestamp": start}) + "\n" if start else "")
                    + talk + "\n")
        proc = subprocess.run([sys.executable, SCRIPT], input=json.dumps({"session_id": conversation, "transcript_path": log}),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env={**os.environ, "GATE_E_GUARD_BASE": self.base, "HARNESS_STATE_DIR": state or self.state,
                                   "TMPDIR": CHILD_TMP})
        return proc.returncode, proc.stderr


def test_closed_cycle_without_ledger_line_is_asked_once():
    with tempfile.TemporaryDirectory() as tmp:
        p = _LedgerProject(tmp)
        code, err = p.stop()
        assert code == 2 and "SESS-1: python3" in err and "--finding" in err and p.base in err, f"got {code}: {err}"
        for conversation in ("c1", "c2"):
            code, err = p.stop(conversation)
            assert code == 0, f"{conversation}: 답하지 않은 회차를 다시 막았다: {err}"
    print("  PASS: 원장에 없는 닫은 회차 → 한 번만 묻는다(새 대화에서도)")


def test_asked_command_writes_the_line():
    """물음에 적힌 명령이 그대로 돌고(빈칸이 든 경로), 돌린 뒤에는 원장에 줄이 있다."""
    with tempfile.TemporaryDirectory() as tmp:
        p = _LedgerProject(tmp, {LEDGER: _row("OLD-1"), f"{ARCHIVE_DIR}/ARCHIVE_2026-12-24_MID-1.md": _closed("MID-1")})
        code, err = p.stop()
        assert code == 2, f"got {code}: {err}"
        for line in [x.split(": ", 1)[1] for x in err.splitlines() if ": python3 " in x]:
            args = shlex.split(line.replace("--base <이 작업을 시작하기 전 커밋>", "").replace("<모델 ID>", "m"))
            subprocess.run([sys.executable, *args[1:]], check=True, capture_output=True)
        with open(os.path.join(p.base, LEDGER), encoding="utf-8") as f:
            ids = [json.loads(x)["session_id"] for x in f]
        assert sorted(ids) == ["MID-1", "OLD-1", "SESS-1"], ids
    print("  PASS: 물음의 명령을 돌리면 지금 회차와 넘어간 회차가 모두 적힌다")


def test_cycle_passed_in_one_response_is_asked_from_its_archive():
    """한 응답에서 닫고 다음 회차로 넘어가면 세션 문서에는 다음 회차만 있다. 하루가 지난 것 · 열린 것은 묻지 않는다.

    MID-1 을 빠뜨리고 다음 회차를 적은 원장이다 — 원장의 마지막 줄이 더 나중이어도 앞의 것을 찾는다."""
    with tempfile.TemporaryDirectory() as tmp:
        p = _LedgerProject(tmp, {
            LEDGER: _row("NEXT-1", "2999-01-01T00:00:00+09:00"),
            f"{ARCHIVE_DIR}/ARCHIVE_2026-12-24_MID-1.md": _closed("MID-1"),
            f"{ARCHIVE_DIR}/ARCHIVE_2026-12-24_OPEN-1.md": _closed("OPEN-1").replace("✅E", "D"),
            f"{ARCHIVE_DIR}/ARCHIVE_2026-12-20_OLD-1.md": _closed("OLD-1")}, state="C")
        os.utime(os.path.join(p.base, ARCHIVE_DIR, "ARCHIVE_2026-12-20_OLD-1.md"), (1787000000, 1787000000))
        code, err = p.stop()
        assert code == 2 and "MID-1: python3" in err and "--doc" in err, f"got {code}: {err}"
        assert "OPEN-1" not in err and "OLD-1" not in err and "SESS-1" not in err, err
    print("  PASS: 한 응답에서 넘어간 회차 → 아카이브로 묻는다")


def test_cycle_closed_by_an_earlier_conversation_is_not_asked():
    """닫은 뒤에 세션 문서만 고친 새 대화 — 문서의 시각은 새것이어도 아카이브의 시각이 대화보다 앞선다."""
    with tempfile.TemporaryDirectory() as tmp:
        rel = f"{ARCHIVE_DIR}/ARCHIVE_2026-12-20_SESS-1.md"
        p = _LedgerProject(tmp, {rel: _closed("SESS-1")})
        os.utime(os.path.join(p.base, rel), (1787000000, 1787000000))
        code, err = p.stop()
        assert code == 0 and not err, f"got {code}: {err}"
    print("  PASS: 앞 대화가 닫은 회차 → 문서만 고쳐도 묻지 않는다")


def test_slimmed_document_is_asked_from_its_archive():
    """닫자마자 세션 문서를 정리하면 Gate D 결과는 아카이브에만 있다 — 그 아카이브를 읽는 명령을 준다."""
    with tempfile.TemporaryDirectory() as tmp:
        p = _LedgerProject(tmp, {f"{ARCHIVE_DIR}/ARCHIVE_2026-12-24_SESS-1.md": _closed("2026-12-24_SESS-1")})
        code, err = p.stop()
        assert code == 2 and err.count(": python3 ") == 1 and "--doc" in err and "--base" in err, f"got {code}: {err}"
    print("  PASS: 정리된 세션 문서 → 아카이브로 한 번 묻는다")


def test_unreadable_archive_does_not_hide_the_question():
    with tempfile.TemporaryDirectory() as tmp:
        p = _LedgerProject(tmp, {f"{ARCHIVE_DIR}/ARCHIVE_2026-12-24_MID-1.md": _closed("MID-1")})
        with open(os.path.join(p.base, ARCHIVE_DIR, "ARCHIVE_2026-12-24_BAD-1.md"), "wb") as f:
            f.write("한글".encode("cp949"))
        code, err = p.stop()
        assert code == 2 and "MID-1: python3" in err and "SESS-1: python3" in err, f"got {code}: {err}"
    print("  PASS: 못 읽는 아카이브 하나 → 나머지는 묻는다")


def test_nothing_to_ask_is_quiet():
    done = {LEDGER: _row("SESS-1")}
    for name, kw, stop in (
            ("원장에 줄이 있음", {"files": done}, {}),
            ("날짜만 다르게 붙은 같은 회차", {"files": {LEDGER: _row("2026-12-24_SESS-1")}}, {}),
            ("이 대화가 시작하기 전에 닫음", {}, {"start": FAR_AHEAD}),
            ("대화 시작 시각을 모름", {}, {"start": None}),
            ("원장을 둘 곳이 없음", {"answers": "worklog_path: \"w.md\"\n"}, {}),
            ("열린 회차", {"state": "C"}, {}),
            ("이 대화에 나온 적 없는 회차", {}, {"talk": "다른 이야기"})):
        with tempfile.TemporaryDirectory() as tmp:
            code, err = _LedgerProject(tmp, **kw).stop(**stop)
            assert code == 0 and not err, f"{name}: got {code}: {err}"
    print("  PASS: 물을 것이 없는 일곱 경우 → 조용하다")


def test_ledger_question_needs_a_place_to_remember():
    """물은 이름을 적지 못하면 묻지 않는다 — 적지 못한 채 막으면 응답마다 막힌다. 그 자리에 폴더를 두어 쓰기만 실패하게 한다."""
    with tempfile.TemporaryDirectory() as tmp:
        p = _LedgerProject(tmp)
        assert p.stop()[0] == 2
        (name,) = [x for x in os.listdir(p.state) if "ledger" in x]
        other = os.path.join(tmp, "state2")
        os.makedirs(os.path.join(other, name))
        code, err = p.stop(state=other)
        assert code == 0 and "Traceback" not in err, f"got {code}: {err}"
    print("  PASS: 물은 이름을 적지 못함 → 막지 않는다")


# --- 횟수 파일 자리 (SEC-FIX-4-a, 2026-12-22) ---
# 공유 임시 폴더에 세션 ID 로 지은 이름을 두면 같은 PC 의 다른 계정이 그 자리에 파일을 먼저 둘 수 있었다.

def _mismatch():
    return index_yaml("SESS-1", "✅E (2026-05-18, PASS)"), current_md("SESS-1", "D (확인 대기)", "D (확인 대기)")


def test_counter_lives_in_state_dir():
    """막으면 횟수 파일이 상태 폴더에 생기고, 공유 임시 폴더에는 생기지 않는다."""
    sid = "t-state-where"
    clear_counter(sid)
    _remove(old_counter_file(sid))
    code, _ = run_hook(*_mismatch(), session_id=sid)
    assert code == 2, f"expected 2, got {code}"
    assert _read(counter_file(sid)) == "1", f"상태 폴더 횟수: {_read(counter_file(sid))!r}"
    assert not os.path.exists(old_counter_file(sid)), "공유 임시 폴더에 횟수 파일이 생겼다"
    clear_counter(sid)
    print("  PASS: 횟수 파일은 상태 폴더에만 생긴다")


def test_gate_d_counter_lives_in_state_dir():
    """Gate D 기록 카운터(`<세션>-gate-d`)도 상태 폴더에 생긴다."""
    sid = "t-state-gated"
    clear_counter(sid)
    _remove(old_counter_file(f"{sid}-gate-d"))
    code, _ = run_hook(index_yaml("SESS-1", "✅E"), current_md("SESS-1", "✅E 완료", "✅E 완료"),
                       session_id=sid, transcript=[wrote_e()])
    assert code == 2, f"expected 2, got {code}"
    assert _read(counter_file(f"{sid}-gate-d")) == "1", f"상태 폴더 횟수: {_read(counter_file(f'{sid}-gate-d'))!r}"
    assert not os.path.exists(old_counter_file(f"{sid}-gate-d")), "공유 임시 폴더에 횟수 파일이 생겼다"
    clear_counter(sid)
    print("  PASS: Gate D 기록 카운터도 상태 폴더에만 생긴다")


def test_planted_counter_in_shared_temp_is_ignored():
    """공유 임시 폴더의 옛 이름에 큰 숫자를 둔 파일이 있어도 막는다."""
    sid = "t-state-planted"
    clear_counter(sid)
    with open(old_counter_file(sid), "w", encoding="utf-8") as f:
        f.write("99")
    try:
        code, _ = run_hook(*_mismatch(), session_id=sid)
        assert code == 2, f"심어 둔 파일을 읽고 통과시켰다: exit {code}"
    finally:
        _remove(old_counter_file(sid))
        clear_counter(sid)
    print("  PASS: 공유 임시 폴더에 심어 둔 횟수 파일은 읽지 않는다")


def test_default_state_dir_under_claude_config():
    """HARNESS_STATE_DIR 이 없으면 CLAUDE_CONFIG_DIR/harness-state 에 만들고, 본인만 연다(0700)."""
    sid = "t-state-default"
    with tempfile.TemporaryDirectory() as cfg:
        code, _ = run_hook(*_mismatch(), session_id=sid,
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
        codes = [run_hook(*_mismatch(), session_id=sid, extra_env=env)[0] for _ in range(MAX_BLOCKS + 1)]
    assert codes == [2] * MAX_BLOCKS + [0], codes
    _remove(old_counter_file(sid))
    print("  PASS: 만들 수 없는 상태 폴더 → 임시 폴더로, 한도 그대로")


def test_relative_state_dir_is_not_used():
    """상대 경로 상태 폴더는 쓰지 않는다 — 작업 폴더에 아무것도 생기지 않고, 한도는 그대로다."""
    sid = "t-state-relative"
    _remove(old_counter_file(sid))
    with tempfile.TemporaryDirectory() as work:
        env = {"HARNESS_STATE_DIR": "rel-state"}
        codes = [run_hook(*_mismatch(), session_id=sid, extra_env=env, cwd=work)[0]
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
            codes = [run_hook(*_mismatch(), session_id=sid, extra_env={"HARNESS_STATE_DIR": ro})[0]
                     for _ in range(MAX_BLOCKS + 1)]
        finally:
            os.chmod(ro, 0o700)
    assert codes == [2] * MAX_BLOCKS + [0], codes
    _remove(old_counter_file(sid))
    print("  PASS: 쓸 수 없는 상태 폴더 → 임시 폴더로, 한도 그대로")


if __name__ == "__main__":
    tests = [
        test_active_session_allows,
        test_completed_consistent_allows,
        test_mismatch_blocks,
        test_different_session_allows,
        test_missing_index_allows,
        test_malformed_current_allows,
        test_loop_guard_releases_after_max,
        test_loop_guard_stays_released_after_max,
        test_stop_hook_active_allows,
        # Gate D 기록 없이 ✅E (2026-10-28)
        test_e_without_gate_d_written_this_session_blocks,
        test_e_with_gate_d_record_allows,
        test_e_from_earlier_session_allows,
        test_e_written_by_bash_heredoc_blocks,
        test_gate_d_block_releases_after_max,
        test_gate_d_block_stays_released_after_max,
        test_reading_the_session_file_is_not_writing_e,
        test_shell_writes_still_count_as_writing_e,
        test_gate_d_marker_needs_both_counts,
        test_e_in_index_only_without_session_doc_blocks,
        test_gate_d_markers_moved_to_archive_allows,
        test_doc_cleanup_in_this_conversation_allows,
        test_e_written_for_another_folder_allows,
        test_e_written_after_the_conversation_began_still_blocks,
        test_mention_of_previous_e_in_new_session_allows,
        # 아카이브의 Gate D 표지 (GATE-E-ARCHIVE-D-1)
        test_archive_with_gate_d_markers_allows,
        test_archive_with_one_marker_blocks,
        test_archive_of_other_session_blocks,
        test_bad_archive_settings_block,
        test_unreadable_archive_does_not_hide_good_one,
        test_only_unreadable_archive_blocks,
        test_archive_is_read_only_when_about_to_block,
        # 날짜로 시작하는 세션 ID 의 아카이브 (SESSION-ID-DATE-1)
        test_date_first_session_finds_its_archive,
        test_same_name_of_another_day_blocks,
        test_date_first_archive_without_a_name_inside_blocks,
        test_date_first_archive_with_one_marker_blocks,
        test_unreadable_dated_archive_does_not_hide_good_one,
        test_block_message_names_the_archive_with_one_date,
        # 원장 물음 (LEDGER-ASK-1)
        test_closed_cycle_without_ledger_line_is_asked_once,
        test_asked_command_writes_the_line,
        test_cycle_passed_in_one_response_is_asked_from_its_archive,
        test_cycle_closed_by_an_earlier_conversation_is_not_asked,
        test_slimmed_document_is_asked_from_its_archive,
        test_unreadable_archive_does_not_hide_the_question,
        test_nothing_to_ask_is_quiet,
        test_ledger_question_needs_a_place_to_remember,
        # 횟수 파일 자리 (SEC-FIX-4-a)
        test_counter_lives_in_state_dir,
        test_gate_d_counter_lives_in_state_dir,
        test_planted_counter_in_shared_temp_is_ignored,
        test_default_state_dir_under_claude_config,
        test_uncreatable_state_dir_falls_back_and_limit_holds,
        test_relative_state_dir_is_not_used,
        test_unwritable_state_dir_falls_back_and_limit_holds,
    ]
    print(f"gate-e-sync-guard.py 테스트 ({len(tests)}건)")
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
