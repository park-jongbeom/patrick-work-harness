"""HSA-2 분할 회귀 가드 테스트 (HSA-2-b fixture+golden 재설계)

HSA-2(2026-05-28) `session-dashboard-sync.py` 819줄을 3 모듈
(parsers + renderer + sync 진입점)로 분할한 직후 회귀 가드.
HSA-2-b(2026-05-28) T2를 시점 무관 fixture+golden 경로로 재설계 —
이전 baseline 환경변수·subprocess·`/tmp` 의존 제거(HSA-2-FIXB-1 해소).

T1: import 정합 — 3 모듈 import 가능 + 5 핵심 함수 호출 가능
T2: HTML byte-for-byte 동등성 — 인라인 fixture markdown → `parse_*` →
    `generate_html` → `fixtures/dashboard_golden.html`과 비교.
    타임스탬프 2곳(최종 동기화·마지막 업데이트)만 정규식 마스킹.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

FIXTURES_DIR = HOOKS_DIR / "fixtures"
GOLDEN_HTML = FIXTURES_DIR / "dashboard_golden.html"

# 시점 무관 fixture markdown — Gate B 시점 1회 확정. 변경 시 golden 재생성 필요.
FIXTURE_CURRENT_SESSION_MD = """\
# 현재 세션 상태

> **세션 ID**: HSA-FIXTURE-1 (고정 입력 회귀 가드 — HSA-2-b 도입)
> **세션 주제**: 고정 입력 배너 제목 회귀 가드
> **작업 의도**: 의도 필드가 있을 때 배너 본문이 priority_note 대신 이 문장을 쓰는지 검증한다.
> **현재 상태**: ✅E 완료

---

## 대시보드

| 항목 | 값 |
|------|-----|
| 현재 Gate | **✅E 완료** |
| Gate 진행 | A✅ → B✅ → C✅ → E✅ |
| 변경 파일 | 2 (NEW 1 / MODIFY 1) |
| 저장소 | plans |
| 착수일 | 2026-01-01 |
| 완료일 | 2026-01-01 |
| R/V/D 분해 | R=0 / V=1 / D=1 |
| Gate별 권장 모델 | B: Sonnet 4.6 (medium/off) |
"""

FIXTURE_SESSION_INDEX_MD = """\
---
project: "Fixture Project"
last_updated: "2026-01-01"
gate: "A (승인 대기) — FIXTURE-A"
next_action: "Gate A 승인 후 /gate-c 시작."
priority_note: "FIXTURE — 시점 무관 회귀 가드"
sessions: []
---

# 세션 인덱스

## 현재 세션

| 세션 ID | 제목 | 저장소 | 상태 |
|---------|------|--------|------|
| FIXTURE-A | 활성 fixture 세션 | plans | A (승인 대기) |

## 최근 완료 세션

