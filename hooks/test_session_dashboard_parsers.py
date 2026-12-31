#!/usr/bin/env python3
"""session_dashboard_parsers.py 시험 (HARNESS-TEST-GAP-2, 2026-09-24).

이 모듈은 `session-dashboard-sync.py` 가 import 해서 쓰지만 시험이 하나도
없었다. 파서가 조용히 틀리면 **대시보드가 틀린 값을 그럴듯하게 보여준다** —
빈 화면이면 알아채지만 잘못된 세션 ID·상태는 알아채기 어렵다.

실제로 시험을 쓰다가 결함을 하나 잡았다: 세션 ID 정규식이 `[A-Z0-9\\-]+`
라서 이 하네스의 실제 세션 ID(`...-1-a-3`)를 소문자 앞에서 잘라냈다.
대시보드에 `HARNESS-CROSSCHECK-FIX-1-` 까지만 나오고 있었다.

계약은 전부 **실행해서 확인한 것**이다(추측하지 않는다):
  - `parse_current_session` → dict, 표 값은 칸 안의 글만(닫는 `|` 제외 — 2026-10-22 정정)
  - `parse_session_index`   → **8-tuple** (호출부가 언패킹한다)
  - `_strip_history`        → **리터럴** `\\n> (이전 ` 을 구분자로 이후를 절단
    (`priority_note` 는 단일행 YAML 이라 개행이 리터럴 `\\n` 으로 저장된다)
"""

import importlib.util
import os
import sys
import unittest

_SPEC = importlib.util.spec_from_file_location(
    "sdp", os.path.join(os.path.dirname(__file__), "session_dashboard_parsers.py")
)
sdp = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sdp)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan_gaps  # noqa: E402


class TestParseCurrentSession(unittest.TestCase):

    def test_real_format_extracts_id_and_status(self):
        content = (
            "# 현재 세션 상태\n\n"
            "> **세션 ID**: HARNESS-CROSSCHECK-FIX-1-a-3 (재계획 2차)\n"
            "> **현재 상태**: 진행 중\n"
        )
        d = sdp.parse_current_session(content)
        self.assertEqual(d["session_id"], "HARNESS-CROSSCHECK-FIX-1-a-3")
        self.assertIn("진행 중", d["status"])

    def test_emphasized_status_value_is_read_plain(self):
        """#5 — 상태 값의 굵게·코드 표시를 걷어 낸다. 훅이 「D 로 시작」을 보고, 대시보드 배지에 `**` 가 찍히지 않는다."""
        for raw in ("**D (확인 대기)**", "**D** (확인 대기)", "`D (확인 대기)`"):
            d = sdp.parse_current_session(f"> **현재 상태**: {raw}\n")
            self.assertEqual(d["status"], "D (확인 대기)", raw)

    def test_lowercase_suffix_not_truncated(self):
        """회귀 가드 — 세션 ID 의 소문자 꼬리(`-a-3`)를 잘라내지 않는다.

        2026-09-24 실측: 정규식이 `[A-Z0-9\\-]+` 라서 대시보드에
        `HARNESS-CROSSCHECK-FIX-1-` 까지만 표시되고 있었다. 이 하네스의
        세션 ID 규칙(`-a-1`·`-b-2`)에 소문자가 들어간다.
        """
        d = sdp.parse_current_session("> **세션 ID**: PROJ-FIX-1-b-2\n")
        self.assertEqual(d["session_id"], "PROJ-FIX-1-b-2")

    def test_session_id_without_parenthetical(self):
        d = sdp.parse_current_session("> **세션 ID**: ABC-123\n")
        self.assertEqual(d["session_id"], "ABC-123")

    def test_session_id_starting_with_a_date_is_read_whole(self):
        """밑줄에서 끊어 읽어 원장 43줄에 날짜만 남았다 — 어느 회차인지 알 수 없었다 (SESSION-ID-DATE-1)."""
        for raw, sid, topic in (
                ("2026-12-24_TURN-2 (둘째 회차 — 화면)", "2026-12-24_TURN-2", "둘째 회차 — 화면"),
                ("2026-07-08_PHASE-7-a-SPIKE", "2026-07-08_PHASE-7-a-SPIKE", ""),
                ("FEAT_LOGIN-1 (로그인)", "FEAT_LOGIN-1", "로그인"),
                ("2026-12-24_로그인-1 (화면)", "2026-12-24_로그인-1", "화면")):      # 한글도 이름이다 — 가드와 같은 이름을 읽는다
            d = sdp.parse_current_session(f"> **세션 ID**: {raw}\n> **현재 상태**: C\n")
            self.assertEqual((d["session_id"], d["work_topic"]), (sid, topic))

    def test_dashboard_table_fields(self):
        content = (
            "| Gate 진행 | A-OK to B-OK |\n"
            "| 변경 파일 | 7개 |\n"
            "| 착수일 | 2026-09-24 |\n"
        )
        d = sdp.parse_current_session(content)
        # 닫는 `|` 는 값이 아니다 — 예전에는 붙여 돌려줘 대시보드에 「A✅ … E☐ |」로 보였다(2026-10-22 고침)
        self.assertEqual(d["gate_progress"], "A-OK to B-OK")
        self.assertEqual(d["files_changed"], "7개")
        self.assertEqual(d["start_date"], "2026-09-24")

    def test_every_table_field_drops_the_closing_pipe(self):
        content = (
            "| 저장소 | api, web |\n"
            "| 완료일 | 2026-10-22 |\n"
            "| R/V/D 분해 | R=0 / V=1 / D=1 |\n"
        )
        d = sdp.parse_current_session(content)
        self.assertEqual(d["repos"], ["api", "web"])
        self.assertEqual(d["end_date"], "2026-10-22")
        self.assertEqual(d["test_result"], "R=0 / V=1 / D=1")

    def test_label_without_table_pipes_still_reads(self):
        """표가 아닌 `라벨 | 값` 한 줄도 예전처럼 읽는다(뒤 파이프가 없으면 줄 끝까지)."""
        self.assertEqual(sdp.parse_current_session("착수일 | 2026-09-24\n")["start_date"], "2026-09-24")

    def test_missing_fields_do_not_crash(self):
        """빈 입력에서 죽지 않는다 — 파서가 죽으면 대시보드가 통째로 안 뜬다."""
        d = sdp.parse_current_session("")
        self.assertEqual(d["session_id"], "")
        self.assertEqual(d["repos"], [])

    def test_returns_all_expected_keys(self):
        """호출부가 기대하는 키가 빠지면 KeyError 로 동기화가 멈춘다."""
        d = sdp.parse_current_session("")
        for k in ("session_id", "work_topic", "status", "gate_progress",
                  "repos", "files_changed", "start_date", "end_date"):
            self.assertIn(k, d, f"키 누락: {k}")


class TestStripHistory(unittest.TestCase):
    """DASHBOARD-BANNER-FIX-2 회귀 — 과거 이력이 배너로 새지 않는다."""

    def test_history_after_separator_is_cut(self):
        text = "현재 세션 head 내용\\n> (이전 SESSION-1) 과거 내용\\n> (이전 SESSION-2) 더 과거"
        out = sdp._strip_history(text)
        self.assertIn("현재 세션 head", out)
        self.assertNotIn("SESSION-1", out)
        self.assertNotIn("SESSION-2", out)

    def test_head_without_history_is_untouched(self):
        text = "현재 세션 head 만 있고 이력은 없다"
        self.assertEqual(sdp._strip_history(text).strip(), text.strip())

    def test_jikjeon_terminator_in_head_is_kept(self):
        """`직전: X` 종결 라인은 구분자 **앞**이라 살아남아야 한다.

        FIX-1 이 콜론 앵커(`이전:|직전:`)로 잘랐다가 head 를 지나쳐 과포착한
        자리다. 종결자를 이력으로 오인하면 현재 상태가 배너에서 사라진다.
        """
        text = "현재 head 내용 · 직전: SESSION-9 완료\\n> (이전 SESSION-8) 과거"
        out = sdp._strip_history(text)
        self.assertIn("직전: SESSION-9", out)
        self.assertNotIn("SESSION-8", out)


class TestParseSessionIndex(unittest.TestCase):

    def test_returns_eight_tuple(self):
        """실측 계약: 8-tuple 을 돌려준다. 호출부가 언패킹하므로 길이가 계약이다."""
        r = sdp.parse_session_index('project: "my-project"\nlast_updated: "2026-09-24"\n')
        self.assertIsInstance(r, tuple)
        self.assertEqual(len(r), 8, f"언패킹 길이가 바뀌면 sync 가 죽는다: {r}")

    def test_project_and_last_updated_positions(self):
        r = sdp.parse_session_index('project: "my-project"\nlast_updated: "2026-09-24"\n')
        self.assertEqual(r[1], "2026-09-24", "last_updated 위치")
        self.assertEqual(r[5], "my-project", "project 위치")

    def test_empty_input_does_not_crash(self):
        r = sdp.parse_session_index("")
        self.assertIsInstance(r, tuple)
        self.assertEqual(len(r), 8)

    _HEAD = "| 세션 ID | 제목 | 저장소 | 상태 |\n|---|---|---|---|\n"

    def _ids(self, text):
        s = sdp.parse_session_index(text)[0]
        return [x["id"] for x in s["active"]], [x["id"] for x in s["completed"]]

    def test_note_between_heading_and_table(self):
        """제목과 표 사이의 설명 줄 때문에 「최근 완료」가 조용히 비었다(2026-12-22, 이 저장소의 세션 인덱스)."""
        text = ("## 현재 세션\n\n> 설명\n\n" + self._HEAD + "| A-1 | 가 | r | C |\n\n"
                "## 최근 완료 세션\n\n> 옛 행은 지웠다 — `ARCHIVE_*_{세션ID}.md`\n\n" + self._HEAD
                + "| B-1 | 나 | r | ✅E |\n| B-2 | 다 | r | ✅E |\n")
        self.assertEqual(self._ids(text), (["A-1"], ["B-1", "B-2"]))

    def test_section_without_table_does_not_borrow_the_next_one(self):
        """「현재 세션」을 글로만 적은 문서가 있다 — 다음 절의 표를 활성 세션으로 읽으면 안 된다."""
        text = ("## 현재 세션\n\n**A-1** — 글로만 적은 세션\n\n"
                "## 최근 완료 세션\n\n" + self._HEAD + "| B-1 | 나 | r | ✅E |\n")
        self.assertEqual(self._ids(text), ([], ["B-1"]))

    _EN = "| Session ID | Title | Repo | Status |\n|---|---|---|---|\n"

    def test_english_tables_from_the_old_init_are_read(self):
        """v1.4.0 전의 `/init` 은 영어 표를 만들었다 — 승인 대기 세션이 있는데 「활성 세션 없음」으로 나왔다(2026-12-26)."""
        for tail in ("", " (last 7)", " (완료 세션 — 정리됨)"):
            text = ("## Active / Planned Sessions\n\n" + self._EN + "| A-1 | 가 | r | A (승인 대기) |\n\n"
                    f"## Recent Completed{tail}\n\n" + self._EN + "| B-1 | 나 | r | ✅E |\n")
            self.assertEqual(self._ids(text), (["A-1"], ["B-1"]), tail)

    def test_english_table_with_other_columns_is_not_read_by_position(self):
        """칸 순서가 다른 표를 자리로 읽으면 상태가 제목으로 나온다."""
        text = ("## Recent Completed Sessions\n\n| Session ID | Status | Completed Date | Track |\n|---|---|---|---|\n"
                "| B-1 | ✅E | 2026-07-07 | 나 |\n")
        self.assertEqual(self._ids(text), ([], []))

    def test_finished_rows_move_to_the_front_of_completed(self):
        text = ("## 현재 세션\n\n" + self._HEAD + "| A-1 | 가 | r | ✅E (2026-12-24) |\n| A-2 | 나 | r | C |\n"
                "| A-3 | 다 | r | **✅** (2026-12-22) |\n\n## 최근 완료 세션\n\n" + self._HEAD + "| B-1 | 라 | r | ✅E |\n")
        self.assertEqual(self._ids(text), (["A-2"], ["A-1", "A-3", "B-1"]))
        self.assertEqual(sdp.parse_session_index(text)[4], "가", "배너 대체값은 첫 완료 카드와 같은 세션이다")

    def test_check_mark_inside_a_running_status_stays_active(self):
        for status in ("D ✅ (검토 카드 확인 대기)", "A ✅ · B ✅ · C 진행", "A✅ → B✅", ""):
            text = "## 현재 세션\n\n" + self._HEAD + f"| A-1 | 가 | r | {status} |\n"
            self.assertEqual(self._ids(text), (["A-1"], []), status)

    def test_session_in_both_tables_is_shown_once(self):
        text = ("## 현재 세션\n\n" + self._HEAD + "| A-1 | 가 | r | ✅E |\n\n"
                "## 최근 완료 세션\n\n" + self._HEAD + "| B-1 | 나 | r | ✅E |\n| A-1 | 가 | r | ✅E |\n")
        self.assertEqual(self._ids(text), ([], ["A-1", "B-1"]))


