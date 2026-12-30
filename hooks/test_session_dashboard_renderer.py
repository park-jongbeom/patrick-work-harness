#!/usr/bin/env python3
"""session_dashboard_renderer.py 시험 (HARNESS-TEST-GAP-3, 2026-09-24).

`session-dashboard-sync.py` 가 import 하는 마지막 미시험 모듈이다.
렌더러가 조용히 틀리면 **대시보드가 그럴듯한 화면으로 틀린 상태를 보여준다** —
오늘 `parsers` 에서 세션 ID 가 잘려 표시되던 결함이 같은 성격이었다.

계약은 전부 **실행해서 확인한 것**이다:
  - `generate_html(current_session, sessions, last_updated, current_title,
    priority_note, last_completed_title, project, gate_status, next_action)` → HTML str
  - `sessions` 는 `{"active": [...], "completed": [...]}` dict
  - 배너 제목은 **폴백 체인**: `intent_title` → `current_title` → `work_topic`
    → `last_completed_title` → `"(작업 주제 미기재)"`
"""

import importlib.util
import os
import re
import unittest

_SPEC = importlib.util.spec_from_file_location(
    "sdr", os.path.join(os.path.dirname(__file__), "session_dashboard_renderer.py")
)
sdr = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sdr)
import session_dashboard_parsers as sdr_parsers  # noqa: E402 — 렌더러가 훅 폴더를 경로에 넣은 뒤다

_KEYS = ("session_id", "work_topic", "intent_title", "intent_note", "status",
         "gate_progress", "files_changed", "start_date", "end_date",
         "test_result", "model_rec")


def cs(**over):
    """current_session dict — 지정한 키만 채우고 나머지는 빈 값."""
    d = {k: "" for k in _KEYS}
    d["repos"] = []
    d.update(over)
    return d


def render(current=None, sessions=None, **kw):
    args = dict(last_updated="2026-09-24", current_title="", priority_note="",
                last_completed_title="", project="", gate_status="", next_action="")
    args.update(kw)
    return sdr.generate_html(
        current or cs(),
        sessions if sessions is not None else {"active": [], "completed": []},
        args["last_updated"], args["current_title"], args["priority_note"],
        args["last_completed_title"], args["project"], args["gate_status"],
        args["next_action"],
    )


class TestGenerateHtml(unittest.TestCase):

    def test_returns_complete_html_document(self):
        html = render()
        self.assertTrue(html.startswith("<!DOCTYPE html>"), html[:40])
        self.assertIn("</html>", html)

    def test_css_is_inlined(self):
        """CSS 를 못 읽으면 스타일 없는 날것으로 뜬다 — 링크가 아니라 인라인이어야 한다."""
        html = render()
        self.assertIn("<style", html)

    def test_session_id_is_rendered(self):
        html = render(cs(session_id="PROJ-FIX-1-a-3"))
        self.assertIn("PROJ-FIX-1-a-3", html)

    def test_dashboard_fields_are_rendered(self):
        html = render(cs(status="ZS", gate_progress="ZG", files_changed="ZF",
                         start_date="ZD", test_result="ZT", model_rec="ZM"))
        for mark in ("ZS", "ZG", "ZF", "ZD", "ZT", "ZM"):
            self.assertIn(mark, html, f"{mark} 가 렌더링되지 않았다")

    def test_model_row_only_for_docs_that_have_one(self):
        """모델 배정을 뺀 뒤(2026-12-22) 새 문서에는 권장 모델 칸이 없다 — 빈 줄을 그리지 않고, 옛 문서는 그대로 보인다."""
        self.assertNotIn("권장 모델", render(cs(test_result="R=0")))
        self.assertIn("권장 모델", render(cs(model_rec="C: Sonnet")))

    def _period(self, **over):
        """「작업 기간」 칸의 글만 — 태그를 걷어 낸다."""
        html = render(cs(**over))
        cell = html.split('<div class="meta-label">작업 기간</div>', 1)[1].split('<div class="meta-item">', 1)[0]
        return " ".join(re.sub(r"<[^>]+>", " ", cell).split())

    def test_period_does_not_claim_in_progress(self):
        """끝난 세션에도 「진행 중」 배지가 늘 붙어 있었다 — 글이 고정이었다(2026-12-22)."""
        self.assertEqual(self._period(status="✅E 완료", start_date="2026-12-19"), "2026-12-19")
        self.assertEqual(self._period(status="C (확인 대기)", start_date="2026-12-19", end_date="—"), "2026-12-19")

    def test_period_shows_the_end_date(self):
        done = {"status": "✅E 완료", "start_date": "2026-12-19"}
        self.assertEqual(self._period(end_date="2026-12-22", **done), "2026-12-19 ~ 2026-12-22")
        self.assertEqual(self._period(end_date="2026-12-19", **done), "2026-12-19")

    def test_judgment_score_is_not_labelled_as_a_verification_result(self):
        """`R/V/D 분해` 칸의 점수가 「검증 결과」 이름으로 나와, 시험 결과로 읽혔다."""
        html = render(cs(test_result="R=3: R5 새 인증 규칙"))
        row = html[:html.index("R=3: R5")].rsplit("<tr>", 1)[1]
        self.assertIn("설계 판단 점수", row)


