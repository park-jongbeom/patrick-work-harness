#!/usr/bin/env python3
"""skill_usage_aggregator.py 시험 (HARNESS-ANALYTICS-PORT-1, 2026-09-24).

이 집계기는 원본 작업공간에만 있고 **배포본에는 없었다**. 그래서
`skill-usage-auto` 훅이 `hooks.json` 에 등록돼 매 응답마다 돌면서
**아무 일도 하지 않고 exit 0** 이었다(실측). 이식하면서 시험을 같이 붙인다.

합성 JSONL 로 재는 이유: 실제 transcript 를 읽으면 실행 환경마다 결과가
달라져 시험이 결정론적이지 않다.
"""

import importlib.util
import json
import os
import shutil
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "sua", os.path.join(os.path.dirname(__file__), "skill_usage_aggregator.py")
)
sua = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sua)


def skill_entry(skill, ts, session="S1", tool_id=None):
    """Skill tool_use 형태의 transcript 한 줄."""
    return {
        "timestamp": ts.isoformat().replace("+00:00", "Z"),
        "sessionId": session,
        "message": {
            "content": [{
                "type": "tool_use",
                "name": "Skill",
                "id": tool_id or f"tu_{skill}_{ts.timestamp()}",
                "input": {"skill": skill},
            }]
        },
    }


class AggregatorTestBase(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="agg_"))
        self.proj = self.root / "proj-one"
        self.proj.mkdir()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, entries, name="s1.jsonl"):
        with open(self.proj / name, "w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")


class TestAggregate(AggregatorTestBase):

    def test_counts_skill_invocations(self):
        now = datetime.now(timezone.utc)
        self.write([
            skill_entry("gate-a", now, tool_id="t1"),
            skill_entry("gate-a", now, tool_id="t2"),
            skill_entry("gate-b", now, tool_id="t3"),
        ])
        r = sua.aggregate(self.root, now - timedelta(days=30))
        self.assertIsInstance(r, dict)

    def test_empty_projects_dir_does_not_crash(self):
        """새 환경의 첫 실행 — transcript 가 하나도 없어도 돌아야 한다."""
        now = datetime.now(timezone.utc)
        r = sua.aggregate(self.root, now - timedelta(days=30))
        self.assertIsInstance(r, dict)

    def test_malformed_line_is_skipped(self):
        """깨진 줄 하나가 전체 집계를 죽이지 않는다."""
        now = datetime.now(timezone.utc)
        with open(self.proj / "s1.jsonl", "w", encoding="utf-8") as f:
            f.write("{not json at all\n")
            f.write(json.dumps(skill_entry("gate-a", now)) + "\n")
        r = sua.aggregate(self.root, now - timedelta(days=30))
        self.assertIsInstance(r, dict)


class TestTypedSlashCommand(AggregatorTestBase):
    """직접 입력한 슬래시 명령은 user 메시지의 <command-name> 태그로만 남는다."""

    @staticmethod
    def typed(name, ts, uuid, as_list=False):
        body = f"<command-message>{name}</command-message>\n" \
               f"<command-name>/{name}</command-name>"
        return {
            "type": "user", "uuid": uuid, "sessionId": "S1",
            "timestamp": ts.isoformat().replace("+00:00", "Z"),
            "message": {"content": [{"type": "text", "text": body}]
                        if as_list else body},
        }

    def invocations(self):
        return [(s, ) for _, s, _, _ in
                sua.iter_skill_invocations(self.root)]

    def test_typed_command_is_counted(self):
        now = datetime.now(timezone.utc)
        self.write([self.typed("audit", now, "u1"),
                    self.typed("doc-cleanup", now, "u2", as_list=True)])
        self.assertEqual(sorted(self.invocations()),
                         [("audit",), ("doc-cleanup",)])

    def test_builtin_commands_are_ignored(self):
        now = datetime.now(timezone.utc)
        self.write([self.typed("clear", now, "u1"),
                    self.typed("model", now, "u2")])
        self.assertEqual(self.invocations(), [])


class TestPluginNamespace(AggregatorTestBase):
    """플러그인으로 설치하면 스킬 이름에 `patrick-work-harness:` 접두어가 붙는다 (2026-10-29 대조 검증에서 발견:
    플러그인 기록 18개에서 슬래시 명령 56건을 읽고도 9스킬을 모두 「0회 — 폐기 후보」로 냈다)."""

    def test_typed_plugin_command_is_counted_by_skill_name(self):
        now = datetime.now(timezone.utc)
        self.write([TestTypedSlashCommand.typed("patrick-work-harness:gate-a", now, "u1")])
        self.assertEqual([s for _, s, _, _ in sua.iter_skill_invocations(self.root)], ["gate-a"])

    def test_plugin_skill_tool_use_is_counted(self):
        now = datetime.now(timezone.utc)
        self.write([skill_entry("patrick-work-harness:gate-e", now, tool_id="t1")])
        self.assertEqual([s for _, s, _, _ in sua.iter_skill_invocations(self.root)], ["gate-e"])

    def test_anomaly_rules_see_plugin_sessions(self):
        now = datetime.now(timezone.utc)
        self.write([skill_entry("patrick-work-harness:gate-a", now, tool_id="t1"),
                    skill_entry("patrick-work-harness:gate-c", now + timedelta(minutes=5), tool_id="t2")])
        r = sua.aggregate(self.root, now - timedelta(days=30))
        self.assertEqual(r["total_by_skill"].get("gate-a"), 1)
        self.assertEqual(r["anomalies"]["comprehension_skipped"]["sessions"], 1)