class TestParsersFromReview(unittest.TestCase):
    """파서 — 코드 리뷰(2026-10-15)가 재현한 결함."""

    def test_parenthesized_evaluation_is_evaluated(self):
        """괄호로 감싼 실제 평가는 자리표시가 아니다 — 끝난 질문이 다시 뜨면 안 된다."""
        doc = ("## Gate B — 이해도\n\n### 질문 1\n무엇?\n"
               "- **읽을 곳**: 이해 브리핑 「왜 바꾸나」\n- **평가**: (통과 — 정확히 답함)\n")
        self.assertTrue(sdp.parse_comprehension(doc)["questions"][0]["evaluated"])

    def test_placeholder_evaluation_is_pending(self):
        for ph in ("(답변 후 기록)", "(filled after the answer)"):
            doc = f"## Gate B — 이해도\n\n### 질문 1\n무엇?\n- **평가**: {ph}\n"
            self.assertFalse(sdp.parse_comprehension(doc)["questions"][0]["evaluated"], ph)

    def test_plan_change_line_leaves_the_question_as_it_was(self):
        """gate-b Step 3 가 평가 아래에 적는 「계획 변경」은 질문 본문·평가 판정을 바꾸지 않는다."""
        doc = ("## Gate B — 이해도\n\n### 질문 1\n무엇?\n- **읽을 곳**: 이해 브리핑 「왜 바꾸나」\n"
               "- **평가**: (답변 후 기록)\n- **계획 변경**: 없음\n")
        q = sdp.parse_comprehension(doc)["questions"][0]
        self.assertEqual((q["text"], q["where"], q["evaluated"]), ("무엇?", "이해 브리핑 「왜 바꾸나」", False))

    def test_colon_inside_bold_label(self):
        self.assertEqual(sdp._labeled_items("- **왜 바꾸나:** 이유"), [("왜 바꾸나", "이유")])

    def test_unindented_note_is_not_glued_to_last_item(self):
        items = sdp._labeled_items("- **되돌리는 법**: 되돌림\n  이어짐\n\n메모 문단\n- 일반 글머리")
        self.assertEqual(items, [("되돌리는 법", "되돌림 이어짐")])

    def test_heading_inside_code_fence_is_not_a_section(self):
        """계획이 인용한 템플릿의 `### 질문 N` 이 절을 쪼개지 않는다."""
        doc = ("## Gate A — 계획\n\n### 이해 브리핑\n- **왜 바꾸나**: a\n\n"
               "### 템플릿\n```\n### 질문 N\n본문\n```\n### 다음 절\nx\n")
        titles = [t for t, _ in sdp.parse_gate_documents(doc)[0]["sections"]]
        self.assertEqual(titles, ["이해 브리핑", "템플릿", "다음 절"])

    def test_evidence_before_after_on_one_line_uses_final(self):
        """「ⓒ 1건 → 승격, 최종 ⓒ 0건」 은 한 주장의 전후 — 최종값을 쓴다."""
        doc = "## Gate A 계획\n\n### 주장-근거 대조\n\n- ⓒ 1건 → 실측 승격, 최종 ⓒ 0건\n"
        self.assertNotIn("ⓒ", sdp.parse_gate_a_plan(doc)["evidence"])

    def test_table_cells_split_respects_escape(self):
        self.assertEqual(sdp.split_table_cells("| x \\| y | z |"), ["x | y", "z"])


class TestParseGateAPlan(unittest.TestCase):
    """Gate A 계획 파싱 (DASHBOARD-PLAN-VIZ-1).

    계약은 전부 실행해서 확인한 것이고, 표기 변형은 원본 작업공간의 계획
    문서 909개에서 실측한 빈도를 근거로 골랐다.
    """

    PLAN = (
        "# 현재 세션 상태\n\n"
        "> **세션 ID**: T-1\n\n"
        "## Gate A 계획\n\n"
        "### 2. 변경 파일 (2개)\n\n"
        "**1. `a/b.py` (수정)**\n"
        "- 무언가 고친다\n\n"
        "**2. `c/d.py` (생성)**\n\n"
        "### 3. 구현 Step (2개)\n\n"
        "1. **첫 단계** 설명\n"
        "2. **둘째 단계** 설명\n\n"
        "### 리스크 및 대응\n\n"
        "| 리스크 | 원인 | 대응 |\n"
        "|---|---|---|\n"
        "| 오판 | 정규식 | 폴백 |\n\n"
        "### Gate A 범위 점검\n\n"
        "- [x] 변경 파일 ≤ 7개 (2개)\n"
        "- [ ] 구현 Step ≤ 5개\n\n"
        "## 다음 절\n"
    )

    def test_absent_plan_returns_present_false(self):
        """계획이 없으면 present=False — 렌더러가 패널을 통째로 생략한다."""
        d = sdp.parse_gate_a_plan("# 제목\n\n본문뿐\n")
        self.assertFalse(d["present"])
        self.assertEqual(d["files"], [])

    def test_empty_input_does_not_crash(self):
        d = sdp.parse_gate_a_plan("")
        self.assertFalse(d["present"])

    def test_returns_all_expected_keys(self):
        """렌더러가 .get 없이 쓰는 키가 빠지면 대시보드가 죽는다."""
        d = sdp.parse_gate_a_plan("")
        for k in ("present", "files", "steps", "risks", "scope_checks",
                  "refs", "verify", "evidence"):
            self.assertIn(k, d, f"키 누락: {k}")

    def test_files_steps_risks_scope_extracted(self):
        d = sdp.parse_gate_a_plan(self.PLAN)
        self.assertTrue(d["present"])
        self.assertEqual(len(d["files"]), 2, d["files"])
        self.assertIn("a/b.py", d["files"][0])
        self.assertEqual(len(d["steps"]), 2, d["steps"])
        self.assertEqual(d["steps"][0][0], "1")
        self.assertEqual(len(d["risks"]), 1, d["risks"])
        self.assertEqual(d["risks"][0][0], "오판")

    def test_unchecked_scope_item_is_false(self):
        """미체크 항목이 True 로 들어가면 화면이 통과로 거짓 안심시킨다."""
        d = sdp.parse_gate_a_plan(self.PLAN)
        flags = dict((t, ok) for ok, t in d["scope_checks"])
        self.assertTrue(any(v for v in flags.values()))
        self.assertIn(False, [ok for ok, _ in d["scope_checks"]])

    def test_plan_block_stops_at_next_h2(self):
        """`## 다음 절` 이후 내용이 계획으로 새면 안 된다."""
        block = sdp._plan_block(self.PLAN)
        self.assertIn("변경 파일", block)
        self.assertNotIn("다음 절", block)

    def test_plain_numbered_file_list(self):
        """굵기 없는 번호목록 파일 표기 — 실측 최다 형식."""
        text = ("## Gate A — 계획\n\n### 변경 파일 (2)\n\n"
                "1. `x/y.ts` (신규) — 설명\n2. `z.ts` (수정)\n")
        d = sdp.parse_gate_a_plan(text)
        self.assertEqual(len(d["files"]), 2, d["files"])

    def test_bold_label_sections_when_no_h3(self):
        """`###` 가 없고 `**변경 파일**:` 라벨만 있는 문서도 읽는다."""
        text = ("## Gate A — 계획\n\n**변경 파일 (2, ≤7)**:\n\n"
                "1. `a.ts` (신규)\n2. `b.ts` (수정)\n")
        d = sdp.parse_gate_a_plan(text)
        self.assertEqual(len(d["files"]), 2, d["files"])

    def test_h3_present_means_bold_labels_do_not_split(self):
        """`###` 가 있으면 본문 속 `**강조**:` 로 절이 쪼개지면 안 된다.

        굵은 라벨을 무조건 절 구분자로 인정했다가 파일 추출이 54%→7% 로
        무너진 자리다(실측 회귀).
        """
        text = ("## Gate A 계획\n\n### 변경 파일 (2)\n\n"
                "**설계 결정**: 어쩌고\n\n1. `a.ts` (신규)\n2. `b.ts` (수정)\n")
        d = sdp.parse_gate_a_plan(text)
        self.assertEqual(len(d["files"]), 2, d["files"])

    def test_inline_risk_split_keeps_noun_dot(self):
        """` · ` 로 나열한 리스크는 건별로 끊되, 명사 접속 `A·B` 는 유지."""
        text = ("## Gate A 계획\n\n### 요약\n\n"
                "- 위험: nested JSON·배열 오판(폴백) · 값 변경 통과\n")
        d = sdp.parse_gate_a_plan(text)
        self.assertEqual(len(d["risks"]), 2, d["risks"])
        self.assertIn("nested JSON·배열", d["risks"][0][0])

    def test_evidence_tags_counted(self):
        """ⓒ(미승격 주장) 개수는 사람이 가장 먼저 의심할 신호다."""
        text = "## Gate A 계획\n\n### 근거\n\n- ⓐ 실측 · ⓐ 또 · ⓒ 추론\n"
        d = sdp.parse_gate_a_plan(text)
        self.assertEqual(d["evidence"].get("ⓐ"), 2)
        self.assertEqual(d["evidence"].get("ⓒ"), 1)


class TestVizHelpers(unittest.TestCase):
    """시각화 보조 (DASHBOARD-PLAN-VIZ-2)."""

    def test_severity_defaults_to_med(self):
        """🔴 경중이 안 적혔으면 low 가 아니라 med — 안 적힌 위험을 낮음으로
        칠하면 화면이 「전부 안전하다」고 거짓말한다."""
        self.assertEqual(sdp.risk_severity(["그냥 위험"]), "med")

    def test_severity_low_and_high_keywords(self):
        self.assertEqual(sdp.risk_severity(["사소한 표기 오류"]), "low")
        self.assertEqual(sdp.risk_severity(["낮은 위험"]), "low")
        self.assertEqual(sdp.risk_severity(["치명적 데이터 손실"]), "high")

    def test_severity_reads_all_cells(self):
        """표 형식이면 대응 칸의 표현까지 본다."""
        self.assertEqual(
            sdp.risk_severity(["오판", "정규식", "영향 없음"]), "low"
        )

    def test_group_files_by_directory(self):
        g = sdp.group_files(["x/a.py (수정)", "x/b.py (수정)", "y/c.py (생성)"])
        self.assertEqual([d for d, _ in g], ["x/", "y/"])
        self.assertEqual(len(g[0][1]), 2)

    def test_group_files_keeps_non_path_entries(self):
        """경로가 아닌 설명 줄도 버리지 않는다 — 버리면 계획이 화면에서 샌다."""
        g = sdp.group_files(["설명만 있는 줄"])
        self.assertEqual(g, [("", ["설명만 있는 줄"])])

    def test_scope_gauges_extract_actual_and_limit(self):
        g = sdp.scope_gauges([(True, "변경 파일 ≤ 7개 (2개)")])
        self.assertEqual(g, [("변경 파일", 2, 7)])

    def test_scope_gauges_skip_items_without_numbers(self):
        """수치가 없는 서술형은 게이지에서 빠진다(체크 목록으로 남는다)."""
        self.assertEqual(sdp.scope_gauges([(True, "논리적 이유 1가지")]), [])

    def test_scope_gauges_handle_silcheuk_form(self):
        """`(실측 6)` 표기(실측 존재)도 읽는다."""
        g = sdp.scope_gauges([(True, "변경 파일 ≤ 7개 (실측 6)")])
        self.assertEqual(g, [("변경 파일", 6, 7)])