class TestTitleFallbackChain(unittest.TestCase):
    """배너 제목 폴백 — 앞 단계가 비었을 때만 다음으로 내려간다."""

    def test_intent_title_wins(self):
        html = render(cs(intent_title="A_INTENT", work_topic="B_TOPIC"),
                      current_title="C_TITLE", last_completed_title="D_LAST")
        self.assertIn("A_INTENT", html)

    def test_current_title_when_no_intent(self):
        html = render(cs(work_topic="B_TOPIC"),
                      current_title="C_TITLE", last_completed_title="D_LAST")
        self.assertIn("C_TITLE", html)

    def test_work_topic_when_no_intent_or_title(self):
        """`work_topic` 은 3순위다 — 앞 둘이 비어야 비로소 쓰인다.

        이 시험을 쓰다가 「work_topic 이 렌더링 안 된다」고 오판할 뻔했다.
        `current_title` 을 채운 채로 재서 3순위까지 내려가지 않았을 뿐이다.
        """
        html = render(cs(work_topic="B_TOPIC"), last_completed_title="D_LAST")
        self.assertIn("B_TOPIC", html)

    def test_last_completed_when_all_empty(self):
        html = render(cs(), last_completed_title="D_LAST")
        self.assertIn("D_LAST", html)

    def test_placeholder_when_everything_empty(self):
        self.assertIn("작업 주제 미기재", render(cs(session_id="X-1", status="A")))

    def test_label_says_whether_the_work_is_still_going(self):
        """끝났거나 연 세션이 없는데 「지금 하는 작업」이라고 적었다(2026-12-30)."""
        label = lambda html: re.search(r'<div class="purpose-label">(.*?)</div>', html).group(1)
        for status in ("C (구현 중)", "D ✅ (확인 대기)"):
            self.assertEqual(label(render(cs(session_id="X-1", status=status, intent_title="T"))), "🎯 지금 하는 작업", status)
        self.assertEqual(label(render(cs(session_id="X-1", status="✅E 완료", intent_title="T"))), "🏁 마지막으로 끝낸 작업")
        self.assertEqual(label(render(cs(status="세션 없음"), last_completed_title="D_LAST")), "🏁 마지막으로 끝낸 작업")
        empty = render(cs(status="세션 없음"))
        self.assertIn("열린 작업 없음", empty)
        self.assertNotIn("작업 주제 미기재", empty)


class TestSessionLists(unittest.TestCase):

    def test_active_and_completed_are_rendered(self):
        """세션 dict 계약: `id`·`repo`·`status`·`title` 4키 (파서가 만드는 형태)."""
        sessions = {
            "active": [{"id": "ACT-1", "repo": "r1", "status": "진행", "title": "진행 세션"}],
            "completed": [{"id": "DONE-1", "repo": "r2", "status": "완료", "title": "완료 세션"}],
        }
        html = render(sessions=sessions)
        self.assertIn("ACT-1", html)
        self.assertIn("DONE-1", html)

    def test_missing_session_key_raises(self):
        """키가 빠지면 KeyError 로 **즉시** 죽는다 — 조용히 넘어가지 않는다.

        렌더러는 파서 출력을 그대로 받으므로, 파서가 키를 빠뜨리면 여기서
        멈추는 편이 낫다. 빈 화면은 알아채지만 일부만 빠진 화면은 못 알아챈다.
        """
        with self.assertRaises(KeyError):
            render(sessions={"active": [{"id": "X", "title": "키 누락"}],
                             "completed": []})

    def test_empty_lists_do_not_crash(self):
        """세션이 하나도 없어도 렌더링된다 — 새 프로젝트의 첫 실행이 이 경우다."""
        html = render(sessions={"active": [], "completed": []})
        self.assertTrue(html.startswith("<!DOCTYPE html>"))

    def test_completed_section_is_hidden_when_there_is_nothing_to_show(self):
        """완료 표가 없는 프로젝트의 화면에 제목만 있는 칸이 나왔다(2026-12-26). 활성 칸은 비어도 남는다."""
        row = {"id": "X-1", "repo": "r", "status": "✅E", "title": "가"}
        empty = render(sessions={"active": [], "completed": []})
        self.assertNotIn("최근 완료 세션", empty)
        self.assertIn("활성 세션 없음", empty)
        self.assertIn("최근 완료 세션", render(sessions={"active": [], "completed": [row]}))


class TestMarkdownBlocksFromReview(unittest.TestCase):
    """계획 전문 패널의 마크다운 변환 — 코드 리뷰(2026-10-15)가 재현한 결함."""

    def test_shallower_items_are_not_dropped(self):
        """첫 항목보다 얕게 들여쓴 항목이 있어도 하나도 버리지 않는다."""
        out = sdr._md_block_to_html("  - first\n- second\n- third")
        for word in ("first", "second", "third"):
            self.assertIn(word, out)

    def test_numbered_list_survives_blank_lines(self):
        """빈 줄이 낀 번호 목록이 「1. 1. 1.」 로 다시 시작하지 않는다."""
        out = sdr._md_block_to_html("1. a\n\n2. b\n\n3. c")
        self.assertEqual(out.count("<ol"), 1)
        self.assertEqual(out.count("<li>"), 3)

    def test_numbered_list_keeps_start(self):
        out = sdr._md_block_to_html("3. c\n4. d")
        self.assertIn('<ol start="3">', out)

    def test_code_block_under_item_stays_a_block(self):
        """항목 아래 들여쓴 코드 블록은 한 줄로 뭉개지지 않고 <pre> 로 남는다."""
        out = sdr._md_block_to_html("1. step\n   ```bash\n   run x\n   ```\n2. next")
        self.assertIn("<pre>run x</pre>", out)
        self.assertIn("<li>next</li>", out)

    def test_table_cell_keeps_escaped_and_code_pipes(self):
        """`\\|` 와 백틱 안 `|` 는 칸을 나누지 않는다."""
        out = sdr._md_block_to_html("| a | b |\n|---|---|\n| x \\| y | `p|q` |")
        self.assertIn("<td>x | y</td>", out)
        self.assertIn("<td><code>p|q</code></td>", out)
        self.assertEqual(out.count("<td>"), 2)

    def test_list_type_change_starts_new_list(self):
        out = sdr._md_block_to_html("- a\n1. b")
        self.assertIn("<ul><li>a</li></ul>", out)
        self.assertIn("<ol><li>b</li></ol>", out)