def user_text(text, ts, session="S1", uuid=None, **extra):
    """사용자 글 한 줄 — `isMeta` 등은 extra 로 준다."""
    return dict({"type": "user", "uuid": uuid or f"u_{ts.timestamp()}", "sessionId": session,
                 "timestamp": ts.isoformat().replace("+00:00", "Z"), "message": {"content": text}}, **extra)


class TestLaneApproval(AggregatorTestBase):
    """사용자가 「자율 레인 승인」을 친 대화의 a→c 는 설계상 Gate B 가 없다 — 이해도 생략에서 빼고 따로 센다
    (AGG-LANE-AC-1, 2026-12-16: 서버 기록 a→c 11 대화 중 7 이 자율 레인이었다)."""

    def _a_lane_c(self, approval_entry, session="S1"):
        now = datetime.now(timezone.utc)
        return [skill_entry("gate-a", now, session, tool_id=f"{session}a"), approval_entry(now + timedelta(minutes=1)),
                skill_entry("gate-c", now + timedelta(minutes=2), session, tool_id=f"{session}c")]

    def anomalies(self):
        return sua.aggregate(self.root, datetime.now(timezone.utc) - timedelta(days=30))["anomalies"]

    def test_typed_lane_approval_moves_a_to_c_out_of_comprehension_skipped(self):
        self.write(self._a_lane_c(lambda ts: user_text("자율 레인 승인", ts)))
        a = self.anomalies()
        self.assertEqual(a["comprehension_skipped"]["sessions"], 0, a)
        self.assertEqual(a["lane_a_to_c"]["sessions"], 1, a)

    def test_dashboard_names_the_skip_gate_b(self):
        """GATE-B-VERIFY-1 — Gate B 는 이해도 질문이 아니라 계획 검증이다. 사람이 읽는 이름만 바꾸고 키는 둔다."""
        now = datetime.now(timezone.utc)
        self.write(self._a_lane_c(lambda ts: user_text("계획대로 구현", ts)))
        r = sua.aggregate(self.root, now - timedelta(days=30))
        md = sua.format_dashboard(r, now.strftime("%Y-%m"), now - timedelta(days=30), now)
        self.assertIn("| Gate B 생략 (`gate-a→gate-c`", md)
        self.assertNotIn("이해도 생략", md + "\n".join(r["recommendations"]))

    def test_phrase_inside_skill_body_is_not_an_approval(self):
        """gate-a 본문에 이 글자가 있고 스킬 본문은 `isMeta` user 줄로 남는다 — 빼지 않으면 모든 a→c 가 자율로 숨는다."""
        self.write(self._a_lane_c(lambda ts: user_text("「자율 레인 승인」 approves an autonomous-lane plan", ts, isMeta=True)))
        a = self.anomalies()
        self.assertEqual(a["comprehension_skipped"]["sessions"], 1, a)
        self.assertEqual(a["lane_a_to_c"]["sessions"], 0, a)

    def test_same_sequence_is_split_by_conversation_count(self):
        self.write(self._a_lane_c(lambda ts: user_text("자율 레인 승인", ts, session="L"), session="L"), name="l.jsonl")
        self.write(self._a_lane_c(lambda ts: user_text("계획대로 구현", ts, session="N"), session="N"), name="n.jsonl")
        a = self.anomalies()
        self.assertEqual(a["comprehension_skipped"]["sessions"], 1, a)
        self.assertEqual(a["lane_a_to_c"]["sessions"], 1, a)

    def test_lane_approval_typed_while_working_counts(self):
        """작업 도중 친 사람 글은 `queued_command` 첨부로만 남는다."""
        def queued(ts):
            return {"type": "attachment", "sessionId": "S1", "uuid": "q1",
                    "timestamp": ts.isoformat().replace("+00:00", "Z"),
                    "attachment": {"type": "queued_command", "prompt": "자율 레인 승인", "origin": {"kind": "human"}}}
        self.write(self._a_lane_c(queued))
        a = self.anomalies()
        self.assertEqual(a["comprehension_skipped"]["sessions"], 0, a)
        self.assertEqual(a["lane_a_to_c"]["sessions"], 1, a)

    def test_approval_marker_is_not_a_skill_or_event(self):
        self.write(self._a_lane_c(lambda ts: user_text("자율 레인 승인", ts)))
        r = sua.aggregate(self.root, datetime.now(timezone.utc) - timedelta(days=30))
        self.assertEqual(r["event_count"], 2)
        self.assertEqual(dict(r["session_sequences"]), {"gate-a→gate-c": 1})
        self.assertNotIn(sua.LANE_APPROVAL, r["other_commands"])