| 세션 ID | 제목 | 저장소 | 상태 |
|---------|------|--------|------|
| FIXTURE-1 | 고정 입력 회귀 가드 | plans | ✅E |
| FIXTURE-2 | 두번째 fixture | plans | ✅E |
"""

# 타임스탬프 마스킹 — renderer가 datetime.now()를 2곳에 주입한다:
#   (1) 푸터 "최종 동기화: {now}"
#   (2) 헤더 "📅 마지막 업데이트: {now} KST"
# golden 생성 시각과 테스트 실행 시각이 달라도 회귀 아님 → 둘 다 마스킹.
TIMESTAMP_RE = re.compile(
    r"(최종 동기화|마지막 업데이트):\s*\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}"
)


def _mask(html_text):
    return TIMESTAMP_RE.sub(r"\1: <MASKED>", html_text)


class TestSessionDashboardSplit(unittest.TestCase):
    def test_t1_imports_and_callables(self):
        """3 모듈 import 정합 + 5 함수 호출 가능"""
        import session_dashboard_parsers as p
        import session_dashboard_renderer as r
        import importlib.util

        # session-dashboard-sync.py는 하이픈 포함이라 spec_from_file_location 경유
        sync_path = HOOKS_DIR / "session-dashboard-sync.py"
        spec = importlib.util.spec_from_file_location(
            "session_dashboard_sync", sync_path
        )
        sync_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sync_mod)

        self.assertTrue(callable(p.parse_current_session))
        self.assertTrue(callable(p.parse_session_index))
        self.assertTrue(callable(r.generate_html))
        self.assertTrue(callable(sync_mod.read_markdown))
        self.assertTrue(callable(sync_mod.main))

    def test_t2_html_golden_equivalence(self):
        """fixture 입력 → generate_html → golden HTML byte 동등 (타임스탬프 마스킹)"""
        import session_dashboard_parsers as p
        import session_dashboard_renderer as r

        cur = p.parse_current_session(FIXTURE_CURRENT_SESSION_MD)
        (
            sessions,
            last_updated,
            current_title,
            priority_note,
            last_completed_title,
            project,
            gate_status,
            next_action,
        ) = p.parse_session_index(FIXTURE_SESSION_INDEX_MD)
        output = r.generate_html(
            cur,
            sessions,
            last_updated,
            current_title,
            priority_note,
            last_completed_title,
            project,
            gate_status,
            next_action,
        )

        self.assertTrue(
            GOLDEN_HTML.exists(),
            f"golden 파일 부재: {GOLDEN_HTML}. "
            "fixture 변경 시 fixtures/dashboard_golden.html 재생성 필요.",
        )

        golden_masked = _mask(GOLDEN_HTML.read_text(encoding="utf-8"))
        output_masked = _mask(output)

        if golden_masked != output_masked:
            g_lines = golden_masked.splitlines()
            o_lines = output_masked.splitlines()
            for i, (a, b) in enumerate(zip(g_lines, o_lines)):
                if a != b:
                    self.fail(
                        f"첫 차이 L{i + 1}:\n"
                        f"  golden: {a!r}\n"
                        f"  output: {b!r}"
                    )
            self.fail(
                f"길이 차이: golden={len(g_lines)} vs output={len(o_lines)}"
            )

    def test_t3_intent_absent_fallback(self):
        """세션 주제·작업 의도 부재 → 제목 work_topic·본문 priority_note 폴백

        DASHBOARD-INTENT-1: 의도 필드를 추가하지 않은 과거 세션 문서가
        배너에서 무회귀로 동작하는지 가드 (제목=괄호 작업 주제, 본문=priority_note).
        """
        import session_dashboard_parsers as p
        import session_dashboard_renderer as r

        md_no_intent = (
            "# 현재 세션 상태\n\n"
            "> **세션 ID**: LEGACY-1 (과거 세션 작업 주제)\n"
            "> **현재 상태**: ✅E 완료\n\n"
            "## 대시보드\n\n"
            "| 항목 | 값 |\n|------|-----|\n| 변경 파일 | 1 |\n"
        )
        cur = p.parse_current_session(md_no_intent)
        self.assertEqual(cur["intent_title"], "")
        self.assertEqual(cur["intent_note"], "")

        (
            sessions,
            last_updated,
            current_title,
            priority_note,
            last_completed_title,
            project,
            gate_status,
            next_action,
        ) = p.parse_session_index(FIXTURE_SESSION_INDEX_MD)
        html = r.generate_html(
            cur,
            sessions,
            last_updated,
            current_title,
            priority_note,
            last_completed_title,
            project,
            gate_status,
            next_action,
        )
        # 제목 폴백: work_topic (FIXTURE는 sessions:[] → current_title 공백)
        self.assertIn("과거 세션 작업 주제", html)
        # 본문 폴백: priority_note
        self.assertIn("FIXTURE — 시점 무관 회귀 가드", html)

    def test_t4_priority_note_history_stripped(self):
        """priority_note 메가라인 → 현재 세션 head만(과거 이력 체인 절단)

        DASHBOARD-BANNER-FIX-1: priority_note 캡처가 `(이전 priority_note)`
        체인 전량을 포착해 배너에 과거 기록을 덤프하던 버그의 회귀 가드.
        FIX-2: 앵커를 콜론(`이전:|직전:`)→구조적 이력 구분자(개행 선행
        `> (이전 `)로 전환. 콜론 앵커가 세션 중간 head에서 과포착하던
        "head+직전1건 잔존"을 차단. 3 케이스로 강화.
        FIX-3: 케이스 1을 실 2-백슬래시 포맷으로 보강. 실 SESSION_INDEX
        구분자는 백슬래시 2개형이 다수라 1-백슬래시 전용 앵커로는 절단점이
        둘째 백슬래시 앞 → trailing 백슬래시 1개 잔존. 수량자 `+` 적용 후
        3 케이스 모두 무-trailing-백슬래시 단언 추가.
        """
        import session_dashboard_parsers as p

        # 케이스 1: 완료 head — 실 2-백슬래시 구분자(SESSION_INDEX 다수 포맷).
        # FIX-3: \\\\n(소스) = 실 백슬래시 2개. trailing 백슬래시 잔존 회귀 가드.
        mega_done = (
            "---\n"
            'priority_note: "**현재 세션 — ✅E 완료** 현재 작업 설명. '
            "직전: PREV-1 ✅E.\\\\n> (이전 priority_note) "
            '**PREV-1 — ✅E 완료** 과거 세션 본문. 직전: PREV-2 ✅E."\n'
            "---\n"
        )
        (_s, _u, _t, note_done, _l, _p, _g, _n) = p.parse_session_index(mega_done)
        self.assertIn("현재 작업 설명", note_done)
        self.assertIn("직전: PREV-1 ✅E", note_done)  # 현재 head 종결 라인 보존
        self.assertNotIn("(이전 priority_note)", note_done)
        self.assertNotIn("과거 세션 본문", note_done)  # 이력 본문 절단
        self.assertNotIn("PREV-2", note_done)  # 이력 전용 토큰 절단
        self.assertFalse(note_done.endswith(chr(92)))  # trailing 백슬래시 0

        # 케이스 2: 세션 중간(A/B/C) head — `직전:`/`이전:` 종결자 부재.
        # 콜론 앵커였다면 첫 과거 항목 콜론까지 과포착("head+직전1건 잔존").
        mega_mid = (
            "---\n"
            'priority_note: "**현재 세션 — B 확인 대기** 현재 작업 설명. '
            "사용자 Gate B 확인 → /gate-c.\\n> (이전 priority_note) "
            '**PREV-1 — ✅E 완료** 과거 세션 본문. 직전: PREV-2 ✅E."\n'
            "---\n"
        )
        (_s, _u, _t, note_mid, _l, _p, _g, _n) = p.parse_session_index(mega_mid)
        self.assertIn("현재 작업 설명", note_mid)
        self.assertNotIn("(이전 priority_note)", note_mid)
        self.assertNotIn("과거 세션 본문", note_mid)
        self.assertNotIn("PREV-1", note_mid)  # 과포착 회귀 가드(콜론 앵커 결함)
        self.assertNotIn("PREV-2", note_mid)
        self.assertFalse(note_mid.endswith(chr(92)))  # trailing 백슬래시 0

        # 케이스 3: 현재 head prose 내 `> (이전 ` 백틱 인용(개행 선행 없음)
        # → 구분자 오인 금지(prose 보존·실제 이력만 절단).
        mega_prose = (
            "---\n"
            'priority_note: "**현재 세션** 앵커를 `> (이전 `로 전환했다. '
            "직전: PREV-1 ✅E.\\n> (이전 priority_note) "
            'HISTORY_BODY 과거 세션 본문."\n'
            "---\n"
        )
        (_s, _u, _t, note_prose, _l, _p, _g, _n) = p.parse_session_index(mega_prose)
        self.assertIn("`> (이전 `로 전환", note_prose)  # 백틱 prose 보존
        self.assertIn("직전: PREV-1 ✅E", note_prose)
        self.assertNotIn("HISTORY_BODY", note_prose)  # 실제 이력만 절단
        self.assertFalse(note_prose.endswith(chr(92)))  # trailing 백슬래시 0



class TestSyncedPageNamesTheEngineVersion(unittest.TestCase):
    """동기화 스크립트를 실제로 돌려 만든 화면에 하네스 버전이 있다 (2026-11-11)."""

    def sync(self, hooks_dir, lay=None):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        if lay:
            lay(Path(base))
        (Path(base) / "CURRENT_SESSION.md").write_text(FIXTURE_CURRENT_SESSION_MD, encoding="utf-8")
        (Path(base) / "SESSION_INDEX.md").write_text(FIXTURE_SESSION_INDEX_MD, encoding="utf-8")
        env = dict(os.environ, DASHBOARD_SYNC_BASE=base)
        env.pop("CLAUDE_PROJECT_DIR", None)
        p = subprocess.run([sys.executable, str(Path(hooks_dir) / "session-dashboard-sync.py")], env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        out = Path(base) / "session-dashboard.html"
        self.assertTrue(out.exists(), p.stderr)
        return out.read_text(encoding="utf-8")

    def test_page_shows_the_version_of_the_engine_that_drew_it(self):
        version = json.loads((HOOKS_DIR.parent / "plugin.json").read_text(encoding="utf-8"))["version"]
        html = self.sync(HOOKS_DIR)
        top = re.search(r'<div class="last-updated">(.*?)</div>', html, re.S).group(1)
        self.assertIn(f"하네스 v{version}", top)

    def test_page_says_the_project_skills_are_older_than_the_hooks(self):
        def lay(base):
            (base / ".claude" / "skills" / "gate-a").mkdir(parents=True)
            (base / ".claude" / "skills" / "gate-a" / "SKILL.md").write_text("", encoding="utf-8")
            (base / ".claude" / "harness-answers.yml").write_text('_engine_version: "0.0.1"\n', encoding="utf-8")

        self.assertIn("이 프로젝트의 스킬은 옛 판 v0.0.1", self.sync(HOOKS_DIR, lay))
        self.assertNotIn("옛 판", self.sync(HOOKS_DIR))

    def test_page_still_renders_when_the_version_cannot_be_read(self):
        """일부 파일만 복사한 설치(버전 읽는 모듈 없음)에서도 화면은 뜨고, 버전은 모른다고 적는다."""
        partial = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, partial, True)
        for name in ("session-dashboard-sync.py", "session_dashboard_parsers.py", "session_dashboard_renderer.py",
                     "dashboard.css"):
            shutil.copy(HOOKS_DIR / name, partial)
        html = self.sync(partial)
        self.assertIn("하네스 버전 모름", html)
        self.assertIn("고정 입력 배너 제목 회귀 가드", html)


_GATE_B_DOC = """# 현재 세션 상태