class TestGateAPlanPanel(unittest.TestCase):
    """Gate A 계획 패널 (DASHBOARD-PLAN-VIZ-1).

    설계 근거는 조사 결과다 — 승인 버튼을 늘리지 않고(Anthropic 계측: 권한
    프롬프트의 약 93%가 승인되고, 많이 볼수록 주의가 줄어든다) 읽고 판단할
    요약만 얹는다. 그래서 **버튼이 없다는 것 자체가 계약**이다.
    """

    PLAN = {
        "present": True,
        "files": ["a/b.py (수정)", "c/d.py (생성)"],
        "steps": [("1", "첫 단계"), ("2", "둘째 단계")],
        "risks": [["오판", "정규식", "폴백"]],
        "scope_checks": [(True, "변경 파일 ≤ 7개"), (False, "Step ≤ 5개")],
        "refs": "기존 패턴 재사용",
        "verify": "T1 통과",
        "evidence": {"ⓐ": 2, "ⓒ": 1},
    }

    def test_absent_plan_renders_nothing(self):
        """계획이 없으면 패널이 통째로 빠진다 — 빈 껍데기를 두지 않는다."""
        self.assertEqual(sdr.render_gate_a_plan(None), "")
        self.assertEqual(sdr.render_gate_a_plan({"present": False}), "")

    @staticmethod
    def _full(plan):
        """계획을 넘겨 전체 문서를 렌더한다.

        모듈 상단 `render()` 헬퍼는 9개 인자 계약을 고정하는 용도라
        `gate_a_plan` 을 넘기지 않는다 — 여기서만 직접 호출한다.
        """
        return sdr.generate_html(
            cs(), {"active": [], "completed": []}, "2026-09-24",
            "", "", "", "", "", "", plan,
        )

    def test_no_plan_keeps_dashboard_rendering(self):
        """계획이 없어도 대시보드 자체는 계속 떠야 한다."""
        html = self._full(None)
        self.assertIn("</html>", html)
        self.assertNotIn('class="plan-review"', html)

    def test_panel_shows_counts_and_items(self):
        html = self._full(self.PLAN)
        self.assertIn("plan-review", html)
        self.assertIn("Gate A 계획", html)
        # VIZ-2: 파일은 디렉터리로 묶여 `a/` + `b.py` 로 쪼개 렌더된다
        # (전체 경로 문자열은 더 이상 한 덩어리로 나오지 않는다)
        self.assertIn("a/", html)
        self.assertIn("b.py", html)
        self.assertIn("첫 단계", html)
        self.assertIn("오판", html)

    def test_files_are_grouped_by_directory(self):
        """같은 디렉터리 파일은 한 묶음으로 — 「어디에 몰렸나」가 보여야 한다."""
        plan = dict(self.PLAN, files=["x/a.py (수정)", "x/b.py (수정)",
                                      "y/c.py (생성)"])
        html = sdr.render_gate_a_plan(plan)
        self.assertIn("plan-dir", html)
        # x/ 묶음의 개수 배지가 2 여야 한다
        self.assertIn('<span class="plan-dir-count">2</span>', html)

    def test_scope_gauge_renders_bar(self):
        """한도·실제치가 있으면 막대로 — 「2/7」은 읽어야 알고 막대는 보인다."""
        plan = dict(self.PLAN,
                    scope_checks=[(True, "변경 파일 ≤ 7개 (2개)")])
        html = sdr.render_gate_a_plan(plan)
        self.assertIn("plan-bar-fill", html)
        self.assertIn("2 / 7", html)

    def test_scope_gauge_flags_near_limit(self):
        """한도 80% 이상은 색이 달라진다 — 「아직 통과」와 「곧 걸린다」는 다르다."""
        near = dict(self.PLAN, scope_checks=[(True, "구현 Step ≤ 5개 (5개)")])
        self.assertIn("plan-bar-near", sdr.render_gate_a_plan(near))
        far = dict(self.PLAN, scope_checks=[(True, "변경 파일 ≤ 7개 (1개)")])
        self.assertNotIn("plan-bar-near", sdr.render_gate_a_plan(far))

    def test_step_pipeline_rendered(self):
        """실행 순서는 가로 흐름으로도 보여준다(목록은 상세로 남긴다)."""
        html = sdr.render_gate_a_plan(self.PLAN)
        self.assertIn("plan-flow", html)
        self.assertIn("plan-node", html)
        self.assertIn("plan-arrow", html)  # 2개 이상이면 화살표

    def test_risk_severity_dot_and_legend(self):
        """경중 점은 **범례와 함께**만 뜻이 선다(색만으로 전하지 않는다)."""
        plan = dict(self.PLAN, risks=[["치명적 데이터 손실", "x", "y"],
                                      ["사소한 표기", "x", "y"]])
        html = sdr.render_gate_a_plan(plan)
        self.assertIn("plan-dot-high", html)
        self.assertIn("plan-dot-low", html)
        self.assertIn("plan-legend", html)

    def test_legend_says_default_is_unmarked(self):
        """🔴 경중 미표기가 기본값임을 숨기지 않는다 — AI 가 판정한 척하면 안 된다."""
        plan = dict(self.PLAN, risks=[["경중 표현 없는 위험", "x", "y"]])
        html = sdr.render_gate_a_plan(plan)
        self.assertIn("미표기", html)

    def test_unproven_claim_tile_is_flagged(self):
        """ⓒ 가 남으면 그 타일만 경고색 — 가장 먼저 의심할 자리다."""
        html = sdr.render_gate_a_plan(self.PLAN)
        self.assertIn("plan-tile-warn", html)

    def test_no_unproven_claim_has_no_warning(self):
        plan = dict(self.PLAN, evidence={"ⓐ": 3})
        self.assertNotIn("plan-tile-warn", sdr.render_gate_a_plan(plan))

    def test_failed_scope_check_is_marked(self):
        """미체크 범위 항목이 통과처럼 보이면 거짓 안심을 준다."""
        html = sdr.render_gate_a_plan(self.PLAN)
        self.assertIn("plan-check-fail", html)

    def test_panel_has_no_approval_button(self):
        """승인 버튼을 넣지 않는 것이 이 패널의 설계 계약이다."""
        html = sdr.render_gate_a_plan(self.PLAN)
        for bad in ("<button", "<form", 'type="submit"'):
            self.assertNotIn(bad, html, f"승인 UI 금지: {bad}")

    def test_html_is_escaped(self):
        """계획 본문의 `<T>`·`&` 가 화면을 깨뜨리면 안 된다."""
        plan = dict(self.PLAN, files=["<script>alert(1)</script> & x"])
        html = sdr.render_gate_a_plan(plan)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_panel_appears_before_session_list(self):
        """검토용 패널은 세션 목록보다 위에 온다 — 먼저 읽을 것이 먼저."""
        html = self._full(self.PLAN)
        self.assertLess(
            html.index("plan-review"), html.index("활성 세션"),
            "계획 패널이 활성 세션 아래로 내려갔다",
        )

    def test_risk_table_row_shape_is_padded(self):
        """열 수가 모자란 리스크 행에도 표가 깨지지 않는다."""
        plan = dict(self.PLAN, risks=[["단독 위험"]])
        html = sdr.render_gate_a_plan(plan)
        self.assertIn("단독 위험", html)