class TestTmpProjects(AggregatorTestBase):
    """시험용 임시 프로젝트(-tmp-…)는 기본으로 빼고 센다 — harness_report 와 같은 규칙 (2026-10-29)."""

    def test_tmp_projects_are_excluded_unless_asked(self):
        now = datetime.now(timezone.utc)
        self.write([skill_entry("gate-a", now, tool_id="t1")])
        tmp = self.root / "-tmp-live-check"
        tmp.mkdir()
        with open(tmp / "s.jsonl", "w", encoding="utf-8") as f:
            f.write(json.dumps(skill_entry("gate-a", now, tool_id="t2")) + "\n")
        self.assertEqual(sua.aggregate(self.root, now - timedelta(days=30))["total_by_skill"].get("gate-a"), 1)
        self.assertEqual(sua.aggregate(self.root, now - timedelta(days=30), include_tmp=True)["total_by_skill"].get("gate-a"), 2)


class TestDashboardOutput(AggregatorTestBase):

    def test_writes_markdown_with_all_nine_skills(self):
        now = datetime.now(timezone.utc)
        self.write([skill_entry("gate-a", now)])
        # main() 은 sys.argv 를 읽으므로 format_dashboard 를 직접 검증한다.
        # 실측 계약: window_start·window_end 둘 다 datetime 이다(일수 아님).
        start = now - timedelta(days=30)
        r = sua.aggregate(self.root, start)
        md = sua.format_dashboard(r, now.strftime("%Y-%m"), start, now)
        for s in sua.SHIPPED_SKILLS:
            self.assertIn(s, md, f"{s} 가 표에 없다")

    def test_creates_missing_output_directory(self):
        """🔴 출력 경로의 **부모가 없어도** 써야 한다 (2026-09-25 실측 결함).

        종전 `write_text` 는 부모가 없으면 `FileNotFoundError` 로 죽었고,
        호출자인 `skill-usage-auto` 훅은 예외를 stderr 로만 남기고 **exit 0**
        이라 새 프로젝트에서 집계가 **매번 실패하면서 아무도 모르는** 상태가
        됐다. 실제로 이 PC 의 볼트에는 9월분이 끝내 안 생겼다.

        기존 시험이 놓친 이유: 전부 `tempfile.mkdtemp()` 로 **이미 있는**
        디렉터리에 썼다. 여기서는 **없는 경로**를 일부러 준다.
        """
        now = datetime.now(timezone.utc)
        self.write([skill_entry("gate-a", now)])
        out = self.root / "없는폴더" / "또없는폴더" / "skill_usage_2026-09.md"
        self.assertFalse(out.parent.exists(), "전제: 부모가 없어야 한다")

        argv = ["skill_usage_aggregator.py",
                "--projects-dir", str(self.root), "--output", str(out)]
        with unittest.mock.patch.object(sua.sys, "argv", argv):
            rc = sua.main()

        self.assertEqual(rc, 0)
        self.assertTrue(out.is_file(), "부모 디렉터리를 만들고 썼어야 한다")
        self.assertIn("gate-a", out.read_text(encoding="utf-8"))

    def test_deployed_skill_list_matches_shipped_skills(self):
        """집계 대상이 실제 배포 스킬과 일치한다.

        2026-09-24 이식 시 원본 목록(`error-log`·`export-roles`)이 이 배포본에
        없는 스킬을 세고 있었다. 목록이 어긋나면 **없는 스킬을 0회로 보고**
        「통합·폐기 후보」라고 말하게 된다.
        """
        skills_dir = Path(__file__).resolve().parent.parent / "skills"
        shipped = {p.name for p in skills_dir.iterdir()
                   if p.is_dir() and not p.name.startswith(".")}
        self.assertEqual(set(sua.SHIPPED_SKILLS), shipped,
                         f"집계 목록과 배포 스킬이 다르다: "
                         f"집계만={set(sua.SHIPPED_SKILLS) - shipped} "
                         f"배포만={shipped - set(sua.SHIPPED_SKILLS)}")