# 합성 문서다 — 실제 세션 계획을 시험 자료로 쓰지 않는다(공개 저장소).
# 모양만 실측을 따른다: 3칸 파일 표 · 중첩 Step · 4열 리스크 표 · 사전 조사 절.
_DOC = """# 현재 세션 상태

> **세션 ID**: DEMO-1

## Gate A — 구현 계획 (2026-10-11)

계획 머리말 한 줄.

### 사전 조사 결과

- 새 이미지가 뜨는 순간 마이그레이션이 적용된다.
  - 실패하면 기동이 멈춘다.

### 변경 파일 목록

| # | 저장소 | 경로 |
|---|--------|------|
| 1 | repo-a | `docs/INDEX.md` |

### 리스크와 대응

| # | 리스크 | 심각도 | 대응 |
|---|--------|--------|------|
| 1 | 기동 실패 | 심각 | 사전 대조 |

### 점검 결과

- 주장-근거 대조 ✅ (ⓒ 0건)

#### 하위 제목

하위 본문.

## Gate B — 이해도 게이트

- 판정: 일반 위험

### 질문 1

무엇이 보이는가?

## 직전 완료 세션

- 다른 절 — Gate 블록이 아니다.
"""


class TestParseGateDocuments(unittest.TestCase):
    """계획 전문 파싱 (DASHBOARD-FULL-PLAN, 2026-10-11).

    요약 파서는 다섯 가지만 골라 한 줄씩으로 만든다. 이쪽 계약은 반대다 —
    **고르지 않고, 다듬지 않는다.**
    """

    def setUp(self):
        self.docs = sdp.parse_gate_documents(_DOC)
        self.by_gate = {d["gate"]: d for d in self.docs}

    def test_splits_gate_blocks_in_order(self):
        self.assertEqual([d["gate"] for d in self.docs], ["A", "B"])
        self.assertEqual(self.by_gate["A"]["heading"],
                         "Gate A — 구현 계획 (2026-10-11)")

    def test_block_ends_at_next_same_level_heading(self):
        """`## 직전 완료 세션` 은 Gate B 블록에 섞이지 않는다."""
        text = "".join(b for _t, b in self.by_gate["B"]["sections"])
        self.assertNotIn("다른 절", text)

    def test_every_section_is_kept(self):
        """요약 파서가 버리던 절(사전 조사·점검 결과)이 전부 남는다."""
        titles = [t for t, _b in self.by_gate["A"]["sections"]]
        self.assertEqual(
            titles,
            ["", "사전 조사 결과", "변경 파일 목록", "리스크와 대응", "점검 결과"],
        )

    def test_lead_text_before_first_section_is_kept(self):
        self.assertEqual(self.by_gate["A"]["sections"][0],
                         ("", "계획 머리말 한 줄."))
        self.assertIn("판정: 일반 위험", self.by_gate["B"]["sections"][0][1])

    def test_body_is_raw_markdown(self):
        """중첩 항목의 들여쓰기와 표 문법이 그대로다 — 렌더러가 살려야 한다."""
        body = dict(self.by_gate["A"]["sections"])["사전 조사 결과"]
        self.assertIn("\n  - 실패하면 기동이 멈춘다.", body)
        risk = dict(self.by_gate["A"]["sections"])["리스크와 대응"]
        self.assertIn("| 1 | 기동 실패 | 심각 | 사전 대조 |", risk)

    def test_deeper_heading_stays_inside_section(self):
        body = dict(self.by_gate["A"]["sections"])["점검 결과"]
        self.assertIn("#### 하위 제목", body)
        self.assertIn("하위 본문.", body)

    def test_no_gate_block_returns_empty_list(self):
        self.assertEqual(sdp.parse_gate_documents("# 제목\n\n본문\n"), [])
        self.assertEqual(sdp.parse_gate_documents(""), [])

    def test_plan_block_contract_unchanged(self):
        """일반화 뒤에도 `_plan_block` 은 Gate A 본문만 돌려준다."""
        block = sdp._plan_block(_DOC)
        self.assertIn("### 사전 조사 결과", block)
        self.assertNotIn("질문 1", block)


class TestLosslessSummaryFields(unittest.TestCase):
    """요약 패널이 잃던 것 세 가지 — 실측으로 찾은 결함의 회귀 방지."""

    def setUp(self):
        self.plan = sdp.parse_gate_a_plan(_DOC)

    def test_file_table_keeps_every_cell(self):
        """앞 2칸만 이으면 `| # | 저장소 | 경로 |` 표에서 경로가 떨어진다."""
        self.assertEqual(self.plan["files"], ["1 — repo-a — docs/INDEX.md"])

    def test_risk_header_is_passed_through(self):
        self.assertEqual(self.plan["risk_header"],
                         ["#", "리스크", "심각도", "대응"])
        self.assertEqual(self.plan["risks"],
                         [["1", "기동 실패", "심각", "사전 대조"]])

    def test_count_notation_is_not_an_unproven_claim(self):
        """`ⓒ 0건` 은 개수를 적은 것이지 미검증 주장이 아니다."""
        self.assertNotIn("ⓒ", self.plan["evidence"])

    def test_real_tags_are_still_counted(self):
        doc = _DOC.replace("(ⓒ 0건)", "(ⓒ 2건)\n- 추론 주장 하나 ⓒ\n- 또 하나 ⓒ")
        self.assertEqual(sdp.parse_gate_a_plan(doc)["evidence"]["ⓒ"], 2)

    def test_no_risk_table_means_no_header(self):
        doc = "## Gate A\n\n### 리스크\n\n- 위험 하나\n"
        self.assertEqual(sdp.parse_gate_a_plan(doc)["risk_header"], [])

    def test_written_unproven_count_is_shown(self):
        """「ⓒ 2건」이라고 적었는데 0건으로 나오면 검토자가 놓친다."""
        doc = _DOC.replace("(ⓒ 0건)", "(ⓒ 2건)")
        self.assertEqual(sdp.parse_gate_a_plan(doc)["evidence"]["ⓒ"], 2)

    def test_tag_legend_rows_are_not_claims(self):
        """범례 표(`| ⓒ 추론 | … |`)는 주장이 아니다(엔진 이슈 #3 잔여)."""
        legend = ("\n| 태그 | 기준 |\n|---|---|\n| ⓐ 실측 | 명령 |\n"
                  "| ⓑ 파일 인용 | 줄 |\n| **ⓒ 추론** | 그 밖 |\n")
        doc = _DOC.replace("### 점검 결과\n", "### 점검 결과\n" + legend)
        self.assertEqual(sdp.parse_gate_a_plan(doc)["evidence"], {})


_BRIEF_DOC = """# 현재 세션 상태

## Gate A — 구현 계획

### 이해 브리핑

- **왜 바꾸나**: 화면에 <핵심>이 없다.
- **어떻게 동작하나**: 지금 → 바뀐 뒤.
  이어진 줄도 본문이다.
- **가장 깨지기 쉬운 곳**: 옛 문서.
- **되돌리는 법**: 커밋을 되돌린다.

### 변경 파일

1. `a.py` (수정)

## Gate B — 이해도 게이트

- **판정**: 일반 위험

### 질문 1 (힌트 후 통과)

첫 질문인가?

- **읽을 곳**: 이해 브리핑 「가장 깨지기 쉬운 곳」
- **평가**: 통과

### 질문 2

둘째 질문인가?

- **읽을 곳**: 이해 브리핑 「되돌리는 법」
- **평가**: (답변 후 기록)
"""


class TestParseComprehension(unittest.TestCase):
    """이해 브리핑 4항목·Gate B 질문 (HARNESS-DASH-LEARN-1-b-2)."""

    def setUp(self):
        self.c = sdp.parse_comprehension(_BRIEF_DOC)

    def test_four_labels_in_order(self):
        self.assertEqual([lb for lb, _ in self.c["briefing"]],
                         list(sdp.BRIEFING_LABELS))
        self.assertEqual(self.c["missing"], [])

    def test_continuation_line_joins_item(self):
        self.assertEqual(dict(self.c["briefing"])["어떻게 동작하나"],
                         "지금 → 바뀐 뒤. 이어진 줄도 본문이다.")

    def test_pilot_labels_are_aliased(self):
        """규칙화 전 시범 계획 2건이 쓴 라벨도 같은 칸에 들어간다."""
        doc = (_BRIEF_DOC.replace("**왜 바꾸나**", "**왜 하는가**")
               .replace("**어떻게 동작하나**", "**핵심 동작**"))
        labels = [lb for lb, _ in sdp.parse_comprehension(doc)["briefing"]]
        self.assertEqual(labels, list(sdp.BRIEFING_LABELS))

    def test_missing_label_is_reported(self):
        doc = _BRIEF_DOC.replace("- **되돌리는 법**: 커밋을 되돌린다.\n", "")
        self.assertEqual(sdp.parse_comprehension(doc)["missing"], ["되돌리는 법"])

    def test_no_briefing_section_means_both_empty(self):
        """절이 없는 것과 항목이 빠진 것은 다르게 말해야 한다."""
        c = sdp.parse_comprehension(_DOC)
        self.assertEqual((c["briefing"], c["missing"]), ([], []))

    def test_questions_with_where_and_evaluation(self):
        q = self.c["questions"]
        self.assertEqual([x["title"] for x in q], ["질문 1 (힌트 후 통과)", "질문 2"])
        self.assertEqual(q[1]["text"], "둘째 질문인가?")
        self.assertEqual(q[1]["where"], "이해 브리핑 「되돌리는 법」")
        self.assertEqual([x["evaluated"] for x in q], [True, False])

    def test_empty_input_does_not_crash(self):
        self.assertEqual(sdp.parse_comprehension(""),
                         {"briefing": [], "missing": [], "questions": []})

    def test_parser_failure_returns_empty(self):
        """내부 예외는 빈 값으로 — 동기화 전체가 실패하면 안 된다."""
        import unittest.mock as um
        with um.patch.object(sdp, "_labeled_items", side_effect=RuntimeError):
            self.assertEqual(sdp.parse_comprehension(_BRIEF_DOC),
                             {"briefing": [], "missing": [], "questions": []})


_VERIFY_DOC = """# 현재 세션 상태

## Gate A — 계획 (2026-12-18)

### 이해 브리핑
- **왜 바꾸나**: 화면에 없다.
- **어떻게 동작하나**: 지금 → 바뀐 뒤.
- **가장 깨지기 쉬운 곳**: 표 꼴.
- **되돌리는 법**: 커밋을 되돌린다.

## Gate B — 계획 검증 (2026-12-18)

### 검증 영역

- 영역 — docs: README.md (기본 경로)

### 검증 항목
| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |
|---|---|---|---|---|
| C1 | 사실 주장 | grep 결과 | 다시 grep | — |
| C4 | 되돌리기 | git revert | 되돌림 명령을 한 번 실제로 실행, 못 하면 검증 못 함 | — |
| C5 | 신뢰 경계 | 이스케이프 | `<script>` 시험 | ● |

### 되돌리기 판정
- 미발동 — 변경 파일 6개, 해당 없음
- **새 문맥 검토**: 지적 1 · 고침 1(내용 0) · 올림 0 · 반박 0 · 방향 0(고침 0 · 올림 0)
- **계획 변경**: 없음
"""