class TestGateDocuments(unittest.TestCase):
    """계획 전문 패널 (DASHBOARD-FULL-PLAN, 2026-10-11).

    요약 패널은 고른 것만 보여준다. 이 패널의 계약은 **문서에 있는 것은
    화면에도 있다**는 것이다 — 변환이 실패한 절까지 포함해서.
    """

    DOCS = [
        {"gate": "A", "heading": "Gate A — 구현 계획", "sections": [
            ("", "머리말 한 줄."),
            ("실행 순서", "- **Step 1** 사전 점검\n  - 중단 조건: 값이 하나라도 남으면\n"
                          "  - 백업 확보\n- Step 2 병합\n\n1. 첫째\n2. 둘째"),
            ("리스크", "| # | 리스크 | 심각도 | 대응 |\n|---|---|---|---|\n"
                       "| 1 | 기동 실패 | 심각 | `사전 대조` |"),
            ("범위", "- [x] 파일 ≤ 7개\n- [ ] 미결 항목\n\n> 인용 한 줄\n\n"
                     "#### 하위 제목\n\n본문 <T> & 끝"),
        ]},
        {"gate": "B", "heading": "Gate B — 이해도 게이트", "sections": [
            ("질문 1", "무엇이 보이는가?"),
        ]},
    ]

    def setUp(self):
        self.html = sdr.render_gate_documents(self.DOCS)

    def test_no_documents_render_nothing(self):
        self.assertEqual(sdr.render_gate_documents([]), "")
        self.assertEqual(sdr.render_gate_documents(None), "")

    def test_nested_list_is_preserved(self):
        """하위 항목이 상위 항목 **안**에 들어간다 — 납작하게 펴지 않는다."""
        self.assertIn(
            "<li><strong>Step 1</strong> 사전 점검"
            "<ul><li>중단 조건: 값이 하나라도 남으면</li><li>백업 확보</li></ul></li>",
            self.html,
        )
        self.assertIn("<ol><li>첫째</li><li>둘째</li></ol>", self.html)

    def test_table_keeps_every_column_and_its_own_header(self):
        for cell in ("<th>#</th>", "<th>심각도</th>", "<th>대응</th>",
                     "<td>기동 실패</td>", "<td><code>사전 대조</code></td>"):
            self.assertIn(cell, self.html)

    def test_checkbox_quote_and_subheading(self):
        self.assertIn("<li>✅ 파일 ≤ 7개</li>", self.html)
        self.assertIn("<li>☐ 미결 항목</li>", self.html)
        self.assertIn("<blockquote>인용 한 줄</blockquote>", self.html)
        self.assertIn("<h4>하위 제목</h4>", self.html)

    def test_body_is_escaped_before_formatting(self):
        self.assertIn("본문 &lt;T&gt; &amp; 끝", self.html)
        html = sdr.render_gate_documents([{
            "gate": "A", "heading": "<b>제목</b>",
            "sections": [("<script>x</script>", "`<i>` **<u>굵게</u>**")],
        }])
        self.assertNotIn("<script>", html)
        self.assertNotIn("<b>제목</b>", html)
        self.assertIn("<code>&lt;i&gt;</code>", html)
        self.assertIn("<strong>&lt;u&gt;굵게&lt;/u&gt;</strong>", html)

    def test_gates_follow_document_order(self):
        """A→D 문서 순서다. 나중 Gate 를 위에 두면 C·D 진행 뒤 계획이 맨
        아래로 밀린다. 지금 답할 질문은 이해 패널이 맨 위에 따로 띄운다."""
        self.assertLess(self.html.index("Gate A — 구현 계획"),
                        self.html.index("Gate B — 이해도 게이트"))

    def test_process_sections_start_folded(self):
        """절차 기록 절은 접혀 있고 나머지는 펼쳐져 있다. 목차에는 둘 다 있다."""
        docs = [{"gate": "A", "heading": "Gate A", "sections": [
            ("이해 브리핑", "본문"), ("Gate별 권장 모델", "표"),
            ("Gate A 범위 점검", "- [x] 파일"),
        ]}]
        html = sdr.render_gate_documents(docs)
        self.assertIn('id="gate-a-s0" open>', html)
        self.assertIn('id="gate-a-s1">', html)
        self.assertIn('id="gate-a-s2">', html)
        self.assertIn('href="#gate-a-s1"', html)

    def test_lead_section_and_toc(self):
        self.assertIn("머리말 한 줄.", self.html)
        self.assertIn('href="#gate-a-s1"', self.html)
        self.assertIn('id="gate-a-s1"', self.html)

    def test_failed_section_shows_raw_text_and_others_still_render(self):
        """절 하나가 터져도 그 절은 **원문으로 남고** 나머지는 계속 그린다.

        절을 빼면 읽는 사람이 렌더 문제로 빠진 것을 계획에 없는 것으로 안다.
        """
        real = sdr._md_block_to_html

        def boom(md):
            if "기동 실패" in md:
                raise ValueError("변환 실패 모의")
            return real(md)

        sdr._md_block_to_html = boom
        try:
            html = sdr.render_gate_documents(self.DOCS)
        finally:
            sdr._md_block_to_html = real
        self.assertIn("doc-raw", html)
        self.assertIn("| 1 | 기동 실패 | 심각 | `사전 대조` |", html)
        self.assertIn("<ol><li>첫째</li><li>둘째</li></ol>", html)

    def test_panel_has_no_approval_button(self):
        self.assertNotIn("<button", self.html)
        self.assertNotIn("<form", self.html)

    def test_omitting_documents_keeps_page_identical(self):
        """`gate_docs` 를 안 넘긴 호출은 예전과 바이트 동일하다(시각만 다름)."""
        import re as _re

        def mask(h):
            return _re.sub(r"마지막 업데이트: [\d\-: ]+KST", "T", h)

        base = cs(session_id="DEMO-1", status="A")
        sessions = {"active": [], "completed": []}
        args = (base, sessions, "2026-10-11", "", "", "", "", "", "")
        self.assertEqual(mask(sdr.generate_html(*args)),
                         mask(sdr.generate_html(*args, None, [])))
        with_docs = sdr.generate_html(*args, None, self.DOCS)
        self.assertIn("gate-doc", with_docs)
        self.assertLess(with_docs.index('class="gate-doc"'),
                        with_docs.index("활성 세션"))