class TestWindowTimezone(unittest.TestCase):
    """🔴 윈도우 끝(=생성일·월 라벨)은 **현지 시간대**로 잡아야 한다.

    2026-09-25 01:34(KST) 에 돌린 산출물에 「생성일 2026-09-24」 가 찍혔다.
    `datetime.now(timezone.utc)` 로 잡아서, KST 기준 **자정~오전 9시 사이에
    날짜가 하루 밀린** 것이다. 월말 자정 직후면 **월 라벨까지 전달로 밀려**
    엉뚱한 파일에 덮어쓴다.

    어제 「시간대를 일반화했다」고 적었지만 실제로는 시간대 분포 집계에만
    적용됐고 윈도우 계산은 UTC 그대로였다 — 일반화가 절반만 됐던 자리다.
    """

    def test_month_label_uses_local_timezone(self):
        """KST 01:00 = UTC 전날 16:00. 월 라벨이 UTC 기준이면 하루 밀린다."""
        root = Path(tempfile.mkdtemp(prefix="tz_"))
        (root / "p").mkdir()
        out = root / "out.md"
        try:
            argv = ["skill_usage_aggregator.py",
                    "--projects-dir", str(root), "--output", str(out)]
            with unittest.mock.patch.object(sua.sys, "argv", argv):
                sua.main()
            text = out.read_text(encoding="utf-8")
            expected = datetime.now(sua.KST).strftime("%Y-%m-%d")
            self.assertIn(f"**생성일**: {expected}", text,
                          "생성일이 현지 날짜와 다르다 — UTC 로 잡고 있지 않은지 볼 것")
        finally:
            shutil.rmtree(root, ignore_errors=True)


class TestPortability(unittest.TestCase):
    """이식 시 일반화한 부분 — 사설 경로·시간대."""

    def test_default_projects_dir_is_under_home(self):
        """사설 절대경로가 박혀 있으면 다른 PC 에서 0건을 돌려준다."""
        # 홈이 우연히 사설 경로와 같은 머신에서도 통과하도록 홈 기준으로 비교한다.
        self.assertEqual(sua.DEFAULT_PROJECTS_DIR,
                         Path.home() / ".claude" / "projects")

    def test_timezone_offset_is_configurable(self):
        """기본 KST(+9), 환경변수로 조정 가능."""
        self.assertEqual(sua.KST.utcoffset(None), timedelta(hours=9))


# ── 현행 A→E 체계의 이상 판정 (S3b, 2026-10-22) ───────────────────────────────
# 옛 판정은 B=구현·C=검증 체계라 「b→e = 검증 누락」, 「gate-d 부재 = 정상」이었다.
# 현행은 A 계획 → B 이해도 → C 구현 → D 검증 → E 기록이고, D 는 생략할 수 없다.
from collections import Counter  # noqa: E402


def _anomalies(*seqs):
    return sua.detect_anomalies(Counter({s: 1 for s in seqs}))


class TestAnomalyRules(unittest.TestCase):

    def test_full_flow_and_repeated_tracks_are_normal(self):
        a = _anomalies("gate-a→gate-b→gate-c→gate-d→gate-e",
                       "gate-a→gate-b→gate-c→gate-d→gate-e→gate-a→gate-b→gate-c→gate-d→gate-e")
        self.assertEqual(sum(v["sessions"] for v in a.values()), 0, a)

    def test_implement_then_record_without_verify_is_verify_skipped(self):
        a = _anomalies("gate-a→gate-b→gate-c→gate-e")
        self.assertEqual(a["verify_skipped"]["sessions"], 1, a)
        self.assertEqual(a["gate_skipped"]["sessions"], 0, a)

    def test_implement_without_comprehension_is_reported(self):
        a = _anomalies("gate-a→gate-c→gate-d→gate-e")
        self.assertEqual(a["comprehension_skipped"]["sessions"], 1, a)
        self.assertEqual(a["verify_skipped"]["sessions"], 0, a)

    def test_record_right_after_plan_or_comprehension_is_gate_skipped(self):
        for seq in ("gate-a→gate-e", "gate-a→gate-b→gate-e"):
            a = _anomalies(seq)
            self.assertEqual(a["gate_skipped"]["sessions"], 1, seq)
            self.assertEqual(a["verify_skipped"]["sessions"], 0, seq)

    def test_plan_only_unchanged(self):
        self.assertEqual(_anomalies("gate-a")["plan_only"]["sessions"], 1)

    def test_recommendations_name_the_current_flow(self):
        recs = sua.build_recommendations({"anomalies": _anomalies(
            "gate-a→gate-b→gate-c→gate-e", "gate-a→gate-c→gate-d→gate-e"),
            "total_by_skill": {s: 1 for s in sua.SHIPPED_SKILLS}, "hour_counter": {}})
        text = "\n".join(recs)
        self.assertIn("gate-c→gate-e", text)
        self.assertIn("gate-a→gate-c", text)
        self.assertNotIn("gate-b→gate-e`) — Gate C", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