_GATE_D = """
## Gate D — 검증 (2026-12-18)

### 3-B. 검증 항목
| ID | 결과 | 증거 |
|---|---|---|
| C1 사실 주장 | 통과 | 못 하면 검증 못 함 이라던 조건은 맞지 않았다 |
| C5 신뢰 경계 | 검증 못 함 — 브라우저 없음 | 대신 단위 시험 · 사용자가 화면 확인 |

**검증 항목: 통과 1 · 실패 0 · 검증 못 함 1 · 잘못 켬 0**
"""


class TestParsePlanVerification(unittest.TestCase):
    """맨 위 「계획 검증」 상자 값 — 새 Gate B 표와 Gate D 결과 (DASH-GATEB-VERIFY-1)."""

    def verify(self, doc):
        return sdp.parse_comprehension(doc).get("verify")

    def test_gate_b_only(self):
        """Gate B 표의 조건문(C4 「못 하면 검증 못 함」)은 검증 못 함이 아니다."""
        v = self.verify(_VERIFY_DOC)
        self.assertEqual(v["ids"], ["C1", "C4", "C5"])
        self.assertEqual(v["reviewer"], ["C5"])
        self.assertEqual(v["undo"], "미발동 — 변경 파일 6개, 해당 없음")
        self.assertEqual(v["changed"], "")
        self.assertEqual((v["gate_d"], v["d_summary"], v["unverified"]), (False, "", []))

    def test_gate_d_unverified_row_and_bold_summary(self):
        """ID 칸이 「C5 신뢰 경계」 꼴이어도 ID 는 C5. 증거 칸 중간의 「검증 못 함」은 잡지 않는다."""
        v = self.verify(_VERIFY_DOC + _GATE_D)
        self.assertEqual(v["unverified"], [
            ("C5", "브라우저 없음 · 대신 단위 시험 · 사용자가 화면 확인")])
        self.assertEqual(v["d_summary"], "검증 항목: 통과 1 · 실패 0 · 검증 못 함 1 · 잘못 켬 0")
        self.assertTrue(v["gate_d"])

    def test_unverified_head_is_cut_wherever_the_cell_is(self):
        """상자 앞머리가 이미 「⚠️ 검증 못 함 —」이다 — 칸 머리를 떼야 같은 말이 한 번 (DASH-UNVERIFIED-DUP-1)."""
        cases = (
            ("| C5 | 신뢰 경계 | 검증 못 함 — 브라우저 없음 |", ("C5", "신뢰 경계 · 브라우저 없음")),
            ("| C5 | 검증 못 함 |", ("C5", "")),
            ("| C5 | 검증 못 함：브라우저 없음 |", ("C5", "브라우저 없음")),
        )
        for row, want in cases:
            with self.subTest(row=row):
                doc = _VERIFY_DOC + "\n## Gate D — 검증\n\n| ID | 결과 |\n|---|---|\n" + row + "\n"
                self.assertEqual(self.verify(doc)["unverified"], [want])

    def test_summary_line_shapes(self):
        line = "검증 항목: 통과 7 · 실패 0 · 검증 못 함 0 · 잘못 켬 0"
        for shape in (line, "- " + line, f"**{line}**"):
            with self.subTest(shape=shape):
                doc = _VERIFY_DOC + "\n## Gate D — 검증\n\n" + shape + "\n"
                self.assertEqual(self.verify(doc)["d_summary"], line)

    def test_last_gate_d_block_wins(self):
        first = "\n## Gate D — 검증 (1차)\n\n검증 항목: 통과 0 · 실패 1 · 검증 못 함 0 · 잘못 켬 0\n"
        v = self.verify(_VERIFY_DOC + first + _GATE_D)
        self.assertTrue(v["d_summary"].startswith("검증 항목: 통과 1"))

    def test_plan_change_values(self):
        changed = _VERIFY_DOC.replace("**계획 변경**: 없음", "**계획 변경**: 있음 — 실행 순서를 바꿈")
        self.assertEqual(self.verify(changed)["changed"], "실행 순서를 바꿈")
        missing = _VERIFY_DOC.replace("- **계획 변경**: 없음\n", "")
        self.assertIsNone(self.verify(missing)["changed"])

    def test_old_documents_have_no_verify_key(self):
        """질문형 Gate B·Gate B 없는 문서는 반환이 지금과 같다."""
        for doc in (_BRIEF_DOC, _DOC, ""):
            self.assertNotIn("verify", sdp.parse_comprehension(doc))

    def test_new_block_below_old_block_is_read(self):
        doc = _VERIFY_DOC.replace(
            "## Gate B — 계획 검증", "## Gate B — 이해도 게이트\n\n### 질문 1\n\n옛 질문?\n\n## Gate B — 계획 검증")
        self.assertEqual(self.verify(doc)["ids"], ["C1", "C4", "C5"])

    def test_failure_keeps_briefing(self):
        """새 읽기의 예외는 `verify` 만 뺀다 — gate_b_trigger 가 같은 함수의 브리핑을 쓴다."""
        import unittest.mock as um
        with um.patch.object(sdp, "_parse_plan_verification", side_effect=RuntimeError):
            c = sdp.parse_comprehension(_VERIFY_DOC)
        self.assertNotIn("verify", c)
        self.assertEqual(dict(c["briefing"])["되돌리는 법"], "커밋을 되돌린다.")


#: 빠진 것이 없는 문서 — 늘 켜는 항목이 다 있고 판정과 검토 기록이 있다
_FULL_DOC = _VERIFY_DOC.replace("| C4 |", "| C2 | 완료 증명 | 시험 | 시험 | — |\n| C3 | 실패 | 없음 | 오류 주입 | — |\n| C4 |").replace(
    "| C5 |", "| C8 | 비밀값 | 없음 | grep | 기계 |\n| C5 |")
_UNDO_LINE = "- 미발동 — 변경 파일 6개, 해당 없음\n"
_REVIEW_LINE = "- **새 문맥 검토**: 지적 1 · 고침 1(내용 0) · 올림 0 · 반박 0 · 방향 0(고침 0 · 올림 0)\n"
_CHANGE_LINE = "- **계획 변경**: 없음\n"