class TestEngineVersionLabel(unittest.TestCase):
    """화면 맨 윗줄에 하네스 버전을 보인다 (2026-11-11).

    사용자는 대시보드 맨 위로 판단한다. 이 화면을 어느 판이 그렸는지 맨 위에서 보여야 작업 PC 가 갱신됐는지
    화면만으로 안다(2026-11-11 — 받은 사용 기록으로 두 PC 가 옛 판에 머문 것을 뒤늦게 알았다).
    """

    ARGS = (cs(session_id="DEMO-1", status="A"), {"active": [], "completed": []}, "2026-11-11", "", "", "", "", "", "")

    @staticmethod
    def top_line(html):
        import re as _re
        return _re.search(r'<div class="last-updated">(.*?)</div>', html, _re.S).group(1)

    def test_installed_version_shows_on_the_top_line(self):
        html = sdr.generate_html(*self.ARGS, engine_version={"value": "1.20.0", "source": "plugin.json"})
        self.assertIn("하네스 v1.20.0", self.top_line(html))
        self.assertNotIn("프로젝트 설정 기준", self.top_line(html))
        self.assertLess(html.index("하네스 v1.20.0"), html.index('class="purpose-banner"'))

    def test_version_recorded_by_the_project_is_marked_as_such(self):
        """매니페스트 없이 손으로 복사한 설치는 프로젝트 설정에 적힌 값뿐이다 — 돌고 있는 판과 다를 수 있다고 표시한다."""
        html = sdr.generate_html(*self.ARGS, engine_version={"value": "1.18.0", "source": "harness-answers.yml"})
        self.assertIn("하네스 v1.18.0 (프로젝트 설정 기준)", self.top_line(html))

    def test_older_skill_copies_are_said_next_to_the_hook_version(self):
        """훅은 PC 에 한 벌, 스킬은 프로젝트마다 사본 — 훅의 판만 보이면 옛 스킬로 도는 것을 모른다 (SKILL-COPY-STALE-1)."""
        top = self.top_line(sdr.generate_html(*self.ARGS, engine_version={"value": "2.16.5", "source": "plugin.json", "skills": "2.9.4<b>"}))
        self.assertIn("하네스 v2.16.5", top)
        self.assertIn("이 프로젝트의 스킬은 옛 판 v2.9.4&lt;b&gt;", top)
        self.assertIn("/harness-update", top)
        for version in ({"value": "2.16.5", "source": "plugin.json"}, {"value": "2.9.4", "source": "harness-answers.yml", "skills": "2.9.4"}):
            self.assertNotIn("옛 판", self.top_line(sdr.generate_html(*self.ARGS, engine_version=version)))

    def test_unknown_version_is_said_not_hidden(self):
        html = sdr.generate_html(*self.ARGS, engine_version={"value": None, "source": "모름"})
        self.assertIn("하네스 버전 모름", self.top_line(html))

    def test_v_prefix_is_not_doubled_and_markup_is_escaped(self):
        html = sdr.generate_html(*self.ARGS, engine_version={"value": "v1.20.0<b>", "source": "plugin.json"})
        self.assertIn("하네스 v1.20.0&lt;b&gt;", self.top_line(html))

    def test_omitting_the_version_keeps_the_page_identical(self):
        """버전을 안 넘긴 호출은 예전과 바이트 동일하다 — 시험이 고정한 호출 계약."""
        import re as _re

        def mask(h):
            return _re.sub(r"마지막 업데이트: [\d\-: ]+KST", "T", h)

        plain = sdr.generate_html(*self.ARGS)
        self.assertEqual(mask(plain), mask(sdr.generate_html(*self.ARGS, engine_version=None)))
        self.assertNotIn("하네스 v", plain)
        self.assertNotIn("하네스 버전", plain)
        self.assertRegex(self.top_line(plain).strip(), r"KST$")


class TestPageOpensAtTheTop(unittest.TestCase):
    """다시 그려진 화면은 맨 위(「지금 하는 작업」)부터 보인다 (2026-11-11).

    브라우저는 새로고침 뒤 이전 스크롤 위치를 되살린다. 실제 세션 사본으로 재현: 머리 칸을 읽던 자리(839px)로 돌아가
    맨 위 배너가 화면 밖에 있었다. 사용자는 맨 위로 판단한다.
    """

    def test_reload_does_not_restore_the_old_scroll_position(self):
        html = render(cs(session_id="DEMO-1"))
        tail = html[html.rindex("</div>"):]
        self.assertIn("history.scrollRestoration = 'manual'", tail)
        self.assertIn("scrollTo(0, 0)", tail)
        self.assertLess(html.index("<script>"), html.index("</body>"))

    def test_body_scrolls_instead_of_the_window_so_no_script_is_needed(self):
        """편집기 미리보기는 페이지 안 스크립트를 막고, 첫 제목 자리와 갱신 전 창 위치로 스스로 옮긴다(DASH-TOP-1).

        `html` 이 넘침을 숨기면 `body` 의 스크롤이 창으로 넘어가지 않는다 — 되살릴 창 위치가 없고, 다시 그린 `body` 는 맨 위다.
        """
        html = render(cs(session_id="DEMO-1"))
        style = html[html.index("<style>"):html.index("</style>")]

        def rule(selector):
            return re.search(r"\n        " + re.escape(selector) + r" \{(.*?)\}", style, re.S).group(1)

        self.assertIn("overflow: hidden", rule("html"))
        self.assertIn("height: 100%", rule("html"))
        self.assertRegex(rule("body"), r"(?<!-)height: 100vh")      # 높이가 묶여야 body 안에서 스크롤된다
        self.assertRegex(rule("body"), r"height: 100vh;\s*height: 100dvh;")  # 휴대폰 주소창 뒤로 끝줄이 숨지 않게
        self.assertIn("overflow-y: auto", rule("body"))
        printed = re.search(r"@media print \{\s*html, body \{(.*?)\}", style, re.S).group(1)
        self.assertIn("height: auto", printed)                      # 인쇄가 한 쪽으로 잘리지 않게
        self.assertIn("overflow: visible", printed)

    def test_script_also_resets_body_and_takes_focus_only_in_its_own_window(self):
        html = render(cs(session_id="DEMO-1"))
        script = html[html.index("<script>"):html.index("</script>")]
        self.assertIn("document.body.scrollTop = 0", script)
        # 편집기 미리보기는 틀 안이다 — 갱신될 때마다 편집 중인 커서를 뺏으면 안 된다
        self.assertRegex(script, r"if \(window\.top === window\) \{[^}]*document\.body\.focus\(")
        self.assertEqual(script.count(".focus("), 1)


