#!/usr/bin/env python3
"""
세션 대시보드 HTML 자동 동기화 스크립트
CURRENT_SESSION.md/SESSION_INDEX.md를 읽어 session-dashboard.html을 맞춘다.
편집 도구를 쓴 직후(PostToolUse)와 응답이 끝날 때(Stop) 돈다 — 셸 명령으로
고친 세션 문서는 응답 끝에서만 그려진다(DASH-STOP-SYNC-1, 2026-12-24).

HSA-2(2026-05-28): 819줄 → 진입점(read_markdown·main)만 보존하는
얇은 진입점으로 슬림화. 파싱·렌더링은 동일 디렉토리의
`session_dashboard_parsers.py`·`session_dashboard_renderer.py`로 분리.
파일명·경로는 Stop hook 호환을 위해 불변.
"""

import os
import re
import sys
from pathlib import Path

# Windows cp949 콘솔 UnicodeEncodeError 방지 (Python 3.7+)
# 성공 메시지 print("✅ …") 가 터지면 바로 아래 except 가
# 그 예외를 잡아 "동기화 실패" 를 stderr 로 출력한다 —
# HTML 은 정상 생성됐는데 실패로 오보하는 구조.
# HARNESS-SYNC-RECONCILE-2-b (2026-08-07)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 동일 디렉토리 모듈 import 보장 (Stop hook 실행 시 cwd가 hook 디렉토리가 아닐 수 있음)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from session_dashboard_parsers import (  # noqa: E402
    gate_stage,
    parse_current_session,
    parse_gate_a_plan,
    parse_comprehension,
    parse_gate_documents,
    parse_session_index,
)
from session_dashboard_renderer import generate_html  # noqa: E402

try:
    from plan_gaps import gate_b_gap_notice, gate_b_gaps  # noqa: E402
except ImportError as _e:       # 일부 파일만 복사한 설치 — 화면은 그리고, 확인하지 못했다고 말한다
    _NOT_CHECKED = f"계획 검증을 확인하지 못함({type(_e).__name__})"

    def gate_b_gaps(content):
        return [_NOT_CHECKED] if re.search(r"^###[ \t]+검증 항목", content or "", re.MULTILINE) else []

    def gate_b_gap_notice(gaps, closing=False):
        return f"⚠️  {' · '.join(gaps)}"

# R-4-2-b: 3단 우선순위 (① custom env[테스트] → ② CLAUDE_PROJECT_DIR 파생 → ③ 절대경로 폴백)
#   error-topics-guard.py:38-43·gate-e-sync-guard.py:39-44와 동일 패턴 (정본 재사용)
PROJECT_ROOT = Path(
    os.environ.get("DASHBOARD_SYNC_BASE")
    or os.environ.get("CLAUDE_PROJECT_DIR")
    or os.environ.get("CLAUDE_PROJECT_DIR", ".")
)
CURRENT_SESSION_FILE = PROJECT_ROOT / "CURRENT_SESSION.md"
SESSION_INDEX_FILE = PROJECT_ROOT / "SESSION_INDEX.md"
OUTPUT_HTML = PROJECT_ROOT / "session-dashboard.html"
# 화면에서 그릴 때마다 달라지는 글은 맨 윗줄의 이 시각뿐이다. 문서에서 온 글은 `<` 가 바뀌어 들어가 여기에 맞지 않는다.
DRAWN_AT = re.compile(r'(<div class="last-updated">\s*📅 마지막 업데이트: )\d{4}-\d{2}-\d{2} \d{2}:\d{2}')


def read_markdown(file_path):
    """마크다운 파일 읽기"""
    if not file_path.exists():
        return ""
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def read_engine_version():
    """이 화면을 그리는 하네스의 버전. 읽는 모듈이 없거나 실패해도 화면은 떠야 한다 — 그때는 모른다고 적는다."""
    try:
        from session_ledger import engine_version

        return engine_version(str(PROJECT_ROOT))
    except Exception:
        return {"value": None, "source": "모름"}