class TestGateBGaps(unittest.TestCase):
    """계획 검증에서 빠진 것 — 판정 자리를 제목만 찍은 18회차가 조용히 끝났다 (GATE-B-GAP-NOTICE-1)."""

    def gaps(self, doc):
        return plan_gaps.gate_b_gaps(doc)

    def test_complete_block_has_no_gaps(self):
        self.assertEqual(self.gaps(_FULL_DOC), [])
        self.assertEqual(self.gaps(_FULL_DOC.replace(_UNDO_LINE, _UNDO_LINE[2:])), [], "글머리 없이 적은 판정")

    AREA_LINE = "- 영역 — docs: README.md (기본 경로)\n"

    def test_area_section_without_an_area(self):
        """보조 스킬 줄만 있는 절이 채워진 것처럼 보여 25회차가 조용히 끝났다 (AREA-GAP-NOTICE-1)."""
        companion = "- 보조 스킬 — systematic-debugging(Gate D 2-B 진전 없음)\n"
        for body in ("", "-\n", companion, companion[2:], "- **보조 스킬** — 없음\n", companion + "- 뺀 보조 스킬: hallmark — 화면 없음\n",
                     "- 보조 스킬 확인 못 함 — ImportError: x\n", "- companion_skills 의 모르는 영역 이름 — app\n",
                     "- 판정 불가 — 변경 파일 목록을 읽지 못함\n"):
            with self.subTest(body=body):
                self.assertEqual(self.gaps(_FULL_DOC.replace(self.AREA_LINE, body)), ["영역 판정 없음"])
        self.assertEqual(self.gaps(_FULL_DOC.replace("### 검증 영역\n\n" + self.AREA_LINE, "")), ["영역 판정 없음"], "절이 없는 꼴")

    def test_any_written_area_counts(self):
        """손으로 적은 꼴도 판정이다 — 판정기의 출력 꼴만 받으면 잘 적은 문서에 매번 알린다."""
        for body in ("- 영역 — 없음 (선언)\n", "- docs: README.md\n", "web · api\n", "- **영역**: web\n",
                     "- 보조 스킬 — hallmark(Gate C)\n- 더한 영역: web — 화면 글을 바꾼다\n"):
            with self.subTest(body=body):
                self.assertEqual(self.gaps(_FULL_DOC.replace(self.AREA_LINE, body)), [])

    def test_area_of_an_earlier_block_does_not_count(self):
        doc = _FULL_DOC.replace("### 검증 영역\n\n" + self.AREA_LINE, "").replace(
            "## Gate B", "## Gate B — 이해도 게이트\n\n### 검증 영역\n\n" + self.AREA_LINE + "\n## Gate B", 1)
        self.assertEqual(self.gaps(doc), ["영역 판정 없음"])

    def test_missing_area_is_said_first(self):
        """영역을 정하면 켜지는 항목이 달라지고, 그것이 뒤의 검토 조건을 바꾼다."""
        doc = _FULL_DOC.replace(self.AREA_LINE, "").replace(_UNDO_LINE, "")
        self.assertEqual(self.gaps(doc), ["영역 판정 없음", "되돌리기 판정 없음"])
        notice = plan_gaps.gate_b_gap_notice(self.gaps(doc))
        self.assertLess(notice.index("gate_areas.py"), notice.index("gate_b_trigger.py"))

    def test_heading_only_verdict(self):
        """실제로 빠진 꼴 — 생성 스크립트가 `### 되돌리기 판정` 제목만 찍었다."""
        doc = _FULL_DOC.replace(_UNDO_LINE + _REVIEW_LINE + _CHANGE_LINE, "")
        self.assertEqual(self.gaps(doc), ["되돌리기 판정 없음", "새 문맥 검토 기록 없음(● 항목(C5))"])
        self.assertEqual(self.gaps(doc.replace("### 되돌리기 판정\n", "")), self.gaps(doc), "절 제목까지 없는 꼴")

    def test_review_reason_without_the_verdict_is_still_a_gap(self):
        """검토를 하지 않은 이유만 적고 판정기 결과를 적지 않은 회차가 있었다."""
        doc = _FULL_DOC.replace(_UNDO_LINE, "").replace(_REVIEW_LINE, "- **새 문맥 검토**: 하지 않음 — 한 줄 변경\n")
        self.assertEqual(self.gaps(doc), ["되돌리기 판정 없음"])

    def test_review_recorded_anywhere_counts(self):
        """이미 한 검토를 다시 시키지 않는다 — Gate D 에 적은 회차가 있었다."""
        doc = _FULL_DOC.replace(_REVIEW_LINE, "")
        self.assertEqual(self.gaps(doc), ["새 문맥 검토 기록 없음(● 항목(C5))"])
        for line in ("- **새 문맥 검토**: 지적 14건", "- **계획의 새 문맥 검토**: 12건", "- **새 문맥 검토**: 실패 — 준비하지 못함"):
            with self.subTest(line=line):
                self.assertEqual(self.gaps(doc + "\n## Gate D — 검증\n\n" + line + "\n"), [])
        self.assertNotEqual(self.gaps(doc + "\n## Gate D — 검증\n\n새 문맥 검토를 할지 정한다\n"), [], "말하기만 한 글은 기록이 아니다")

    def test_bold_mention_inside_a_sentence_is_not_a_record(self):
        """기록은 줄 머리의 목록 항목이다 — 글 중간에 굵게 적은 이름은 검토를 했다는 뜻이 아니다."""
        doc = _FULL_DOC.replace(_REVIEW_LINE, "")
        for line in ("- 다음 단계에서 **새 문맥 검토**: 부를지 정한다", "구현 전에 **새 문맥 검토** 를 부른다"):
            with self.subTest(line=line):
                self.assertEqual(self.gaps(doc + "\n## Gate C — 구현\n\n" + line + "\n"), ["새 문맥 검토 기록 없음(● 항목(C5))"])

    def test_label_without_a_value_is_not_a_record(self):
        """제목만 찍는 스크립트는 라벨도 값 없이 찍는다."""
        for line in ("- **새 문맥 검토**: \n", "- **새 문맥 검토**\n", "- **새 문맥 검토**:\n- **계획 변경**: 없음\n"):
            with self.subTest(line=line):
                self.assertEqual(self.gaps(_FULL_DOC.replace(_REVIEW_LINE, line)), ["새 문맥 검토 기록 없음(● 항목(C5))"])

    def test_record_of_an_earlier_cycle_does_not_count(self):
        old = "## Gate B — 이해도 게이트\n\n" + _REVIEW_LINE + "\n## Gate B — 계획 검증"
        doc = _FULL_DOC.replace(_REVIEW_LINE, "").replace("## Gate B — 계획 검증", old)
        self.assertEqual(self.gaps(doc), ["새 문맥 검토 기록 없음(● 항목(C5))"])

    def test_other_lines_are_not_read_as_the_verdict(self):
        for line in ("- **계획의 새 문맥 검토**: 12건\n", _REVIEW_LINE + "  - 상세: 고침\n"):
            with self.subTest(line=line):
                self.assertEqual(self.gaps(_FULL_DOC.replace(_UNDO_LINE + _REVIEW_LINE, line)), ["되돌리기 판정 없음"])
        for line in ("- 판정 불가 — 변경 파일 목록을 읽지 못함\n", "- **미발동** — 해당 없음\n", "- 발동 — 운영: Dockerfile\n"):
            with self.subTest(line=line):
                self.assertEqual(self.gaps(_FULL_DOC.replace(_UNDO_LINE, line)), [])

    def test_verdict_written_as_fired_needs_a_review(self):
        """판정기가 못 보는 위험은 모델이 발동으로 적는다(gate-b Step 3). 그때도 검토가 켜져야 한다."""
        doc = _FULL_DOC.replace(_REVIEW_LINE, "").replace("시험 | ● |", "시험 | — |").replace(
            _UNDO_LINE, "- 발동 — 고객 메일은 되돌릴 수 없다\n")
        (gap,) = self.gaps(doc)
        self.assertTrue(gap.startswith("새 문맥 검토 기록 없음(판정을 발동으로 적음"), gap)

    def test_review_not_due_needs_no_record(self):
        self.assertEqual(self.gaps(_FULL_DOC.replace(_REVIEW_LINE, "").replace("시험 | ● |", "시험 | — |")), [])

    def test_undecided_reviewer_cell(self):
        doc = _FULL_DOC.replace(_REVIEW_LINE, "").replace("시험 | ● |", "시험 | 막는 가드면 ● |")
        self.assertEqual(self.gaps(doc), ["새 문맥 검토를 켤지 정하지 않음(C5)"])

    def test_always_on_rows(self):
        self.assertEqual(self.gaps(_VERIFY_DOC), ["늘 켜는 항목 빠짐(C2 · C3 · C8)"])
        for files, want in (("1. `docs/a.md` (수정)", "C3 · C8"), ("1. `docs/a.md` (수정)\n2. `src/a.py` (수정)", "C2 · C3 · C8"),
                            ("", "C2 · C3 · C8")):
            with self.subTest(files=files):
                doc = _VERIFY_DOC.replace("| C5 |", "| DOC3 | 숫자 | a | b | — |\n| C5 |").replace(
                    "## Gate B", "### 변경 파일\n" + files + "\n\n## Gate B")
                self.assertEqual(self.gaps(doc), [f"늘 켜는 항목 빠짐({want})"], "C2 는 문서만 고칠 때 DOC 행이 대신한다")
        self.assertEqual(self.gaps(_FULL_DOC.replace("| C3 | 실패", "| **C3** 실패하면 | 실패")), [], "ID 칸에 이름까지 적은 꼴")

    def test_documents_without_a_gate_b_table_are_silent(self):
        elsewhere = "## Gate B — 이해도 게이트\n\n### 질문 1\n\n왜?\n\n## Gate C — 검증\n\n### 검증 항목\n- 빌드 통과\n"
        for doc in ("", None, _DOC, _BRIEF_DOC, elsewhere):
            self.assertEqual(self.gaps(doc), [])

    def test_empty_table_is_not_silent(self):
        head = "| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |\n|---|---|---|---|---|\n"
        i, j = _FULL_DOC.index(head) + len(head), _FULL_DOC.index("### 되돌리기 판정")
        doc = _FULL_DOC[:i] + "\n" + _FULL_DOC[j:]
        self.assertEqual(self.gaps(doc), ["검증 항목 표를 읽지 못함(비었거나 꼴이 다름)"])
        self.assertEqual(self.gaps(doc.replace(_UNDO_LINE, "")),
                         ["되돌리기 판정 없음", "검증 항목 표를 읽지 못함(비었거나 꼴이 다름)"], "표가 비어도 판정은 따로 본다")

    def test_failure_is_said_not_swallowed(self):
        import unittest.mock as um
        import fresh_review
        doc = _FULL_DOC.replace(_UNDO_LINE + _REVIEW_LINE, "")
        with um.patch.object(fresh_review, "decide", side_effect=ValueError):
            self.assertEqual(self.gaps(doc), ["되돌리기 판정 없음", "계획 검증을 확인하지 못함(ValueError)"])

    def test_parsers_do_not_import_this_module(self):
        """가져오는 방향은 session_dashboard_parsers ← plan_gaps 한쪽뿐이다 — 파서가 부르면 서로 가져오기가 돈다(PARSER-SPLIT-1)."""
        import ast
        with open(sdp.__file__, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertNotIn("plan_gaps", names)

    def test_ledger_line_is_written_without_this_module(self):
        """일부 파일만 복사한 설치 — 이 파일이 없어도 원장 줄은 남고, 확인하지 못했다고 적힌다(코드 리뷰 지적)."""
        import json
        import shutil
        import subprocess
        import tempfile
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        here, repo = os.path.dirname(os.path.abspath(__file__)), os.path.join(root, "repo")
        hooks = shutil.copytree(here, os.path.join(root, "hooks"), ignore=shutil.ignore_patterns("plan_gaps.py", "test_*", "__pycache__"))
        os.makedirs(os.path.join(repo, ".claude"))
        with open(os.path.join(repo, ".claude", "harness-answers.yml"), "w", encoding="utf-8") as f:
            f.write('archive_path: "archive"\n')
        with open(os.path.join(repo, "CURRENT_SESSION.md"), "w", encoding="utf-8") as f:
            f.write("> **세션 ID**: T-GAP-1\n\n" + _FULL_DOC)
        p = subprocess.run([sys.executable, os.path.join(hooks, "session_ledger.py"), "append", "--repo", repo], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(os.path.join(repo, "archive", "session-ledger.jsonl"), encoding="utf-8") as f:
            flags = json.loads(f.read())["flags"]
        self.assertIn("계획 검증 빠짐 — 계획 검증을 확인하지 못함(ModuleNotFoundError)", flags)
        self.assertIn("계획 검증을 확인하지 못함(ModuleNotFoundError)", p.stderr)

    def test_review_rule_is_asked_once(self):
        """`decide` 는 되돌리기 판정기를 거쳐 `parse_comprehension` 을 다시 부른다 — 그 안에서 부르면 문서 하나에 199번 돌았다."""
        import unittest.mock as um
        import fresh_review
        doc = _FULL_DOC.replace(_REVIEW_LINE, "")
        with um.patch.object(fresh_review, "decide", wraps=fresh_review.decide) as decide, \
                um.patch.object(sdp, "_parse_plan_verification", wraps=sdp._parse_plan_verification) as parse:
            sdp.parse_comprehension(doc)
            self.assertEqual(decide.call_count, 0)
            self.assertTrue(self.gaps(doc))
        self.assertEqual(decide.call_count, 1)
        self.assertLessEqual(parse.call_count, 3)

    def test_gate_stage(self):
        """이 서버 기록에서 실제로 쓰인 「현재 Gate」 칸의 꼴."""
        for cell, want in (("A (승인 대기)", "A"), ("⏸ A 승인 대기 (B 계획 검증 포함)", "A"), ("A·B 완료 — 승인 대기", "A"),
                           ("B 통과 → C 대기", "B"), ("C 구현", "C"), ("**C (구현 중)**", "C"), ("Gate C", "C"),
                           ("D 완료 → E 진행(자율 레인)", "D"), ("**✅E 완료**", "E"), ("✅ 완료", ""), ("—", "")):
            with self.subTest(cell=cell):
                self.assertEqual(sdp.gate_stage(f"| 항목 | 값 |\n|---|---|\n| 현재 Gate | {cell} |\n| Gate 진행 | A✅ |\n"), want)
        self.assertEqual((sdp.gate_stage(""), sdp.gate_stage(None)), ("", ""))

    def test_notice_names_only_what_is_needed(self):
        import re
        self.assertEqual(plan_gaps.gate_b_gap_notice([]), "")
        verdict = plan_gaps.gate_b_gap_notice(["되돌리기 판정 없음"])
        paths = re.findall(r'python3 "([^"]+)" CURRENT_SESSION\.md', verdict)
        self.assertEqual([os.path.basename(p) for p in paths], ["gate_b_trigger.py", "fresh_review.py"])
        self.assertTrue(all(os.path.isfile(p) for p in paths), "찍은 명령은 그대로 돌아야 한다")
        self.assertNotIn("행으로 더한다", verdict)
        area = plan_gaps.gate_b_gap_notice(["영역 판정 없음"])
        paths = re.findall(r'python3 "([^"]+)" CURRENT_SESSION\.md', area)
        self.assertEqual([os.path.basename(p) for p in paths], ["gate_areas.py"])
        self.assertTrue(os.path.isfile(paths[0]))
        self.assertIn("점검 항목", area)
        rows = plan_gaps.gate_b_gap_notice(["늘 켜는 항목 빠짐(C3)"])
        self.assertNotIn("python3", rows)
        self.assertIn("행으로 더한다", rows)
        for text in (verdict, rows):
            self.assertIn("그 스크립트도 고친다", text)

    def test_every_gap_comes_with_something_to_do(self):
        for gap, action in (("새 문맥 검토를 켤지 정하지 않음(C5)", "검토자 칸을"), ("검증 항목 표를 읽지 못함(비었음)", "CHECKLIST.md"),
                            ("새 문맥 검토 기록 없음(R=6)", "fresh_review.py"), ("계획 검증을 확인하지 못함(ImportError)", "훅 폴더")):
            with self.subTest(gap=gap):
                self.assertIn(action, plan_gaps.gate_b_gap_notice([gap]).split("\n", 2)[2])

    def test_notice_at_the_end_does_not_say_before(self):
        gaps = ["되돌리기 판정 없음"]
        self.assertIn("다음 단계로 가기 전에", plan_gaps.gate_b_gap_notice(gaps))
        closing = plan_gaps.gate_b_gap_notice(gaps, closing=True)
        self.assertNotIn("다음 단계로 가기 전에", closing)
        self.assertIn("다음 회차는 구현하기 전에", closing)


_LANE_DOC = (
    "# 현재 세션 상태\n\n"
    "> **세션 ID**: T-LANE\n\n"
    "## Gate A 계획\n\n"
    "### 이해 브리핑\n\n"
    "- **왜 바꾸나**: 슬러그 함수가 공백을 남긴다.\n\n"
    "### 레인 판정\n\n"
    "- **레인**: 자율\n"
    "- **걸린 트리거**: 없음\n"
    "- **기준 커밋**: `3bb3b42`\n"
    "- **수락 명령**: `python3 -m pytest tests/test_slug.py -q`\n\n"
    "### 변경 파일 (2개)\n\n"
    "1. `src/slug.py` (수정)\n"
    "2. `tests/test_slug.py` (생성)\n\n"
    "## Gate B\n"
)


def _d_doc(*bodies):
    """Gate D 블록을 차례로 단 세션 문서. 블록 사이에 다른 Gate 블록을 끼워 `## ` 절단을 함께 본다."""
    parts = ["# 현재 세션 상태\n\n## Gate A — 계획\n\n- 계획\n"]
    for i, body in enumerate(bodies):
        parts.append(f"\n## Gate D — 검증 {i + 1}차\n\n{body}\n")
        parts.append(f"\n## Gate C — 보강 {i + 1}\n\n- self-debug 9회 · FIX-B 9건 (블록 밖 — 읽지 않는다)\n")
    return "".join(parts)


class TestGateDMarkers(unittest.TestCase):
    """Gate D 를 다시 돌아 블록이 여럿이면 두 표지를 다 가진 가장 새 블록에서 읽는다 (GATE-D-LAST-1).

    첫 블록만 읽던 때는 재검증에서 줄어든 FIX-B 가 카드·원장에 낡게 남고, 첫 블록에 표지가 없으면 재검증 블록에
    써도 Gate E 가드가 막았다."""

    OLD = "- self-debug 1회 · FIX-B 2건 · DEP 1건"
    NEW = "- self-debug 0회 · FIX-B 0건 · DEP 0건"

    def marks(self, doc):
        m = sdp.gate_d_markers(doc)
        return (m["self_debug"], m["fix_b"], m["dep"])

    def test_rerun_block_values_win(self):
        """① 재검증 블록의 값이 남는다."""
        self.assertEqual(self.marks(_d_doc(self.OLD, self.NEW)), (0, 0, 0))

    def test_markers_only_in_rerun_block_count_as_recorded(self):
        """② 첫 블록에 표지가 없어도 재검증 블록에 있으면 기록이다(옛 동작은 거짓 → Gate E 가드가 막았다)."""
        doc = _d_doc("- 시험 통과", self.NEW)
        self.assertTrue(sdp.gate_d_recorded(doc))
        self.assertEqual(self.marks(doc), (0, 0, 0))

    def test_rerun_block_without_markers_falls_back(self):
        """③ 재검증 블록에 표지가 없으면 앞 블록 값 — 새 정지를 만들지 않는다."""
        doc = _d_doc(self.OLD, "- 재검증: 시험 통과")
        self.assertTrue(sdp.gate_d_recorded(doc))
        self.assertEqual(self.marks(doc), (1, 2, 1))

    def test_partial_rerun_block_does_not_mix_rounds(self):
        """③' 재검증 블록에 표지가 하나뿐이면 세 값 모두 앞 블록 것 — 한 결과에 두 회차가 섞이지 않는다."""
        self.assertEqual(self.marks(_d_doc(self.OLD, "- self-debug 0회")), (1, 2, 1))

    def test_single_block_unchanged(self):
        """④ 블록 하나는 옛 동작과 같다(블록 안 첫 일치)."""
        doc = _d_doc("- self-debug 3회\n- FIX-B 1건 · DEP 2건\n- 최종: FIX-B 0건")
        self.assertEqual(self.marks(doc), (3, 1, 2))
        self.assertTrue(sdp.gate_d_recorded(doc))

    def test_nothing_to_read_is_none_without_error(self):
        """⑤ 블록 없음·None·빈 글·본문 없는 블록 — 모두 None, 예외 없음(가드가 죽으면 통과로 보인다)."""
        for doc in (None, "", "# 제목\n\n- self-debug 0회 · FIX-B 0건\n", "## Gate D — 검증\n", _d_doc("")):
            with self.subTest(doc=doc):
                self.assertEqual(self.marks(doc), (None, None, None))
                self.assertFalse(sdp.gate_d_recorded(doc))

    def test_newest_complete_block_among_three(self):
        """⑥ 블록 셋에서 두 표지를 다 가진 것은 가운데뿐 → 가운데 값."""
        doc = _d_doc("- 시험 통과", self.NEW.replace("0건 · DEP", "3건 · DEP"), "- FIX-B 5건")
        self.assertEqual(self.marks(doc), (0, 3, 0))


class TestParseLaneDecision(unittest.TestCase):
    """레인 판정 블록 (S6, 2026-10-22).

    S7 의 레인 범위 훅이 이 함수로 계획을 읽는다. 대시보드 파서들과 극성이
    반대다 — 칸 하나라도 비거나 못 읽으면 「검토」를 돌려준다(fail-closed).
    자율 레인이 조용히 열리는 경우가 없어야 한다.
    """

    def test_complete_autonomous_block(self):
        d = sdp.parse_lane_decision(_LANE_DOC)
        self.assertEqual(d["lane"], "자율")
        self.assertEqual(d["reasons"], [])
        self.assertEqual(d["base_commit"], "3bb3b42")
        self.assertEqual(d["acceptance"], ["python3 -m pytest tests/test_slug.py -q"])
        self.assertEqual(d["files"], ["src/slug.py", "tests/test_slug.py"])

    def test_missing_base_commit_falls_back_to_review(self):
        d = sdp.parse_lane_decision(_LANE_DOC.replace("- **기준 커밋**: `3bb3b42`\n", ""))
        self.assertEqual(d["lane"], "검토")
        self.assertTrue(any("기준 커밋" in r for r in d["reasons"]))

    def test_non_hex_base_commit_falls_back_to_review(self):
        d = sdp.parse_lane_decision(_LANE_DOC.replace("`3bb3b42`", "HEAD"))
        self.assertEqual(d["lane"], "검토")

    def test_missing_acceptance_command_falls_back_to_review(self):
        d = sdp.parse_lane_decision(_LANE_DOC.replace(
            "`python3 -m pytest tests/test_slug.py -q`", "시험을 돌린다"))
        self.assertEqual(d["lane"], "검토")
        self.assertTrue(any("수락 명령" in r for r in d["reasons"]))

    def test_any_trigger_falls_back_to_review(self):
        d = sdp.parse_lane_decision(_LANE_DOC.replace(
            "- **걸린 트리거**: 없음", "- **걸린 트리거**: 의존성 — requirements.txt"))
        self.assertEqual(d["lane"], "검토")
        self.assertEqual(d["triggers"], "의존성 — requirements.txt")

    def test_file_entry_without_path_falls_back_to_review(self):
        d = sdp.parse_lane_decision(_LANE_DOC.replace("2. `tests/test_slug.py` (생성)", "2. 시험 파일"))
        self.assertEqual(d["lane"], "검토")

    def test_review_lane_and_absent_block_are_review(self):
        self.assertEqual(sdp.parse_lane_decision(_LANE_DOC.replace(
            "- **레인**: 자율", "- **레인**: 검토"))["lane"], "검토")
        self.assertEqual(sdp.parse_lane_decision(_DOC)["lane"], "검토")
        self.assertEqual(sdp.parse_lane_decision("")["lane"], "검토")

    def test_lane_value_must_start_with_autonomous(self):
        """「자율 아님」「검토(자율 불가)」 같은 값은 자율이 아니다."""
        for v in ("**자율**", "자율 (트리거 없음)"):
            self.assertEqual(sdp.parse_lane_decision(_LANE_DOC.replace(
                "- **레인**: 자율", f"- **레인**: {v}"))["lane"], "자율", v)
        for v in ("검토 (자율 불가)", "자율 아님", "모름"):
            self.assertEqual(sdp.parse_lane_decision(_LANE_DOC.replace(
                "- **레인**: 자율", f"- **레인**: {v}"))["lane"], "검토", v)

    def test_parser_failure_is_review(self):
        import unittest.mock as um
        with um.patch.object(sdp, "_labeled_items", side_effect=RuntimeError):
            self.assertEqual(sdp.parse_lane_decision(_LANE_DOC)["lane"], "검토")

    def test_old_format_is_not_split(self):
        self.assertIs(sdp.parse_lane_decision(_LANE_DOC)["split"], False)


#: 새 형식(LANE-LOOP-1-a) — 멈춤 트리거가 「없음」이면 자율, 표시 트리거는 막지 않고 돌려준다
_LANE_SPLIT_DOC = _LANE_DOC.replace(
    "- **걸린 트리거**: 없음\n",
    "- **멈춤 트리거**: 없음\n- **표시 트리거**: 기존 시험 수정 — tests/test_old.py\n")


class TestParseLaneDecisionSplit(unittest.TestCase):
    """반복하는 자율 레인의 판정 블록 (LANE-LOOP-1-a, 2026-11-23). 옛 형식처럼 fail-closed 다."""

    def test_no_stop_trigger_with_flags_is_autonomous(self):
        d = sdp.parse_lane_decision(_LANE_SPLIT_DOC)
        self.assertEqual((d["lane"], d["reasons"], d["split"]), ("자율", [], True))
        self.assertEqual(d["stop_triggers"], "없음")
        self.assertEqual(d["flag_triggers"], "기존 시험 수정 — tests/test_old.py")

    def test_stop_trigger_falls_back_to_review(self):
        d = sdp.parse_lane_decision(_LANE_SPLIT_DOC.replace(
            "- **멈춤 트리거**: 없음", "- **멈춤 트리거**: 스키마 — migrations/002.sql"))
        self.assertEqual(d["lane"], "검토")
        self.assertTrue(any("멈춤 트리거" in r for r in d["reasons"]))

    def test_mixed_old_and_new_labels_fall_back_to_review(self):
        d = sdp.parse_lane_decision(_LANE_SPLIT_DOC.replace(
            "- **멈춤 트리거**: 없음\n", "- **멈춤 트리거**: 없음\n- **걸린 트리거**: 없음\n"))
        self.assertEqual(d["lane"], "검토")
        self.assertTrue(any("섞임" in r for r in d["reasons"]))

    def test_acceptance_command_is_still_required(self):
        d = sdp.parse_lane_decision(_LANE_SPLIT_DOC.replace(
            "`python3 -m pytest tests/test_slug.py -q`", "시험을 돌린다"))
        self.assertEqual(d["lane"], "검토")
        self.assertTrue(any("수락 명령" in r for r in d["reasons"]))


class TestReasonAfterNone(unittest.TestCase):
    """트리거 칸의 「없음」 뒤에 이유를 붙여도 「없음」이다 (LANE-NONE-REASON-1, 2026-12-23).

    왜: 「없음 — 변경 파일 2개…」라고 적은 자율 계획이 승인·구현·검증을 마친 뒤 Gate E 에서 멈췄다.
    """

    NONE = ("없음", "없음.", "없음 — 변경 파일 2개(web/ 아래, 멈춤 범주 경로 아님) · 줄 2줄", "없음—경로 대조함",
            "없음 – 경로 대조함", "없음 (경로 대조함)", "없음(경로 대조함)", "없음（경로 대조함）",
            "없음. (경로 대조함)", "**없음** — 경로 대조함", "`없음` — `src/` 만", "없음\n  (경로 대조함)")
    NOT_NONE = ("", "없다", "해당 없음", "없음이 아님", "없음으로 볼 수 없음", "없음 스키마 변경", "없음, 단 배포", "없음: 배포",
                "없음 · 배포", "없음 - 배포", "없음\n  - 스키마 변경", "없음\n  * 스키마 변경", "수락 명령 없음 — 사람이 본다", "스키마 — migrations/002.sql", "스키마 (없음)")

    @staticmethod
    def read(label, value):
        doc = _LANE_SPLIT_DOC if label == "멈춤 트리거" else _LANE_DOC
        return sdp.parse_lane_decision(doc.replace(f"- **{label}**: 없음", f"- **{label}**: {value}"))

    def test_reason_after_none_is_autonomous(self):
        for label in ("멈춤 트리거", "걸린 트리거"):
            for value in self.NONE:
                with self.subTest(label=label, value=value):
                    d = self.read(label, value)
                    self.assertEqual((d["lane"], d["reasons"]), ("자율", []))

    def test_anything_else_is_still_review(self):
        for label in ("멈춤 트리거", "걸린 트리거"):
            for value in self.NOT_NONE:
                with self.subTest(label=label, value=value):
                    d = self.read(label, value)
                    self.assertEqual(d["lane"], "검토")
                    self.assertEqual(len(d["reasons"]), 1)
                    self.assertTrue(d["reasons"][0].startswith(f"{label}: "), d["reasons"])

    def test_review_lane_stays_review(self):
        d = sdp.parse_lane_decision(_LANE_SPLIT_DOC.replace("- **레인**: 자율", "- **레인**: 검토").replace(
            "- **멈춤 트리거**: 없음", "- **멈춤 트리거**: 없음 — 경로 대조함"))
        self.assertEqual(d["lane"], "검토")


#: plan_tier 1 계획 문서 꼴 — 이 서버의 실제 문서 두 개에서 머리·표·완료 기준 모양만 옮겼다(이름은 일반 글자)
_PLAN_CHECKBOX = """# 실행 계획

## 원칙
- [ ] 이 체크박스는 Phase 밖이라 세지 않는다

## Phase 1 — 기반 세션 기록

| Session ID | 제목 | Gate | 산출물 | 날짜 |
|------------|------|------|--------|------|
| S-261101-01 | 첫 작업 | ✅E (2026-11-01) | 끝 | 2026-11-01 |
| S-261101-02 | 둘째 작업 | ✅ E (2026-11-02) | 끝 | 2026-11-02 |
| S-261122-08 | 지금 작업 | A (승인 대기) | — | 2026-11-22 |

### Phase 1 완료 기준
- [x] 관문 1 — 첫 대화
- [x] 관문 2 — 지연
- [x] 관문 3 — 기기
- [x] 관문 4 — 적재
- [ ] 관문 5 — 9주 사용

## Phase 2 — 학습 모델 (미착수)

| Session ID | 제목 | Gate | 산출물 | 날짜 |
|------------|------|------|--------|------|
| S-261114-03 | 실험 A | ✅E (2026-11-14) | 끝 | 2026-11-14 |

## Phase 3 — 확장 (미착수)

| Session ID | 제목 | Gate | 산출물 | 날짜 |
|------------|------|------|--------|------|
"""

_PLAN_NUMBERED = """# WORK_PLAN

## Phase Model

| Phase | Window | Closes on |
|-------|--------|-----------|
| **Phase 1 — 착수** | W1 | 승인 |

**Phase 1 completion criteria**:
1. 신청 제출
2. 공문 수령

## Phase 1 — 착수

| Session ID | Title | Gate | Status |
|------------|-------|------|--------|
| CORPUS-BASELINE-1 | 기준선 | ✅E (2026-08-29) | ✅ |

## Phase 2 — 생산

| Session ID | Title | Gate | Status |
|------------|-------|------|--------|
| HARNESS-TEST-1 | 시험 | ✅E (2026-08-29) | ✅ |
| DEMO-UI-1-a | 화면 | ✅E (2026-08-30) | ✅ |

```
## Phase 9 — 코드 블록 안은 머리가 아니다
- [ ] 이것도 세지 않는다
```

## 5. 인수인계 메모
- [ ] Phase 밖
"""


class TestParsePlanProgress(unittest.TestCase):
    """대시보드 「전체 계획 중 지금」의 값 — Phase 위치와 완료 기준 체크(DASH-PLAN-PROGRESS-1-a, 2026-11-22)."""

    def test_checkbox_criteria_and_session_found_in_its_phase(self):
        p = sdp.parse_plan_progress(_PLAN_CHECKBOX, "S-261122-08")
        self.assertTrue(p["present"])
        self.assertEqual([x["num"] for x in p["phases"]], [1, 2, 3])
        self.assertEqual((p["current"], p["current_by"]), (0, "session"))
        one = p["phases"][0]
        self.assertEqual((one["title"], one["criteria_done"], one["criteria_total"]), ("기반 세션 기록", 4, 5))
        self.assertEqual((one["rows_done"], one["rows_total"]), (2, 3))      # 「✅ E」 띄어 쓴 꼴도 끝난 행
        self.assertEqual((p["criteria_done"], p["criteria_total"]), (4, 5))  # Phase 밖 체크박스는 빠진다
        self.assertEqual(p["phases"][2]["rows_total"], 0)                     # 머리 행만 있는 표

    def test_session_not_in_any_table_falls_back_to_the_phase_with_the_newest_row(self):
        # 새 세션은 Phase 1 표에 쌓이고(최근 11-22) Phase 2 에는 옛 행만(11-14) — 실제 계획 문서의 꼴(DASH-PHASE-GUESS-1).
        # 자리 순서로 고르면 미착수 Phase 2 를 「지금」으로 보였다.
        p = sdp.parse_plan_progress(_PLAN_CHECKBOX, "S-261123-01")
        self.assertEqual((p["current"], p["current_by"]), (0, "latest_row"))
        self.assertFalse(any(x["has_current"] for x in p["phases"]))

    #: 끝난 Phase 뒤에 「운영 보완」 표로 작업을 잇는 계획 문서 — 실제 문서의 꼴(DASH-OUTSIDE-PHASE-1)
    PLAN_OUTSIDE = (
        "## Phase 1 — 가\n\nOPS-2 가 여기서 나왔다.\n\n- [x] 끝\n\n| 세션 ID | 제목 | 상태 |\n|---|---|---|\n"
        "| APP-1 | 첫째 | ✅E (2026-12-20) |\n\n"
        "## 운영 보완 (MVP 뒤)\n\n드러난 결함을 고친다.\n\n| 세션 ID | 제목 | 상태 |\n|---|---|---|\n"
        "| OPS-1 | 디스크 알림 | ✅E (2026-12-28) |\n| OPS-2 | 꺼진 기기 | C (2026-12-29) |\n\n"
        "## 기기 표\n\n| 이름 | 확인 |\n|---|---|\n| LAP-1 | 2026-12-30 |\n")

    def test_session_row_outside_the_phases_is_named_as_that_section(self):
        """Phase 밖 절의 작업을 끝난 Phase 로 보였다 — 한 프로젝트의 화면 103개 중 36개(2026-12-30)."""
        p = sdp.parse_plan_progress(self.PLAN_OUTSIDE, "OPS-2")
        self.assertEqual((p["current"], p["current_by"]), (None, "session"))   # Phase 1 글이 이름을 불러도 행이 있는 쪽이다
        o = p["outside"]
        self.assertEqual((o["title"], o["rows_done"], o["rows_total"], o["goal"]),
                         ("운영 보완 (MVP 뒤)", 1, 2, "드러난 결함을 고친다."))
        self.assertEqual([r["id"] for r in o["recent"]], ["OPS-2", "OPS-1"])
        self.assertEqual([x["num"] for x in p["phases"]], [1])                  # Phase 목록에는 넣지 않는다 — 레인의 목표 판정이 읽는다
        inside = sdp.parse_plan_progress(self.PLAN_OUTSIDE, "APP-1")
        self.assertEqual((inside["current"], inside["current_by"], inside["outside"]), (0, "session", None))

    def test_guess_counts_rows_outside_the_phases_but_not_other_tables(self):
        p = sdp.parse_plan_progress(self.PLAN_OUTSIDE, "OPS-3")
        self.assertEqual((p["current"], p["current_by"], p["outside"]["title"]), (None, "latest_row", "운영 보완 (MVP 뒤)"))
        newer = self.PLAN_OUTSIDE.replace("2026-12-20", "2026-12-30")
        p = sdp.parse_plan_progress(newer, "OPS-3")
        self.assertEqual((p["current"], p["current_by"], p["outside"]), (0, "latest_row", None))

    #: Phase 를 숫자 없이 이름으로만 적은 계획 문서 — 실제 문서의 꼴(PHASE-NAME-1)
    PLAN_NAMED = (
        "## Phase 운영 — 서버 옮기기\n| 세션 | 내용 | Gate |\n|---|---|---|\n| S-261230-01 | 계정 | ✅E (2026-12-30) |\n\n"
        "## Phase 근거 반영 — 수업에 넣기\n| 세션 | 내용 | Gate |\n|---|---|---|\n| S-261230-02 | 복습 | ✅E (2026-12-30) |\n"
        "| S-261231-01 | 다시 말하기 | A (승인 대기, 2026-12-31) |\n\n## Phase 규칙\n\n앞 Phase 를 끝내고 연다.\n\n## 넘긴 일\n- 없음\n")

    def test_phases_with_a_name_only_are_read(self):
        """숫자가 없다고 진행 칸이 통째로 사라졌다."""
        p = sdp.parse_plan_progress(self.PLAN_NAMED, "S-261231-01")
        self.assertEqual((p["present"], p["current"], p["current_by"]), (True, 1, "session"))
        self.assertEqual([(x["num"], x["title"], x["rows_done"], x["rows_total"]) for x in p["phases"]],
                         [("", "운영 — 서버 옮기기", 1, 1), ("", "근거 반영 — 수업에 넣기", 1, 2)])    # 설명뿐인 「Phase 규칙」은 뺀다
        self.assertEqual(sdp.parse_plan_progress(self.PLAN_NAMED, "")["current"], 1)

    def test_a_named_phase_beside_numbered_ones_changes_nothing(self):
        numbered = "## Phase 1 — 가\n\n| 세션 ID | 제목 | 상태 |\n|---|---|---|\n| APP-1 | 첫째 | ✅E (2026-12-20) |\n\n"
        p = sdp.parse_plan_progress(numbered + self.PLAN_NAMED, "APP-1")
        self.assertEqual([x["num"] for x in p["phases"]], [1])

    def test_only_explaining_named_sections_is_no_plan(self):
        self.assertEqual(sdp.parse_plan_progress("## Phase 규칙\n\n차례로 한다.\n"), {"present": False})

    def test_named_phase_is_drawn_without_a_place_number(self):
        from session_dashboard_renderer import render_plan_progress

        html = render_plan_progress(sdp.parse_plan_progress(self.PLAN_NAMED, "S-261231-01"))
        self.assertIn('<div class="progress-head">Phase 근거 반영 — 수업에 넣기</div>', html)
        self.assertIn("☐ <strong>운영 — 서버 옮기기</strong>", html)
        self.assertNotIn("Phase 밖", html)

    #: 세션 이름을 날짜로 시작하는 계획 문서 — 같은 날의 회차가 두 Phase 에 나뉘어 적혀 있다
    PLAN_DATE_FIRST = (
        "## Phase 1 — 가\n\n| Session ID | 제목 | Gate |\n|---|---|---|\n"
        "| 2026-12-23_SETUP-1 | 준비 | ✅E (2026-12-23) |\n| **2026-12-24_TURN-1** | 첫째 | ✅E (2026-12-24) |\n\n"
        "## Phase 2 — 나\n\n| Session ID | 제목 | Gate |\n|---|---|---|\n"
        "| 2026-12-24_TURN-2 | 둘째 | ✅E (2026-12-24) |\n| 2026-12-24_TURN-20 | 셋째 | C (구현 중) |\n\n"
        "## Phase 3 — 다\n\n2026-12-24 에 시작한다.\n")

    def test_date_first_session_ids_count_as_rows_and_find_their_phase(self):
        """날짜만 읽으면 그 날짜가 적힌 첫 Phase 를 「지금」으로 짚고, 표의 회차는 하나도 세지 않았다 (SESSION-ID-DATE-1)."""
        for sid, phase in (("2026-12-24_TURN-1", 0), ("2026-12-24_TURN-2", 1), ("2026-12-24_TURN-20", 1)):
            read = sdp.parse_current_session(f"> **세션 ID**: {sid} (회차)\n")["session_id"]
            p = sdp.parse_plan_progress(self.PLAN_DATE_FIRST, read)
            self.assertEqual((p["current"], p["current_by"]), (phase, "session"), sid)
            self.assertEqual([x["has_current"] for x in p["phases"]], [i == phase for i in range(3)], sid)
        self.assertEqual([(x["rows_done"], x["rows_total"]) for x in p["phases"]], [(2, 2), (1, 2), (0, 0)])
        self.assertEqual(p["phases"][0]["recent"][0]["id"], "2026-12-24_TURN-1")

    def test_a_date_alone_is_not_a_session_row(self):
        """첫 칸이 날짜인 표(일정 · 기록)를 회차로 세지 않는다."""
        rows = "".join(f"| {c} | 글 | ✅E |\n" for c in ("2026-12-24", "2026-12-24_", "2026-12-24_합계", "2026-12-24 TURN-1", "합계", "TURN"))
        p = sdp.parse_plan_progress(f"## Phase 1 — 가\n\n| 날짜 | 제목 | Gate |\n|---|---|---|\n{rows}")
        self.assertEqual(p["phases"][0]["rows_total"], 0)

    def test_newest_row_rules_dates_ties_and_undated_tables(self):
        def plan(rows1, rows2):
            head = "| Session ID | 제목 | Gate |\n|---|---|---|\n"
            return f"## Phase 1 — 가\n\n{head}{rows1}\n## Phase 2 — 나\n\n{head}{rows2}"
        cases = [
            ("| A-1 | 가 | ✅E |\n", "| B-1 | 나 | ✅E |\n", 1),                                   # 날짜 없음 → 마지막 자리
            ("| A-1 | 가 | ✅E (2026-11-20) |\n", "| B-1 | 나 | ✅E (2026-11-20) |\n", 1),             # 같은 날 → 뒤 자리
            ("| A-1 | 가 | ✅E (2026-11-20) |\n", "| B-1 | 나 | ✅E |\n", 0),                         # 날짜 있는 Phase 가 이긴다
            ("| A-1 | 가 | ✅E (2026-11-20) |\n", "| B-1 | 나 | 예정 (2026-12-15) |\n", 1),          # 행에 적힌 날짜는 기록으로 본다
        ]
        for rows1, rows2, want in cases:
            p = sdp.parse_plan_progress(plan(rows1, rows2), "Z-9")
            self.assertEqual((p["current"], p["current_by"]), (want, "latest_row"), (rows1, rows2))

    def test_numbered_criteria_give_no_ratio(self):
        p = sdp.parse_plan_progress(_PLAN_NUMBERED, "DEMO-UI-1-a")
        self.assertEqual((p["criteria_done"], p["criteria_total"]), (0, 0))
        self.assertEqual((p["current"], p["current_by"]), (1, "session"))
        self.assertEqual((p["phases"][1]["rows_done"], p["phases"][1]["rows_total"]), (2, 2))

    def test_phase_model_and_fenced_heads_are_not_phases(self):
        p = sdp.parse_plan_progress(_PLAN_NUMBERED)
        self.assertEqual([x["num"] for x in p["phases"]], [1, 2])
        self.assertEqual(p["phases"][1]["criteria_total"], 0)                # 코드 블록·다음 절의 체크박스는 빠진다
        self.assertEqual((p["current"], p["current_by"]), (1, "latest_row"))
        # 세션 ID 의 앞부분만 같은 다른 세션을 지금 세션으로 짚지 않는다
        self.assertEqual(sdp.parse_plan_progress(_PLAN_NUMBERED, "DEMO-UI-1")["current_by"], "latest_row")

    def test_no_phase_heads_is_not_present(self):
        for text in ("", "# 계획\n\n## 1. 우선순위\n- [ ] 할 일\n", None):
            self.assertEqual(sdp.parse_plan_progress(text, "X-1"), {"present": False})
        only_criteria = "## Phase 1 — 준비\n- [x] 하나\n- [ ] 둘\n\n## Phase 2 — 다음\n- [ ] 셋\n"
        p = sdp.parse_plan_progress(only_criteria)
        self.assertEqual((p["current"], p["current_by"]), (0, "criteria"))

    def test_chain_reads_the_last_n_of_m_in_the_topic(self):
        p = sdp.parse_plan_progress(_PLAN_CHECKBOX, "", "설정 블록 — 하네스 기능 3/3")
        self.assertEqual(p["chain"], {"index": 3, "total": 3})
        self.assertEqual(sdp.parse_plan_progress(_PLAN_CHECKBOX, "", "8화면 중 4/8 — 체인 2/3")["chain"],
                         {"index": 2, "total": 3})
        for topic in ("단일 1/1", "범위 5/3", "숫자 없음", ""):
            self.assertIsNone(sdp.parse_plan_progress(_PLAN_CHECKBOX, "", topic)["chain"], topic)

    def details(self, body, sid=""):
        return sdp.parse_plan_progress(f"# 계획\n\n## Phase 1 — 가\n\n{body}\n\n## Phase 2 — 나\n", sid)["phases"][0]

    def test_goal_is_the_first_sentence_of_the_paragraph_under_the_heading(self):
        for body, want in (
            ("게시판을 **공개**한다. 글쓰기는 `늘리지` 않는다.\n연 이유: 있음.\n\n둘째 문단.", "게시판을 공개한다."),
            ("v2.6.0 과 index.html 을 고친다. 뒤 문장.", "v2.6.0 과 index.html 을 고친다."),
            ("한 문장이\n두 줄에 걸친다. 다음.", "한 문장이 두 줄에 걸친다."),
            ("마침표 없는 문단", "마침표 없는 문단"),
            ("> 하네스 안내 문장이다. `/gate-e` 가 붙인다.\n> 둘째 줄.\n\n진짜 목표다. 뒤.", "진짜 목표다."),   # 인용은 건너뛴다
            ("> 하네스 안내 문장이다.\n\n| 세션 | 제목 |\n|---|---|\n| A-1 | 가 |\n\n표 뒤 문단이다.", ""),   # 표가 먼저면 비운다
            ("- 목록이 먼저\n\n문단.", ""),
            ("1. 신청\n2. 공문", ""),
            ("### 결정\n\n문단.", ""),
            ("**Phase 1 완료 기준**:\n1. 신청", ""),                                                    # 목록의 이름표
            ("```\n코드 안 문장이다.\n```\n", ""),
            ("공개한다. 할 일은 다음과 같다:\n- 하나", "공개한다."),                                       # 이름표가 뒤에 붙은 문단
            ("<!-- 안내\n주석이다. -->\n\n목표다. 뒤.", "목표다."),
            ("***\n\n가로줄 뒤 문단.", ""),
            ("**흐름**\n\n- 하나", ""),                                                                # 굵은 이름표 하나
            ("**게시판을 공개한다.**\n\n- 하나", "게시판을 공개한다."),                                    # 굵게 쓴 문장은 목표다
            ("**게시판**을 **공개**", "게시판을 공개"),
            ("", ""),
        ):
            self.assertEqual(self.details(body)["goal"], want, body)
        long = self.details("가" * 200)["goal"]
        self.assertEqual((len(long), long[-1]), (120, "…"))

    def test_criteria_keep_their_text_and_state(self):
        one = self.details("- [x] **앱** 뼈대 — `GET /healthz`\n* [ ] 색인 확인\n- [X] 대문자\n\n```\n- [ ] 코드 안\n```")
        self.assertEqual(one["criteria"], [(True, "앱 뼈대 — GET /healthz"), (False, "색인 확인"), (True, "대문자")])
        self.assertEqual((one["criteria_done"], one["criteria_total"]), (2, 3))
        self.assertEqual(len(self.details("- [ ] " + "가" * 300)["criteria"][0][1]), 160)

    def test_criterion_pattern_is_the_one_the_lane_card_reads(self):
        # 레인 카드(`criteria()`)와 대시보드가 같은 기준을 다른 글로 보이면 안 된다 — 두 파일이 같은 식을 따로 갖는다
        spec = importlib.util.spec_from_file_location("lane_card", os.path.join(os.path.dirname(__file__), "lane_card.py"))
        lane_card = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lane_card)
        self.assertEqual(sdp._CHECKBOX.pattern, lane_card.CRITERION.pattern)
        self.assertEqual(sdp._CHECKBOX.flags, lane_card.CRITERION.flags)

    def test_recent_sessions_are_the_three_newest_rows(self):
        head = "| Session ID | 제목 | Gate | 산출물 |\n|---|---|---|---|\n"
        rows = ("| A-1 | 날짜 없음 | ✅E | - |\n"
                "| A-2 | 옛 것 | ✅E (2026-11-01) | - |\n"
                "| A-3 | **셋째** | ✅E (2026-11-20) | 2026-11-19 |\n"
                "| A-4 | 같은 날 앞 | ⏹ 이관 종료 (2026-11-22) | - |\n"
                "| A-5 | 같은 날 뒤 | 예정 | 2026-11-22 |\n")
        self.assertEqual(self.details(head + rows)["recent"], [
            {"id": "A-5", "title": "같은 날 뒤", "mark": "", "date": "2026-11-22"},
            {"id": "A-4", "title": "같은 날 앞", "mark": "⏹", "date": "2026-11-22"},
            {"id": "A-3", "title": "셋째", "mark": "✅", "date": "2026-11-20"},
        ])
        self.assertEqual(self.details(head)["recent"], [])
        self.assertEqual(self.details("| Session ID |\n|---|\n| A-1 |\n")["recent"],                    # 칸이 하나뿐인 행
                         [{"id": "A-1", "title": "", "mark": "", "date": ""}])

    def test_recent_mark_is_done_only_for_a_finished_row(self):
        head = "| Session ID | 제목 | Gate |\n|---|---|---|\n"
        one = self.details(head + "| A-1 | 가 | A ✅ · B ✅ · C ⏳ (2026-11-02) |\n| A-2 | 나 | ✅ E (2026-11-01) |\n")
        self.assertEqual([r["mark"] for r in one["recent"]], ["⏳", "✅"])      # Gate 마다의 ✅ 는 끝난 세션이 아니다
        self.assertEqual(one["rows_done"], 1)

    def test_planned_dates_do_not_push_real_sessions_out_of_recent(self):
        head = "| Session ID | 제목 | Gate |\n|---|---|---|\n"
        rows = "| A-1 | 가 2026-11-30 까지 | 예정 |\n| A-2 | 나 | 예정 (2999-01-01) |\n| A-3 | 다 | ✅E (2026-11-20) |\n"
        recent = self.details(head + rows)["recent"]
        self.assertEqual((recent[0]["id"], recent[0]["date"]), ("A-3", "2026-11-20"))
        self.assertEqual([r["date"] for r in recent[1:]], ["", ""])              # 제목의 기한·앞날은 기록한 날이 아니다

    def test_a_failure_in_the_display_values_keeps_the_counts(self):
        # 자율 레인의 목표 판정(`lane_card.loop_verdict`)이 같은 값을 쓴다 — 화면용 값이 죽어도 Phase 가 사라지면 안 된다
        import unittest.mock as um
        want = sdp.parse_plan_progress(_PLAN_CHECKBOX, "S-261122-08")
        with um.patch.object(sdp, "_phase_goal", side_effect=RuntimeError):
            got = sdp.parse_plan_progress(_PLAN_CHECKBOX, "S-261122-08")
        self.assertTrue(got["present"])
        for a, b in zip(got["phases"], want["phases"]):
            self.assertEqual((a["goal"], a["criteria"], a["recent"]), ("", [], []))
            for key in ("num", "title", "criteria_done", "criteria_total", "rows_done", "rows_total", "has_current"):
                self.assertEqual(a[key], b[key], key)

    def test_failure_is_not_present(self):
        import unittest.mock as um
        with um.patch.object(sdp, "split_table_cells", side_effect=RuntimeError):
            self.assertEqual(sdp.parse_plan_progress(_PLAN_CHECKBOX, "S-261122-08"), {"present": False})


if __name__ == "__main__":
    unittest.main(verbosity=2)