class TestLongHeaderValues(unittest.TestCase):
    """머리 칸의 긴 「다음 행동」·「Gate 상태」는 앞부분만 보이고 전문은 접는다 (2026-11-11).

    실제 인덱스의 next_action 은 끝난 항목까지 이어 붙어 974~1,031 바이트였고, 머리 칸 하나가 화면 높이(1,025px)를 넘었다.
    """

    LONG = "⓪ 첫 일 Gate A 승인 대기 → " + " → ".join(f"끝난 항목 {i} 설명이 길게 이어진다" for i in range(1, 40))

    def header(self, **kw):
        html = render(cs(session_id="DEMO-1"), **kw)
        return html[html.index("<header>"):html.index("</header>")]

    def test_long_next_action_shows_its_head_and_folds_the_rest(self):
        head = self.header(next_action=self.LONG)
        visible = head[head.index("다음 행동"):head.index("meta-more")]
        self.assertIn("⓪ 첫 일 Gate A 승인 대기", visible)
        self.assertNotIn("끝난 항목 30", visible)
        self.assertIn('<details class="meta-more">', head)
        self.assertIn("끝난 항목 39", head)

    def test_long_gate_status_folds_the_same_way(self):
        head = self.header(gate_status=self.LONG)
        self.assertIn('<details class="meta-more">', head)

    def test_short_values_render_as_before(self):
        head = self.header(next_action="CALC-SUB-1 계획(/gate-a).", gate_status="✅E")
        self.assertNotIn("meta-more", head)
        self.assertIn("CALC-SUB-1 계획(/gate-a).", head)


class TestRiskTableColumns(unittest.TestCase):
    """요약 패널의 리스크 표 — 계획의 열을 그대로 따른다."""

    BASE = {"present": True, "files": [], "steps": [], "scope_checks": [],
            "refs": "", "verify": "", "evidence": {}}

    def test_uses_plan_header_and_all_columns(self):
        plan = dict(self.BASE,
                    risks=[["1", "기동 실패", "심각", "사전 대조"]],
                    risk_header=["#", "리스크", "심각도", "대응"])
        html = sdr.render_gate_a_plan(plan)
        self.assertIn("<th></th><th>#</th><th>리스크</th><th>심각도</th>"
                      "<th>대응</th>", html)
        self.assertIn("<td>사전 대조</td>", html)

    def test_legacy_header_when_plan_gives_none(self):
        plan = dict(self.BASE, risks=[["오판", "정규식", "폴백"]])
        html = sdr.render_gate_a_plan(plan)
        self.assertIn("<th></th><th>리스크</th><th>원인</th><th>대응</th>", html)

    def test_short_rows_are_padded_to_header_width(self):
        plan = dict(self.BASE, risks=[["1", "짧은 행"]],
                    risk_header=["#", "리스크", "심각도", "대응"])
        html = sdr.render_gate_a_plan(plan)
        self.assertIn("<td>짧은 행</td><td></td><td></td>", html)