def read_plan_progress(current_session):
    """「전체 계획 중 지금」 칸의 값 — plan_tier 1 의 계획 문서(`single_plan_file`)를 읽는다(DASH-PLAN-PROGRESS-1-b).

    설정 읽기는 `master-plan-stale-guard.py` 의 `_answer` 를 쓴다. plan_tier 2 는 아직 꼴을 모른다 — None(칸 없음).
    가드 파일이 없는 일부 복사 설치·설정 없음·파일 없음·읽기 실패도 모두 None 이다. 화면의 나머지는 그대로 뜬다.
    """
    try:
        import importlib.util

        from session_dashboard_parsers import parse_plan_progress

        guard_path = Path(os.path.dirname(os.path.abspath(__file__))) / "master-plan-stale-guard.py"
        spec = importlib.util.spec_from_file_location("_mpsg_answers", guard_path)
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        raw = read_markdown(PROJECT_ROOT / ".claude" / "harness-answers.yml")
        if guard._answer(raw, "plan_tier") != "1":
            return None
        name = guard._answer(raw, "single_plan_file")
        if not name or name.startswith(("${", "<")):
            return None
        path = Path(name) if os.path.isabs(name) else PROJECT_ROOT / name
        text = read_markdown(path)
        if not text:
            return None
        return parse_plan_progress(
            text, current_session.get("session_id", ""), current_session.get("work_topic", "")
        )
    except Exception:
        return None


def already_drawn(html_content):
    """화면 파일이 그린 시각만 빼고 이 내용 그대로인가. 읽지 못하면 아니라고 본다 — 새로 쓴다.

    응답이 끝날 때마다 도는데 시각만 바꿔 다시 쓰면, 화면을 git 에 올리는 프로젝트에 늘 바뀐 파일이 남는다.
    파일의 고친 시각으로 견주지 않는다 — 편집이 겹치면 옛 문서로 그린 화면이 새 문서보다 늦게 적힐 수 있다.
    """
    try:
        with open(OUTPUT_HTML, "r", encoding="utf-8") as f:
            drawn = f.read()
    except (OSError, ValueError):
        return False
    return DRAWN_AT.sub(r"\1", drawn, count=1) == DRAWN_AT.sub(r"\1", html_content, count=1)


def main():
    """메인 함수"""
    try:
        # 파일 읽기
        current_content = read_markdown(CURRENT_SESSION_FILE)
        index_content = read_markdown(SESSION_INDEX_FILE)

        if not current_content or not index_content:
            print(
                "⚠️  CURRENT_SESSION.md 또는 SESSION_INDEX.md를 찾을 수 없습니다.",
                file=sys.stderr,
            )
            return

        # 데이터 파싱
        current_session = parse_current_session(current_content)
        # Gate A 계획(사람 검토용 패널). 계획이 없거나 형식이 달라 못 읽으면
        # 빈 dict → 렌더러가 패널을 생략한다(대시보드는 계속 뜬다).
        gate_a_plan = parse_gate_a_plan(current_content)
        # Gate A~D 블록 전문(고르지 않은 원문). 블록이 없으면 빈 목록 → 패널 생략.
        gate_docs = parse_gate_documents(current_content)
        # 이해 브리핑 4항목·Gate B 질문 → 화면 맨 위 이해 패널.
        comprehension = parse_comprehension(current_content)
        gaps = gate_b_gaps(current_content)
        if gaps:
            comprehension["verify"] = dict(comprehension.get("verify") or {}, gaps=gaps)
        (
            sessions,
            last_updated,
            current_title,
            priority_note,
            last_completed_title,
            project,
            gate_status,
            next_action,
        ) = parse_session_index(index_content)

        # HTML 생성
        html_content = generate_html(
            current_session,
            sessions,
            last_updated,
            current_title,
            priority_note,
            last_completed_title,
            project,
            gate_status,
            next_action,
            gate_a_plan,
            gate_docs,
            comprehension,
            engine_version=read_engine_version(),
            plan_progress=read_plan_progress(current_session),
        )

        # 파일 저장
        same = already_drawn(html_content)
        if not same:
            with open(OUTPUT_HTML, "w", encoding="utf-8") as f:
                f.write(html_content)

        print(f"✅ session-dashboard.html 동기화 완료{' — 바뀐 것 없음' if same else ''} ({OUTPUT_HTML})")

        # 계획 단계(A·B)에서는 말하지 않는다 — 정상 절차도 블록을 먼저 쓰고 판정기를 돌려, 그 사이는 늘 빈칸이다.
        # 표준 오류로 찍는다 — 이 스크립트를 부르며 `>/dev/null` 로 출력을 버려도 남는다.
        stage = gate_stage(current_content)
        if gaps and stage in ("C", "D", "E"):
            print(gate_b_gap_notice(gaps, closing=stage == "E"), file=sys.stderr)

    except Exception as e:
        print(
            f"❌ session-dashboard.html 동기화 실패: {e}",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