> **세션 ID**: T-GAP-1
> **현재 상태**: 진행 중

| 항목 | 값 |
|------|-----|
| 현재 Gate | {stage} |

## Gate A — 계획

### 이해 브리핑
- **되돌리는 법**: 커밋을 되돌린다.

### 변경 파일 (1개)
1. `src/a.py` (수정)

## Gate B — 계획 검증

### 검증 영역
- 영역 — docs: README.md (기본 경로)

### 검증 항목
| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |
|---|---|---|---|---|
| C1 | 사실 | a | b | — |
| C2 | 완료 | a | b | — |
| C3 | 실패 | a | b | — |
| C4 | 되돌리기 | a | b | — |
| C8 | 비밀값 | a | b | 기계 |

### 되돌리기 판정
{verdict}
"""


class TestSyncSaysWhatPlanVerificationLacks(unittest.TestCase):
    """구현 단계인데 계획 검증이 비어 있으면 화면을 그리는 자리에서 바로 말한다 (GATE-B-GAP-NOTICE-1, 2026-12-24)."""

    def sync(self, stage, verdict="", hooks_dir=HOOKS_DIR, **env_more):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        (Path(base) / "CURRENT_SESSION.md").write_text(_GATE_B_DOC.format(stage=stage, verdict=verdict), encoding="utf-8")
        (Path(base) / "SESSION_INDEX.md").write_text(FIXTURE_SESSION_INDEX_MD, encoding="utf-8")
        env = dict(os.environ, DASHBOARD_SYNC_BASE=base, **env_more)
        env.pop("CLAUDE_PROJECT_DIR", None)
        p = subprocess.run([sys.executable, str(Path(hooks_dir) / "session-dashboard-sync.py")], env=env,
                           capture_output=True, stdin=subprocess.DEVNULL)
        out, err = p.stdout.decode("utf-8"), p.stderr.decode("utf-8")      # 깨진 글자는 여기서 오류가 난다
        self.assertEqual(p.returncode, 0, err)
        self.assertEqual(len(out.splitlines()), 1, out)
        self.assertTrue(out.startswith("✅ session-dashboard.html 동기화 완료"), out)
        return err, (Path(base) / "session-dashboard.html").read_text(encoding="utf-8")

    WARNING = "계획 검증에서 빠진 것 — 되돌리기 판정 없음"

    def test_implementation_stage_says_it(self):
        for stage in ("C (구현 중)", "D (진행 중)"):
            with self.subTest(stage=stage):
                err, html = self.sync(stage)
                self.assertIn("덜 됐다 — 되돌리기 판정 없음", err)
                self.assertIn("다음 단계로 가기 전에", err)
                self.assertIn(self.WARNING, html)

    def test_finished_stage_points_at_the_next_cycle(self):
        err, _ = self.sync("✅E 완료")
        self.assertIn("다음 회차는 구현하기 전에", err)

    def test_planning_stage_shows_it_on_the_page_only(self):
        """정상 절차도 블록을 먼저 쓰고 판정기를 돌린다 — 그 사이에 모델을 재촉하지 않는다."""
        for stage in ("A (승인 대기)", "B", "—"):
            with self.subTest(stage=stage):
                err, html = self.sync(stage)
                self.assertEqual(err, "")
                self.assertIn(self.WARNING, html)

    def test_filled_block_is_silent(self):
        err, html = self.sync("C (구현 중)", "- 미발동 — 변경 파일 1개, 해당 없음")
        self.assertEqual(err, "")
        self.assertNotIn("빠진 것 —", html)

    def test_notice_is_utf8_on_a_cp949_console(self):
        self.assertIn("덜 됐다", self.sync("C", PYTHONIOENCODING="cp949")[0])

    def test_missing_rule_module_is_said_and_the_page_is_drawn(self):
        """일부 파일만 복사한 설치 — 검토 규칙 파일이 없으면 화면은 그리고, 확인하지 못했다고 말한다."""
        partial = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, partial, True)
        for name in ("session-dashboard-sync.py", "session_dashboard_parsers.py", "session_dashboard_renderer.py",
                     "dashboard.css"):
            shutil.copy(HOOKS_DIR / name, partial)
        err, html = self.sync("C", hooks_dir=partial)
        for text in (err, html):
            self.assertIn("계획 검증을 확인하지 못함(ModuleNotFoundError)", text)


#: plan_tier 1 계획 문서 꼴(이 서버의 실제 문서 모양만 — 이름은 일반 글자)
_PLAN_DOC = """# 실행 계획