class TestComprehensionPanel(unittest.TestCase):
    """맨 위 이해 패널 (HARNESS-DASH-LEARN-1-b-2)."""

    COMP = {
        "briefing": [("왜 바꾸나", "화면에 <핵심>이 없다."),
                     ("어떻게 동작하나", "지금 → 바뀐 뒤."),
                     ("가장 깨지기 쉬운 곳", "옛 문서."),
                     ("되돌리는 법", "커밋을 되돌린다.")],
        "missing": [],
        "questions": [
            {"title": "질문 1 (통과)", "text": "첫 질문?", "where": "", "evaluated": True},
            {"title": "질문 2", "text": "둘째 질문?",
             "where": "이해 브리핑 「되돌리는 법」", "evaluated": False},
        ],
    }

    def setUp(self):
        self.html = sdr.render_comprehension(self.COMP, True)

    def test_pending_question_comes_before_cards(self):
        self.assertLess(self.html.index("지금 답할 질문 — 질문 2"),
                        self.html.index("이 계획 이해하기"))

    def test_where_links_to_existing_card(self):
        self.assertIn('href="#brief-3"', self.html)
        self.assertIn('id="brief-3"', self.html)

    def test_where_without_label_has_no_link(self):
        comp = dict(self.COMP, questions=[
            {"title": "질문 1", "text": "q", "where": "전문의 리스크 표", "evaluated": False}])
        self.assertNotIn("comp-jump", sdr.render_comprehension(comp, True))

    def test_evaluated_question_is_not_in_the_box(self):
        box = self.html[: self.html.index("이 계획 이해하기")]
        self.assertNotIn("첫 질문?", box)
        self.assertIn("지난 질문 1개", self.html)

    def test_no_pending_question_means_no_box(self):
        comp = dict(self.COMP, questions=self.COMP["questions"][:1])
        self.assertNotIn("comp-question", sdr.render_comprehension(comp, True))

    def test_missing_item_says_so(self):
        comp = dict(self.COMP, briefing=self.COMP["briefing"][:3],
                    missing=["되돌리는 법"])
        self.assertIn("계획에 이 항목이 없다", sdr.render_comprehension(comp, True))

    def test_plan_without_briefing_says_so(self):
        empty = {"briefing": [], "missing": [], "questions": []}
        self.assertIn("이해 브리핑이 없다", sdr.render_comprehension(empty, True))

    def test_no_plan_no_briefing_renders_nothing(self):
        empty = {"briefing": [], "missing": [], "questions": []}
        self.assertEqual(sdr.render_comprehension(empty, False), "")

    def test_body_is_escaped(self):
        self.assertIn("&lt;핵심&gt;", self.html)
        self.assertNotIn("<핵심>", self.html)

    def test_panel_has_no_approval_button(self):
        self.assertNotIn("<button", self.html)
        self.assertNotIn("<form", self.html)

    def test_page_order_and_default_identity(self):
        """이해 패널 → 규모와 순서 순서이고, 인자를 안 주면 화면이 예전과 같다."""
        import re as _re

        def mask(h):
            return _re.sub(r"마지막 업데이트: [\d\-: ]+KST", "T", h)

        base = cs(session_id="DEMO-1", status="A")
        sessions = {"active": [], "completed": []}
        args = (base, sessions, "2026-10-14", "", "", "", "", "", "")
        plan = {"present": True, "files": ["a.py"], "steps": [], "risks": [],
                "scope_checks": [], "refs": "", "verify": "", "evidence": {}}
        self.assertEqual(mask(sdr.generate_html(*args, plan, None)),
                         mask(sdr.generate_html(*args, plan, None, None)))
        page = sdr.generate_html(*args, plan, None, self.COMP)
        self.assertLess(page.index("이 계획 이해하기"), page.index("규모와 순서"))

    def test_panel_comes_before_status_cards(self):
        """상태 카드 글이 길어도 이해 패널이 첫 화면에 남게 카드보다 앞에 둔다(2026-10-15)."""
        base = cs(session_id="DEMO-1", status="A")
        sessions = {"active": [], "completed": []}
        page = sdr.generate_html(base, sessions, "", "", "", "", "", "", "",
                                 None, None, self.COMP)
        self.assertLess(page.index("이 계획 이해하기"), page.index('class="meta-info"'))

    def test_status_cards_render_inline_markdown(self):
        """카드의 **굵게**·`코드`·~~취소~~ 를 그대로 노출하지 않고, 꺾쇠는 이스케이프한다."""
        base = cs(session_id="DEMO-1", status="A", gate_progress="A✅ → **B** <x>")
        sessions = {"active": [], "completed": []}
        page = sdr.generate_html(base, sessions, "", "", "", "", "",
                                 "`G` 완료", "~~끝남~~ **다음**")
        self.assertIn("<strong>B</strong> &lt;x&gt;", page)
        self.assertIn("<code>G</code> 완료", page)
        self.assertIn("<del>끝남</del> <strong>다음</strong>", page)

    def test_broken_panel_input_keeps_rest_of_page(self):
        """패널 입력이 깨져도 대시보드 나머지는 뜬다(패널만 빠진다)."""
        base = cs(session_id="DEMO-1", status="A")
        sessions = {"active": [], "completed": []}
        bad = {"briefing": [("왜 바꾸나",)], "missing": [], "questions": []}
        page = sdr.generate_html(base, sessions, "", "", "", "", "", "", "",
                                 None, None, bad)
        self.assertIn("활성 세션", page)
        self.assertNotIn('class="comp-panel"', page)


class TestPlanVerificationBox(unittest.TestCase):
    """맨 위 「계획 검증」 상자 (DASH-GATEB-VERIFY-1)."""

    BASE = {"ids": ["C1", "C4", "C5"], "reviewer": ["C5"], "undo": "미발동 — 해당 없음",
            "changed": "", "gate_d": False, "d_summary": "", "unverified": []}

    def render(self, **kw):
        comp = dict(TestComprehensionPanel.COMP, verify=dict(self.BASE, **kw))
        return sdr.render_comprehension(comp, True)

    def test_box_sits_above_briefing_cards(self):
        html = self.render()
        self.assertLess(html.index("계획 검증 (Gate B)"), html.index("이 계획 이해하기"))
        self.assertIn("검증 항목 3개", html)
        self.assertIn("검토자 항목(●): C5", html)
        self.assertIn("미발동 — 해당 없음", html)

    def test_states(self):
        """Gate D 전 · 요약 줄 · 요약 줄 없는 Gate D · 검증 못 함이 상자 맨 위."""
        self.assertIn("Gate D</strong>: Gate D 전", self.render())
        self.assertIn("통과 7 · 실패 0", self.render(gate_d=True, d_summary="검증 항목: 통과 7 · 실패 0"))
        self.assertIn("요약 줄 없음", self.render(gate_d=True))
        html = self.render(gate_d=True, unverified=[("C5", "검증 못 함 — 브라우저 없음")])
        box = html[html.index("계획 검증 (Gate B)"):]
        self.assertLess(box.index('class="comp-missing">⚠️ 검증 못 함 — <strong>C5</strong>'),
                        box.index("검증이 바꾼 것"))

    def test_gaps_come_first_and_are_escaped(self):
        """빠진 것은 상자 맨 위. 까닭에는 계획의 파일 이름이 들어온다 (GATE-B-GAP-NOTICE-1)."""
        html = self.render(gaps=["되돌리기 판정 없음", "새 문맥 검토 기록 없음(운영: <img src=x onerror=a()>)"],
                           unverified=[("C5", "브라우저 없음")])
        box = html[html.index("계획 검증 (Gate B)"):]
        self.assertLess(box.index('comp-missing">⚠️ 계획 검증에서 빠진 것 — 되돌리기 판정 없음</span>'), box.index("⚠️ 검증 못 함"))
        self.assertIn("&lt;img src=x onerror=a()&gt;", box)
        self.assertNotIn("<img", html)
        self.assertEqual(self.render(gaps=[]), self.render())

    def test_gaps_alone_draw_the_box(self):
        """표를 읽지 못한 문서는 다른 값이 없다 — 그래도 빠졌다는 말은 보인다."""
        html = sdr.render_comprehension(dict(TestComprehensionPanel.COMP, verify={"gaps": ["검증 항목 표를 읽지 못함"]}), True)
        self.assertIn("빠진 것 — 검증 항목 표를 읽지 못함", html)
        for untold in ("검증이 바꾼 것", "검증 항목 0개", "Gate D 전"):       # 읽지 못한 것을 「없음」이라고 하지 않는다
            self.assertNotIn(untold, html)

    def test_empty_unverified_text_has_no_colon(self):
        html = self.render(unverified=[("C5", "")])
        self.assertIn("⚠️ 검증 못 함 — <strong>C5</strong></span>", html)

    def test_parsed_row_says_unverified_once_and_is_escaped(self):
        """파서가 칸 머리를 뗀 뒤 렌더러가 이스케이프한다 — 두 모듈을 이어서 본다 (DASH-UNVERIFIED-DUP-1)."""
        import session_dashboard_parsers as parsers
        doc = ("## Gate A — 계획\n\n### 이해 브리핑\n- **왜 바꾸나**: x\n\n"
               "## Gate B — 계획 검증\n\n### 검증 항목\n| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |\n"
               "|---|---|---|---|---|\n| C5 | 신뢰 경계 | a | b | ● |\n\n"
               "## Gate D — 검증\n\n| ID | 결과 | 증거 |\n|---|---|---|\n"
               "| C5 | 검증 못 함 — <script>alert(1)</script> | 대신 한 것: 코드 읽기 |\n")
        html = sdr.render_comprehension(parsers.parse_comprehension(doc), True)
        line = html[html.index('class="comp-missing">⚠️'):]
        line = line[: line.index("</span>")]
        self.assertEqual(line.count("검증 못 함"), 1)
        self.assertIn("C5</strong>: &lt;script&gt;alert(1)&lt;/script&gt; · 대신 한 것: 코드 읽기", line)
        self.assertNotIn("<script>", html)

    def test_plan_change_values(self):
        self.assertIn("검증이 바꾼 것</strong>: 없음", self.render())
        self.assertIn("검증이 바꾼 것</strong>: 기록 없음", self.render(changed=None))
        self.assertIn("검증이 바꾼 것</strong>: 실행 순서", self.render(changed="실행 순서"))

    def test_document_text_is_escaped(self):
        html = self.render(changed="<script>alert(1)</script>",
                           unverified=[("<img src=x onerror=a()>", "<b>x</b>")])
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<b>x", html)
        self.assertIn("&lt;script&gt;", html)

    def test_no_verify_is_unchanged(self):
        comp = TestComprehensionPanel.COMP
        self.assertNotIn("계획 검증", sdr.render_comprehension(comp, True))
        self.assertEqual(sdr.render_comprehension(dict(comp, verify={}), True),
                         sdr.render_comprehension(comp, True))

    def test_verify_alone_draws_panel(self):
        empty = {"briefing": [], "missing": [], "questions": [], "verify": dict(self.BASE)}
        self.assertIn("계획 검증 (Gate B)", sdr.render_comprehension(empty, False))

    def test_box_failure_keeps_cards(self):
        import unittest.mock as um
        with um.patch.object(sdr, "_render_plan_verification", side_effect=RuntimeError):
            html = self.render()
        self.assertNotIn("계획 검증 (Gate B)", html)
        self.assertIn('id="brief-0"', html)


class TestDocumentValuesAreEscaped(unittest.TestCase):
    """SEC-FIX-3 — 세션 문서는 남이 쓴 글일 수 있다. 배너·카드·표에 넣는 값은 태그가 아니라 글자로 보인다."""

    def _page(self, mark):
        """`mark(이름)` 을 모든 칸에 넣은 화면. 칸 이름은 파서에게 묻는다 — 나중에 는 칸도 이 시험에 걸린다."""
        current = {k: [mark(k)] if isinstance(v, list) else mark(k)
                   for k, v in sdr_parsers.parse_current_session("").items()}
        sessions = {g: [{k: mark(f"{g}_{k}") for k in ("id", "title", "repo", "status")}]
                    for g in ("active", "completed")}
        top = {k: mark(k) for k in ("last_updated", "current_title", "priority_note", "last_completed_title",
                                    "project", "gate_status", "next_action")}
        # 배너는 앞 값이 있으면 뒤 값을 안 쓴다 — 앞 값을 하나씩 비워 대체값까지 모두 그린다
        pages = [render(current, sessions, **top)]
        for blank in (("intent_title", "intent_note"), ("intent_title", "current_title"),
                      ("intent_title", "current_title", "work_topic")):
            pages.append(render({k: "" if k in blank else v for k, v in current.items()}, sessions,
                                **{k: "" if k in blank else v for k, v in top.items()}))
        names = [*current, *top, *(f"{g}_{k}" for g in sessions for k in sessions[g][0])]
        return "\n".join(pages), names

    def test_no_value_reaches_the_page_as_a_tag(self):
        page, names = self._page(lambda name: f"<img src=x id={name}>")
        self.assertEqual(re.findall(r"<img src=x id=(\w+)>", page), [], "태그째 나온 칸")
        missing = [n for n in names if f"&lt;img src=x id={n}&gt;" not in page]
        self.assertEqual(missing, [], "화면에 없는 칸 — 이 시험이 그 칸을 보지 못한다")

    def test_values_are_escaped_exactly_once(self):
        page, names = self._page(lambda name: f"{name} & \"q\"")
        self.assertNotIn("&amp;amp;", page)
        self.assertNotIn("&amp;quot;", page)
        missing = [n for n in names if f"{n} &amp; &quot;q&quot;" not in page]
        self.assertEqual(missing, [], "글이 그대로 보이지 않는 칸")


if __name__ == "__main__":
    unittest.main(verbosity=2)