## Phase 1 — 기반

| Session ID | 제목 | Gate |
|------------|------|------|
| S-261101-01 | 첫 작업 | ✅E (2026-11-01) |
| S-261101-02 | 둘째 작업 | ✅E (2026-11-02) |
| {sid} | 지금 작업 | A (승인 대기) |

### Phase 1 완료 기준
- [x] 관문 1
- [x] 관문 2
- [x] 관문 3
- [x] 관문 4
- [ ] 관문 5

## Phase 2 — 학습 <모델> & 확장

| Session ID | 제목 | Gate |
|------------|------|------|

## Phase 3 — 사업화
"""


class TestSyncedPageShowsPlanProgress(unittest.TestCase):
    """동기화가 계획 문서를 읽어 맨 위에 「전체 계획 중 지금」 칸을 그린다(DASH-PLAN-PROGRESS-1-b, 2026-11-22)."""

    def sync(self, answers=None, plan=None, plan_name="WORK_PLAN.md"):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        (Path(base) / "CURRENT_SESSION.md").write_text(FIXTURE_CURRENT_SESSION_MD, encoding="utf-8")
        (Path(base) / "SESSION_INDEX.md").write_text(FIXTURE_SESSION_INDEX_MD, encoding="utf-8")
        if answers is not None:
            (Path(base) / ".claude").mkdir()
            (Path(base) / ".claude" / "harness-answers.yml").write_text(answers, encoding="utf-8")
        if plan is not None:
            (Path(base) / plan_name).write_text(plan, encoding="utf-8")
        env = dict(os.environ, DASHBOARD_SYNC_BASE=base)
        env.pop("CLAUDE_PROJECT_DIR", None)
        p = subprocess.run([sys.executable, str(HOOKS_DIR / "session-dashboard-sync.py")], env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        out = Path(base) / "session-dashboard.html"
        self.assertTrue(out.exists(), p.stderr)
        return out.read_text(encoding="utf-8")

    TIER1 = 'plan_tier: "1"\nsingle_plan_file: "WORK_PLAN.md"   # 단일 계획 문서\n'

    def panel(self, html):
        m = re.search(r'<div class="progress-panel">(.*?)\n        </div>\n', html, re.S)
        return m.group(1) if m else None

    def test_panel_shows_phase_criteria_and_rows_right_under_the_banner(self):
        html = self.sync(self.TIER1, _PLAN_DOC.format(sid="HSA-FIXTURE-1"))
        body = self.panel(html)
        self.assertIsNotNone(body)
        self.assertLess(html.index('class="purpose-banner"'), html.index('class="progress-panel"'))
        self.assertLess(html.index('class="progress-panel"'), html.index("<header>"))
        self.assertIn("Phase 1 / 3 · 기반", body)
        self.assertIn("4 / 5 · 80%", body)
        self.assertIn("전체 4 / 5 · 80%", body)
        self.assertIn("기준 4/5 · 세션 3(끝 2)", body)
        self.assertIn("학습 &lt;모델&gt; &amp; 확장", body)               # 계획 글은 이스케이프한다
        self.assertNotIn("추정", body)
        self.assertRegex(body, r'<details class="progress-phase now" open>\s*<summary>⏳ <strong>1 기반')

    def test_guessed_phase_says_it_is_a_guess_and_why(self):
        body = self.panel(self.sync(self.TIER1, _PLAN_DOC.format(sid="S-261101-03")))
        self.assertIn("추정 — 지금 세션이 계획 표에 아직 없어 마지막 기록 Phase 로 추정", body)

    def test_work_outside_the_phases_is_shown_as_its_own_section(self):
        plan = ("## Phase 1 — 기반\n\n- [x] 끝\n\n| 세션 ID | 제목 | 상태 |\n|---|---|---|\n| APP-1 | 첫째 | ✅E (2026-12-20) |\n\n"
                "## 운영 <보완>\n\n| 세션 ID | 제목 | 상태 |\n|---|---|---|\n| {sid} | 꺼진 기기 | C (2026-12-29) |\n")
        body = self.panel(self.sync(self.TIER1, plan.format(sid="HSA-FIXTURE-1")))
        self.assertIn('<div class="progress-head">Phase 밖 · 운영 &lt;보완&gt;', body)
        self.assertNotIn("추정", body)
        self.assertIn("⏳ <strong>Phase 밖 운영 &lt;보완&gt;</strong>", body)
        self.assertIn("✅ <strong>1 기반</strong>", body)                 # 끝난 Phase 는 끝난 것으로 보인다
        guess = self.panel(self.sync(self.TIER1, plan.format(sid="OPS-9")))
        self.assertIn("추정 — 지금 세션이 계획 표에 아직 없어 가장 최근에 기록된 절로 추정", guess)

    def test_numbered_criteria_show_no_bar(self):
        plan = ("## Phase 1 — 착수\n\n1. 신청\n2. 공문\n\n| Session ID | Title | Gate |\n|---|---|---|\n"
                "| HSA-FIXTURE-1 | 지금 작업 | A (승인 대기) |\n\n## Phase 2 — 생산\n")
        body = self.panel(self.sync(self.TIER1, plan))
        self.assertIn("Phase 1 / 2 · 착수", body)
        self.assertIn("완료 기준 체크박스(- [ ])가 없어 비율을 내지 않는다", body)
        self.assertNotIn("plan-bar-row", body)
        # 세션 행도 체크박스도 없으면 지금 Phase 를 짚지 않는다(-a 의 규칙)
        lost = self.panel(self.sync(self.TIER1, "## Phase 1 — 착수\n\n1. 신청\n\n## Phase 2 — 생산\n"))
        self.assertIn("Phase 2개 — 지금 Phase 를 찾지 못함", lost)

    PHASES = ("# 계획\n\n## Phase 1 — 첫 버전\n\n외부에 공개한다. 뒤 문장.\n\n- [x] 앱 뼈대\n\n"
              "| Session ID | 제목 | Gate |\n|---|---|---|\n| OLD-1 | 뼈대 | ✅E (2026-11-01) |\n\n"
              "## Phase 2 — 유입 (2026-12-17 X-1 Gate A 로 신설 — 사용자 승인)\n\n사람이 들어오게 한다.\n\n"
              "- [x] 주소 하나\n- [ ] 색인 확인\n\n"
              "| Session ID | 제목 | Gate |\n|---|---|---|\n| HSA-FIXTURE-1 | 지금 작업 | A (2026-12-20) |\n"
              "| NEW-1 | 검색 등록 | ✅E (2026-12-17) |\n\n## Phase 3 — 확장 (미착수)\n")

    def phase(self, body, num):
        """Phase 한 칸의 HTML — 접기(details) 또는 접을 것이 없는 한 줄(div)."""
        found = re.findall(r'<(details|div) class="progress-phase(?: now)?"( open)?>(.*?)</\1>', body, re.S)
        return next((tag, bool(opened), inner) for tag, opened, inner in found if f"<strong>{num} " in inner)

    def test_each_phase_shows_its_goal_and_only_the_current_one_is_open(self):
        body = self.panel(self.sync(self.TIER1, self.PHASES))
        self.assertIn("Phase 2 / 3 · 유입<", body)                      # 언제 만들었는지 적은 괄호는 화면에서 뺀다
        self.assertNotIn("Gate A 로 신설", body)
        tag, opened, one = self.phase(body, 1)
        self.assertEqual((tag, opened), ("details", False))
        summary = one[:one.index("</summary>")]
        self.assertIn("외부에 공개한다.", summary)                       # 접혀 있어도 목표는 보인다
        self.assertNotIn("뒤 문장", one)
        self.assertNotIn("앱 뼈대", summary)
        tag, opened, two = self.phase(body, 2)
        self.assertEqual((tag, opened), ("details", True))
        self.assertIn("✅ 주소 하나", two)
        self.assertIn("☐ 색인 확인", two)
        self.assertLess(two.index("지금 작업"), two.index("검색 등록"))   # 최근 세션은 늦은 날짜부터
        tag, _, three = self.phase(body, 3)
        self.assertEqual(tag, "div")                                    # 펼칠 것이 없으면 접기를 만들지 않는다
        self.assertIn("확장 (미착수)", three)

    def test_more_than_six_phases_keep_other_goals_folded(self):
        def plan(n):
            return "# 계획\n\n" + "".join(f"## Phase {i} — 이름{i}\n\n목표{i} 문장이다.\n\n- [{'x' if i < n else ' '}] 기준{i}\n\n"
                                          for i in range(1, n + 1))
        def folded_goal_is_visible(n):
            _, opened, one = self.phase(self.panel(self.sync(self.TIER1, plan(n))), 1)
            self.assertFalse(opened)
            self.assertIn("목표1 문장이다.", one)
            return "목표1 문장이다." in one[:one.index("</summary>")]
        self.assertTrue(folded_goal_is_visible(6))
        self.assertFalse(folded_goal_is_visible(7))
        _, opened, last = self.phase(self.panel(self.sync(self.TIER1, plan(7))), 7)
        self.assertTrue(opened)
        self.assertIn("목표7 문장이다.", last[:last.index("</summary>")])   # 지금 Phase 의 목표는 늘 보인다

    def test_long_criteria_lists_say_how_many_are_left_out(self):
        plan = "## Phase 1 — 가\n\n" + "".join(f"- [ ] 기준{i:02d}\n" for i in range(1, 16))
        body = self.panel(self.sync(self.TIER1, plan))
        self.assertIn("기준12", body)
        self.assertNotIn("기준13", body)
        self.assertIn("외 3개(남은 것 3)", body)
        # 끝난 기준이 앞에 몰려 있어도 남은 것은 늘 보인다
        plan = "## Phase 1 — 가\n\n" + "".join(f"- [{'x' if i <= 12 else ' '}] 기준{i:02d}\n" for i in range(1, 16))
        body = self.panel(self.sync(self.TIER1, plan))
        for i in (13, 14, 15):
            self.assertIn(f"☐ 기준{i}", body)
        self.assertLess(body.index("기준01"), body.index("기준13"))     # 문서에 적힌 순서 그대로
        self.assertIn("외 3개(모두 끝남)", body)

    def test_only_origin_notes_are_dropped_from_titles(self):
        for note, kept in (("(12/3 승인)", False), ("(2026-12-04 사용자 요청)", False), ("(2026-12-10 사용자 선택, 이 Gate A 승인으로 등록)", False),
                           ("(미착수)", True), ("(2/3)", True), ("(2/3 완료)", True), ("(2026-12-31 마감)", True)):
            body = self.panel(self.sync(self.TIER1, f"## Phase 1 — 이름 {note}\n\n- [ ] 하나\n"))
            self.assertEqual(note in body, kept, note)

    def test_plan_text_is_escaped_everywhere_it_is_shown(self):
        bad = "<img src=x onerror=alert(1)>"
        plan = (f"## Phase 1 — 이름{bad}\n\n목표{bad} 문장.\n\n- [ ] 기준{bad}\n\n"
                f"| Session ID | 제목 | Gate |\n|---|---|---|\n| HSA-FIXTURE-1 | 세션{bad} | A |\n")
        body = self.panel(self.sync(self.TIER1, plan))
        self.assertNotIn("<img", body)
        for where in ("이름", "목표", "기준", "세션"):
            self.assertIn(where + "&lt;img src=x onerror=alert(1)&gt;", body)

    def test_no_panel_without_a_tier1_plan(self):
        plan = _PLAN_DOC.format(sid="HSA-FIXTURE-1")
        for answers, doc in ((None, plan),                                            # 설정 없음
                             ('plan_tier: "2"\nsingle_plan_file: "WORK_PLAN.md"\n', plan),  # plan_tier 2 는 아직
                             (self.TIER1, None),                                       # 계획 문서 없음
                             ('plan_tier: "1"\nsingle_plan_file: "<single_plan_file>"\n', plan)):  # 자리표시
            html = self.sync(answers, doc)
            self.assertNotIn("progress-panel", html.split("</style>", 1)[1], answers)


class TestSamePageIsLeftAlone(unittest.TestCase):
    """응답이 끝날 때마다 돌므로, 내용이 같으면 화면 파일을 건드리지 않는다 (DASH-STOP-SYNC-1, 2026-12-24).

    시각만 바꿔 다시 쓰면 화면을 git 에 올리는 프로젝트에서 응답마다 바뀐 파일이 남는다. 반대로 새 내용을 같은 것으로 보면 옛 화면이 남는다.
    """

    OLD = "2026-01-01 00:00"
    STAMP = re.compile(r"(마지막 업데이트: )\d{4}-\d{2}-\d{2} \d{2}:\d{2}")

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, True)
        self.page = self.base / "session-dashboard.html"
        self.put("CURRENT_SESSION.md", FIXTURE_CURRENT_SESSION_MD)
        self.put("SESSION_INDEX.md", FIXTURE_SESSION_INDEX_MD)

    def put(self, name, text):
        (self.base / name).write_text(text, encoding="utf-8")

    def run_sync(self, **env_more):
        env = dict(os.environ, DASHBOARD_SYNC_BASE=str(self.base), **env_more)
        env.pop("CLAUDE_PROJECT_DIR", None)
        p = subprocess.run([sys.executable, str(HOOKS_DIR / "session-dashboard-sync.py")], env=env,
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.decode("utf-8"), p.stderr.decode("utf-8")

    def drawn_long_ago(self):
        """한 번 그린 뒤 그린 시각을 옛날로 돌려놓는다 → 그 화면의 바이트"""
        self.run_sync()
        text, n = self.STAMP.subn(r"\g<1>" + self.OLD, self.page.read_text(encoding="utf-8"), count=1)
        self.assertEqual(n, 1)
        self.page.write_text(text, encoding="utf-8")
        os.utime(self.page, (1_000_000_000, 1_000_000_000))
        return self.page.read_bytes()

    def left_alone(self, before, **env_more):
        out, _ = self.run_sync(**env_more)
        self.assertEqual(self.page.read_bytes(), before)
        self.assertEqual(self.page.stat().st_mtime, 1_000_000_000)
        self.assertTrue(out.startswith("✅ session-dashboard.html 동기화 완료"), out)
        self.assertIn("바뀐 것 없음", out)

    def redrawn(self, *texts):
        out, _ = self.run_sync()
        page = self.page.read_text(encoding="utf-8")
        self.assertNotIn(self.OLD, self.STAMP.search(page).group(0))
        self.assertNotIn("바뀐 것 없음", out)
        for text in texts:
            self.assertIn(text, page)

    def test_same_documents_change_neither_the_text_nor_the_time(self):
        self.left_alone(self.drawn_long_ago())

    def test_a_page_written_with_windows_line_ends_is_the_same_page(self):
        self.drawn_long_ago()
        self.page.write_bytes(self.page.read_bytes().replace(b"\n", b"\r\n"))
        os.utime(self.page, (1_000_000_000, 1_000_000_000))
        self.left_alone(self.page.read_bytes())

    def test_same_page_under_a_cp949_console(self):
        self.left_alone(self.drawn_long_ago(), PYTHONIOENCODING="cp949", PYTHONUTF8="0")

    def test_the_first_page_does_not_say_nothing_changed(self):
        self.redrawn("고정 입력 배너 제목 회귀 가드")

    def test_either_session_document_is_drawn_when_it_changes(self):
        self.drawn_long_ago()
        self.put("CURRENT_SESSION.md", FIXTURE_CURRENT_SESSION_MD.replace("고정 입력 배너 제목 회귀 가드", "새로 쓴 주제"))
        self.redrawn("새로 쓴 주제")
        self.drawn_long_ago()
        self.put("SESSION_INDEX.md", FIXTURE_SESSION_INDEX_MD.replace("Gate A 승인 후 /gate-c 시작.", "새로 쓴 다음 행동"))
        self.redrawn("새로 쓴 다음 행동")

    def test_a_plan_document_alone_is_drawn_when_it_changes(self):
        (self.base / ".claude").mkdir()
        self.put(".claude/harness-answers.yml", TestSyncedPageShowsPlanProgress.TIER1)
        plan = "## Phase 1 — 첫 단계\n\n- [ ] 하나\n"
        self.put("WORK_PLAN.md", plan)
        self.drawn_long_ago()
        self.put("WORK_PLAN.md", plan.replace("첫 단계", "이름을 바꾼 단계"))
        self.redrawn("이름을 바꾼 단계")

    def test_a_date_written_in_a_document_is_content(self):
        """빼고 견주는 것은 맨 윗줄의 시각뿐이다 — 문서가 같은 글자를 담고 있어도 그 변경은 그린다."""
        line = '<div class="last-updated"> 📅 마지막 업데이트: %s KST'
        doc = FIXTURE_CURRENT_SESSION_MD.replace("고정 입력 배너 제목 회귀 가드", line % "2026-03-03 03:03")
        self.put("CURRENT_SESSION.md", doc)
        self.drawn_long_ago()
        self.put("CURRENT_SESSION.md", doc.replace("2026-03-03 03:03", "2026-04-04 04:04"))
        self.redrawn("2026-04-04 04:04")

    def test_a_page_drawn_by_another_version_is_redrawn(self):
        self.drawn_long_ago()
        text, n = re.subn(r"하네스 v[\d.]+", "하네스 v0.0.1", self.page.read_text(encoding="utf-8"))
        self.assertGreater(n, 0)
        self.page.write_text(text, encoding="utf-8")
        self.redrawn()
        self.assertNotIn("하네스 v0.0.1", self.page.read_text(encoding="utf-8"))

    def test_a_broken_page_is_replaced(self):
        whole = self.drawn_long_ago()
        for broken in (b"", whole[:len(whole) // 2], whole + b"</div></html>", b"\xff\xfe" + whole):
            self.page.write_bytes(broken)
            self.redrawn("고정 입력 배너 제목 회귀 가드")

    def test_no_page_without_session_documents(self):
        (self.base / "SESSION_INDEX.md").unlink()
        self.run_sync()
        self.assertFalse(self.page.exists())

    def test_what_plan_verification_lacks_is_said_even_when_nothing_changed(self):
        self.put("CURRENT_SESSION.md", _GATE_B_DOC.format(stage="C", verdict=""))
        first = self.run_sync()[1]
        self.assertIn("덜 됐다 — 되돌리기 판정 없음", first)
        self.assertEqual(self.run_sync()[1], first)


if __name__ == "__main__":
    unittest.main(verbosity=2)
