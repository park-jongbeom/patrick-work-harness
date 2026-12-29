"""harness_report.py 시험 — 대화 기록에서 하네스가 실제로 어떻게 동작했는지 뽑는다.

합성 대화 기록(JSONL)을 임시 projects 폴더에 만들어 넣고 결과를 본다. 기록 형식은 Claude Code 2.1.307 의 실제
대화 기록에서 확인한 것을 따른다(2026-10-22): 훅 실행은 `attachment` 줄(hook_success·hook_system_message 등,
toolUseID·command·stdout·durationMs), 훅의 exit 2 거부는 도구 결과의 「PreToolUse:X hook error: [명령]: …」,
Stop 훅은 `stop_hook_summary`.
"""

import ast
import contextlib
import copy
import datetime
import glob
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness_report as hr  # noqa: E402
import report_metrics  # noqa: E402

GUARD = "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/lane-scope-guard.py\""
TEST_GUARD = "python3 /home/u/.claude/hooks/patrick-work-harness/test-write-guard.py"
SOURCE_GUARD = "python3 \"${CLAUDE_PROJECT_DIR}/../plans/hooks/master-plan-stale-guard.py\""
TAMPER = "python3 /home/u/.claude/hooks/patrick-work-harness/test-tampering-guard.py"
VAULT = "python3 /home/u/.claude/hooks/patrick-work-harness/vault-context.py"
#: 볼트 훅이 내는 보통 글의 첫 줄(`vault-context.py` MARK) — 훅에 그대로 있는지는 꼬리표 없는 글머리 시험이 본다
EXCERPT = "[볼트 발췌 — vault-context] 세션 시작 · 압축 때 하네스가 넣는 옵시디언 볼트 발췌\n볼트: /w/vault — 마지막 커밋 …"
#: 변조 가드 경고 끝의 안내문(앞 두 줄은 빈 줄과 제목) — 뒤 두 줄이 훅에 그대로 있는지는 시험이 본다
TAMPER_GUIDE = ["", "💡 Guidance:",
                "  - Pattern A/B/C in test files: Likely reward-hacking. Revert and re-implement.",
                "  - [이번 세션 커밋]: already committed in this session — shown once; review the commit."]


def tamper_warning(*violations):
    """변조 가드 경고의 꼴(`test-tampering-guard.py` 의 lines) — 꼬리표 없는 첫 줄, 위반 줄, 늘 붙는 안내문."""
    return "\n".join(["⚠️  REWARD-HACKING PATTERNS DETECTED:", ""] + [f"  {p}: {d}" for p, d in violations] + TAMPER_GUIDE)


def user(text, ts="2026-10-23T10:00:00Z", **extra):
    return {"type": "user", "timestamp": ts, "cwd": "/w/proj-a", "message": {"content": text}, **extra}


def assistant(model="claude-sonnet-5-5", tools=(), ts="2026-10-23T10:00:01Z"):
    content = [{"type": "tool_use", "id": tid, "name": name, "input": inp} for tid, name, inp in tools]
    return {"type": "assistant", "timestamp": ts, "message": {"model": model, "content": content or [{"type": "text", "text": "ok"}]}}


def tool_result(tid, text="done", error=False):
    return {"type": "user", "timestamp": "2026-10-23T10:00:02Z",
            "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": error}]}}


def hook(kind, name, command="", stdout="", content="", tid=None, ms=40):
    att = {"type": kind, "hookName": name, "hookEvent": name.split(":")[0], "command": command,
           "stdout": stdout, "content": content, "durationMs": ms}
    if tid:
        att["toolUseID"] = tid
    return {"type": "attachment", "timestamp": "2026-10-23T10:00:01Z", "attachment": att}


def ask(reason="보호 경로"):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                              "permissionDecisionReason": reason}}, ensure_ascii=False)


def said(text):
    return {"type": "assistant", "timestamp": "2026-10-23T10:00:01Z",
            "message": {"model": "claude-sonnet-5-5", "content": [{"type": "text", "text": text}]}}


def gate(letter):
    return assistant(tools=[("g" + letter, "Skill", {"skill": "gate-" + letter})])


_FEEDBACK_HOME = {}


def setUpModule():
    """로컬 보고서(`hr.main`)는 이 PC 의 사용 요약 상태 파일을 읽는다 — 시험이 진짜 상태를 읽어 PC 마다 결과가 달라지지 않게
    빈 폴더로 돌린다. 상태가 필요한 시험은 각자 폴더를 만든다(REPORT-LOCAL-SEGMENT-1)."""
    _FEEDBACK_HOME["old"] = os.environ.get("HARNESS_FEEDBACK_HOME")
    _FEEDBACK_HOME["dir"] = tempfile.mkdtemp()
    os.environ["HARNESS_FEEDBACK_HOME"] = _FEEDBACK_HOME["dir"]


def tearDownModule():
    if _FEEDBACK_HOME.get("old") is None:
        os.environ.pop("HARNESS_FEEDBACK_HOME", None)
    else:
        os.environ["HARNESS_FEEDBACK_HOME"] = _FEEDBACK_HOME["old"]
    shutil.rmtree(_FEEDBACK_HOME.get("dir", ""), ignore_errors=True)


class ReportCase(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def session(self, lines, project="-w-proj-a", sid="s1"):
        d = os.path.join(self.root, project)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + ".jsonl"), "w", encoding="utf-8") as f:
            for line in lines:
                f.write((line if isinstance(line, str) else json.dumps(line, ensure_ascii=False)) + "\n")

    def rows(self, **kw):
        return {r["session"]: r for r in hr.collect(self.root, **kw)["sessions"]}


class TestUserAndModel(ReportCase):

    def test_counts_only_what_the_user_typed(self):
        self.session([
            user("계획 세워라"),
            user("<command-name>/gate-a</command-name>"),               # 직접 입력한 슬래시 명령 — 센다
            user("Base directory for this skill …", isMeta=True),        # 스킬 본문
            user("요약…", isCompactSummary=True),                       # 압축 요약
            user("<local-command-stdout>ok</local-command-stdout>"),     # 로컬 명령 출력
            tool_result("t1"),                                           # 도구 결과
            user("대조 검증 해달라"),
            assistant("claude-opus-5-5"), assistant("claude-opus-5-5"), assistant("claude-sonnet-5-5"),
        ])
        r = self.rows()["s1"]
        self.assertEqual(r["user_prompts"], 3)
        self.assertEqual(r["cross_check_requests"], 1)
        self.assertEqual(r["models"], {"claude-opus-5-5": 2, "claude-sonnet-5-5": 1})
        self.assertEqual(r["project"], "proj-a")


class TestHookDecisions(ReportCase):

    def test_ask_outcome_is_joined_by_tool_use_id(self):
        self.session([
            assistant(tools=[("t1", "Edit", {}), ("t2", "Edit", {})]),
            hook("hook_success", "PreToolUse:Edit", GUARD, ask(), tid="t1", ms=120),
            tool_result("t1", "edited"),                                   # 허용
            hook("hook_success", "PreToolUse:Edit", GUARD, ask(), tid="t2", ms=180),
            tool_result("t2", "The user doesn't want to proceed", error=True),   # 거부
        ])
        g = self.rows()["s1"]["guards"]["lane-scope-guard.py"]
        self.assertEqual(g["ask"], 2)
        self.assertEqual(g["ask_allowed"], 1)
        self.assertEqual(g["ask_denied"], 1)
        self.assertEqual((g["ms_median"], g["ms_max"]), (150, 180))

    def test_exit2_deny_is_read_from_the_tool_result(self):
        self.session([
            assistant(tools=[("t1", "Bash", {"command": "git commit -m x"})]),
            tool_result("t1", "PreToolUse:Bash hook error: [python3 /h/hooks/commit-msg-guard.py]: 형식 위반", error=True),
        ])
        self.assertEqual(self.rows()["s1"]["guards"]["commit-msg-guard.py"]["deny"], 1)

    def test_json_deny_with_stop_and_block(self):
        stop = json.dumps({"continue": False, "stopReason": "범위", "hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "범위"}})
        self.session([
            assistant(tools=[("t1", "Skill", {"skill": "gate-e"})]),
            hook("hook_success", "PreToolUse:Skill", GUARD, stop, tid="t1"),
            hook("hook_success", "UserPromptExpansion", GUARD, json.dumps({"decision": "block", "reason": "x"})),
        ])
        g = self.rows()["s1"]["guards"]["lane-scope-guard.py"]
        self.assertEqual((g["deny"], g["stop"], g["block"]), (1, 1, 1))

    def test_silent_success_is_not_a_firing(self):
        self.session([hook("hook_success", "PreToolUse:Edit", GUARD, "", tid="t9")])
        self.assertEqual(self.rows()["s1"]["guards"].get("lane-scope-guard.py", {}).get("fired", 0), 0)

    def test_repeated_notice_is_measured(self):
        msg = "[COMPREHENSION-LEDGER-STALE] 이해도 ledger 만료 항목 24건 — 재검증 권장"
        self.session([hook("hook_system_message", "Stop", "", content=msg) for _ in range(5)]
                     + [hook("hook_system_message", "Stop", "", content="[GATE-E-SYNC] 다른 알림")])
        r = self.rows()["s1"]
        self.assertEqual(r["max_repeat_notice"]["count"], 5)
        self.assertTrue(r["max_repeat_notice"]["text"].startswith("[COMPREHENSION-LEDGER-STALE]"))
        self.assertEqual(r["guards"]["comprehension-ledger-stale-guard.py"]["notice"], 5)   # 꼬리표 → 그 훅 파일
        self.assertEqual(r["max_repeat_notice"]["owner"], "comprehension-ledger-stale-guard.py")

    def test_repeated_notice_of_another_hook_names_that_hook(self):
        other = 'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/verify_gate.py"'
        self.session([hook("hook_system_message", "Stop", other, content="[검증 게이트] 문서 1개(01_고객사_보고서.md)")] * 3)
        self.assertEqual(self.rows()["s1"]["max_repeat_notice"]["owner"], "verify_gate.py")

    def test_report_shows_the_owner_when_the_text_was_not_sent(self):
        path = os.path.join(self.root, "sent.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"session": "s1", "project": "p", "last": "2026-11-10T00:00:00Z", "first": "", "guards": {},
                                "models": {}, "skills": {}, "special": {}, "gates": "", "engine_source": [],
                                "user_prompts": 0, "cross_check_requests": 0, "auto_mode_denials": 0,
                                "safety_check_denials": 0, "context": {},
                                "max_repeat_notice": {"count": 4, "text": "", "owner": "verify_gate.py"}}) + "\n")
        out = os.path.join(self.root, "out")
        hr.main(["--sessions", path, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            self.assertIn("4회 — (verify_gate.py 의 알림 — 문구는 보내지 않았다)", f.read())

    def test_list_shaped_attachment_content(self):
        """실제 기록에서 알림 content 가 문자열이 아니라 블록 목록인 경우가 있었다(2026-10-22 첫 실행에서 발견)."""
        self.session([hook("hook_system_message", "Stop", "", content=[{"type": "text", "text": "[GATE-E-SYNC] 알림"}]),
                      {"type": "attachment", "attachment": {"type": "hook_success", "hookName": "Stop", "stdout": ["x"]}}])
        self.assertEqual(self.rows()["s1"]["guards"]["gate-e-sync-guard.py"]["notice"], 1)

    def test_notice_tag_joins_its_hook_row(self):
        """Stop 알림에는 명령이 안 남아 꼬리표로만 보인다 — 같은 훅의 실행 시간 행과 한 줄로 합친다(2026-10-28 대조 검증:
        두 줄로 나뉘어 훅 수를 잘못 셌다). 엔진 훅이 내지 않는 꼬리표는 그대로 둔다."""
        stale = "python3 /home/u/.claude/hooks/patrick-work-harness/comprehension-ledger-stale-guard.py"
        self.session([hook("hook_system_message", "Stop", "", content="[COMPREHENSION-LEDGER-STALE] 만료 1건"),
                      {"type": "system", "subtype": "stop_hook_summary", "hookInfos": [{"command": stale, "durationMs": 300}]},
                      hook("hook_system_message", "Stop", "", content="[OTHER-TOOL] 남의 알림")])
        g = self.rows()["s1"]["guards"]
        self.assertEqual(g["comprehension-ledger-stale-guard.py"], {"notice": 1, "fired": 1, "ms_median": 300, "ms_max": 300})
        self.assertNotIn("COMPREHENSION-LEDGER-STALE", g)
        self.assertEqual(g["OTHER-TOOL"]["notice"], 1)

    def test_every_engine_notice_tag_has_one_owner(self):
        self.assertEqual(hr.NOTICE_OWNERS.get("DOCKER-GUARD"), "docker-command-guard.py")
        self.assertEqual(hr.NOTICE_OWNERS.get("GATE-A-SYNC"), "gate-a-sync-guard.py")
        self.assertTrue(all(v in hr.ENGINE_HOOKS for v in hr.NOTICE_OWNERS.values()))

    def test_untagged_tamper_warning_joins_its_hook_row(self):
        """변조 가드 경고는 꼬리표가 없고 Stop 알림이라 명령도 없다 — 첫 줄 글귀로 주인을 찾아, 알림·맥락(목록꼴)·실행 시간이
        한 행이 된다. 전에는 「(기타) Stop」에 들어 변조 가드 행이 발동 0 이었다(REPORT-TAMPER-NOTICE-1)."""
        text = tamper_warning(("Pattern B", "Assertion lines decreased by 2"))
        self.session([hook("hook_system_message", "Stop", "", content=text),
                      hook("hook_additional_context", "Stop", "", content=[text]),
                      {"type": "system", "subtype": "stop_hook_summary", "hookInfos": [{"command": TAMPER, "durationMs": 200}]}])
        row = self.rows()["s1"]
        self.assertEqual(row["guards"]["test-tampering-guard.py"],
                         {"notice": 1, "context": 1, "fired": 2, "ms_median": 200, "ms_max": 200})
        self.assertNotIn("Stop", row["guards"])
        self.assertEqual(row["max_repeat_notice"]["owner"], "test-tampering-guard.py")

    def test_plain_output_of_a_session_start_hook_counts_as_context(self):
        """세션 시작 훅의 보통 글은 맥락에 들어가지만 기록에는 hook_success 의 stdout 으로만 남는다 — 전용 줄만 세던 동안 볼트
        발췌가 들어간 세션이 늘 0 이었다(VAULT-COUNT-1)."""
        self.session([hook("hook_success", "SessionStart:startup", VAULT, EXCERPT, content=EXCERPT, ms=100),
                      hook("hook_success", "SessionStart:compact", VAULT, EXCERPT, content=EXCERPT, ms=200)])
        self.assertEqual(self.rows()["s1"]["guards"],
                         {"vault-context.py": {"context": 2, "fired": 2, "ms_median": 150, "ms_max": 200}})

    def test_vault_excerpt_without_a_command_joins_its_hook_row(self):
        """명령이 `command hook N` 으로만 남은 기록이 있다(2.1.345, 발췌 211회 중 46회) — 글머리로 볼트 훅의 행에 넣는다.
        전에는 「SessionStart:clear」라는 다른 훅으로 세졌다."""
        self.session([hook("hook_success", "SessionStart:clear", "command hook 2", EXCERPT, content=EXCERPT, ms=80)])
        self.assertEqual(self.rows()["s1"]["guards"],
                         {"vault-context.py": {"context": 1, "fired": 1, "ms_median": 80, "ms_max": 80}})

    def test_other_hook_output_is_not_counted_as_context(self):
        """Claude Code 는 출력이 `{` 로 시작하지 않을 때만 보통 글로 읽는다. JSON 으로 넣은 맥락은 전용 줄이 따로 남아 거기서 한 번만
        세고, Stop·PostToolUse 의 보통 글은 맥락에 들어가지 않는다."""
        other = "python3 /w/other.py"
        added = json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "글"}}, ensure_ascii=False)
        no_stdout = hook("hook_success", "SessionStart:startup", other)
        del no_stdout["attachment"]["stdout"]
        for label, lines, context in (
                ("빈 출력", [hook("hook_success", "SessionStart:startup", other, " \n")], 0),
                ("출력 칸이 없는 기록", [no_stdout], 0),
                ("빈 JSON", [hook("hook_success", "SessionStart:startup", other, "{}")], 0),
                ("JSON", [hook("hook_success", "SessionStart:startup", other, '\n{"continue": true}')], 0),
                ("JSON 맥락", [hook("hook_success", "SessionStart:startup", other, added),
                              hook("hook_additional_context", "SessionStart:startup", other, content=["글"])], 1),
                ("Stop 의 글", [hook("hook_success", "Stop", other, "끝")], 0),
                ("PostToolUse 의 글", [hook("hook_success", "PostToolUse:Edit", other, "갱신")], 0)):
            with self.subTest(label):
                self.session(lines)
                g = self.rows()["s1"]["guards"]["other.py"]
                self.assertEqual((g.get("context", 0), g.get("fired", 0)), (context, context))

    def test_untagged_notice_heads_are_still_in_their_hooks(self):
        """주인을 글귀로 찾으므로, 훅의 글귀가 바뀌면 보고서가 다시 조용히 이벤트 이름으로 센다 — 여기서 실패해야 한다.
        시험의 변조 경고(`tamper_warning`)가 흉내 내는 안내문 두 줄도 훅에 그대로 있어야 아래 글귀 셈 시험이 뜻이 있다."""
        for head, owner in hr.UNTAGGED_NOTICES.items():
            self.assertIn(owner, hr.ENGINE_HOOKS)
            with open(os.path.join(HERE, owner), encoding="utf-8") as f:
                self.assertIn(head, f.read())
        with open(os.path.join(HERE, "test-tampering-guard.py"), encoding="utf-8") as f:
            source = f.read()
        for line in TAMPER_GUIDE[2:]:
            self.assertIn(json.dumps(line, ensure_ascii=False), source)

    def test_tamper_notice_phrases_count_violation_lines_not_the_guidance(self):
        """안내문에 「Pattern A/B/C」와 「[이번 세션 커밋]:」이 늘 있다 — 위반 줄만 센다. 안내문 글귀로 세던 동안 세션 커밋
        경고 수가 모든 변조 경고 수와 같았다(실제 기록 세션 셋에서 3=3 · 4=4 · 4=4)."""
        cases = {"work_a": (("Pattern A", "@Disabled annotation introduced"),),
                 "work_b": (("Pattern B", "Assertion lines decreased by 2"),),
                 "commit_a": (("Pattern A", "[이번 세션 커밋 abc1234..HEAD] @Disabled annotation introduced"),)}
        for sid, violations in cases.items():
            self.session([hook("hook_system_message", "Stop", "", content=tamper_warning(*violations))], sid=sid)
        special = {sid: (r["special"]["tamper_pattern_a"], r["special"]["tamper_session_commit"])
                   for sid, r in self.rows().items()}
        self.assertEqual(special, {"work_a": (1, 0), "work_b": (0, 0), "commit_a": (1, 1)})

    def test_pattern_a_prediction_counts_pattern_a_warnings(self):
        """TAMPER-ANNOT-1 확인 시점은 「Pattern A 경고 10회」 — 예측표가 「셀 수 없음」 대신 이 수를 센다."""
        self.session([hook("hook_system_message", "Stop", "", content=tamper_warning(("Pattern A", "@Disabled annotation introduced"))),
                      hook("hook_system_message", "Stop", "", content=tamper_warning(("Pattern B", "Assertion lines decreased by 1")))])
        prefix, count, target, _ = next(m for m in hr.METRICS if m[0].startswith("시험 변조 가드는 어노테이션 자리의"))
        self.assertEqual((count(list(self.rows().values())), target), (1, 10))

    def test_one_broken_session_does_not_stop_the_report(self):
        self.session([user("ok")], sid="good")
        self.session([{"type": "attachment", "attachment": {"type": "hook_success", "hookName": 7, "command": 3}}], sid="odd")
        data = hr.collect(self.root)
        self.assertIn("good", {r["session"] for r in data["sessions"]})

    def test_auto_mode_and_safety_check_denials(self):
        self.session([
            tool_result("a", "Permission for this action was denied by the Claude Code auto mode classifier. Reason: x", error=True),
            tool_result("b", "Permission for this command was denied by a built-in Claude Code safety check, not by the user.", error=True),
        ])
        r = self.rows()["s1"]
        self.assertEqual((r["auto_mode_denials"], r["safety_check_denials"]), (1, 1))


class TestEngineSourceAndGates(ReportCase):

    def test_engine_source_from_hook_paths(self):
        self.session([hook("hook_success", "PreToolUse:Edit", GUARD, "")], sid="p")
        self.session([hook("hook_success", "PreToolUse:Edit", TEST_GUARD, "")], sid="i")
        self.session([{"type": "system", "subtype": "stop_hook_summary", "hookInfos": [{"command": SOURCE_GUARD, "durationMs": 50}]}], sid="s")
        self.session([user("안녕")], sid="n")
        r = self.rows()
        self.assertEqual([r[k]["engine_source"] for k in ("p", "i", "s", "n")],
                         [["plugin"], ["install.sh"], ["source-copy"], []])

    def test_gate_sequence_skills_and_c_to_e(self):
        self.session([
            assistant(tools=[("t1", "Skill", {"skill": "patrick-work-harness:gate-a"})]),
            user("<command-name>/gate-c</command-name>"),
            assistant(tools=[("t2", "Skill", {"skill": "gate-e"}), ("t3", "Skill", {"skill": "audit"})]),
        ])
        r = self.rows()["s1"]
        self.assertEqual(r["gates"], "a c e")
        self.assertEqual(r["c_to_e"], 1)
        self.assertEqual(r["skills"]["audit"], 1)


class TestCollection(ReportCase):

    def test_project_name_of_a_session_moved_from_windows(self):
        """REPORT-COUNT-1 — 노트북에서 옮겨 온 대화를 서버가 읽으면 `d:\\…` 전체가 이름이 되어 한 프로젝트가 둘로 갈렸다."""
        for sid, cwd in (("w1", "d:\\Users\\u\\work\\site"), ("w2", "D:\\work\\site\\"), ("w3", "/w/site/")):
            self.session([user("일", cwd=cwd)], sid=sid)
        self.assertEqual({r["project"] for r in self.rows().values()}, {"site"})


    def test_tmp_projects_are_excluded_unless_asked(self):
        self.session([user("x")], project="-tmp-s8c-canary")
        self.session([user("y")])
        self.assertEqual(set(self.rows()), {"s1"})
        self.assertEqual(len(hr.collect(self.root, include_tmp=True)["sessions"]), 2)

    def test_since_filters_by_last_activity(self):
        self.session([user("old", ts="2026-09-01T00:00:00Z")], sid="old")
        self.session([user("new", ts="2026-10-23T00:00:00Z")], sid="new")
        self.assertEqual(set(self.rows(since="2026-10-01")), {"new"})

    def test_unreadable_lines_are_counted_not_fatal(self):
        self.session(["{not json", user("ok")])
        data = hr.collect(self.root)
        self.assertEqual(data["bad_lines"], 1)
        self.assertEqual(data["sessions"][0]["user_prompts"], 1)


def call(mid, ctx, out=100, stop="end_turn", model="claude-sonnet-5-5"):
    """응답 한 번 — 실제 기록처럼 내용 블록마다 줄이 나뉘고 같은 message.id·usage 가 되풀이된다."""
    usage = {"input_tokens": 2, "cache_creation_input_tokens": 0, "cache_read_input_tokens": ctx - 2, "output_tokens": out}
    return {"type": "assistant", "timestamp": "2026-10-23T10:00:01Z",
            "message": {"id": mid, "model": model, "usage": usage, "stop_reason": stop,
                        "content": [{"type": "text", "text": "ok"}]}}


def skill_body(name):
    return {"type": "user", "isMeta": True, "timestamp": "2026-10-23T10:00:02Z",
            "message": {"content": [{"type": "text", "text": f"Base directory for this skill: /w/.claude/skills/{name}\n\n# 절차"}]}}


class TestContextCost(ReportCase):

    def test_skill_load_jump_share_and_output_limit_stops(self):
        self.session([user("시작"), call("m1", 30000), call("m1", 30000),   # 같은 응답의 두 줄은 한 번으로 센다
                      user("<command-name>/gate-a</command-name>"), skill_body("gate-a"),
                      call("m2", 46000), call("m3", 47000, stop="max_tokens"),
                      skill_body("deep-research"), call("m4", 57000)])       # 하네스 밖 스킬은 몫에 넣지 않는다
        c = self.rows()["s1"]["context"]
        self.assertEqual((c["calls"], c["first"], c["max"], c["max_tokens_stops"]), (4, 30000, 57000, 1))
        self.assertEqual(c["input_total"], 30000 + 46000 + 47000 + 57000)
        self.assertEqual(c["skill_loads"], {"gate-a": [16000], "deep-research": [10000]})
        self.assertEqual(c["harness_skill_tokens"], 16000 * 3)              # 적재 뒤 호출 3번 동안 실려 있다

    def test_sidechain_and_synthetic_calls_are_not_counted(self):
        side = call("m9", 99000)
        side["isSidechain"] = True
        self.session([call("m1", 20000), side, call("m2", 21000, model="<synthetic>")])
        c = self.rows()["s1"]["context"]
        self.assertEqual((c["calls"], c["max"]), (1, 20000))

    def test_harness_skill_names_match_the_engine(self):
        skills = os.path.join(os.path.dirname(HERE), "skills")
        self.assertEqual(hr.HARNESS_SKILLS, {d for d in os.listdir(skills) if os.path.isdir(os.path.join(skills, d))})

    def test_report_has_context_cost_section(self):
        self.session([user("시작"), call("m1", 30000), skill_body("gate-b"), call("m2", 34000)])
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        hr.main(["--projects-dir", self.root, "--out", out])
        md = open(os.path.join(out, "report.md"), encoding="utf-8").read()
        self.assertIn("## 문맥 비용", md)
        # 응답 · 첫 응답 · 응답당 평균 · 최대 · 압축(자동/수동) · Gate A 회차 · 이월 · 새 대화 절감 · 적재 · 몫 · 출력 한도
        self.assertIn("| proj-a | `s1` | 2 | 30000 | 32000 | 34000 | 0/0 | 0 | — | 0% | gate-b 4000 | 6% | 0 |", md)


class TestComprehensionSkipped(ReportCase):

    def test_a_then_c_without_b_is_counted_per_session(self):
        """Gate A 다음 Gate B 없이 Gate C — 사용 집계기의 「이해도 생략(a→c)」과 같은 기준으로 센다 (2026-10-29)."""
        rows = [{"gates": "a c d e"}, {"gates": "a b c d e"}, {"gates": "a b c a c"}, {"gates": ""}, {"gates": "b c"}]
        self.assertEqual(hr._a_to_c(rows), 2)


class TestPredictionsAndOutput(ReportCase):

    DECISION_LOG = """# 결정 기록

### [2026-10-22] 레인 범위 가드는 쓰기 전에 묻고 Gate E 에서 실제 diff 로 막는다 — 확인할 수 없으면 막는다
- **예측**: 확인 창 10회 중 오탐 …
- **확인 시점**: 확인 창 10회
- **결과**:

### [2026-10-21] 엔진 배포 파일 일관성을 시험으로 묶는다
- **확인 시점**: 3회 릴리스 뒤
- **결과**:

### [2026-10-20] 끝난 결정
- **결과**: 확인됨
"""

    def test_pending_predictions_are_mapped_or_listed_as_uncountable(self):
        self.session([assistant(tools=[("t1", "Edit", {})]),
                      hook("hook_success", "PreToolUse:Edit", GUARD, ask(), tid="t1"), tool_result("t1")])
        path = os.path.join(self.root, "DECISION_LOG.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.DECISION_LOG)
        data = hr.collect(self.root)
        preds = hr.prediction_progress(path, data["sessions"])
        self.assertEqual(len(preds), 2)                       # 결과가 찬 항목은 빼고 대기 항목만
        lane = next(p for p in preds if p["title"].startswith("레인 범위 가드"))
        self.assertEqual((lane["countable"], lane["count"], lane["target"]), (True, 1, 10))
        lint = next(p for p in preds if p["title"].startswith("엔진 배포 파일"))
        self.assertFalse(lint["countable"])
        self.assertTrue(lint["source"])

    def test_pending_reads_the_last_line_head_result_line(self):
        """판정 칸은 줄 머리 결과 줄 중 마지막 줄이다 — 항목의 첫 표지를 읽어, 본문에 표지를 적은 항목과 첫 결과 줄에 실험
        결과를 적은 옛 항목 2건이 대기 예측에서 빠졌다(RESULT-LINE-2). 판정 칸 뒤 본문의 표지도 판정이 아니다 — 줄 머리 조건을
        빼도 앞 세 항목은 같은 답이라, 넷째 항목이 그 조건을 붙잡는다(RESULT-LINE-3)."""
        path = os.path.join(self.root, "DECISION_LOG.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("### [2026-12-01] 본문 표지\n- **결정**: 줄 머리 `- **결과**:` 를 둔다\n- **결과**:\n\n"
                    "### [2026-12-02] 실험 결과 줄 뒤 판정 칸\n- **결과**: 8/8 통과\n- **확인 시점**: 다음 실험\n- **결과**:\n\n"
                    "### [2026-12-03] 빈 줄 뒤 판정\n- **결과**:\n- **결과**: 맞음\n\n"
                    "### [2026-12-04] 판정 칸 뒤 본문 표지\n- **결과**:\n- **메모**: 채울 때는 `- **결과**: 맞음` 꼴\n")
        self.assertEqual(hr.pending_entries(path), [("2026-12-01", "본문 표지"), ("2026-12-02", "실험 결과 줄 뒤 판정 칸"),
                                                    ("2026-12-04", "판정 칸 뒤 본문 표지")])

    def test_report_files_are_written_outside_and_flag_empty_input(self):
        out = tempfile.mkdtemp()                  # 읽는 폴더 밖 — 안에 두면 자기 출력을 대화 기록으로 읽는다
        self.addCleanup(shutil.rmtree, out, True)
        rc = hr.main(["--projects-dir", self.root, "--out", out])
        self.assertEqual(rc, 0)
        md = open(os.path.join(out, "report.md"), encoding="utf-8").read()
        self.assertIn("세션 0개", md)
        self.assertIn("형식 확인 필요", md)
        self.session([user("x")])
        hr.main(["--projects-dir", self.root, "--out", out])
        rows = [json.loads(l) for l in open(os.path.join(out, "sessions.jsonl"), encoding="utf-8")]
        self.assertEqual(len(rows), 1)


class TestStopBlocks(ReportCase):
    """Stop 가드의 차단 — exit 2 는 `stop_hook_summary.hookErrors` 의 `[명령]: 메시지` 로만 남고, JSON 차단은 `hook_blocking_error`
    첨부로 남는다. 실행 실패는 hookErrors 와 `hook_non_blocking_error` 첨부 양쪽에 남는다(2026-11-05 실제 기록에서 확인)."""

    GUARD = "python3 /h/hooks/gate-e-sync-guard.py"

    def summary(self, *errors):
        return {"type": "system", "subtype": "stop_hook_summary", "hookInfos": [{"command": self.GUARD, "durationMs": 50}],
                "hookErrors": list(errors), "preventedContinuation": False}

    def test_exit2_block_is_read_from_hook_errors(self):
        self.session([self.summary(f"[{self.GUARD}]: [GATE-E-SYNC] Gate D 기록 없이 ✅E (1/3)")])
        g = self.rows()["s1"]["guards"]["gate-e-sync-guard.py"]
        self.assertEqual((g.get("block"), g.get("fired")), (1, 1))

    def test_failures_are_not_counted_twice(self):
        fail = "Failed with non-blocking status code: /bin/sh: /x/hook.py: No such file or directory"
        self.session([self.summary(fail, "Failed to run: Hook command references ${CLAUDE_PLUGIN_ROOT} …"),
                      hook("hook_non_blocking_error", "Stop", content=fail)])
        guards = self.rows()["s1"]["guards"]
        self.assertEqual(sum(g.get("error", 0) for g in guards.values()), 1)
        self.assertEqual(sum(g.get("block", 0) for g in guards.values()), 0)

    def test_json_block_is_counted_once_and_named(self):
        text = "검증 게이트(tools/verify_gate.py) — 종료 보류 1/2회"
        att = {"type": "attachment", "timestamp": "2026-10-23T10:00:01Z",
               "attachment": {"type": "hook_blocking_error", "hookName": "Stop", "hookEvent": "Stop",
                              "blockingError": {"blockingError": text, "command": ""}}}
        self.session([att, self.summary(text)])
        guards = self.rows()["s1"]["guards"]
        self.assertEqual(guards.get("verify_gate.py", {}).get("block"), 1, guards)
        self.assertEqual(sum(g.get("block", 0) for g in guards.values()), 1)

    def test_tagged_json_block_goes_to_its_hook(self):
        att = {"type": "attachment", "timestamp": "2026-10-23T10:00:01Z",
               "attachment": {"type": "hook_blocking_error", "hookName": "Stop", "hookEvent": "Stop",
                              "blockingError": {"blockingError": "[GATE-E-SYNC] Gate E 미완료 (1/3)"}}}
        self.session([att])
        self.assertEqual(self.rows()["s1"]["guards"]["gate-e-sync-guard.py"]["block"], 1)


class TestSessionsFromElsewhere(ReportCase):
    """노트북에서 만든 sessions.jsonl 을 이 서버의 DECISION_LOG 와 맞댄다 — 대화 기록은 노트북에만 있다(2026-11-05)."""

    def test_report_from_a_sessions_file(self):
        self.session([gate("b"), said(TestGateBRounds.ASKED), user("스킵하고 구현해라"), gate("c")])
        laptop = os.path.join(self.root, "laptop-out")
        hr.main(["--projects-dir", self.root, "--out", laptop])
        log = os.path.join(self.root, "DECISION_LOG.md")
        with open(log, "w", encoding="utf-8") as f:
            f.write("### [2026-10-01] Gate B 스킵은 증거가 아니다 — 시험\n- **결정**: x\n- **결과**:\n")
        here = os.path.join(self.root, "server-out")
        rc = hr.main(["--sessions", os.path.join(laptop, "sessions.jsonl"), "--decision-log", log, "--out", here])
        self.assertEqual(rc, 0)
        md = open(os.path.join(here, "report.md"), encoding="utf-8").read()
        self.assertIn("세션 1개", md)
        self.assertRegex(md, r"\| 2026-10-01 \| Gate B 스킵은 증거가 아니다[^|]*\| 1 \| 20 \|")
        self.assertIn("받은 세션 기록", md)

    def test_a_received_file_with_its_meta_line_is_read_directly(self):
        # 받은 파일의 첫 줄은 보낸 정보다 — `--since` 없이 바로 주면 그 줄을 세션으로 읽어 KeyError: 'guards' 로 죽었다(2026-12-10)
        self.session([gate("a"), user("Gate A 승인"), gate("c")])
        laptop = os.path.join(self.root, "laptop-out")
        hr.main(["--projects-dir", self.root, "--out", laptop])
        received = os.path.join(self.root, "LAPTOP-20261209T055958Z.jsonl")
        with open(os.path.join(laptop, "sessions.jsonl"), encoding="utf-8") as src, \
                open(received, "w", encoding="utf-8") as dst:
            dst.write(json.dumps({"_meta": {"pc": "LAPTOP", "sent_at": "2026-12-09T05:59:58Z", "sessions": 1,
                                            "lane_ledgers": []}}) + "\n")
            dst.write(src.read())
        here = os.path.join(self.root, "server-out")
        self.assertEqual(hr.main(["--sessions", received, "--out", here]), 0)
        self.assertIn("세션 1개", open(os.path.join(here, "report.md"), encoding="utf-8").read())

    def test_missing_sessions_file_is_an_error(self):
        with self.assertRaises(SystemExit):
            hr.main(["--sessions", os.path.join(self.root, "없음.jsonl"), "--out", os.path.join(self.root, "o")])


class TestGateBRounds(ReportCase):
    """호출 순서가 아니라 사람의 응답을 센다 — 2026-10 의 집계기는 스킵이 이어진 달을 「이상 패턴 없음」으로 냈다."""

    ASKED = "**다음 단계**: 위 질문에 답해 주세요. 답하지 않고 넘어가려면 「스킵」이라고 명시해 주세요"
    PASSED = "**다음 단계**: Gate B 확인 후 「Gate C 시작」또는 「구현」으로 응답하면 `/gate-c` 가 시작됩니다."

    def rounds(self, lines):
        self.session(lines)
        return self.rows()["s1"]["gate_b"]

    def test_skip_is_counted_though_the_gate_order_looks_normal(self):
        for reply in ("스킵하고 구현해라", "스킴하고 구현해라", "skip"):      # 「스킴」은 실제 기록의 오타
            self.assertEqual(self.rounds([gate("b"), said(self.ASKED), user(reply), gate("c")]), {"skipped": 1}, reply)

    def test_answer_closes_as_answered(self):
        r = self.rounds([gate("b"), said(self.ASKED), user("훅 파일끼리 import 가 되어 일부만 옮기면 깨진다"),
                         said(self.PASSED), user("구현"), gate("c")])
        self.assertEqual(r, {"answered": 1})

    def test_answer_then_skip_on_the_next_question_is_partial(self):
        r = self.rounds([gate("b"), said(self.ASKED), user("훅 파일끼리 import 가 되어 일부만 옮기면 깨진다"),
                         said(self.ASKED), user("스킵하고 구현해라"), gate("c")])
        self.assertEqual(r, {"partial": 1})

    def test_round_without_a_question(self):
        self.assertEqual(self.rounds([gate("b"), said(self.PASSED), user("구현"), gate("c")]), {"none": 1})

    def test_bare_go_word_is_not_an_answer(self):
        r = self.rounds([gate("b"), said(self.ASKED), user("구현"), said(self.ASKED), user("진행"), gate("c")])
        self.assertEqual(r, {"unanswered": 1})
        for reply in ("구현해라", "계획대로 구현", "계획대로 구현해라", "Gate C 시작"):     # gate-b·gate-c 가 받는 문구
            self.assertEqual(self.rounds([gate("b"), said(self.ASKED), user(reply), gate("c")]), {"unanswered": 1}, reply)

    def test_question_written_to_the_session_document_counts_as_asked(self):
        """v1.7.0 전 문구에는 「위 질문에 답해」가 없다 — 평가 자리표시로 본다."""
        written = assistant(tools=[("e1", "Edit", {"file_path": "/w/CURRENT_SESSION.md", "old_string": "x",
                                                   "new_string": "### 질문 1\n무엇?\n- **평가**: (답변 후 기록)\n"})])
        self.assertEqual(self.rounds([gate("b"), written, said(self.PASSED), user("구현"), gate("c")]), {"unanswered": 1})

    def test_question_only_in_the_reply_counts_as_asked(self):
        """v1.7.0 전에는 질문을 대화에만 적은 회차가 있다 — 실제 기록 대조에서 3회가 「질문 없음」으로 잡혔다."""
        r = self.rounds([gate("b"), said("질문 1 — 왜 바꾸나요? 답을 받으면 평가합니다."), user("계획이 틀렸다고 본 이유는 옛 행 때문이다"),
                         said(self.PASSED), gate("c")])
        self.assertEqual(r, {"answered": 1})
        self.assertEqual(self.rounds([gate("b"), said("이해도 질문 없이 통과합니다. 질문 0건."), user("구현"), gate("c")]), {"none": 1})

    def test_later_instruction_after_a_silent_pass_is_not_an_answer(self):
        """맨 「구현」으로 넘어간 뒤의 지시를 답으로 세면 무언 통과가 「답함」이 된다 — 실제 기록 대조에서 나왔다."""
        r = self.rounds([gate("b"), said("질문 1 — 왜 바꾸나요?"), user("구현"), said("구현을 시작합니다."),
                         user("시험도 같이 돌리고 실패하면 고친 뒤 결과를 알려줘"), gate("c")])
        self.assertEqual(r, {"unanswered": 1})

    def test_round_ends_when_the_model_moves_on_without_gate_c(self):
        """Gate C 호출 없이 구현으로 넘어간 회차가 열려 있으면 몇 시간 뒤의 「질문 1」 언급이 대기를 다시 켠다 — 실제 기록 대조."""
        r = self.rounds([gate("b"), said("질문 1 — 왜 바꾸나요?"), user("구현"), said("구현을 시작합니다."), user("검증"),
                         said("Gate B 질문 1 문구를 고쳤습니다."), user("좋다, 그 부분은 그대로 두고 다음 작업으로 넘어가라")])
        self.assertEqual(r, {"unanswered": 1})

    def test_mention_after_a_skip_does_not_turn_it_into_an_answer(self):
        r = self.rounds([gate("b"), said(self.ASKED), user("스킵하고 구현해라"), said("질문 1 은 미답으로 기록했습니다."),
                         user("시험도 같이 돌리고 실패하면 고친 뒤 결과를 알려줘")])
        self.assertEqual(r, {"skipped": 1})

    def test_background_notice_is_not_a_reply(self):
        r = self.rounds([gate("b"), said(self.ASKED), user("<task-notification><task-id>x</task-id></task-notification>"),
                         user("스킵하고 구현해라"), gate("c")])
        self.assertEqual(r, {"skipped": 1})

    def test_script_removing_the_placeholder_does_not_reopen_the_question(self):
        """Bash 스크립트에는 지울 옛 글자도 들어 있다 — 그 자리표시를 새 질문으로 읽으면 다음 입력이 답이 된다(실제 기록 대조)."""
        script = assistant(tools=[("b1", "Bash", {"command": "python3 - <<'EOF'\np='CURRENT_SESSION.md'\n"
                                                             "s=s.replace('- **평가**: (답변 후 기록)','- **평가**: 미답')\nEOF"})])
        r = self.rounds([gate("b"), said("질문 1 — 왜 바꾸나요?"), user("구현"), script, user("검증")])
        self.assertEqual(r, {"unanswered": 1})

    def test_filling_the_evaluation_does_not_reopen_the_question(self):
        filled = assistant(tools=[("e1", "Edit", {"file_path": "/w/CURRENT_SESSION.md", "old_string": "- **평가**: (답변 후 기록)",
                                                  "new_string": "- **평가**: 통과 — 파일을 짚어 답함"})])
        r = self.rounds([gate("b"), said(self.ASKED), user("훅 파일끼리 import 가 되어 일부만 옮기면 깨진다"), filled,
                         said(self.PASSED), user("이제 구현으로 넘어가도 좋고 시험도 같이 돌려라"), gate("c")])
        self.assertEqual(r, {"answered": 1})

    def test_long_answer_mentioning_skip_is_an_answer(self):
        answer = "이 계획은 원장의 스킵 행을 증거로 읽어서, 만료 전이면 큰 폭발반경 변경도 질문 없이 통과하는 것이 가장 깨지기 쉬운 곳이다"
        self.assertEqual(self.rounds([gate("b"), said(self.ASKED), user(answer), said(self.PASSED), gate("c")]), {"answered": 1})

    def test_typed_gate_command_is_not_an_answer(self):
        r = self.rounds([user("<command-name>/gate-b</command-name>"), said(self.ASKED),
                         user("<command-name>/gate-c</command-name>")])
        self.assertEqual(r, {"unanswered": 1})

    def test_each_call_is_its_own_round(self):
        r = self.rounds([gate("b"), said(self.ASKED), user("스킵"), gate("c"), gate("a"),
                         gate("b"), said(self.PASSED), gate("c")])
        self.assertEqual(r, {"skipped": 1, "none": 1})

    def test_session_ending_on_a_pending_question(self):
        self.assertEqual(self.rounds([gate("b"), said(self.ASKED)]), {"unanswered": 1})

    def test_subagent_lines_are_not_the_round(self):
        side = said(self.ASKED)
        side["isSidechain"] = True
        self.assertEqual(self.rounds([gate("b"), side, said(self.PASSED), user("구현"), gate("c")]), {"none": 1})

    def test_plan_change_is_read_from_the_evaluation(self):
        def filled(value):
            return assistant(tools=[("e1", "Edit", {"file_path": "/w/CURRENT_SESSION.md", "old_string": "x",
                                                    "new_string": f"- **평가**: 통과\n- **계획 변경**: {value}\n"})])
        r = self.rounds([gate("b"), said(self.ASKED), user("훅 파일끼리 import 가 되어 일부만 옮기면 깨진다"),
                         filled("있음 — 위험 서술을 고침"), gate("c"),
                         gate("b"), said(self.ASKED), user("훅 파일끼리 import 가 되어 일부만 옮기면 깨진다"),
                         filled("없음"), gate("c")])
        self.assertEqual(r, {"answered": 2, "plan_changed": 1, "plan_same": 1})

    def test_plan_verification_round_is_counted_apart(self):
        """계획 검증 Gate B(GATE-B-VERIFY-1) — 쓴 글에 `### 검증 항목` 표가 있으면 옛 질문형 칸과 따로 센다.
        그 회차의 「계획 변경」이 옛 plan_changed 에 섞이면 옛 예측(질문이 계획을 바꾼 비율)의 셈이 흐려진다."""
        def verified(value):
            return assistant(tools=[("e1", "Edit", {"file_path": "/w/CURRENT_SESSION.md", "old_string": "x",
                                                    "new_string": "## Gate B — 계획 검증 (2026-12-18)\n### 검증 항목\n"
                                                                  f"| ID | 항목 |\n- **계획 변경**: {value}\n"})])
        r = self.rounds([gate("b"), verified("있음 — C3 재시도 방법을 적음"), gate("c"),
                         gate("b"), verified("없음"), gate("c"), gate("b"), said(self.PASSED), gate("c")])
        self.assertEqual(r, {"verified": 2, "verified_changed": 1, "verified_same": 1, "none": 1})

    def test_session_without_gate_b_has_no_rounds(self):
        self.assertEqual(self.rounds([gate("a"), gate("c")]), {})

    CONFIRM = ("**다음 단계**: 위 세 줄을 확인하고 「진행」이라고 답하면 구현을 시작합니다. 묻고 싶은 것이나 바꿀 것이 있으면 "
               "그대로 적어 주세요 — 「질문해 줘」라고 하면 이해 확인 질문을 하나 냅니다.")

    def test_report_shows_responses_next_to_gate_order(self):
        self.session([gate("b"), said(self.ASKED), user("스킵하고 구현해라"), gate("c")])
        data = hr.collect(self.root)
        md = hr.render(data, None, self.root, None)
        self.assertIn("## Gate B 회차 (계획 검증 · 옛 질문형)", md)
        # 계획 검증 · 검증이 바꿈 · 질문 없음 · 알림 · 확인(진행) · 답함 · 일부 답 뒤 스킵 · 스킵 · 답 없음 · 계획 변경
        self.assertRegex(md, r"\| 합계 \| \| \| 0 \| 0/0 \| 0 \| 0 \| 0 \| 0 \| 0 \| 1 \| 0 \| 0/0 \|")

    def test_confirmation_round_closes_on_a_go_word(self):
        """확인형 Gate B(2026-11-10) — 되돌리기 어려운 변경 앞에서 한 번 멈추고 「진행」 한 마디로 넘어간다. 시험이 아니다."""
        self.assertEqual(self.rounds([gate("b"), said(self.CONFIRM), user("진행"), gate("c")]), {"confirmed": 1})

    def test_confirmation_round_with_a_change_counts_as_engaged(self):
        write = assistant(tools=[("w1", "Edit", {"file_path": "/w/proj-a/CURRENT_SESSION.md", "old_string": "a",
                                                  "new_string": "- **평가**: 확인 — 계획 변경\n- **계획 변경**: 있음 — 운영 반영을 뺐다"})])
        self.assertEqual(self.rounds([gate("b"), said(self.CONFIRM), user("운영 DB 반영은 빼고 개발 DB 에만 하자"), write, gate("c")]),
                         {"answered": 1, "plan_changed": 1})

    NOTICE = "되돌리기 전에 알림 — 데이터: db/migrations/1.sql\n- **가장 깨지기 쉬운 곳**: 운영 칸\n- **되돌리는 법**: 내림 스크립트"

    def test_notice_round_is_counted_apart_from_no_question(self):
        """알림형 Gate B(2026-11-17) — 발동이면 멈추지 않고 알림만 남긴다. 「질문 없음」에 섞이면 알림 회차를 셀 수 없다."""
        self.assertEqual(self.rounds([gate("b"), said(self.NOTICE), gate("c")]), {"notified": 1})
        write = assistant(tools=[("w1", "Edit", {"file_path": "/w/proj-a/CURRENT_SESSION.md", "old_string": "a",
                                                  "new_string": "### 알림\n" + self.NOTICE})])
        self.assertEqual(self.rounds([gate("b"), write, gate("c")]), {"notified": 1})
        self.assertEqual(self.rounds([gate("b"), said(self.PASSED), gate("c")]), {"none": 1})
        grep = assistant(tools=[("b1", "Bash", {"command": "grep -n '되돌리기 전에 알림' CURRENT_SESSION.md"})])
        self.assertEqual(self.rounds([gate("b"), grep, gate("c")]), {"none": 1})      # 읽기만 한 셸 명령은 알림이 아니다
        heredoc = assistant(tools=[("b2", "Bash", {"command": "cat >> CURRENT_SESSION.md <<'EOF'\n### 알림\n" + self.NOTICE + "\nEOF"})])
        self.assertEqual(self.rounds([gate("b"), heredoc, gate("c")]), {"notified": 1})   # 셸로 쓴 알림도 센다

    def test_requested_confirmation_after_a_notice_is_a_stop(self):
        """「게이트 걸어줘」로 멈춘 회차는 알림이 아니라 확인이다."""
        self.assertEqual(self.rounds([gate("b"), said(self.NOTICE), said(self.CONFIRM), user("진행"), gate("c")]),
                         {"confirmed": 1})

    def test_notice_rounds_are_not_stops_and_have_a_column(self):
        self.assertEqual(hr._gate_b_asked([{"gate_b": {"notified": 3, "confirmed": 1}}]), 1)
        self.session([gate("b"), said(self.NOTICE), gate("c")])
        md = hr.render(hr.collect(self.root), None, self.root, None)
        self.assertIn("| 질문 없음 | 알림 | 확인(진행) |", md)
        self.assertRegex(md, r"\| 합계 \| \| \| 0 \| 0/0 \| 0 \| 1 \| 0 \|")

    def test_question_rounds_feed_the_pending_prediction(self):
        self.assertEqual(hr._gate_b_asked([{"gate_b": {"none": 3, "answered": 1, "partial": 1, "skipped": 2, "unanswered": 1}},
                                           {"gate_b": {}}, {}]), 5)
        self.assertEqual(hr._gate_b_asked([{"gate_b": {"confirmed": 2, "none": 4}}]), 2)   # 확인 회차도 멈춘 회차다


class TestFreshReviewTraces(ReportCase):
    """새 문맥 검토(fresh_review.py) 흔적 — 노트북 보고서만으로 시험 운영을 판정한다(2026-11-10)."""

    RUN = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/fresh_review.py" "/w/proj-a/CURRENT_SESSION.md"'
    PROMPT = "[새 문맥 검토] 너는 이 계획을 처음 읽는 검토자다."

    def notice(self, tid, tokens, ms):
        """하위 에이전트가 뒤에서 돌면 사용량은 완료 알림(`queue-operation` 줄)에만 남는다(실제 기록)."""
        return {"type": "queue-operation", "operation": "enqueue", "timestamp": "2026-10-23T10:05:00Z",
                "content": f"<task-notification>\n<task-id>a1</task-id>\n<tool-use-id>{tid}</tool-use-id>\n"
                           f"<status>completed</status>\n<usage><subagent_tokens>{tokens}</subagent_tokens>"
                           f"<tool_uses>8</tool_uses><duration_ms>{ms}</duration_ms></usage>\n</task-notification>"}

    def run_script(self, tid, first_line, force=False):
        return [assistant(tools=[(tid, "Bash", {"command": self.RUN + (" --force" if force else "")})]),
                tool_result(tid, first_line + "\n…")]

    def test_script_outcomes_review_usage_and_records(self):
        sync = tool_result("r1", "## 다시 쓴 계획 …")
        sync["toolUseResult"] = {"status": "completed", "totalTokens": 100000, "totalDurationMs": 360000}
        record = "- **새 문맥 검토**: 지적 3 · 고침 2(내용 1) · 올림 1 · 반박 0"
        self.session(self.run_script("f1", "발동 — R=6") + self.run_script("f2", "발동 — --force", force=True)
                     + self.run_script("f3", "미실행 — 이해도 게이트 미발동 · R=0")
                     + self.run_script("f4", "실패 — 준비하지 못함: OSError: x") + [
            assistant(tools=[("f5", "Bash", {"command": "grep -n x hooks/fresh_review.py"})]), tool_result("f5", "1: x"),
            assistant(tools=[("r1", "Agent", {"subagent_type": "Plan", "prompt": self.PROMPT})]), sync,
            assistant(tools=[("r2", "Agent", {"subagent_type": "Plan", "prompt": self.PROMPT})]),
            tool_result("r2", "Async agent launched successfully."), self.notice("r2", 40000, 180000),
            self.notice("r2", 40000, 180000),                               # 같은 알림이 enqueue·remove 두 줄로 남는다
            assistant(tools=[("x1", "Agent", {"prompt": "다른 일을 맡긴다"})]), tool_result("x1"),
            assistant(tools=[("w1", "Edit", {"file_path": "/w/proj-a/CURRENT_SESSION.md", "old_string": "a",
                                              "new_string": f"미발동 — 해당 없음\n{record}\n"})]),
            assistant(tools=[("w2", "Write", {"file_path": "/w/proj-a/CURRENT_SESSION.md",
                                               "content": f"# 문서\n{record}\n"})]),          # 같은 기록을 다시 쓴 것
            assistant(tools=[("w3", "Write", {"file_path": "/w/x.md",
                                               "content": "- **새 문맥 검토**: 지적 N · 고침 M(내용 X) · 올림 K · 반박 J\n"})]),
        ])
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual((f["fired"], f["forced"], f["not_run"], f["failed"]), (1, 1, 1, 1))
        self.assertNotIn("unknown", f)                                    # 파일 이름을 grep 한 것은 실행이 아니다
        self.assertEqual(f["reviews"], 2)
        self.assertEqual((f["tokens"], f["ms"]), ([100000, 40000], [360000, 180000]))   # 부른 순서: r1 → r2
        self.assertEqual(f["records"], ["지적 3 · 고침 2(내용 1) · 올림 1 · 반박 0"])   # 자리표시 줄은 기록이 아니다

    def test_asking_for_usage_is_not_a_review_run(self):
        """사용법만 물은 명령은 실패도 회차도 아니다(2026-12-26). 명령 글이 아니라 출력으로 가른다."""
        old = ("실패 — 준비하지 못함: FileNotFoundError: [Errno 2] No such file or directory: '--help'\n"
               "Gate B 블록의 되돌리기 판정 아래에 `- **새 문맥 검토**: 실패 — 스크립트가 준비하지 못함` 한 줄을 남긴다.")
        usage = "사용:\n  python3 fresh_review.py [CURRENT_SESSION.md 경로] [--force]"
        s = 'python3 "/h/hooks/fresh_review.py"'
        asked = [(f"ls; {s} --help 2>&1 | head", "a.py\n" + old), (f"{s} -h", usage), (f"{s} C.md --help", usage),
                 (f'{s} "--help"', usage), (f"{s} 2>&1 --help", usage),
                 (f'grep -n "python3 fresh_review.py" S.md; {s} --help', "3: x\n" + usage),
                 (f"python3 /h/hooks/gate_b_trigger.py C.md; {s} --help", "발동 — 데이터: a.sql\n" + usage)]
        ran = [(f"{s} --help; {s} C.md", usage + "\n발동 — R=6\n…", "fired"),
               (f"{s} --help; {s} C.md", old + "\n발동 — R=6\n…", "fired"),
               (f"{s} C.md --help", "발동 — R=6\n…", "fired"),                    # 도움말이 없던 판은 실제로 돌았다
               (f"{s} --help; {s} C.md", usage + "\n미실행 — 되돌리기 미발동 · R=0", "not_run"),
               (f"{s} C.md 2>&1 | grep -h 실패; ls --help", "실패 — 준비하지 못함: OSError: x", "failed")]
        for i, (command, output, *want) in enumerate(asked + ran):
            with self.subTest(command=command, output=output[:30]):
                self.session([assistant(tools=[("h", "Bash", {"command": command})]), tool_result("h", output)], sid=f"u{i}")
                f = self.rows()[f"u{i}"].get("fresh_review") or {}      # 흔적이 없으면 칸도 없다
                self.assertEqual({k: f[k] for k in ("fired", "forced", "not_run", "failed", "unknown") if f.get(k)},
                                 {want[0]: 1} if want else {})

    def test_review_usage_keeps_call_order(self):
        """REVIEW-ORDER-1 — 검토 호출 ID 를 집합에 모아 토큰·시간 목록 순서가 해시 시드마다 달랐다. 호출 12개면 집합 순서가 우연히
        부른 순서와 같을 일이 거의 없다. 토큰은 크기순이 아니다 — 정렬로 고쳐도 이 시험에 걸린다. r06 은 사용량이 없어 개수에만 든다."""
        tokens = [7, 3, 11, 1, 9, 5, 0, 12, 2, 8, 4, 10, 6]
        events = []
        for i, tok in enumerate(tokens):
            tid = f"r{i:02d}"
            events.append(assistant(tools=[(tid, "Agent", {"subagent_type": "Plan", "prompt": self.PROMPT})]))
            if i == 6:
                events.append(tool_result(tid, "Async agent launched successfully."))
            elif i % 2:
                events += [tool_result(tid, "Async agent launched successfully."), self.notice(tid, tok * 1000, tok * 100)]
            else:
                res = tool_result(tid, "## 다시 쓴 계획 …")
                res["toolUseResult"] = {"status": "completed", "totalTokens": tok * 1000, "totalDurationMs": tok * 100}
                events.append(res)
        self.session(events)
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual(f["reviews"], 13)
        want = [t for i, t in enumerate(tokens) if i != 6]
        self.assertEqual(f["tokens"], [t * 1000 for t in want])
        self.assertEqual(f["ms"], [t * 100 for t in want])

    def test_gate_b_reasons_count_as_fired(self):
        """GATE-B-VERIFY-1 — 검토자가 Gate B 로 옮겨 발동 사유가 「되돌리기 어려움(…)」「● 항목(…)」이 됐다. 옛 사유만 보면 「알 수 없음」이 된다.
        첫 줄은 앞에 묶어 돌린 판정기의 줄이다 — 첫 줄이 「발동 —」이면 사유를 읽지 않고 발동으로 세어 시험이 비었다(EMPTY-TEST-FIX-1)."""
        self.session(self.run_script("f1", "미발동 — 해당 없음\n발동 — 되돌리기 어려움(데이터: db/1.sql)")
                     + self.run_script("f2", "미발동 — 해당 없음\n발동 — ● 항목(C2, B1)")
                     + self.run_script("f3", "미실행 — 되돌리기 미발동 · ● 항목 없음 · R=0/3"))
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual((f["fired"], f["not_run"]), (2, 1))
        self.assertNotIn("unknown", f)

    def test_a_command_a_hook_blocked_is_not_a_review_run(self):
        """REPORT-COUNT-1 — 받은 기록의 「알 수 없음」 13건 중 7건이 프로젝트 훅이 막아 돌지 않은 명령이었다. 다시 친 명령만 센다."""
        blocked = "PreToolUse:Bash hook error: [python \"$CLAUDE_PROJECT_DIR/.claude/hooks/heredoc-guard.py\"]: " \
                  "[heredoc-guard] `python -` 는 이 PC 에서 멈춥니다."
        self.session([assistant(tools=[("b1", "Bash", {"command": self.RUN})]), tool_result("b1", blocked, error=True)]
                     + self.run_script("f1", "발동 — R=6") + [self.write_record("w1")])
        row = self.rows()["s1"]
        self.assertEqual(row["fresh_review"]["fired"], 1)
        self.assertNotIn("unknown", row["fresh_review"])
        self.assertEqual(row["fresh_review"]["recorded"], 1)               # 기록은 돈 회차에 붙는다
        self.assertEqual(row["guards"]["heredoc-guard.py"]["deny"], 1)     # 막은 일은 가드 표에 남는다

    def test_only_blocked_review_commands_leave_no_review_trace(self):
        self.session([assistant(tools=[("b1", "Bash", {"command": self.RUN})]),
                      tool_result("b1", "PreToolUse:Bash hook error: [x]: 막음", error=True)])
        self.assertFalse(self.rows()["s1"].get("fresh_review"))

    REC = "- **새 문맥 검토**: 지적 8 · 고침 8(내용 4) · 올림 0 · 반박 0"

    def write_record(self, tid, tool="Edit"):
        if tool == "Bash":
            return assistant(tools=[(tid, "Bash", {"command": f"cat >> /w/proj-a/CURRENT_SESSION.md <<'EOF'\n{self.REC}\nEOF"})])
        return assistant(tools=[(tid, "Edit", {"file_path": "/w/proj-a/CURRENT_SESSION.md", "old_string": "a",
                                                "new_string": f"미발동 — 해당 없음\n{self.REC}\n"})])

    def test_records_are_counted_per_round_not_as_a_set(self):
        """같은 글의 기록이 두 회차에 있으면 둘이다 — 집합으로 모아 받은 자료에서 발동 24회에 기록 8개로 보였다(2026-11-17)."""
        self.session(self.run_script("f1", "발동 — R=6") + [self.write_record("w1")]
                     + self.run_script("f2", "발동 — R=6") + [self.write_record("w2")])
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual((f["fired"], f["recorded"], len(f["records"])), (2, 2, 2))

    def test_record_written_with_a_shell_command_counts(self):
        script = "python3 - <<'EOF'\nopen('CURRENT_SESSION.md', 'a').write('''\n" + self.REC + "''')\nEOF"   # 실제 기록의 꼴
        self.session(self.run_script("f1", "발동 — R=6") + [self.write_record("w1", tool="Bash")]
                     + self.run_script("f2", "발동 — R=6") + [assistant(tools=[("w2", "Bash", {"command": script})])])
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual(f["recorded"], 2)
        self.assertEqual(f["records"][1], "지적 8 · 고침 8(내용 4) · 올림 0 · 반박 0")    # 닫는 따옴표는 기록이 아니다

    def test_record_inside_a_script_string_counts(self):
        """스크립트가 문자열 바꾸기로 끼운 기록은 따옴표나 글자 그대로의 \\n 뒤에 붙는다 — 실제 대화에서 발동 4회의 기록이 1로 보였다(2026-11-17)."""
        after_quote = ("python3 - <<'EOF'\np='CURRENT_SESSION.md'; t=open(p).read()\n"
                       't=t.replace("- **수동 추가**:", "' + self.REC + '\\n- **수동 추가**:")\nopen(p,"w").write(t)\nEOF')
        after_newline = ("python3 - <<'EOF'\np='CURRENT_SESSION.md'; t=open(p).read()\n"
                         't=t.replace("판정", "판정\\n' + self.REC + '")\nopen(p,"w").write(t)\nEOF')
        self.session(self.run_script("f1", "발동 — R=6") + [assistant(tools=[("w1", "Bash", {"command": after_quote})])]
                     + self.run_script("f2", "발동 — R=6")
                     + [assistant(tools=[("g1", "Bash", {"command": 'grep -n "- **새 문맥 검토**: 지적 3" CURRENT_SESSION.md'})]),
                        assistant(tools=[("w2", "Bash", {"command": after_newline})])])
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual(f["recorded"], 2)
        self.assertEqual(f["records"], ["지적 8 · 고침 8(내용 4) · 올림 0 · 반박 0"] * 2)   # 따옴표·\n 은 기록이 아니다

    def test_rewriting_a_record_does_not_fill_an_earlier_round(self):
        """문서를 통째로 다시 써 같은 기록이 또 나와도, 기록 없이 지나간 앞 회차를 채우지 않는다."""
        self.session(self.run_script("f1", "발동 — R=6") + self.run_script("f2", "발동 — R=6")
                     + [self.write_record("w1"), self.write_record("w2")]
                     + self.run_script("f3", "미실행 — 이미 검토함 — 계획을 크게 바꿨으면 --force 로 다시 돌린다"))
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual((f["fired"], f["recorded"], len(f["records"])), (2, 1, 1))

    def test_report_shows_recorded_rounds_out_of_fired(self):
        self.session(self.run_script("f1", "발동 — R=6") + self.run_script("f2", "발동 — R=6") + [self.write_record("w1")])
        md = hr.render(hr.collect(self.root), None, self.root, None)
        self.assertIn("기록 1/2 회차 · 기록 없는 발동 1", md)

    def test_blocked_gate_call_is_counted_and_left_out_of_the_order(self):
        self.session([gate("d"), tool_result("gd"),
                      assistant(tools=[("ge", "Skill", {"skill": "patrick-work-harness:gate-e"})]),
                      tool_result("ge", "PreToolUse:Skill hook error: [레인] Gate D 기록 없음", error=True)])
        row = self.rows()["s1"]
        self.assertEqual((row["blocked_gate_calls"], row["gates"]), (1, "d"))

    def test_session_without_review_has_no_entry(self):
        self.session([gate("a"), tool_result("ga")])
        row = self.rows()["s1"]
        self.assertNotIn("fresh_review", row)
        self.assertEqual(row["blocked_gate_calls"], 0)

    def test_report_section_shows_a_fired_run_without_a_record_and_counts_the_prediction(self):
        self.session(self.run_script("f1", "발동 — 이해도 게이트 발동(데이터: db/migrations/1.sql)"))
        log = os.path.join(self.root, "DECISION_LOG.md")
        with open(log, "w", encoding="utf-8") as f:
            f.write("### [2026-10-01] Gate A 계획을 대화 밖 검토자가 다시 써 보게 한다 — 시험\n- **결정**: x\n- **결과**:\n")
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--decision-log", log, "--out", out])
        md = open(os.path.join(out, "report.md"), encoding="utf-8").read()
        self.assertIn("## 새 문맥 검토", md)
        self.assertIn("없음(건너뜀?)", md)
        self.assertRegex(md, r"\| 2026-10-01 \| Gate A 계획을 대화 밖 검토자가[^|]*\| 1 \| 10 \|")


def boundary(trigger="auto", pre=0):
    """압축 경계 — 실제 기록(2.1.312~2.1.319)의 system 줄: compactMetadata 에 trigger·preTokens."""
    return {"type": "system", "subtype": "compact_boundary", "timestamp": "2026-10-23T10:00:03Z",
            "content": "Conversation compacted", "compactMetadata": {"trigger": trigger, "preTokens": pre}}


def compact_summary(text="이전 대화 요약"):
    return {"type": "user", "isCompactSummary": True, "timestamp": "2026-10-23T10:00:03Z", "message": {"content": text}}


def reattached(name, chars):
    """자동 압축 뒤 Claude Code 가 다시 붙인 스킬 본문(`invoked_skills` 첨부, 문서상 스킬마다 앞 5,000토큰)."""
    return {"type": "attachment", "timestamp": "2026-10-23T10:00:03Z",
            "attachment": {"type": "invoked_skills", "skills": [{"name": name, "path": "projectSettings:" + name,
                                                                 "content": "x" * chars}]}}


def body(name, chars):
    head = f"Base directory for this skill: /w/.claude/skills/{name}\n\n"
    return {"type": "user", "isMeta": True, "timestamp": "2026-10-23T10:00:02Z",
            "message": {"content": [{"type": "text", "text": head + "x" * (chars - len(head))}]}}


def typed(name):
    return user(f"<command-message>{name}</command-message>\n<command-name>/{name}</command-name>")


#: 압축으로 앞 본문이 빠진 뒤의 안내(2.1.322~2.1.345 실제 기록) — 이 서버의 Gate 안내 402건 중 236건이 이 꼴이었다(2026-12-14)
NOTE_EARLIER = ("Skill /{} was loaded earlier (see the invoked-skills reminder above); this is a NEW invocation — "
                "follow those instructions now, including any setup steps.")


def loaded_note(name, text="Skill /{} is already loaded above; instructions unchanged."):
    """같은 스킬을 같은 내용으로 다시 부르면 본문 대신 이 한 줄이 붙는다(2.1.312·2.1.319 실제 기록). 본문과 달리
    내용이 목록이 아니라 문자열이다 — 목록으로 만든 첫 시험은 통과했지만 실제 기록 7건을 하나도 세지 못했다."""
    return {"type": "user", "isMeta": True, "timestamp": "2026-10-23T10:00:02Z",
            "message": {"content": text.format(name)}}


def skill_call(tid, name, args=None):
    return [assistant(tools=[(tid, "Skill", {"skill": name, **({"args": args} if args else {})})]),
            tool_result(tid, f"Launching skill: {name}")]


def image_result(tid, count):
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "A" * 5000}}
    return {"type": "user", "timestamp": "2026-10-23T10:00:02Z",
            "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": [image] * count}]}}


class TestContextAccounting(ReportCase):
    """요약이 압축·회차 이월·문맥 출처·스킬 다시 싣기를 센다 — 판단은 노트북 피드백을 받은 뒤에 한다(2026-11-10)."""

    def test_skill_share_stops_at_compaction_and_counts_the_reattached_copy(self):
        self.session([user("시작"), call("m1", 30000), typed("gate-a"), body("gate-a", 32000),
                      call("m2", 46000), call("m3", 47000),
                      boundary("auto", 47000), compact_summary(), reattached("gate-a", 16000),
                      call("m4", 20000), call("m5", 21000)])
        c = self.rows()["s1"]["context"]
        self.assertEqual(c["compactions"], {"auto": 1, "manual": 0, "pre_tokens": [47000]})
        # 본문 16000 토큰(글자 32000 → 글자당 0.5)은 압축 전 응답 2번, 다시 붙은 사본 8000 토큰은 압축 뒤 응답 2번
        self.assertEqual(c["harness_skill_tokens"], 16000 * 2 + 8000 * 2)

    def test_load_right_after_a_compaction_is_estimated_not_negative(self):
        self.session([user("시작"), call("m1", 30000), call("m2", 400000), boundary("auto", 400000),
                      *skill_call("t1", "doc-cleanup"), body("doc-cleanup", 20000), call("m3", 50000), call("m4", 51000)])
        c = self.rows()["s1"]["context"]
        self.assertGreater(c["skill_loads"]["doc-cleanup"][0], 0)    # 50000-400000 은 본문 크기가 아니다
        self.assertGreater(c["harness_skill_tokens"], 0)

    def test_cycle_carry_and_fresh_start_saving(self):
        lines = [user("시작"), call("m1", 30000), typed("gate-a"), body("gate-a", 2000), call("m2", 50000), call("m3", 80000),
                 *skill_call("t2", "gate-a"), loaded_note("gate-a"), call("m4", 90000), call("m5", 100000)]
        self.session(lines)
        c = self.rows()["s1"]["context"]
        self.assertEqual((c["cycles"], c["carry"]), (2, [0, 50000]))
        self.assertEqual(c["fresh_saving"], 50000 + 50000)           # 둘째 회차의 응답 2번이 이월분만큼 덜 실렸을 것
        self.session(lines[:-1] + [boundary("auto", 90000), call("m5", 20000)])
        self.assertEqual(self.rows()["s1"]["context"]["fresh_saving"], 50000)   # 압축 뒤에는 이미 줄었다

    def test_reload_modes_duplicates_and_loaded_notes(self):
        self.session([user("시작"), call("m1", 30000),
                      typed("gate-b"), body("gate-b", 1000), call("m2", 31000),
                      *skill_call("t1", "gate-c"), body("gate-c", 1000), call("m3", 32000),
                      *skill_call("t2", "gate-a", "작업 이름"), body("gate-a", 1000), call("m4", 33000),
                      *skill_call("t3", "gate-b"), loaded_note("gate-b"), call("m5", 33100),
                      typed("gate-c"), body("gate-c", 1000), call("m6", 34000),          # 앞 사본이 아직 문맥에 있다
                      boundary("manual", 34000), typed("gate-c"), body("gate-c", 1000), call("m7", 20000)])
        r = self.rows()["s1"]["context"]["reloads"]
        by_skill = r.pop("by_skill")
        self.assertEqual(r, {"typed": 3, "tool": 1, "args": 1, "other": 0, "dup": 1, "dup_tokens": 900, "notes": 1})
        # 어느 스킬이 어떻게 다시 실렸나 — 받은 자료(2026-11-12)에서 다시 실린 본문 대부분이 「인자와 함께 부른 Skill」이었는데
        # 어느 스킬인지 몰라 원인을 찾을 수 없었다
        self.assertEqual(by_skill, {"gate-b": {"typed": 1}, "gate-c": {"tool": 1, "typed": 2, "dup": 1}, "gate-a": {"args": 1}})
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            self.assertIn("gate-a 1", f.read())

    def test_sources_are_weighted_by_residency_and_images_are_counted_apart(self):
        self.session([user("시작해"), call("m1", 30000),
                      assistant(tools=[("r1", "Read", {"file_path": "/w/a.py"})]), tool_result("r1", "y" * 1000),
                      call("m2", 31000),
                      assistant(tools=[("r2", "Read", {"file_path": "/w/a.png"})]), image_result("r2", 2),
                      call("m3", 32000),
                      assistant(tools=[("b1", "Bash", {"command": "ls"})]), tool_result("b1", "z" * 500),
                      call("m4", 33000), boundary("manual", 33000), call("m5", 9000)])
        c = self.rows()["s1"]["context"]
        s = c["sources"]
        # 응답 m1 뒤에 들어온 Read 결과는 m2·m3·m4 에 실리고 압축에서 끝난다(m5 에는 없다)
        self.assertEqual((s["tool:Read"], s["tool:Bash"], s["user"]), (1000 * 3, 500 * 1, 3 * 4))
        self.assertEqual(c["images"], {"count": 2, "resident": 2 * 2})
        self.assertNotIn("A" * 100, json.dumps(s))

    def test_pasted_images_are_counted_with_tool_images(self):
        image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "A" * 5000}}
        pasted = {"type": "user", "timestamp": "2026-10-23T10:00:00Z", "cwd": "/w/proj-a",
                  "message": {"content": [{"type": "text", "text": "이 화면"}, image]}}
        self.session([pasted, call("m1", 30000), call("m2", 31000)])
        self.assertEqual(self.rows()["s1"]["context"]["images"], {"count": 1, "resident": 2})

    def test_claude_code_versions_are_recorded(self):
        self.session([user("a", version="2.1.319"), call("m1", 30000), user("b", version="2.1.320"),
                      user("c", version="2.1.99")])
        self.assertEqual(self.rows()["s1"]["cc_versions"], ["2.1.99", "2.1.319", "2.1.320"])   # 글자순이 아니라 버전순

    def test_windows_skill_path_is_read_on_any_computer(self):
        """윈도 대화 기록을 이 서버에서 읽으면 `\\` 가 나뉘지 않아 경로 전체가 스킬 이름이 됐다(2026-11-10 실제 기록)."""
        win = {"type": "user", "isMeta": True, "timestamp": "2026-10-23T10:00:02Z",
               "message": {"content": [{"type": "text", "text": "Base directory for this skill: "
                                                                "d:\\Users\\u\\work\\proj\\.claude\\skills\\gate-b\n\n# 절차"}]}}
        self.session([user("시작"), call("m1", 30000), typed("gate-b"), win, call("m2", 34000)])
        c = self.rows()["s1"]["context"]
        self.assertEqual((list(c["skill_loads"]), c["reloads"]["typed"]), (["gate-b"], 1))

    def test_report_shows_the_new_columns_and_sections(self):
        self.session([user("시작"), call("m1", 30000), typed("gate-a"), body("gate-a", 2000), call("m2", 31000),
                      assistant(tools=[("r1", "Read", {"file_path": "/w/a.py"})]), tool_result("r1", "y" * 1000),
                      call("m3", 32000)])
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        md = open(os.path.join(out, "report.md"), encoding="utf-8").read()
        self.assertIn("| 압축(자동/수동) |", md)
        self.assertIn("## 문맥 출처", md)
        self.assertRegex(md, r"\| proj-a \| `s1` \|[^\n]*tool:Read \d+%")
        self.assertIn("## 스킬 다시 싣기", md)


def edit(tid, path):
    return [assistant(tools=[(tid, "Edit", {"file_path": path, "old_string": "a", "new_string": "b"})]), tool_result(tid)]


class TestEditTiming(ReportCase):
    """Gate A 승인 전 코드 편집 — 승인 전 편집을 막는 훅을 둘지는 이 수를 보고 정한다(2026-11-10, 외부 평가의 P0)."""

    def test_edits_before_approval_and_outside_the_cycle(self):
        self.session([user("작업하자"), *edit("e0", "/w/proj-a/src/early.py"),             # 회차 밖(Gate A 전)
                      typed("gate-a"), body("gate-a", 500), *edit("e1", "/w/proj-a/src/app.py"),   # 승인 전
                      *edit("e2", "/w/proj-a/CURRENT_SESSION.md"),                         # 계획 문서 — 코드 아님
                      *edit("e3", "C:\\w\\proj-a\\.claude\\settings.json"),       # 하네스 설정 — 코드 아님
                      user("Gate A 승인"), *edit("e4", "/w/proj-a/src/app.py"),            # 승인 뒤
                      *skill_call("t1", "gate-c"), body("gate-c", 300), *edit("e5", "/w/proj-a/src/b.ts"),
                      *skill_call("t2", "gate-e"), body("gate-e", 300), *edit("e6", "/w/proj-a/src/late.kt"),  # 회차 밖(Gate E 뒤)
                      typed("gate-a"), body("gate-a", 500), *skill_call("t3", "gate-c"), body("gate-c", 300),
                      *edit("e7", "/w/proj-a/src/c.py"),                                   # 다음 Gate 호출이 승인 표지
                      assistant(tools=[("b1", "Bash", {"command": "sed -i s/a/b/ src/d.py"})]), tool_result("b1")])
        self.assertEqual(self.rows()["s1"]["edits"],
                         {"code": 6, "pre_approval": 1, "pre_approval_cycles": 1, "pre_approval_outside": 0,
                          "prior_approval": 0, "prior_approval_cycles": 0, "outside_cycle": 2})

    def test_session_without_gates_counts_no_outside_edits(self):
        self.session([user("고쳐줘"), *edit("e1", "/w/proj-a/src/app.py")])
        self.assertEqual(self.rows()["s1"]["edits"], {"code": 1, "pre_approval": 0, "pre_approval_cycles": 0,
                                                      "pre_approval_outside": 0, "prior_approval": 0,
                                                      "prior_approval_cycles": 0, "outside_cycle": 0})

    def test_files_outside_the_project_are_counted_apart(self):
        """임시 스크립트·메시지 파일은 프로젝트 코드가 아니다 — 받은 자료(2026-11-12)에서 승인 전 편집이 17회차 중 14회차였는데
        경로가 없어 무엇을 고친 것인지 가를 수 없었다."""
        self.session([user("시작"), typed("gate-a"), body("gate-a", 500),
                      *edit("e1", "/tmp/fix_index.py"), *edit("e2", "C:\\Users\\u\\AppData\\Local\\Temp\\msg.py"),
                      *edit("e3", "src/app.py"), *edit("e4", "/w/proj-a/src/b.py"), *edit("e5", "/w/proj-ab/x.py")])
        e = self.rows()["s1"]["edits"]
        self.assertEqual((e["pre_approval"], e["pre_approval_cycles"], e["pre_approval_outside"]), (2, 1, 3))

    def test_report_has_the_edit_timing_section(self):
        self.session([user("시작"), call("m1", 30000), typed("gate-a"), body("gate-a", 500),
                      *edit("e1", "/w/proj-a/src/app.py"), call("m2", 31000)])
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("## 코드 편집 시점", md)
        self.assertIn("| proj-a | `s1` | 1 | 1 | 1 (1) | 0 (0) | 0 | 0 |", md)

    def timing(self, *events):
        self.session([user("시작"), *events])
        e = self.rows()["s1"]["edits"]
        return (e["pre_approval"], e["pre_approval_cycles"]), (e["prior_approval"], e["prior_approval_cycles"])

    def plan(self, tid, path="/w/proj-a/src/app.py"):
        """모델이 부른 Gate A 와 그 뒤의 코드 편집 한 번 — 승인 문구도 다음 Gate 호출도 없다."""
        return [*skill_call(tid, "gate-a"), body("gate-a", 500), *edit("e" + tid, path)]

    def test_lane_approval_typed_before_the_plan_is_counted_apart(self):
        """계획이 없을 때 친 「자율 레인 승인」은 앞으로의 계획에 대한 승인이다 — 실사용 1세션의 7회차가 「승인 전」으로 잡혔다(2026-12-14)."""
        self.assertEqual(self.timing(*skill_call("g", "gate-e"), body("gate-e", 300),
                                     user("내일 오전까지 자율 레인 승인할테니 계속 진행해라"), *self.plan("t1"),
                                     user("다음 작업 계속 진행해라"), *self.plan("t2")), ((0, 0), (2, 2)))

    def test_prior_lane_approval_ends_at_a_plan_approval_or_a_typed_gate_a(self):
        self.assertEqual(self.timing(user("자율레인 승인한다"), *self.plan("t1"), user("Gate A 승인"), *self.plan("t2")),
                         ((1, 1), (1, 1)))
        self.assertEqual(self.timing(user("자율 레인 승인한다"), typed("gate-a"), body("gate-a", 500),
                                     *edit("e1", "/w/proj-a/src/app.py")), ((1, 1), (0, 0)))

    def test_lane_approval_of_a_waiting_plan_covers_only_that_plan(self):
        """기다리는 계획에 준 승인은 그 계획 하나의 것이다(gate-a 승인 해석) — 다음 계획의 편집은 그대로 「승인 전」. 목표 Phase 가 있으면 반복이다."""
        self.assertEqual(self.timing(*self.plan("t0", "/w/proj-a/PLAN.md"), user("자율 레인 승인"), *self.plan("t1")),
                         ((1, 1), (0, 0)))
        self.assertEqual(self.timing(*self.plan("t0", "/w/proj-a/PLAN.md"), user("자율 레인 승인: Phase 3 까지"),
                                     *self.plan("t1")), ((0, 0), (1, 1)))

    def test_work_handed_over_until_a_time_is_not_a_lane_approval(self):
        """시각을 정해 맡긴 말은 레인 승인으로 세지 않고, 그 뒤 계획의 편집은 「앞선 승인」이다 (CONTINUOUS-RUN-1)."""
        for text in ("내일 오전 10시까지는 자율 레인 승인할테니 계속 진행해라", "내일 오전 10시까지 멈추지 말고 계속 진행해라"):
            self.assertEqual(self.timing(user(text), *self.plan("t1"), *self.plan("t2")), ((0, 0), (2, 2)), text)
            row = self.rows()["s1"]
            self.assertEqual((row["autonomous_approvals"], row["lane_loops"], row["lane_approvals"]), (0, 0, []), text)

    def test_approval_words_in_pasted_text_are_not_counted(self):
        self.session([user('이 글 봐라 <pasted_content id="7d6e">\n자율 레인 승인\n</pasted_content id="7d6e">')])
        self.assertEqual(self.rows()["s1"]["autonomous_approvals"], 0)

    def test_approval_count_matches_the_guard_without_spaces(self):
        """보고서의 승인 수와 가드가 켜지는 글은 같은 정규식이다."""
        self.session([user("자율레인 승인: Phase 2 까지"), user("자율 레인 승인"), user("자율 레인 확인")])
        row = self.rows()["s1"]
        self.assertEqual((row["autonomous_approvals"], row["lane_loops"]), (2, 1))

    def test_batch_approval_of_an_earlier_plan_does_not_carry_over(self):
        self.assertEqual(self.timing(*self.plan("t0", "/w/proj-a/PLAN.md"), user("C~E 일괄"), *self.plan("t1")),
                         ((1, 1), (0, 0)))

    def test_gate_call_answered_with_the_newer_note_is_seen(self):
        """압축 뒤 다시 부른 스킬은 「was loaded earlier …」 로 답한다 — 못 알아보면 Gate C 를 부른 회차가 「승인 전」이 된다(2026-12-14)."""
        self.assertEqual(self.timing(*skill_call("t1", "gate-a"), body("gate-a", 500), user("걔획대로 구현"),
                                     *skill_call("t2", "gate-c"), loaded_note("gate-c", NOTE_EARLIER),
                                     *edit("e1", "/w/proj-a/src/app.py")), ((0, 0), (0, 0)))


class TestFreshReviewHeads(ReportCase):
    """「알 수 없음」 회차의 첫 줄을 남긴다 — 노트북 실사용 4회 중 3회가 여기 들어갔다(2026-11-10)."""

    RUN, PROMPT, run_script = TestFreshReviewTraces.RUN, TestFreshReviewTraces.PROMPT, TestFreshReviewTraces.run_script

    def test_unknown_runs_keep_their_first_line_and_list_results_are_read_as_text(self):
        listed = tool_result("f2", [{"type": "text", "text": "발동 — R=6\n…"}])
        self.session(self.run_script("f1", "Python was not found; run without arguments to install")
                     + [assistant(tools=[("f2", "Bash", {"command": self.RUN})]), listed])
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual((f.get("unknown"), f.get("fired")), (1, 1))
        self.assertEqual(f["unknown_heads"], ["Python was not found; run without arguments to install"])
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        md = open(os.path.join(out, "report.md"), encoding="utf-8").read()
        self.assertIn("| 알 수 없음 |", md)
        self.assertIn("Python was not found", md)

    def test_verdict_line_is_found_after_other_commands_output(self):
        """한 명령에 다른 스크립트를 이어 붙이면 첫 줄은 그 스크립트의 출력이다 — 받은 자료(2026-11-12)의 「알 수 없음」 12건이
        「미발동 — 변경 파일 7개」(Gate B 판정기)·「ok」 같은 다른 명령의 첫 줄이었다. gate_b_trigger 도 「발동 —」로 시작한다."""
        chained = 'python3 hooks/gate_b_trigger.py CURRENT_SESSION.md; ' + self.RUN
        self.session([
            assistant(tools=[("f1", "Bash", {"command": chained})]),
            tool_result("f1", "미발동 — 변경 파일 7개, 해당 없음\n미실행 — 이해도 게이트 미발동 · R=0"),
            assistant(tools=[("f2", "Bash", {"command": chained})]),
            tool_result("f2", "발동 — 운영 DB\n발동 — R=6\nAgent 도구를 subagent_type \"Plan\" 으로 한 번 부른다."),
            assistant(tools=[("f3", "Bash", {"command": self.RUN + " > /tmp/fr.txt && echo ok"})]), tool_result("f3", "ok")])
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual((f.get("not_run"), f.get("fired"), f.get("unknown")), (1, 1, 1))
        self.assertEqual(f["unknown_heads"], ["ok"])

    def test_partial_output_of_a_fired_run_is_read_as_fired(self):
        """묶은 명령이 출력 일부만 보인 발동 — 이 서버 기록의 제품 프로젝트 「알 수 없음」 10건 중 9건(2026-11-22). 판정 줄 뒤를
        잘랐거나(Agent 줄 없음), 앞을 잘라 지시문만 남았다. Gate B 판정기 줄이나 다른 출력만 있으면 여전히 알 수 없다."""
        import fresh_review as fr
        shapes = {
            "a1": "미발동 — 변경 파일 5개, 해당 없음\n발동 — R=6",
            "a2": "ok\n발동 — 되돌리는 법: 운영 DB\n발동 — 이해도 게이트 발동(되돌리는 법: 운영 DB)",
            "a3": f"{fr.WAIT_LINE}\n-----\n" + fr.PROMPT.splitlines()[0].format(marker=fr.MARKER),
            "a4": "SESSION_INDEX.md:3\n## 지적\n" + next(ln for ln in fr.PROMPT.splitlines() if ln.startswith("- Major:")),
            "u1": "ok\n발동 — 운영 DB",                   # Gate B 판정기 줄(첫 줄 아님)만 — 검토 발동이 아니다
            "u2": "1: x",
        }
        events = []
        for tid, out in shapes.items():
            events += [assistant(tools=[(tid, "Bash", {"command": "python3 x.py && " + self.RUN + " | head -1"})]),
                       tool_result(tid, out)]
        self.session(events)
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual((f.get("fired"), f.get("unknown")), (4, 2))
        self.assertEqual(f["unknown_heads"], ["ok", "1: x"])

    def test_review_that_ran_without_a_record_is_flagged_even_if_no_run_was_recognised(self):
        self.session([assistant(tools=[("r1", "Agent", {"subagent_type": "Plan", "prompt": self.PROMPT})]),
                      tool_result("r1", "다시 쓴 계획")])
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            self.assertIn("없음(건너뜀?)", f.read())


class TestHookTexts(ReportCase):
    """FEEDBACK-DETAIL-1-a (2026-12-03) — 받은 요약에 수만 있어 원인을 못 본 것들: 엔진 훅 오류 21건의 글, 레인 가드 사유,
    「알 수 없음」 검토의 앞 줄·명령, 자율 승인마다 카드 판정까지 사람 입력 수."""

    WIN = "C:\\w\\proj-a"

    def error(self, command, stderr, tid=None):
        att = hook("hook_non_blocking_error", "PreToolUse:Edit", command=command, tid=tid)
        att["attachment"]["stderr"] = stderr
        return att

    def test_engine_hook_error_keeps_its_last_line_and_where_the_edited_file_was(self):
        trace = ("Traceback (most recent call last):\n  File \"C:\\Users\\someone\\lane-scope-guard.py\", line 296\n"
                 "ValueError: path is on mount 'D:', start on mount 'C:'")
        self.session([
            user("자율 레인 승인", cwd=self.WIN),
            assistant(tools=[("e1", "Edit", {"file_path": "D:\\notes\\memory\\a.md"})]), self.error(GUARD, trace, "e1"),
            assistant(tools=[("e2", "Edit", {"file_path": self.WIN + "\\src\\b.py"})]), self.error(GUARD, trace, "e2"),
            self.error('python "$CLAUDE_PROJECT_DIR/.claude/hooks/own_hook.py"', "secret client text")])
        r = self.rows()["s1"]
        self.assertEqual(r["hook_errors"], {"lane-scope-guard.py": {
            "heads": ["ValueError: path is on mount 'D:', start on mount 'C:'"], "places": {"다른 드라이브": 1, "안": 1}}})
        self.assertEqual(r["guards"]["own_hook.py"]["error"], 1)      # 다른 훅은 수만 — 글은 그 프로젝트의 것이다
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("### 엔진 훅 오류 글", md)
        self.assertIn("lane-scope-guard.py 2회 · 다른 드라이브 1, 안 1 — ValueError", md)
        self.assertNotIn("secret client text", md)

    def test_lane_guard_reasons_keep_the_problem_lines(self):
        stop = json.dumps({"continue": False, "stopReason": "[레인] 자율 레인 범위를 벗어나 Gate E 기록을 멈춥니다.\n"
                           "  - 계획 밖 파일 1개: src/x.py\n  - Gate D 기록 없음", "hookSpecificOutput": {
                               "hookEventName": "PreToolUse", "permissionDecision": "deny",
                               "permissionDecisionReason": "[레인] 자율 레인 범위를 벗어나 Gate E 기록을 멈춥니다.\n"
                               "  - 계획 밖 파일 1개: src/x.py\n  - Gate D 기록 없음"}}, ensure_ascii=False)
        self.session([user("자율 레인 승인"), hook("hook_success", "PreToolUse:Skill", command=GUARD, stdout=stop)])
        self.assertEqual(self.rows()["s1"]["lane_reasons"],
                         ["[레인] 자율 레인 범위를 벗어나 Gate E 기록을 멈춥니다. / - 계획 밖 파일 1개: src/x.py / - Gate D 기록 없음"])

    def test_project_guard_block_reasons_first_line_only(self):
        """GUARD-REASONS-1 — 엔진 밖 훅이 막은 사유의 첫 줄을 센다(반복 규칙을 스크립트로 올릴 후보). 엔진 훅의 차단·다른 훅의
        알림·실행 오류는 싣지 않는다."""
        own = 'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/heredoc_guard.py"'
        deny = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                  "permissionDecisionReason": "heredoc 안 역슬래시 금지\n대신 printf 를 쓴다"}},
                          ensure_ascii=False)
        long_reason = json.dumps({"decision": "block", "reason": "가" * 200}, ensure_ascii=False)
        stop = {"type": "system", "subtype": "stop_hook_summary", "hookInfos": [], "preventedContinuation": False,
                "hookErrors": ["[python3 /p/.claude/hooks/verify_gate.py]: 검증 안 된 문서 1개 — 보류 1/2회\n둘째 줄",
                               "[python3 /p/.claude/hooks/verify_gate.py]: 검증 안 된 문서 1개 — 보류 2/2회",
                               "[python3 /h/hooks/gate-e-sync-guard.py]: [GATE-E-SYNC] Gate D 기록 없이 ✅E (1/3)"]}
        self.session([user("일"),
                      hook("hook_success", "PreToolUse:Bash", command=own, stdout=deny, tid="b1"),
                      hook("hook_success", "PreToolUse:Bash", command=own, stdout=deny, tid="b2"),
                      hook("hook_success", "PostToolUse:Edit", command=own, stdout=long_reason),
                      hook("hook_system_message", "Stop", command=own, content="알림 글 — 싣지 않는다"),
                      hook("hook_non_blocking_error", "PreToolUse:Bash", command=own, content="오류 글 — 싣지 않는다"),
                      stop])
        reasons = self.rows()["s1"]["guard_reasons"]
        self.assertEqual(reasons["heredoc_guard.py"], [["heredoc 안 역슬래시 금지", 2], ["가" * 120, 1]])
        self.assertEqual(reasons["verify_gate.py"], [["검증 안 된 문서 1개 — 보류 n/n회", 2]])
        self.assertNotIn("gate-e-sync-guard.py", reasons)
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("### 프로젝트 가드 차단 사유", md)
        self.assertIn("heredoc_guard.py — heredoc 안 역슬래시 금지 · 1세션 2회", md)
        self.assertIn("verify_gate.py — 검증 안 된 문서 1개 — 보류 n/n회 · 1세션 2회", md)
        self.assertNotIn("알림 글 — 싣지 않는다", md)
        self.assertNotIn("오류 글 — 싣지 않는다", md)

    def test_reasons_that_differ_only_in_a_count_are_one_rule(self):
        """REPORT-COUNT-1 — 받은 기록에서 한 규칙이 「(1 work commit(s) …」부터 「(6 …」까지 여섯 줄이었다."""
        self.assertEqual(hr._same_rule("[V] not yet (3 work commit(s) since)"), "[V] not yet (n work commit(s) since)")
        for kept in ("R-12 위반", "exit 2", "[Errno 2] No such file", "Gate D (1차) 전", "(2) 둘째 규칙", "v1.30 (2026-12-08)"):
            self.assertEqual(hr._same_rule(kept), kept)
        old = {"project": "p", "session": "a" * 8, "guards": {},           # 옛 판이 나눠 보낸 행 — 한 세션은 한 번만 센다
               "guard_reasons": {"VAULT": [["[V] not yet (1 work commit(s) since)", 2], ["[V] not yet (2 work commit(s) since)", 1]]}}
        other = {**old, "session": "b" * 8, "guard_reasons": {"VAULT": [["[V] not yet (6 work commit(s) since)", 1]]}}
        lines = [l for l in hr._hook_text_lines([old, other]) if l.startswith("- ")]
        self.assertEqual(lines, ["- p VAULT — [V] not yet (n work commit(s) since) · 2세션 4회"])

    def test_prompts_between_an_approval_and_its_card_verdict(self):
        verdict = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/lane_card.py" verdict --repo . 승인'
        self.session([user("자율 레인 승인"), user("카드 보여줘"), user("승인"),
                      assistant(tools=[("v1", "Bash", {"command": verdict})]), tool_result("v1"),
                      user("다음은 자율 레인 승인 phase 2"), user("잠깐 멈춰")])
        self.assertEqual(self.rows()["s1"]["lane_approvals"], [
            {"prompts_after": 2, "verdict": True, "phase": False},
            {"prompts_after": 1, "verdict": False, "phase": True}])
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("자율 레인 승인 2회(사람 입력 수를 센 판) · 카드 판정까지 간 승인 1회 — 그 사이 사람 입력 중앙 2 · "
                      "3개 이상 1회(승인 줄 포함) · 판정 호출 없이 끝난 승인 1회", md)

    def test_unknown_review_keeps_line_count_and_command_shape_not_text(self):
        """명령·출력의 글은 싣지 않는다 — 이 서버 기록의 「알 수 없음」 하나는 sed 치환 문구에 스크립트 이름이 든 명령이었고, 출력은
        제품 코드 줄이었다(2026-12-03). 꼴로도 「실제로 불렀나, 이름만 들었나」는 가린다."""
        run = TestFreshReviewTraces.RUN + " | wc -l"
        mention = 'cd /w/proj-a && grep -n "fresh_review" x.md; sed -i "s/old/python3 hooks/fresh_review.py 고객명/" y.md'
        heredoc = "python3 - <<'EOF'\n고객명 = 1\nprint('python3 hooks/fresh_review.py')\nEOF\necho done"   # 본문 줄은 명령이 아니다
        self.session([assistant(tools=[("f1", "Bash", {"command": run})]), tool_result("f1", "18 /w/proj-a/x.md\n3\n4\n5"),
                      assistant(tools=[("f2", "Bash", {"command": mention})]), tool_result("f2", "82: 제품 코드 줄"),
                      assistant(tools=[("f3", "Bash", {"command": heredoc})]), tool_result("f3", "done")])
        f = self.rows()["s1"]["fresh_review"]
        self.assertEqual(f["unknown_more"], [
            {"lines": 4, "command": "python→fresh_review ; wc"},
            {"lines": 1, "command": "cd ; grep(fresh_review 언급) ; sed(fresh_review 언급)"},
            {"lines": 1, "command": "python3(fresh_review 언급) ; echo"}])
        self.assertNotIn("고객명", json.dumps(f["unknown_more"], ensure_ascii=False))

    def test_rows_without_the_new_fields_still_render(self):
        """옛 판이 보낸 행에는 칸이 없다 — 보고서가 깨지지 않는다."""
        self.session([user("일")])
        row = self.rows()["s1"]
        for key in ("hook_errors", "lane_reasons", "lane_approvals", "guard_reasons"):
            row.pop(key)
        self.assertEqual(hr._hook_text_lines([row]), [])

    def test_engine_hook_error_lines_show_the_session_dates_newest_first(self):
        """HOOK-ERR-DATE-1: 날짜 없는 줄은 이미 고친 오류를 지금 일로 읽게 했다 — 세션 기간을 싣고 최근 세션부터."""
        def row(session, first, last):
            return {"project": "p", "session": session, "first": first, "last": last,
                    "guards": {"lane-scope-guard.py": {"error": 1}},
                    "hook_errors": {"lane-scope-guard.py": {"heads": ["E"], "places": {"없음": 1}}}}
        lines = [l for l in hr._hook_text_lines([row("old00000", "2026-11-02T04:02:00Z", "2026-11-03T11:38:09Z"),
                                                 row("nodate00", "", ""),
                                                 row("new00000", "2026-11-05T07:19:03Z", "2026-11-08T23:46:12Z")])
                 if l.startswith("- ")]
        self.assertEqual([l.split("`")[1] for l in lines], ["new00000", "old00000", "nodate00"])
        self.assertIn("`new00000` 2026-11-05~2026-11-08 lane-scope-guard.py 1회", lines[0])
        self.assertIn("`nodate00` lane-scope-guard.py 1회", lines[2])

    def test_place_of_the_target_file(self):
        cases = [("/w/proj-a/x.py", "/w/proj-a", "안"), ("/etc/x", "/w/proj-a", "밖"), ("", "/w/p", "없음"),
                 ("D:\\a\\b.md", "C:\\w", "다른 드라이브"), ("C:\\w\\p\\a.md", "C:\\w\\p", "안"),
                 ("c:\\w\\p\\a.md", "C:\\w\\p", "안"), ("C:\\Users\\u\\.claude\\m.md", "C:\\w\\p", "밖"), ("a.py", "C:\\w", "안")]
        self.assertEqual([hr._place(p, c) for p, c, _ in cases], [want for _, _, want in cases])


def ledger_repo(base, cards, verdicts, commits):
    """카드 원장과 날짜를 정한 커밋이 있는 저장소 — commits: (날짜, 제목, 파일)."""
    repo = os.path.join(base, "repo")
    os.makedirs(os.path.join(repo, ".claude"))
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    git = lambda *a, **kw: subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True, env={**env, **kw})
    git("init", "-q")
    with open(os.path.join(repo, ".claude", "harness-answers.yml"), "w", encoding="utf-8") as f:
        f.write("archive_path: docs/archive  # 아카이브\n")
    git("add", "-A")
    git("commit", "-qm", "chore: 시작", GIT_AUTHOR_DATE="2026-10-01T10:00:00+09:00",
        GIT_COMMITTER_DATE="2026-10-01T10:00:00+09:00")
    for when, subject, name in commits:
        with open(os.path.join(repo, name), "a", encoding="utf-8") as f:
            f.write(subject + "\n")
        git("add", name)
        git("commit", "-qm", subject, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    os.makedirs(os.path.join(repo, "docs", "archive"))
    with open(os.path.join(repo, "docs", "archive", "lane-ledger.jsonl"), "w", encoding="utf-8") as f:
        for card in cards:
            f.write(json.dumps({"kind": "card", **card}, ensure_ascii=False) + "\n")
        for cid, verdict in verdicts:
            f.write(json.dumps({"kind": "verdict", "card_id": cid, "verdict": verdict}, ensure_ascii=False) + "\n")
    return repo


class TestLaneLedgers(ReportCase):
    """FEEDBACK-DETAIL-1-b (2026-12-03) — 사전 등록(2026-10-22)의 지표가 각 PC 의 원장과 git 에만 있었다. 원장 요약을 수로 싣는다."""

    NOW = __import__("datetime").datetime(2026, 12, 3, tzinfo=__import__("datetime").timezone.utc)
    CARDS = [{"card_id": "c1", "ts": "2026-11-01T10:00:00+09:00", "files": ["a.py"], "target": None},
             {"card_id": "c2", "ts": "2026-11-05T10:00:00+09:00", "files": ["b.py"], "target": 2},
             {"card_id": "c3", "ts": "2026-11-30T10:00:00+09:00", "files": ["a.py"], "target": None},
             {"card_id": "c4", "ts": "2026-11-10T10:00:00+09:00", "files": [], "target": None}]
    COMMITS = [("2026-11-01T11:00:00+09:00", "feat: 회차 커밋", "a.py"),           # c1 자신의 커밋 — 빼고 센다
               ("2026-11-03T10:00:00+09:00", "fix(a): 다시 고침", "a.py"),         # c1 후속 수정
               ("2026-11-05T11:00:00+09:00", "feat: 회차 커밋", "b.py"),           # c2 자신의 커밋
               ("2026-11-06T10:00:00+09:00", "revert: 되돌림", "b.py"),            # c2 후속 수정
               ("2026-11-20T10:00:00+09:00", "fix: 늦은 수정", "a.py"),            # c1 의 14일 밖, c3 보다 앞
               ("2026-11-30T11:00:00+09:00", "fix: 회차 커밋", "a.py")]            # c3 자신의 커밋

    def repo(self):
        return ledger_repo(tempfile.mkdtemp(dir=self.root), self.CARDS, [("c1", "승인"), ("c2", "심각")], self.COMMITS)

    def test_summary_counts_cards_verdicts_and_follow_ups_within_fourteen_days(self):
        s = hr.lane_ledger_summary(self.repo(), now=self.NOW)
        self.assertEqual(s, {"project": "repo", "cards": 4, "loop_cards": 1,
                             "verdicts": {"승인": 1, "심각": 1, "미판정": 2}, "follow_ups": {"fix": 1, "revert": 1},
                             "cards_with_follow_up": 2, "window_open": 1, "unread": 1,
                             "first": "2026-11-01", "last": "2026-11-30",
                             "times": ["2026-11-01T01:00:00Z", "2026-11-05T01:00:00Z", "2026-11-10T01:00:00Z", "2026-11-30T01:00:00Z"]})

    def test_summaries_follow_the_sessions_working_folders_once_per_repository(self):
        repo = self.repo()
        os.makedirs(os.path.join(repo, "sub"))
        rows = [{"cwd": repo}, {"cwd": os.path.join(repo, "sub")}, {"cwd": "/없는/폴더"}, {"cwd": ""}, {}]
        self.assertEqual([s["project"] for s in hr.lane_ledger_summaries(rows, now=self.NOW)], ["repo"])
        self.assertEqual(hr.lane_ledger_summaries([{"cwd": self.root}]), [])          # 원장이 없는 폴더

    def test_lane_predictions_count_cards_and_are_uncountable_without_summaries(self):
        log = os.path.join(self.root, "DECISION_LOG.md")    # 실제 파일은 판정이 적히면 대기 목록에서 빠진다
        with open(log, "w", encoding="utf-8") as f:
            f.write("### [2026-10-22] 사전 등록 — 자율 레인의 판정 지표·예측·중단 규칙 (첫 자율 과제 전에 커밋)\n- **결과**:\n")
        summary = hr.lane_ledger_summary(self.repo(), now=self.NOW)
        title = lambda progress: next(p for p in progress if p["title"].startswith("사전 등록 — 자율 레인의"))
        with_cards = title(hr.prediction_progress(log, [], ledgers=[summary, {**summary, "cards": 3, "times": summary["times"][:3]}]))
        self.assertEqual((with_cards["countable"], with_cards["count"], with_cards["target"]), (True, 7, 20))
        self.assertEqual(title(hr.prediction_progress(log, []))["countable"], False)   # 옛 판의 받은 요약

    def released(self):
        """카드로 세는 결정 하나와 그것이 실린 1.30.1(12-08) — git 이 없는 폴더라 CHANGELOG 날짜로 판을 찾는다."""
        log, changelog = (os.path.join(self.root, n) for n in ("DECISION_LOG.md", "CHANGELOG.md"))
        with open(log, "w", encoding="utf-8") as f:
            f.write("### [2026-12-08] 레인 범위 가드는 기준 커밋보다 먼저 있던 파일을 뺀다\n- **결과**:\n")
        with open(changelog, "w", encoding="utf-8") as f:
            f.write("# Changelog\n\n## [1.31.0] - 2026-12-09\n\n## [1.30.1] - 2026-12-08\n\n## [1.29.0] - 2026-12-03\n")
        return log, changelog

    def test_cards_made_before_the_release_do_not_bring_the_check_point(self):
        """REPORT-COUNT-1 — 12-08·09 에 낸 변경 넷이 그 전 카드까지 센 150장으로 「때가 됐다」고 나왔다(2026-12-14)."""
        log, changelog = self.released()
        times = ["2026-11-25T01:00:00Z", "2026-12-08T09:59:59Z", "2026-12-08T10:00:00Z", "2026-12-10T00:00:00Z"]
        summary = {"project": "p", "cards": 4, "first": "2026-11-25", "last": "2026-12-10", "times": times}
        count = lambda **kw: [(p["count"], p["undated"]) for p in hr.prediction_progress(
            log, [], changelog=changelog, ledgers=[{**summary, **kw}])][0]
        # 그 판을 건너뛰고 더 새 판을 깔았으면 그때부터다. 그 판 이상을 본 적이 없는 PC 의 카드는 세지 않는다
        self.assertEqual(count(versions_seen={"1.29.0": "2026-12-03T00:00:00Z", "1.31.0": "2026-12-08T10:00:00Z",
                                              "1.32.0": "2026-12-09T10:00:00Z"}), (2, 0))
        self.assertEqual(count(versions_seen={"1.29.0": "2026-12-03T00:00:00Z"}), (0, 0))
        self.assertEqual(count(), (3, 0))                                # 이 PC 의 보고서 — 판 시각이 없어 결정일부터
        self.assertEqual(count(cards=5), (3, 1))                         # 시각을 못 읽은 카드 1장

    def test_cards_without_times_are_shown_as_unknown_not_as_zero(self):
        """시각을 보내지 않는 옛 판의 요약 — 모르는 수를 숨기면 「아직 카드가 없다」로 읽힌다."""
        log, changelog = self.released()
        seen = {"versions_seen": {"1.30.1": "2026-12-08T16:35:17Z"}}
        ledgers = [{"project": "걸침", "cards": 123, "first": "2026-11-25", "last": "2026-12-09", **seen},
                   {"project": "모두 뒤", "cards": 7, "first": "2026-12-10", "last": "2026-12-12", **seen},
                   {"project": "모두 앞", "cards": 5, "first": "2026-11-25", "last": "2026-12-06", **seen},
                   {"project": "첫날이 다음 날(지역 날짜)", "cards": 2, "first": "2026-12-09", "last": "2026-12-12", **seen}]
        progress = hr.prediction_progress(log, [], changelog=changelog, ledgers=ledgers)
        self.assertEqual([(p["count"], p["undated"]) for p in progress], [(7, 125)])
        md = hr.render({"sessions": [], "bad_lines": 0, "failed_sessions": []}, progress, "받은 기록", "", ledgers=ledgers)
        self.assertIn("| 7 (+시각 모름 최대 125) | 10 |", md)
        self.assertIn("카드 시각을 보내지 않은 옛 판의 카드는", md)

    def test_local_report_reads_the_ledger_of_its_own_sessions(self):
        repo = self.repo()
        self.session([user("자율 레인 승인", cwd=repo)])
        out = os.path.join(self.root, "out")
        hr.main(["--projects-dir", self.root, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("## 자율 레인 카드 (프로젝트 원장 요약)", md)
        self.assertRegex(md, r"\| 이 PC \| repo \| 4\(1\) \| 1 \| 0 \| 1 \| 2 \| 1·1\(2\) \| \d \| 1 \| 2026-11-01~2026-11-30 \|")
        self.assertIn("합계 카드 4 · 「심각」 1 · 후속 수정이 있던 카드 2", md)

    def test_local_ledger_prediction_counts_cards_after_this_pc_saw_the_release(self):
        """로컬 원장 요약에도 이 PC 의 `versions_seen` 을 단다 — 판 시각이 없으면 결정일부터 세어 설치 전 카드가 들었다
        (REPORT-LOCAL-SEGMENT-1). 카드: 11-01 · 11-05 · 11-10 · 11-30, 결정 11-02 가 실린 1.21.0 을 처음 본 것은 11-08."""
        repo = self.repo()
        self.session([user("자율 레인 승인", cwd=repo)])
        aux = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, aux, True)
        log = os.path.join(aux, "DECISION_LOG.md")
        with open(log, "w", encoding="utf-8") as f:
            f.write("### [2026-11-02] 사전 등록 — 자율 레인의 판정 지표·예측·중단 규칙 (첫 자율 과제 전에 커밋)\n- **결과**:\n")
        with open(os.path.join(aux, "CHANGELOG.md"), "w", encoding="utf-8") as f:
            f.write("# Changelog\n\n## [1.21.0] - 2026-11-02\n\n## [1.20.0] - 2026-11-01\n")

        def count():
            out = os.path.join(aux, "out")
            with contextlib.redirect_stdout(io.StringIO()):
                hr.main(["--projects-dir", self.root, "--out", out, "--decision-log", log])
            with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
                return int(re.search(r"\| 2026-11-02 \| 사전 등록 — 자율 레인의[^|]*\| (\d+) \| 20 \|", f.read()).group(1))

        self.assertEqual(count(), 3)                             # 상태 파일이 없으면 결정일(11-02)부터
        home = os.path.join(aux, "feedback")
        os.makedirs(home)
        with open(os.path.join(home, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"versions_seen": {"1.20.0": "2026-10-01T00:00:00Z", "1.21.0": "2026-11-08T00:00:00Z"}}, f)
        with mock.patch.dict(os.environ, {"HARNESS_FEEDBACK_HOME": home}):
            self.assertEqual(count(), 2)                         # 11-08 뒤 카드(11-10 · 11-30)만


_TEST_PROCESS = os.getpid()
REAL_MIN_BYTES = hr.PARALLEL_MIN_BYTES


def kill_group(proc):
    """시험이 실패해도 띄운 프로세스를 남기지 않는다."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()
    proc.stdout.close()


def _read_or_die(path):
    """자식에서만 죽는 읽기 — 메모리 부족으로 죽은 자식을 흉내 낸다. 부모가 하나씩 다시 읽을 때는 정상이다."""
    if os.getpid() != _TEST_PROCESS:
        os._exit(9)
    return hr._read_one(path)


def _segments_or_die(job):
    """임시 사본을 만든 채 죽는 자식 — 자식의 정리 코드는 돌지 않는다."""
    if os.getpid() != _TEST_PROCESS:
        tempfile.mkdtemp(prefix="harness-segment-", dir=job[3])
        os._exit(9)
    return hr._segments_one(job)


class TestParallelRead(ReportCase):
    """대화 기록을 나눠 읽어도 하나씩 읽은 것과 같다 (REPORT-PAR-1, 2026-12-26 — 기록 397개를 하나씩 읽느라 127초가 걸렸다)."""
    SEEN = {"1.20.0": "2026-11-01T00:00:00Z", "1.21.0": "2026-11-11T06:06:08Z"}

    def setUp(self):
        super().setUp()
        for i in range(6):
            self.session([user("시작", ts="2026-11-09T01:00:00Z"), {**gate("a"), "timestamp": "2026-11-09T01:00:01Z"}]
                         + [user(f"일 {n}", ts="2026-11-10T01:00:00Z") for n in range(40 * (i % 3))]
                         + ["{깨진 줄", user("뒤", ts="2026-11-12T07:00:00Z"), {**gate("e"), "timestamp": "2026-11-12T07:00:01Z"}],
                         sid=f"s{i}", project=f"-w-p{i % 2}")
        self.tmp = tempfile.mkdtemp()                # 임시 사본이 남는지 보려고 이 시험의 임시 폴더를 따로 둔다
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for patch in (mock.patch.object(hr, "PARALLEL_MIN_BYTES", 0), mock.patch.object(hr, "PARALLEL_WORKERS", 3),
                      mock.patch.object(tempfile, "tempdir", self.tmp)):
            patch.start()
            self.addCleanup(patch.stop)

    def read(self, parallel):
        data = hr.collect(self.root, parallel=parallel)
        extra = hr.local_version_rows(data["sessions"], self.root, self.SEEN, parallel=parallel)
        return json.dumps([data, extra], ensure_ascii=False)

    def pools(self):
        import concurrent.futures
        return mock.patch.object(concurrent.futures, "ProcessPoolExecutor", wraps=concurrent.futures.ProcessPoolExecutor)

    def test_same_rows_in_the_same_order(self):
        one_by_one = self.read(False)
        with self.pools() as pool:
            self.assertEqual(self.read(True), one_by_one)
        self.assertEqual(pool.call_count, 2, "나눠 읽는 길을 지나지 않았다")
        data, extra = json.loads(one_by_one)
        self.assertEqual((len(data["sessions"]), data["bad_lines"], len(extra)), (6, 6, 6))
        self.assertEqual(os.listdir(self.tmp), [])

    def test_one_unreadable_session_fails_alone(self):
        os.mkdir(os.path.join(self.root, "-w-p0", "dir.jsonl"))      # 여는 순간 OSError — 프로세스 고장과 같은 종류의 오류다
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            data = hr.collect(self.root, parallel=True)
        self.assertEqual((len(data["sessions"]), len(data["failed_sessions"])), (6, 1))
        self.assertEqual(err.getvalue(), "", "기록 하나 때문에 전부 다시 읽었다")
        self.assertEqual(data, hr.collect(self.root))

    def test_dead_worker_falls_back_and_leaves_no_copy(self):
        one_by_one, err = self.read(False), io.StringIO()
        real_read, real_seg = hr._read_one, hr._segments_one
        swap, real_map = {real_read: _read_or_die, real_seg: _segments_or_die}, hr._map_files
        with mock.patch.object(hr, "_map_files", lambda fn, *a, **k: real_map(swap[fn], *a, **k)), \
                contextlib.redirect_stderr(err):
            self.assertEqual(self.read(True), one_by_one)
        self.assertEqual(err.getvalue().count("하나씩 다시 읽는다"), 2)
        self.assertEqual(os.listdir(self.tmp), [])

    def test_spawned_workers_give_the_same_rows(self):
        """윈도의 시작 방식 — 자식이 모듈을 처음부터 다시 불러온다."""
        paths = sorted(glob.glob(os.path.join(self.root, "*", "*.jsonl")))
        self.assertEqual(hr._map_files(hr._read_one, paths, paths, start="spawn"), [hr._read_one(p) for p in paths])

    def test_small_input_starts_no_process(self):
        with mock.patch.object(hr, "PARALLEL_MIN_BYTES", 10 ** 9), self.pools() as pool:
            self.read(True)
        pool.assert_not_called()

    def test_other_callers_read_one_by_one(self):
        """응답 끝에 도는 사용 기록 전송은 인자 없이 부른다 — 사용자가 일하는 동안 CPU 를 한꺼번에 쓰지 않는다."""
        with self.pools() as pool:
            data = hr.collect(self.root)
            hr.local_version_rows(data["sessions"], self.root, self.SEEN)
        pool.assert_not_called()

    def test_segment_copies_stay_inside_the_parents_folder(self):
        """갑자기 죽은 자식은 자기 사본을 지우지 못한다 — 부모가 폴더째 지우려면 사본이 모두 그 안에 있어야 한다."""
        data = hr.collect(self.root)
        with mock.patch.object(tempfile, "mkdtemp", wraps=tempfile.mkdtemp) as made:
            hr.local_version_rows(data["sessions"], self.root, self.SEEN)
        parents = {c.kwargs.get("dir") for c in made.call_args_list if c.kwargs["prefix"] == "harness-segment-"}
        self.assertEqual([os.path.basename(p or "")[:17] for p in parents], ["harness-segments-"])

    @unittest.skipUnless(hasattr(os, "mkfifo") and hr.PARALLEL_WORKERS > 1, "mkfifo 가 없거나 CPU 가 적어 나눠 읽지 않는다")
    def test_no_child_outlives_a_killed_parent(self):
        """`timeout` 은 부모에게만 SIGTERM 을 보낸다. 자식도 부모의 표준 출력을 쥐고 있어, 그것이 닫혀야 모두 끝난 것이다."""
        fifo = os.path.join(self.root, "-w-p0", "wait.jsonl")        # 이것을 연 자식은 시험이 놓아줄 때까지 멈춰 있다
        os.mkfifo(fifo)
        with open(os.path.join(self.root, "-w-p0", "big.jsonl"), "wb") as f:
            f.truncate(REAL_MIN_BYTES)                               # 나눠 읽는 문턱을 넘긴다(빈 자리라 디스크를 쓰지 않는다)
        env = {**os.environ, "TMPDIR": self.tmp, "HOME": self.root, "HARNESS_FEEDBACK_HOME": self.root}
        for sig, code in ((signal.SIGTERM, 143), (signal.SIGKILL, -signal.SIGKILL)):
            with self.subTest(sig.name):
                proc = subprocess.Popen([sys.executable, hr.__file__, "--projects-dir", self.root, "--out", self.tmp],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                                        start_new_session=True)
                self.addCleanup(kill_group, proc)
                with open(self.wait_for_reader(fifo), "wb"):
                    proc.send_signal(sig)
                    out, _ = proc.communicate(timeout=10)
                self.assertEqual((proc.returncode, out), (code, b""))

    def wait_for_reader(self, fifo):
        """자식이 `fifo` 를 읽으려고 열 때까지 기다린다 → 쓰는 쪽 fd."""
        until = time.monotonic() + 20
        while time.monotonic() < until:
            with contextlib.suppress(OSError):                       # 읽는 쪽이 아직 없다
                return os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
            time.sleep(0.01)
        self.fail("기록을 읽는 자식이 나오지 않았다")


class TestVersionSegments(ReportCase):
    """갱신 전에 연 대화를 갱신 뒤에도 이어 쓰면, 갱신 뒤 부분만 따로 센 행을 만든다 (2026-11-12 — 받은 자료의 하네스 대화 둘이
    11-09 에 열려 11-12 까지 이어져, 세션 시작 버전으로 거르는 예측표가 갱신 뒤 사건을 모두 0 으로 셌다)."""

    def test_segment_counts_only_what_happened_after_the_version_was_installed(self):
        self.session([user("시작", ts="2026-11-09T01:00:00Z"), {**gate("a"), "timestamp": "2026-11-09T01:00:01Z"},
                      {**gate("b"), "timestamp": "2026-11-09T01:00:02Z"},
                      user("뒤", ts="2026-11-11T07:00:00Z"),
                      {**gate("a"), "timestamp": "2026-11-11T07:00:01Z"}, {**gate("e"), "timestamp": "2026-11-11T07:00:02Z"}])
        full = self.rows()["s1"]
        path = os.path.join(self.root, "-w-proj-a", "s1.jsonl")
        segs = hr.version_segments(path, full, {"1.18.0": "2026-11-01T00:00:00Z", "1.21.0": "2026-11-11T06:06:08Z",
                                                "1.22.0": "2026-11-20T00:00:00Z"})
        self.assertEqual([s["segment"] for s in segs], ["1.21.0"])           # 시작 전·마지막 활동 뒤 버전은 만들지 않는다
        self.assertEqual((full["gates"], segs[0]["gates"]), ("a b a e", "a e"))
        self.assertEqual((segs[0]["session"], segs[0]["first"][:16]), ("s1", "2026-11-11T07:00"))

    def test_predictions_use_the_segment_and_tables_do_not_double_count(self):
        log = os.path.join(self.root, "DECISION_LOG.md")
        with open(log, "w", encoding="utf-8") as f:
            f.write("### [2026-11-10] 훅이 막은 Skill 호출은 Gate 순서에 넣지 않는다\n- **결과**:\n")
        changelog = os.path.join(self.root, "CHANGELOG.md")
        with open(changelog, "w", encoding="utf-8") as f:
            f.write("# Changelog\n\n## [1.21.0] - 2026-11-11\n\n## [1.20.0] - 2026-11-10\n\n## [1.19.0] - 2026-11-10\n")
        rows = [{"session": "long", "last": "2026-11-12T00:00:00Z", "blocked_gate_calls": 5, "engine_at_start": None},
                {"session": "long", "segment": "1.21.0", "last": "2026-11-12T00:00:00Z", "blocked_gate_calls": 2,
                 "engine_at_start": "1.21.0"},
                {"session": "long", "segment": "1.20.0", "last": "2026-11-12T00:00:00Z", "blocked_gate_calls": 3,
                 "engine_at_start": "1.20.0"},
                {"session": "new", "last": "2026-11-12T00:00:00Z", "blocked_gate_calls": 1, "engine_at_start": "1.21.0"}]
        p = hr.prediction_progress(log, rows, changelog=changelog)[0]
        self.assertEqual(p["count"], 4)              # 이 결정은 1.19.0 에 실렸다 → long 의 1.20.0 구간(3) + new(1)

    def test_received_segments_survive_deduplication_and_stay_out_of_the_tables(self):
        self.session([user("시작"), gate("a")])
        row = self.rows()["s1"]
        path = os.path.join(self.root, "in.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({**row, "engine_at_start": None}) + "\n")
            f.write(json.dumps({**row, "segment": "1.21.0", "engine_at_start": "1.21.0"}) + "\n")
        data = hr.load_sessions([path])
        self.assertEqual(sorted(str(r.get("segment")) for r in data["sessions"]), ["1.21.0", "None"])
        md = hr.render(data, None, "x", "")
        self.assertIn("세션 1개", md)
        alone = hr.render({**data, "sessions": [r for r in data["sessions"] if not r.get("segment")]}, None, "x", "")
        self.assertEqual(md.count("`s1`"), alone.count("`s1`"))       # 부분 행은 어느 표에도 다시 나오지 않는다


class TestLocalVersionRows(ReportCase):
    """이 PC 의 대화 기록으로 만드는 보고서도 사용 요약 상태 파일의 `versions_seen` 으로 판 설치 뒤만 예측에 센다
    (REPORT-LOCAL-SEGMENT-1, 2026-12-19 — 판 정보가 없어 설치 전 오경고 8건이 TAMPER-ANNOT-1 의 수로 들었다)."""

    PATTERN_A = ("Pattern A", "@Disabled annotation introduced")

    def setUp(self):
        super().setUp()
        self.aux = tempfile.mkdtemp()                            # 대화 기록 폴더 밖 — 출력의 sessions.jsonl 을 대화로 읽지 않게
        self.addCleanup(shutil.rmtree, self.aux, True)

    def warn(self, ts):
        return {**hook("hook_system_message", "Stop", "", content=tamper_warning(self.PATTERN_A)), "timestamp": ts}

    def state(self, data):
        home = os.path.join(self.aux, "feedback")
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(home, "state.json"), "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return mock.patch.dict(os.environ, {"HARNESS_FEEDBACK_HOME": home})

    def report(self, *extra):
        """TAMPER-ANNOT-1 제목의 결정(12-18)과 그것이 실린 2.0.0 — git 이 없는 폴더라 CHANGELOG 날짜로 판을 찾는다."""
        docs = os.path.join(self.aux, "docs")
        os.makedirs(docs, exist_ok=True)
        log = os.path.join(docs, "DECISION_LOG.md")
        with open(log, "w", encoding="utf-8") as f:
            f.write("### [2026-12-18] 시험 변조 가드는 어노테이션 자리의 `@Disabled` 만 잡는다 (TAMPER-ANNOT-1)\n- **결과**:\n")
        with open(os.path.join(docs, "CHANGELOG.md"), "w", encoding="utf-8") as f:
            f.write("# Changelog\n\n## [2.0.0] - 2026-12-18\n\n## [1.40.3] - 2026-12-17\n")
        out = os.path.join(self.aux, "out")
        with contextlib.redirect_stdout(io.StringIO()):
            hr.main(["--out", out, "--decision-log", log, *(extra or ("--projects-dir", self.root)), "--since", "2026-12-01"])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            md = f.read()
        with open(os.path.join(out, "sessions.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        m = re.search(r"\| 2026-12-18 \| 시험 변조 가드는 [^|]*\| (\d+) \| 10 \|", md)
        return int(m.group(1)), md, rows, out

    def sessions(self):
        # s1 — 상태 기록 뒤(1.40.3 을 깐 뒤) 시작, 도중에 2.0.0 을 봤다: 경고 하나는 그 전, 하나는 그 뒤
        self.session([user("시작", ts="2026-12-18T01:00:00Z"), self.warn("2026-12-18T05:00:00Z"),
                      user("뒤", ts="2026-12-18T07:00:00Z"), self.warn("2026-12-18T07:00:05Z")], sid="s1")
        # s2 — 이 PC 가 판을 기록하기 전에 시작: 판을 몰라 결정일로 센다(받은 기록처럼 버리지 않는다)
        self.session([user("옛", ts="2026-12-16T23:00:00Z"), self.warn("2026-12-18T00:20:00Z")], project="-w-proj-b", sid="s2")

    SEEN = {"versions_seen": {"1.40.3": "2026-12-17T00:00:00Z", "2.0.0": "2026-12-18T06:45:00Z"}}

    def test_local_report_counts_only_after_this_pc_saw_the_release(self):
        self.sessions()
        self.assertEqual(self.report()[0], 3)                    # 상태 파일이 없으면 지금처럼 결정일 뒤 세션 전체
        with self.state(self.SEEN):
            count, md, rows, out = self.report()
        self.assertEqual(count, 2)                               # s1 의 2.0.0 뒤 부분 1 + s2(결정일) 1
        self.assertIn("이 PC 의 보고서면 결정일 뒤 활동했는지로 센다", md)
        by = {(r["session"], r.get("segment")): r for r in rows}
        self.assertEqual(set(by), {("s1", None), ("s1", "2.0.0"), ("s2", None)})
        self.assertEqual((by[("s1", None)]["engine_at_start"], by[("s1", "2.0.0")]["engine_at_start"]), ("1.40.3", "2.0.0"))
        self.assertNotIn("engine_at_start", by[("s2", None)])    # 값이 None 인 키를 달면 결정일 경로를 벗어나 빠진다
        # 이 sessions.jsonl 을 다른 곳에서 `--sessions` 로 읽어도 세션 예측은 같다
        copy = os.path.join(self.aux, "copy.jsonl")
        shutil.copy(os.path.join(out, "sessions.jsonl"), copy)
        self.assertEqual(self.report("--sessions", copy)[0], 2)

    def test_broken_state_reads_as_no_state(self):
        self.sessions()
        for broken in ("{not json", {"versions_seen": ["1.40.3"]}, ["versions_seen"]):
            with self.state(broken):
                self.assertEqual(hr.feedback_versions_seen(), {})
                count, _, rows, _ = self.report()
            self.assertEqual(count, 3)
            self.assertFalse(any("engine_at_start" in r or r.get("segment") for r in rows))
        with self.state(self.SEEN):                              # 환경 변수는 부를 때 읽는다 — 들여온 뒤 바꿔도 닿는다
            self.assertEqual(hr.feedback_versions_seen(), self.SEEN["versions_seen"])


class TestVaultPredictions(unittest.TestCase):
    """볼트 예측 두 건은 발췌가 들어간 하네스 세션을 센다 — 옛 판의 행에는 맥락 칸이 없고 실행 시간만 있다(VAULT-COUNT-1)."""

    ROWS = {"새 행": ({"context": 2, "fired": 2, "ms_median": 90, "ms_max": 90}, "a c d e", 1),
            "시간만 있는 옛 행": ({"ms_median": 90, "ms_max": 90}, "a", 1),
            "오류가 난 옛 행": ({"error": 1, "ms_median": 90, "ms_max": 90}, "a", 0),
            "오류가 한 번 난 새 행": ({"context": 1, "fired": 1, "error": 1, "ms_median": 90, "ms_max": 90}, "a", 1),
            "Gate 가 없는 세션": ({"context": 1, "fired": 1, "ms_median": 90, "ms_max": 90}, "", 0),
            "볼트 훅이 없는 세션": (None, "a c", 0)}

    def test_both_predictions_count_harness_sessions_with_an_excerpt(self):
        rows = {label: {"gates": gates, "guards": {"lane-scope-guard.py": {"fired": 1, "ms_median": 5, "ms_max": 5},
                                                   **({"vault-context.py": guard} if guard else {})}}
                for label, (guard, gates, _) in self.ROWS.items()}
        for head in ("옵시디언 볼트 발췌를 하네스 세션 시작 훅으로", "볼트 읽기 스킬과 Gate A 「볼트 참조」"):
            count = next(m[1] for m in hr.METRICS if m[0] == head)
            for label, (_, _, expected) in self.ROWS.items():
                with self.subTest(f"{head} — {label}"):
                    self.assertEqual(count([rows[label]]), expected)
            self.assertEqual(count(list(rows.values())), 3)
            self.assertEqual(count([]), 0)


class TestPredictionsAfterTheUpdate(ReportCase):
    """갱신 시각이 기록된 PC 의 세션은 그 결정이 든 릴리스 뒤에 시작한 세션만 센다 — 결정일로 세면 갱신 전 세션이 섞인다."""

    def test_rows_with_an_engine_version_are_counted_only_after_the_release(self):
        log = os.path.join(self.root, "DECISION_LOG.md")
        with open(log, "w", encoding="utf-8") as f:
            f.write("### [2026-11-11] 훅이 막은 Skill 호출은 Gate 순서에 넣지 않는다\n- **결과**:\n")
        changelog = os.path.join(self.root, "CHANGELOG.md")
        with open(changelog, "w", encoding="utf-8") as f:
            f.write("# Changelog\n\n## [Unreleased]\n\n## [1.19.0] - 2026-11-11\n\n## [1.18.0] - 2026-11-10\n")
        rows = [{"last": "2026-11-12T00:00:00Z", "blocked_gate_calls": 1, "engine_at_start": v}
                for v in ("1.18.0", "1.19.0", "1.20.1", None)]
        rows.append({"last": "2026-11-12T00:00:00Z", "blocked_gate_calls": 1})        # 갱신 시각이 없는 곳(이 서버)
        p = hr.prediction_progress(log, rows, changelog=changelog)[0]
        self.assertEqual(p["count"], 3)

    def test_feedback_metric_says_what_it_counts(self):
        source = next(m[3] for m in hr.METRICS if m[0].startswith("작업 PC 의 사용 기록 요약을"))
        self.assertIn("결정일 뒤", source)

    def test_direction_metric_counts_only_records_with_the_direction_field(self):
        """FRESH-DIRECTION-1: 갱신 전 PC 의 옛 기록 줄이 섞여도 방향 칸이 있는 기록만 센다."""
        count = next(m for m in hr.METRICS if m[0].startswith("새 문맥 검토자가 계획이 풀려는 문제를"))[1]
        rows = [{"fresh_review": {"records": ["지적 3 · 고침 2(내용 1) · 올림 1 · 반박 0",
                                              "지적 4 · 고침 3(내용 2) · 올림 1 · 반박 0 · 방향 2(고침 1 · 올림 1)"]}},
                {"fresh_review": {"records": ["지적 1 · 고침 1(내용 0) · 올림 0 · 반박 0 · 방향 0(고침 0 · 올림 0)",
                                              "실패 — 검토자가 빈 답을 냈다"]}},
                {"gates": "a"}]
        self.assertEqual(count(rows), 2)


class TestRepeatedSends(ReportCase):
    """노트북은 보낼 때마다 최근 30일 전체를 보낸다 — 받는 쪽은 같은 세션을 한 번만 센다(2026-11-10)."""

    def test_same_session_from_two_sends_keeps_the_latest_row(self):
        paths = []
        for i, (last, prompts) in enumerate((("2026-11-01T10:00:00Z", 1), ("2026-11-03T10:00:00Z", 5))):
            path = os.path.join(self.root, f"send{i}.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"session": "s1", "last": last, "user_prompts": prompts}) + "\n")
                f.write(json.dumps({"session": f"only{i}", "last": last, "user_prompts": 0}) + "\n")
            paths.append(path)
        rows = {r["session"]: r for r in hr.load_sessions(list(reversed(paths)))["sessions"]}
        self.assertEqual(sorted(rows), ["only0", "only1", "s1"])
        self.assertEqual(rows["s1"]["user_prompts"], 5)


class TestFutureTimestamps(ReportCase):
    """시각이 틀린 줄 하나로 마지막 활동이 2126년인 행이 받은 보고서 표 맨 위에 나왔다(2026-12-09 받은 기록, FUTURE-TS-1)."""

    def test_a_line_dated_after_tomorrow_does_not_set_the_session_period(self):
        self.session([user("시작", ts="2026-11-26T06:24:11Z"), user("둘째", ts="2126-11-26T07:41:58Z"),
                      user("끝", ts="2026-11-26T11:17:57Z")])
        r = self.rows()["s1"]
        self.assertEqual((r["first"], r["last"]), ("2026-11-26T06:24:11Z", "2026-11-26T11:17:57Z"))
        self.assertEqual(r["future_timestamps"], 1)
        self.assertEqual(r["user_prompts"], 3)                  # 시각만 틀렸을 뿐 그 줄의 일은 센다

    def test_a_line_from_today_still_sets_the_last_activity(self):
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.session([user("시작", ts="2026-11-26T06:24:11Z"), user("방금", ts=now)])
        r = self.rows()["s1"]
        self.assertEqual(r["last"], now)
        self.assertEqual(r["future_timestamps"], 0)

    def test_received_rows_dated_after_tomorrow_lose_to_the_real_row_or_are_dropped(self):
        paths = []
        sends = ([{"session": "s1", "first": "2026-11-26T06:24:11Z", "last": "2026-11-26T11:17:57Z", "user_prompts": 25}],
                 [{"session": "s1", "first": "2026-11-26T06:24:11Z", "last": "2126-11-26T07:41:58Z", "user_prompts": 25},
                  {"session": "s1", "segment": "1.29.0", "first": "2126-11-26T07:41:58Z", "last": "2126-11-26T07:41:58Z",
                   "user_prompts": 0},
                  {"session": "s2", "first": "2026-11-27T01:00:00Z", "last": "2126-11-27T02:00:00Z", "user_prompts": 1}])
        for i, rows in enumerate(sends):
            path = os.path.join(self.root, f"send{i}.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in rows)
            paths.append(path)
        got = hr.load_sessions(paths)["sessions"]
        self.assertEqual(sorted((r["session"], r.get("segment"), r["last"]) for r in got),
                         [("s1", None, "2026-11-26T11:17:57Z"),
                          ("s2", None, "2026-11-27T01:00:00Z")])     # 정상 행이 없으면 시작 시각을 마지막 활동으로


class TestLessonTraces(ReportCase):
    """교훈 조회·재발(2026-11-18) — Gate D 에서도 교훈을 꺼낼지 정할 기준선. 재발이 어느 교훈인지는 그 PC 의 교훈 파일로 찾고,
    행에는 수만 남긴다."""

    TOPICS = "docs/rules/error_topics/runtime_env.md"
    FILE = ("# 실행 환경\n\n## [2026-10-20] S-1 — pkill -f 가 내 셸까지 죽였다\n- **적용 조건**: 서버를 끄고 다시 켤 때\n"
            "- **근거**: S-1 Gate C exit 144\n- **재발**: [2026-10-23] S-9 Gate D — pkill 다시 exit 144\n\n"
            "## [2026-10-21] S-2 — 화면 시험 도우미가 두 번 누른다\n- **적용 조건**: b\n"
            "- **재발**: [2026-10-23] S-9 Gate D — 두 번째 교훈의 재발\n")

    def setUp(self):
        super().setUp()
        self.proj = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.proj, True)
        os.makedirs(os.path.join(self.proj, "docs", "rules", "error_topics"))
        with open(os.path.join(self.proj, self.TOPICS), "w", encoding="utf-8") as f:
            f.write(self.FILE)

    def start(self):
        return user("시작", cwd=self.proj)

    @staticmethod
    def lookup_text(*entries):
        lines = ["### 과거 교훈 조회 결과 (lessons_lookup.py 가 생성 — 사실 기록)", "- 조회 범위: 저장소 1곳 · 항목 2건"]
        for date, title in entries:
            lines += [f"- [{date}] {title}  (runtime_env.md, 일치 점수 10.0, 재발 기록 1회)", "  - 적용 조건: x"]
        return "\n".join(lines)

    def gate_a_body(self, *entries):
        """gate-a 스킬 본문 — 조회는 스킬이 렌더링될 때 돌아 본문 안에 들어 있다."""
        text = "Base directory for this skill: /x/skills/gate-a\n\n# Gate A Procedure\n" + self.lookup_text(*entries)
        return [gate("a"), {"type": "user", "timestamp": "2026-10-23T10:00:00Z", "cwd": self.proj,
                            "message": {"content": [{"type": "text", "text": text}]}}]

    def query(self, tid, *entries):
        return [assistant(tools=[(tid, "Bash", {"command": 'python3 /x/skills/gate-a/lessons_lookup.py . --query "서버 끄기"'})]),
                tool_result(tid, self.lookup_text(*entries))]

    def shell(self, tid, command):
        return assistant(tools=[(tid, "Bash", {"command": command})])

    S1 = ("2026-10-20", "S-1 — pkill -f 가 내 셸까지 죽였다")
    S2 = ("2026-10-21", "S-2 — 화면 시험 도우미가 두 번 누른다")

    def test_lookups_are_counted_per_gate(self):
        """손으로 부른 조회는 대개 머리를 떼고 본다 — 이 서버 77회 중 54회가 `| grep "^- \\["` 꼴이었다(2026-11-18)."""
        piped = [assistant(tools=[("q2", "Bash", {"command": 'L=$(python3 .claude/skills/gate-a/lessons_lookup.py "$PWD" '
                                                            '--query "화면 시험" 2>&1 | grep -E "^- \\[" | head -2); echo "$L"'})]),
                 tool_result("q2", self.lookup_text(self.S2).split("\n", 2)[2])]
        other = [assistant(tools=[("o1", "Bash", {"command": "sed -n 1,5p CURRENT_SESSION.md"})]),
                 tool_result("o1", "- [2026-10-22] S-3 — 조회가 아닌 글  (인용)")]
        self.session([self.start(), *self.gate_a_body(self.S1), gate("d"), *self.query("q1", self.S1, self.S2),
                      *piped, *other])
        lessons = self.rows()["s1"]["lessons"]
        self.assertEqual(lessons["lookups"], {"a": 1, "d": 2})
        self.assertEqual(lessons["shown"], 2)                       # S-1 은 두 번, S-2 도 두 번 — 조회 아닌 명령의 줄은 아니다

    def test_recurrence_is_linked_to_its_lesson_through_the_file(self):
        """실제 재발 쓰기 6건은 모두 셸 스크립트가 자리 문자열 뒤에 끼운 것이었다(2026-11-18 서버 대화)."""
        recur_s1 = (f"cd {self.proj} && python3 - <<'EOF'\np='{self.TOPICS}'; s=open(p).read()\n"
                    "a='- **근거**: S-1 Gate C exit 144'\n"
                    "s=s.replace(a, a + \"\\n- **재발**: [2026-10-23] S-9 Gate D — pkill 다시 exit 144\")\nopen(p,'w').write(s)\nEOF")
        recur_s2 = assistant(tools=[("w2", "Edit", {"file_path": os.path.join(self.proj, self.TOPICS), "old_string": "- **적용 조건**: b",
                                                     "new_string": "- **적용 조건**: b\n- **재발**: [2026-10-23] S-9 Gate D — 두 번째 교훈의 재발"})])
        missing = ("python3 - <<'EOF'\nopen('docs/rules/error_topics/gone.md','a').write(\"\\n- **재발**: [2026-10-23] S-9 — 없는 파일\")\nEOF")
        self.session([self.start(), *self.gate_a_body(self.S1), gate("d"),
                      self.shell("w1", recur_s1), recur_s2, self.shell("w3", missing)])
        lessons = self.rows()["s1"]["lessons"]
        self.assertEqual(lessons["recur"], 3)
        self.assertEqual(lessons["recur_shown"], {"a": 1})          # S-1 만 앞서 Gate A 조회로 보였다
        self.assertEqual(lessons["recur_unresolved"], 1)

    def test_existing_lines_are_not_new_recurrences(self):
        line = "- **재발**: [2026-10-23] S-9 Gate D — pkill 다시 exit 144"
        rewrite = assistant(tools=[("w1", "Edit", {"file_path": os.path.join(self.proj, self.TOPICS),
                                                    "old_string": line, "new_string": line + " (보충)"})])
        old_date = assistant(tools=[("w2", "Write", {"file_path": os.path.join(self.proj, "docs/rules/error_topics/old.md"),
                                                      "content": "## [2026-09-01] S-0 — 옛 교훈\n- **재발**: [2026-09-02] S-0b — 옛 재발\n"})])
        twice = (f"python3 - <<'EOF'\nopen('{self.TOPICS}','a').write(\"\\n- **재발**: [2026-10-23] S-9 Gate D — 두 번째 교훈의 재발\")\nEOF")
        grep = self.shell("g1", f'grep -n "- **재발**: [2026-10-23] S-7 — 읽기만" {self.TOPICS}')
        self.session([self.start(), rewrite, old_date, self.shell("w3", twice), self.shell("w4", twice), grep])
        lessons = self.rows()["s1"]["lessons"]
        self.assertEqual(lessons["recur"], 1)
        self.assertEqual(lessons["recur_unresolved"], 0)

    def test_new_lessons_need_a_condition_field(self):
        """스크립트가 자리를 찾으려 인용한 옛 제목은 새 교훈이 아니다(실제 대화의 꼴)."""
        new = assistant(tools=[("w1", "Edit", {"file_path": os.path.join(self.proj, self.TOPICS), "old_string": "# 실행 환경\n",
                                                "new_string": "# 실행 환경\n\n## [2026-10-23] S-9 — 새 교훈\n- **적용 조건**: c\n"})])
        anchor = ("python3 - <<'EOF'\np='docs/rules/error_topics/runtime_env.md'; s=open(p).read()\n"
                  "i=s.index(\"## [2026-10-23] S-8 — 자리만 찾은 옛 제목\")\nopen(p,'w').write(s)\nEOF")
        self.session([self.start(), new, self.shell("w2", anchor)])
        self.assertEqual(self.rows()["s1"]["lessons"]["new"], 1)

    def test_engine_candidate_reasons_come_from_new_lessons_only(self):
        """ENGINE-CAND-1-a-1 — 이 서버 기록에서 「범위: 엔진 후보:」 줄을 쓴 도구 호출 13건 중 11건이 Bash(heredoc · 파이썬 문자열)였고,
        3건은 이미 있던 항목을 고친 것(범위 줄만 바꾼 Edit · 범위 줄을 자리 문자열로 쓴 스크립트)이었다(2026-12-15).
        heredoc 의 앞 두 항목은 뒤 항목과 날짜가 다르고, 둘째는 「엔진 후보」 뒤에 콜론이 없다 — 같은 날짜·「프로젝트 (…)」 꼴뿐이면
        항목을 다음 제목에서 자르지 않거나 콜론 조건을 빼도 시험이 통과했다(ENGINE-CAND-1-a-1 Gate D 변이 A·B·E, FIX-B)."""
        topics = os.path.join(self.proj, self.TOPICS)
        edit = assistant(tools=[("w1", "Edit", {"file_path": topics, "old_string": "# 실행 환경\n", "new_string":
                                                "# 실행 환경\n\n## [2026-10-23] S-9 — 새 교훈\n- **적용 조건**: c\n"
                                                "- **범위**: 엔진 후보: Edit 로 쓴 이유\n"})])
        heredoc = (f"cat >> {self.TOPICS} <<'EOF'\n\n## [2026-10-24] S-9 — 둘째\n- **적용 조건**: d\n"
                   "- **범위**: 프로젝트 (엔진 후보 아님 — 이 저장소의 시험 도구)\n\n"
                   "## [2026-10-24] S-9 — 콜론 없는 아님\n- **적용 조건**: d2\n- **범위**: 엔진 후보 아님 — 다른 PC 에는 없는 도구\n\n"
                   "## [2026-10-23] S-9 — 셋째\n- **적용 조건**: e\n- **범위**: 엔진 후보: heredoc 마지막 항목의 이유\nEOF")
        script = ("python3 - <<'EOF'\np='docs/rules/error_topics/testing.md'; s=open(p).read()\n"
                  "s += \"\\n## [2026-10-24] S-9 — 넷째\\n- **적용 조건**: f\\n- **범위**: 엔진 후보: 문자열 안의 이유\\n\"\n"
                  "open(p,'w').write(s)\nEOF")
        rescope = assistant(tools=[("w4", "Edit", {"file_path": topics, "old_string": "- **적용 조건**: b\n",
                                                   "new_string": "- **적용 조건**: b\n- **범위**: 엔진 후보: 고쳐 쓴 이유\n"})])
        anchor = ("python3 - <<'EOF'\np='docs/rules/error_topics/runtime_env.md'; s=open(p).read()\n"
                  "a='- **범위**: 엔진 후보: 자리만 찾은 이유'\ns=s.replace(a, a + ' (보충)')\nopen(p,'w').write(s)\nEOF")
        old_day = assistant(tools=[("w6", "Write", {"file_path": os.path.join(self.proj, "docs/rules/error_topics/old.md"),
                                                     "content": "## [2026-10-01] S-0 — 옛 날짜\n- **적용 조건**: g\n"
                                                                "- **범위**: 엔진 후보: 기간 밖 이유\n"})])
        self.session([self.start(), edit, self.shell("w2", heredoc), self.shell("w3", script), rescope,
                      self.shell("w5", anchor), old_day])
        row = self.rows()["s1"]
        self.assertEqual(row["engine_candidates"], [["2026-10-23", "Edit 로 쓴 이유"], ["2026-10-23", "heredoc 마지막 항목의 이유"],
                                                    ["2026-10-24", "문자열 안의 이유"]])
        self.assertEqual(row["lessons"]["new"], 5)                  # 새 교훈 수는 그대로 — 「엔진 후보」가 아닌 항목도 센다

    def test_engine_candidates_reach_the_report_once(self):
        """같은 항목을 다시 써도, 다른 대화가 같은 항목을 실어도 보고서에는 한 번 — 받는 폴더에는 같은 세션이 보낼 때마다 다시 온다."""
        write = lambda tid: assistant(tools=[(tid, "Edit", {
            "file_path": os.path.join(self.proj, self.TOPICS), "old_string": "# 실행 환경\n",
            "new_string": "# 실행 환경\n\n## [2026-10-23] S-9 — 새 교훈\n- **적용 조건**: c\n- **범위**: 엔진 후보: 두 번 쓴 이유\n"})])

        def printed():
            out, buf = tempfile.mkdtemp(), io.StringIO()
            self.addCleanup(shutil.rmtree, out, True)
            with contextlib.redirect_stdout(buf):
                hr.main(["--projects-dir", self.root, "--out", out])
            return buf.getvalue(), open(os.path.join(out, "report.md"), encoding="utf-8").read()

        self.session([self.start()], sid="s0")
        shown, md = printed()
        self.assertNotIn("엔진 후보 교훈", shown)                   # 없으면 화면 줄도 절도 없다
        self.assertNotIn("### 엔진 후보 교훈", md)
        self.session([self.start(), write("w1"), write("w2")])
        self.session([self.start(), write("w3")], sid="s2")
        self.assertEqual(self.rows()["s1"]["engine_candidates"], [["2026-10-23", "두 번 쓴 이유"]])
        shown, md = printed()
        self.assertIn("엔진 후보 교훈 1건", shown)
        self.assertIn("### 엔진 후보 교훈", md)
        self.assertRegex(md, r"\n- 2026-10-23 \S+ — 두 번 쓴 이유\n")
        self.assertEqual(md.count("두 번 쓴 이유"), 1)
        segment = {"session": "s1", "project": "p", "segment": "1.37.0", "engine_candidates": [["2026-10-23", "부분 행"]]}
        self.assertEqual(hr.engine_candidates([segment]), [])          # 버전별 부분 행은 예측에만 쓴다

    LEDGER ='python3 "${CLAUDE_PLUGIN_ROOT}/hooks/session_ledger.py" append --base abc --model m'

    def test_cycles_left_without_a_ledger_row(self):
        """원장은 Gate E 에서 쓰인다 — Gate E 를 스킬 없이 이어 해 원장을 쓴 회차는 빠진 것이 아니다(이 서버 5건 중 2건, 2026-11-18)."""
        ledger = lambda tid: self.shell(tid, self.LEDGER)
        self.session([self.start(), gate("a"), gate("d"), gate("a"),       # 원장 없이 새 Gate A — 1
                      gate("d"), ledger("l1"), gate("a"),                  # 스킬 없이 Gate E 를 하고 원장을 씀 — 0
                      gate("d"), gate("b"),                                # 계획을 바로 써 Gate B 부터 연 새 회차 — 1
                      gate("d"), gate("e"), ledger("l2"), gate("a"),       # 0
                      gate("d")])                                          # 진행 중인 마지막 회차 — 세지 않는다
        self.session([self.start(), gate("a"), gate("d"), gate("a"), gate("d")], sid="s2")   # 원장을 쓰지 않는 옛 설정
        rows = self.rows()
        self.assertEqual((rows["s1"]["d_without_ledger"], rows["s2"]["d_without_ledger"]), (2, None))
        self.assertEqual(rows["s2"]["lessons"], {"lookups": {}, "shown": 0, "new": 0, "recur": 0, "recur_shown": {},
                                                 "recur_unresolved": 0})
        md = hr.render(hr.collect(self.root), None, self.root, None)
        self.assertRegex(md, r"\| a d a d a d b d e a d \| 없음 \| 0 \| 2 \|")      # 상태 줄을 쓰지 않은 대화 — 문서 Gate 없음
        self.assertRegex(md, r"\| a d a d \| 없음 \| 0 \| — \|")
        self.assertNotIn("## 교훈 조회·재발", md)                     # 교훈 흔적이 없는 행은 표에 넣지 않는다

    def test_field_holds_counts_only(self):
        self.session([self.start(), *self.gate_a_body(self.S1)])
        lessons = self.rows()["s1"]["lessons"]
        flat = [v for v in lessons.values() if not isinstance(v, dict)] + [v for d in lessons.values() if isinstance(d, dict)
                                                                           for v in d.values()]
        self.assertTrue(all(isinstance(v, int) for v in flat))
        self.assertTrue(all(len(k) == 1 for d in (lessons["lookups"], lessons["recur_shown"]) for k in d))
        md = hr.render(hr.collect(self.root), None, self.root, None)
        self.assertIn("## 교훈 조회·재발", md)
        self.assertNotIn("pkill", md)                               # 교훈 제목은 보고서에도 나오지 않는다


class TestWrittenGates(ReportCase):
    """Gate 스킬을 부르지 않고 이어 한 회차도 세션 문서의 「현재 상태」 줄은 남는다 — 갱신 뒤 대화에서 입력 19회 중 스킬은
    1회였고, 실제 Gate D 7회를 스킬 순서는 2회로 셌다(2026-11-19)."""

    DOC = "/w/proj-a/CURRENT_SESSION.md"

    def edit(self, tid, state):
        return assistant(tools=[(tid, "Edit", {"file_path": self.DOC, "old_string": "x", "new_string": f"> **현재 상태**: {state}"})])

    def shell(self, tid, command):
        return assistant(tools=[(tid, "Bash", {"command": command})])

    def replace(self, tid, old, new):
        """실제 기록의 꼴 — 옛 값과 새 값이 한 명령에 함께 든다."""
        return self.shell(tid, f"python3 - <<'E'\np='CURRENT_SESSION.md'; s=open(p,encoding='utf-8').read()\n"
                               f"s=s.replace('> **현재 상태**: {old}','> **현재 상태**: {new}',1)\nopen(p,'w').write(s)\nE")

    def test_status_writes_make_a_gate_order(self):
        self.session([user("시작"), self.edit("w1", "A (승인 대기)"), self.replace("w2", "A (승인 대기)", "C (확인 대기)"),
                      self.replace("w3", "C (확인 대기)", "C (확인 대기)"),          # 같은 값은 한 번
                      assistant(tools=[("w4", "Write", {"file_path": self.DOC, "content": "> **현재 상태**: **D (확인 대기)**\n"})]),
                      self.edit("w5", "✅E 완료 (2026-11-19)")])
        row = self.rows()["s1"]
        self.assertEqual((row["gates"], row["gates_written"]), ("", "a c d e"))

    def test_other_files_and_reads_are_not_states(self):
        self.session([user("시작"),
                      assistant(tools=[("w1", "Write", {"file_path": "/w/proj-a/docs/archive/ARCHIVE_x.md",
                                                         "content": "> **현재 상태**: D (확인 대기)\n"})]),
                      self.shell("g1", 'grep -n "**현재 상태**: D" CURRENT_SESSION.md'),          # 읽기만 한 명령
                      self.shell("c1", "cp CURRENT_SESSION.md docs/archive/ARCHIVE_y.md")])
        self.assertEqual(self.rows()["s1"]["gates_written"], "")

    def test_ledger_gap_and_lookup_gate_follow_the_document(self):
        ledger = self.shell("l1", 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/session_ledger.py" append --base abc --model m')
        lookup = [self.shell("q1", 'python3 .claude/skills/gate-a/lessons_lookup.py "$PWD" --query "x" | grep "^- \\["'),
                  tool_result("q1", "- [2026-10-20] S-1 — 교훈  (testing.md, 일치 점수 9.0, 재발 기록 0회)")]
        self.session([user("시작"), self.edit("w1", "A (승인 대기)"), self.edit("w2", "D (확인 대기)"), *lookup,
                      self.edit("w3", "A (승인 대기)"),                              # 원장 없이 새 회차 — 1
                      self.edit("w4", "D (확인 대기)"), ledger, self.edit("w5", "✅E 완료"), self.edit("w6", "A (승인 대기)")])
        row = self.rows()["s1"]
        self.assertEqual(row["d_without_ledger"], 1)
        self.assertEqual(row["lessons"]["lookups"], {"d": 1})

    def test_progress_uses_the_larger_order_and_table_shows_both(self):
        count = next(m for m in hr.METRICS if m[0].startswith("Gate D 교훈 조회를"))[1]
        rows = [{"gates": "a d", "gates_written": "a d a d a d", "lessons": {}},
                {"gates": "a d a d", "gates_written": "a d", "lessons": {}},
                {"gates": "d d d"}]                                               # 교훈 칸이 없는 옛 행은 세지 않는다
        self.assertEqual(count(rows), 5)
        self.session([user("시작"), gate("a"), self.edit("w1", "A (승인 대기)"), self.edit("w2", "D (확인 대기)")])
        data = hr.collect(self.root)
        self.assertRegex(hr.render(data, None, self.root, None), r"\| a \| a d \| 0 \| — \|")
        del data["sessions"][0]["gates_written"]                                  # 옛 엔진이 보낸 행
        self.assertRegex(hr.render(data, None, self.root, None), r"\| a \| — \| 0 \|")



def queued(text, kind="human"):
    """모델이 일하는 도중 들어온 글 — `attachment` 줄의 `queued_command`(LANE-LOOP-1-b 실측 꼴, test_lane_scope_guard 와 같음)."""
    if kind == "human":
        body = {"prompt": [{"type": "text", "text": text}], "commandMode": "prompt",
                "origin": {"kind": "human"}, "humanTurn": True}
    else:
        body = {"prompt": text, "commandMode": "task-notification" if kind == "task-notification" else "prompt",
                "origin": {"kind": kind}}
    return {"type": "attachment", "timestamp": "2026-10-23T10:00:01Z", "attachment": {"type": "queued_command", **body}}


def bash(tid, command):
    return assistant(tools=[(tid, "Bash", {"command": command})])


CARD = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/lane_card.py" card --run --target 2'
NEXT = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/lane_card.py" next --target 2'


class TestLaneLoop(ReportCase):
    """자율 레인 반복을 센다 — 목표가 있는 승인, 사이클(`card --target`), 사이클 끝 판정(`next`) (LANE-LOOP-1-d)."""

    def test_loop_approval_cycles_and_verdicts(self):
        self.session([
            user("자율 레인 승인: Phase 2 까지"),
            bash("c1", CARD), tool_result("c1", "## 자율 레인 검토 카드 …"),
            bash("n1", NEXT), tool_result("n1", "반복 판정: 계속 — Phase 2 까지 완료 기준 2/3 · 사이클 1/10"),
            bash("c2", CARD), tool_result("c2", "## 자율 레인 검토 카드 …"),
            bash("n2", NEXT), tool_result("n2", "반복 판정: 목표 도달 — Phase 2 까지 완료 기준 3/3 · 사이클 2/10"),
        ])
        r = self.rows()["s1"]
        self.assertEqual((r["lane_loops"], r["autonomous_approvals"], r["lane_cycles"]), (1, 1, 2))
        self.assertEqual(dict(r["lane_verdicts"]), {"계속": 1, "목표 도달": 1})

    def test_approval_without_a_target_is_not_a_loop(self):
        self.session([user("자율 레인 승인"), bash("c1", 'python3 lane_card.py card --run')])
        r = self.rows()["s1"]
        self.assertEqual((r["lane_loops"], r["autonomous_approvals"], r["lane_cycles"]), (0, 1, 0))

    def test_prompts_typed_while_the_model_works_are_user_input(self):
        self.session([
            user("계획 세워라"),
            queued("대조 검증 해달라"),                                   # 사람이 작업 도중 친 글
            queued("자율 레인 승인: Phase 3 까지"),
            queued("<task-notification><task-id>x</task-id></task-notification>", "task-notification"),
            queued("하위 에이전트 보고", "peer"),
        ])
        r = self.rows()["s1"]
        self.assertEqual((r["user_prompts"], r["cross_check_requests"]), (3, 1))
        self.assertEqual((r["autonomous_approvals"], r["lane_loops"]), (1, 1))

    def test_verdict_text_counts_only_from_a_next_call(self):
        self.session([
            bash("r1", "cat skills/SKILL_DETAIL.md"), tool_result("r1", "예: 반복 판정: 계속 — …"),   # 문서 출력
            assistant(tools=[("r2", "Read", {"file_path": "/w/x.md"})]), tool_result("r2", "반복 판정: 멈춤 — …"),
        ])
        r = self.rows()["s1"]
        self.assertEqual(sum(r["lane_verdicts"].values()), 0)

    def test_loop_entries_in_the_decision_log_are_countable(self):
        log = os.path.join(os.path.dirname(HERE), "DECISION_LOG.md")
        loop = [(d, t) for d, t in hr.pending_entries(log) if "LANE-LOOP-1" in t]
        self.assertGreaterEqual(len(loop), 3)
        self.session([user("자율 레인 승인: Phase 2 까지", ts="2026-11-25T10:00:00Z"), bash("c1", CARD)])   # 결정일 뒤의 행
        data = hr.collect(self.root)
        old = dict(data["sessions"][0], session="s-old")
        for key in ("lane_loops", "lane_cycles", "lane_verdicts"):    # 새 칸이 없는 옛 행(다른 PC)
            old.pop(key)
        data["sessions"].append(old)
        progress = {p["title"]: p for p in hr.prediction_progress(log, data["sessions"])}
        for _, title in loop:
            p = progress[title]
            self.assertTrue(p["countable"], f"「미등록」 또는 셀 수 없음: {title}")
            self.assertEqual(p["count"], 1, title)                       # 새 행 1 + 옛 행 0

    def test_report_head_line_only_when_a_loop_ran(self):
        self.session([user("계획 세워라")])
        data = hr.collect(self.root)
        self.assertNotIn("자율 레인 반복", hr.render(data, None, self.root, None))
        self.session([user("자율 레인 승인: Phase 2 까지"), bash("c1", CARD), bash("n1", NEXT),
                      tool_result("n1", "반복 판정: 멈춤 — 막힘")], sid="s2")
        md = hr.render(hr.collect(self.root), None, self.root, None)
        self.assertIn("자율 레인 반복: 승인 1 · 사이클 1 · 판정 계속 0 · 목표 도달 0 · 상한 도달 0 · 멈춤 1", md)

    def test_command_text_inside_a_heredoc_is_not_a_cycle(self):
        """시험 파일을 쓰는 heredoc 안의 명령 글은 실행이 아니다(LANE-LOOP-1-d Gate D, 이 서버 기록 1건)."""
        self.session([
            bash("h1", "cat >> t.py <<'EOF'\nCARD = '" + CARD + "'\nEOF"), tool_result("h1", ""),
            bash("c1", CARD), tool_result("c1", "## 자율 레인 검토 카드 …"),
        ])
        self.assertEqual(self.rows()["s1"]["lane_cycles"], 1)

    def test_a_card_call_that_errored_is_not_a_cycle(self):
        """권한이 거절된 복합 명령은 돌지 않았다 — 실사용(LANE-LOOP-1-d)에서 카드 1장이 사이클 2로 세어졌다."""
        denied = "This Bash command contains multiple operations. The following part requires approval: sed -i …"
        self.session([
            bash("c1", "sed -i 's/- \\[ \\]/- [x]/' PLAN.md && " + CARD), tool_result("c1", denied, error=True),
            bash("c2", CARD), tool_result("c2", "## 자율 레인 검토 카드 …"),
        ])
        self.assertEqual(self.rows()["s1"]["lane_cycles"], 1)


LEDGER_CALL = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/session_ledger.py" append --base abc --model m'


def ledger_out(found, sid="S-1"):
    return f"세션 원장 기록: {sid} · 레인 검토 · 파일 2·10줄 · 사람 지적 {found}건"


class TestLedgerFindings(ReportCase):
    """Gate E 원장 출력의 「사람 지적 N건」을 행에 싣는다 — 지적 수가 각 PC 의 원장 파일에만 있어 2026-10-22 결정의 뒤 절
    (「대조 검증」 회차에서 지적 0 비율)을 받은 기록으로 판정하지 못했다(CHECKPOINT-JUDGE-3, REPORT-LEDGER-FINDINGS-1)."""

    def test_lines_findings_and_cross_checked_cycles(self):
        self.session([
            user("대조 검증 해라"), bash("l1", LEDGER_CALL), tool_result("l1", ledger_out(2)),        # 대조 뒤 지적 2
            user("다음 작업"), bash("l2", LEDGER_CALL), tool_result("l2", ledger_out(0)),            # 요청 없이 0
            queued("대조 검증 해달라"), bash("l3", LEDGER_CALL),                                      # 작업 도중 친 요청 뒤 0
            tool_result("l3", ledger_out(0, "S-3") + " · 깃발: 기준 커밋 없음 — 변경 수치를 세지 않음"),
        ])
        self.assertEqual(self.rows()["s1"]["ledger"], {"lines": 3, "findings": 2, "cross_lines": 2, "cross_zero": 1})

    def test_failed_calls_and_other_commands_are_not_ledger_lines(self):
        fail = "세션 원장을 남길 곳이 없습니다 — .claude/harness-answers.yml 에 archive_path 가 필요합니다."
        self.session([
            user("대조 검증 해라"), bash("l1", LEDGER_CALL), tool_result("l1", fail, error=True),     # 줄이 아니고 요청은 남는다
            bash("c1", "cat docs/archive/ARCHIVE_x.md"), tool_result("c1", ledger_out(5)),           # 원장 호출이 아닌 명령의 출력
            bash("l2", LEDGER_CALL), tool_result("l2", ledger_out(1)),
        ])
        self.session([user("계획 세워라")], sid="s2")
        rows = self.rows()
        self.assertEqual(rows["s1"]["ledger"], {"lines": 1, "findings": 1, "cross_lines": 1, "cross_zero": 0})
        self.assertEqual(rows["s2"]["ledger"], {"lines": 0, "findings": 0, "cross_lines": 0, "cross_zero": 0})
        self.assertTrue(all(type(v) is int for v in rows["s1"]["ledger"].values()))   # 수만 — 지적 글은 싣지 않는다

    def test_reads_the_line_the_ledger_script_really_prints(self):
        """문구가 바뀌면 오류 없이 0 이 나와 「지적 0건」으로 보인다 — 원장 스크립트를 실제로 돌린 출력으로 맞댄다."""
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo, True)
        subprocess.run(["git", "init", "-q", repo], check=True, capture_output=True, stdin=subprocess.DEVNULL)
        answers = os.path.join(repo, ".claude", "harness-answers.yml")
        os.makedirs(os.path.dirname(answers))
        with open(os.path.join(repo, "CURRENT_SESSION.md"), "w", encoding="utf-8") as f:
            f.write("> **세션 ID**: T-LEDGER-OUT\n")

        def run(answers_text):
            with open(answers, "w", encoding="utf-8") as f:
                f.write(answers_text)
            return subprocess.run([sys.executable, os.path.join(HERE, "session_ledger.py"), "append", "--repo", repo,
                                   "--finding", "수 틀림", "--finding", "파일 빠짐"], capture_output=True, text=True,
                                  encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdin=subprocess.DEVNULL)

        failed, ok = run("project: t\n"), run('archive_path: "docs/archive"\n')
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.session([user("대조 검증 해라"),
                      bash("l1", LEDGER_CALL), tool_result("l1", failed.stdout + failed.stderr, error=True),
                      bash("l2", LEDGER_CALL), tool_result("l2", ok.stdout)])
        self.assertEqual(self.rows()["s1"]["ledger"], {"lines": 1, "findings": 2, "cross_lines": 1, "cross_zero": 0})
        self.assertEqual(self.rows()["s1"]["ledger_cycles"], [[None, None, 2, "검토", 1]])   # 기준 커밋 없음 → 변경 수치 없음

    def test_cycle_sizes_lanes_and_human_inputs(self):
        """원장 줄마다 회차 하나 — 레인·크기·그 앞 원장 줄 뒤 사람 글 수(LEDGER-CYCLE-SIZE-1). 크기를 못 읽은 줄도 회차다."""
        fail = "세션 원장을 남길 곳이 없습니다 — .claude/harness-answers.yml 에 archive_path 가 필요합니다."
        self.session([
            user("계획 세워라"), user("Gate A 승인"), bash("l1", LEDGER_CALL), tool_result("l1", ledger_out(2)),
            queued("다음 작업"), bash("l2", LEDGER_CALL),
            tool_result("l2", "세션 원장 기록: S-2 · 레인 자율 · 파일 1·3줄 · 사람 지적 0건"),
            bash("l3", LEDGER_CALL),
            tool_result("l3", "세션 원장 기록: S-3 · 레인 검토 · 변경 수치 없음 · 사람 지적 0건 · 깃발: 기준 커밋 없음 — 변경 수치를 세지 않음"),
            user("올려라"), bash("x1", LEDGER_CALL), tool_result("x1", fail, error=True),         # 실패한 호출은 회차가 아니다
            bash("c1", "cat docs/archive/ARCHIVE_x.md"), tool_result("c1", ledger_out(5)),       # 원장 호출이 아닌 명령의 출력
            bash("l4", LEDGER_CALL), tool_result("l4", "세션 원장 기록: S-4 · 파일 2·10줄 · 사람 지적 1건"),   # 레인 자리가 바뀐 꼴
        ])
        self.session([user("계획 세워라")], sid="s2")
        rows = self.rows()
        cycles = rows["s1"]["ledger_cycles"]
        self.assertEqual(cycles, [[2, 10, 2, "검토", 2], [1, 3, 0, "자율", 1], [None, None, 0, "검토", 0], [None, None, 1, None, 1]])
        self.assertEqual(len(cycles), rows["s1"]["ledger"]["lines"])
        self.assertEqual(rows["s2"]["ledger_cycles"], [])
        for files, lines, found, lane, prompts in cycles:                  # 수와 레인 이름만 — 형까지(1 == True 를 막는다)
            self.assertTrue(all(v is None or type(v) is int for v in (files, lines)))
            self.assertTrue(type(found) is int and type(prompts) is int)
            self.assertIn(lane, ("검토", "자율", None))
        self.assertNotIn("S-", json.dumps(cycles, ensure_ascii=False))     # 세션 ID 는 싣지 않는다

    def test_small_review_cycle_metric_counts_only_the_boundary_inside(self):
        """작은 회차 = 검토 레인·파일 1~2·줄 ≤ 30. 문턱을 3 으로 바꿔도 시험이 모두 통과했다(LEDGER-CYCLE-SIZE-1 Gate D)."""
        count = next(m for m in hr.METRICS if m[0].startswith("사용 요약이 회차마다 바뀐 파일·줄 수와"))[1]
        rows = [{"ledger_cycles": [
            [1, 30, 0, "검토", 1], [2, 30, 3, "검토", 0],                    # 세는 것 — 문턱 바로 안쪽
            [3, 30, 0, "검토", 0], [2, 31, 0, "검토", 0], [0, 0, 0, "검토", 0],   # 파일 밖 · 줄 밖 · 바뀐 파일 없음
            [1, 3, 0, "자율", 0], [None, None, 0, "검토", 0], [None, None, 1, None, 0],   # 자율 레인 · 수치 없음 · 못 읽은 줄
        ]}, {"gates": "a"}]                                                 # 이 칸을 모르는 옛 엔진의 행
        self.assertEqual(count(rows), 2)

    def test_gate_order_table_and_prediction_row(self):
        self.session([gate("a"), user("대조 검증 해라"), bash("l1", LEDGER_CALL), tool_result("l1", ledger_out(0))])
        data = hr.collect(self.root)
        old = dict(data["sessions"][0], session="s-old")
        old.pop("ledger")                                                   # 이 칸을 모르는 옛 엔진의 행
        data["sessions"].append(old)
        md = hr.render(data, None, self.root, None)
        self.assertRegex(md, r"\| `s1` \|[^\n]*\| 1 · 0 · 1\(1\) \|\n")
        self.assertRegex(md, r"\| `s-old` \|[^\n]*\| — \|\n")
        count = next(m for m in hr.METRICS if m[0].startswith("사용 요약이 세션 원장의 사람 지적 수를"))[1]
        self.assertEqual(count(data["sessions"]), 1)                       # 새 행 1 + 옛 행 0


def _guard_module(filename):
    """이름에 `-` 가 든 가드 파일을 모듈로 — 가드가 실제로 내는 글을 시험에 그대로 쓴다."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(filename.replace("-", "_")[:-3], os.path.join(HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestJsonDenyAttribution(ReportCase):
    """JSON 으로 거부한 훅은 첨부 줄 없이 도구 결과 글 「…hook error: …」로만 남는다 — 명령이 없어 꼬리표로 주인을 찾는다
    (REPORT-JSON-DENY-1: 이 서버 기록 301개에서 거부 첨부 0, 그 거부 9건이 어느 가드에도 세어지지 않았다)."""

    def denied(self, text, tool="Skill"):
        self.session([assistant(tools=[("t1", tool, {"skill": "gate-e"})]),
                      tool_result("t1", f"PreToolUse:{tool} hook error: {text}", error=True)])
        return self.rows()["s1"]["guards"]

    def test_lane_guard_deny_and_stop_count_for_the_lane_guard(self):
        lane = _guard_module("lane-scope-guard.py")
        g = self.denied(lane.stop_reason(["계획 밖 파일: src/x.py"]))
        self.assertEqual((g["lane-scope-guard.py"]["deny"], g["lane-scope-guard.py"]["fired"]), (1, 1))
        g = self.denied("[레인] Gate D 기록 없음 — CURRENT_SESSION.md 에 `## Gate D` 블록과 표지가 없다.")   # 실사용 그대로
        self.assertEqual(g["lane-scope-guard.py"]["deny"], 1)

    def test_comprehension_guard_deny_counts_for_its_guard(self):
        """은퇴한 이해도 대기 가드(GATE-B-VERIFY-1)의 옛 거부 글도 그 가드에 센다 — 파일이 없어 꼬리표는 은퇴 목록에서 온다."""
        g = self.denied("[이해도] Gate B 확인이 응답을 기다리고 있어 /gate-c 단계를 시작하지 않습니다 — Q1. "
                        "「진행」이라고 답하거나 바꿀 것·답을 적어 주세요.")          # 그 가드가 내던 글 그대로
        self.assertEqual(g["comprehension-pending-guard.py"]["deny"], 1)

    def test_lane_notice_without_a_command_goes_to_the_lane_guard(self):
        self.session([hook("hook_system_message", "PreToolUse:Skill",
                           content="[레인] 자율 레인 범위 확인 통과 (파일 2/5, 줄 8/400, 기준 커밋 245e39b)")])
        g = self.rows()["s1"]["guards"]
        self.assertEqual(g["lane-scope-guard.py"]["notice"], 1)
        self.assertNotIn("PreToolUse:Skill", g)

    def test_command_form_still_counts_for_the_command(self):
        g = self.denied("[python3 /h/hooks/commit-msg-guard.py]: [PROC] 커밋 메시지 형식 위반", tool="Bash")
        self.assertEqual(g["commit-msg-guard.py"]["deny"], 1)

    def test_headings_with_spaces_are_not_tags_and_unknown_tags_keep_their_name(self):
        self.session([hook("hook_system_message", "Stop", content="[검증 게이트] 안내 글")])
        self.assertIn("Stop", self.rows()["s1"]["guards"])                 # 공백 든 머리말은 꼬리표가 아니다
        g = self.denied("[없는꼬리표] 막습니다")
        self.assertEqual(g["없는꼬리표"]["deny"], 1)


class TestMetricsCoverDecisionLog(unittest.TestCase):
    """DECISION_LOG 의 대기 예측마다 보고서 줄(`METRICS`)이 있다 — 줄 없이 결정을 적으면 예측표에 「미등록」으로만 남아
    확인 시점에 판정 재료가 없었다(REPORT-METRICS-COVER-1: 대기 66건 중 18건, 그중 1건은 제목이 바뀌어 줄이 빗나감)."""

    LOG = os.path.join(os.path.dirname(HERE), "DECISION_LOG.md")

    def titles(self):
        with open(self.LOG, encoding="utf-8") as f:
            return [re.sub(r"^###\s*\[\d{4}-\d{2}-\d{2}\]\s*", "", ln.rstrip("\n")) for ln in f if ln.startswith("### [")]

    def test_every_pending_decision_has_a_row(self):
        missing = [p["title"] for p in hr.prediction_progress(self.LOG, []) if p["source"].startswith("미등록")]
        self.assertEqual(missing, [], "결정을 적으면 hooks/report_metrics.py 의 METRICS 에 "
                         "(제목 앞부분, 셈 함수 또는 None, 목표 또는 None, 재료 설명) 한 줄을 더한다:\n" + "\n".join(missing))

    def test_every_row_matches_a_title_and_no_title_matches_two_rows(self):
        titles = self.titles()
        dead = [m[0] for m in hr.METRICS if not any(t.startswith(m[0]) for t in titles)]
        twice = [t for t in titles if sum(t.startswith(m[0]) for m in hr.METRICS) > 1]
        self.assertEqual(dead, [], "어느 결정 제목에도 맞지 않는 줄 — 제목이 바뀌었으면 줄의 앞부분을 맞춘다")
        self.assertEqual(twice, [], "두 줄이 맞는 제목 — 앞부분을 길게")


class TestWeeklyTrend(ReportCase):
    """보고서 맨 위 주간 추이 — 마지막 활동 주로 묶어 직전 4주 중앙값보다 크게 뛰면 알린다(DRIFT-WATCH-1: 하네스가 모델의
    실수를 걸러 내 사람은 변화를 못 느꼈지만 회차당 응답·가드 차단이 몇 배로 늘었는데, 보고서가 주끼리 비교하지 않았다)."""

    MONDAY = {44: "2026-10-26", 45: "2026-11-02", 46: "2026-11-09", 47: "2026-11-16", 48: "2026-11-23", 49: "2026-11-30"}

    def setUp(self):
        super().setUp()
        self.session([user("시작")])
        self.base = self.rows()["s1"]
        self.made = 0

    def row(self, week, e=10, calls=1000, guards=None, recur=0, ledger=None, comp=0, project="p",
            cc="2.1.300", model="claude-opus-5-5", day=None, **extra):
        self.made += 1
        r = copy.deepcopy(self.base)
        context = dict(r.get("context") or {})
        context.update({"calls": calls, "compactions": {"auto": comp, "manual": 0, "pre_tokens": []}})
        r.update({"session": f"t{self.made}", "project": project, "last": (day or self.MONDAY[week]) + "T10:00:00Z",
                  "gates": " ".join(["a b c d e"] * e) or "a b c d", "context": context, "lessons": {"recur": recur},
                  "guards": {name: {"fired": max(n, 1), "block": n} for name, n in (guards or {}).items()},
                  "cc_versions": [cc], "models": {model: calls}, **extra})
        if ledger:
            r["ledger"] = {"lines": ledger[0], "findings": ledger[1]}
        return r

    def week(self, trend, label, project=None):
        series = trend["projects"][project] if project else trend["total"]
        return next(w for w in series if w["week"] == label)

    def test_groups_by_the_week_of_the_last_activity(self):
        rows = [self.row(48, day="2026-11-29"), self.row(49, day="2026-11-30"),
                self.row(49, segment="2.1.330"), self.row(49, gates="")]           # 부분 행 · Gate 없는 행은 뺀다
        total = hr.weekly_trend(rows)["total"]
        self.assertEqual([(w["week"], w["cycles"]) for w in total], [("2026-W48", 10), ("2026-W49", 10)])

    def test_no_verdict_without_two_base_weeks(self):
        rows = [self.row(45), self.row(46, calls=3000)]
        w = self.week(hr.weekly_trend(rows), "2026-W46")
        self.assertEqual((w["values"]["calls"], w["base"]["calls"], w["flags"]), (300, None, []))
        rows.append(self.row(44))
        self.assertEqual(self.week(hr.weekly_trend(rows), "2026-W46")["flags"], ["calls"])

    def test_week_with_fewer_than_ten_cycles_is_not_judged(self):
        rows = [self.row(45), self.row(46), self.row(47, e=9, calls=2700)]
        w = self.week(hr.weekly_trend(rows), "2026-W47")
        self.assertEqual((w["values"]["calls"], w["base"]["calls"], w["flags"]), (300, 100, []))

    def test_ratio_needs_the_floor_too(self):
        base = [self.row(45, calls=200), self.row(46, calls=200)]
        self.assertEqual(self.week(hr.weekly_trend(base + [self.row(47, calls=400)]), "2026-W47")["flags"], [])
        self.assertEqual(self.week(hr.weekly_trend(base + [self.row(47, calls=600)]), "2026-W47")["flags"], ["calls"])

    def test_blocks_of_a_guard_unseen_in_base_weeks_are_left_out(self):
        rows = [self.row(45, guards={"a.py": 1}), self.row(46, guards={"a.py": 1}),
                self.row(47, guards={"a.py": 1, "new.py": 30})]
        w = self.week(hr.weekly_trend(rows), "2026-W47")
        self.assertEqual((w["values"]["blocks"], w["flags"]), (0.1, []))
        rows.append(self.row(47, e=0, calls=0, guards={"a.py": 10}))
        self.assertEqual(self.week(hr.weekly_trend(rows), "2026-W47")["flags"], ["blocks"])

    def test_findings_need_five_ledger_lines(self):
        rows = [self.row(45, ledger=(10, 1)), self.row(46, ledger=(10, 1)), self.row(47, ledger=(4, 4))]
        self.assertIsNone(self.week(hr.weekly_trend(rows), "2026-W47")["values"]["findings"])
        rows.append(self.row(47, e=0, calls=0, ledger=(6, 0)))
        w = self.week(hr.weekly_trend(rows), "2026-W47")
        self.assertEqual((w["values"]["findings"], w["flags"]), (0.4, ["findings"]))

    def test_alert_points_at_claude_code_when_compactions_rise_too(self):
        base = [self.row(47, comp=1), self.row(48, comp=1)]
        alerts = hr.trend_alerts(hr.weekly_trend(base + [self.row(49, calls=2000, comp=10, cc="2.1.334")]))
        self.assertEqual(len(alerts), 1)
        self.assertIn("2026-W49", alerts[0])
        self.assertIn("Claude Code", alerts[0])
        self.assertIn("2.1.334", alerts[0])
        alerts = hr.trend_alerts(hr.weekly_trend(base + [self.row(49, calls=2000, comp=2)]))
        self.assertEqual(len(alerts), 1)
        self.assertIn("모델 쪽", alerts[0])

    def sized(self, *args, size=(), **kw):
        r = self.row(*args, **kw)
        r["context"]["compactions"]["pre_tokens"] = list(size)
        return r

    def test_alert_points_at_the_model_when_the_main_model_changed(self):
        """2026-W52 압축 알림(8.84 · 기준 2.98)은 「Claude Code 판·설정부터」로 나왔지만, 압축 직전 크기는 그대로였고 주 모델이
        바뀌어 응답마다 문맥이 두 배로 는 것이었다(COMPACT-MODEL-1)."""
        base = [self.sized(47, comp=1, size=[367000]), self.sized(48, comp=1, size=[369000])]
        rows = base + [self.sized(49, comp=5, size=[360000, 366000], model="claude-opus-5-6", cc="2.1.355"),
                       self.sized(49, comp=5, size=[370000], model="claude-opus-5-6", cc="2.1.355")]
        w = self.week(hr.weekly_trend(rows), "2026-W49")
        self.assertEqual((w["flags"], w["lone"], w["base_model"], w["model"]),
                         (["compactions"], {}, "opus-5-5", "opus-5-6"))
        alert = hr.trend_alerts(hr.weekly_trend(rows))[0]
        self.assertIn("주 모델이 바뀌었다(opus-5-5 → opus-5-6) — 모델 쪽부터 본다", alert)
        self.assertIn("압축 직전 크기 중앙값 36.6만 토큰(기준 36.8만)", alert)
        self.assertNotIn("압축만 늘었다", alert)
        self.assertIn("2.1.355", alert)

    def test_model_change_without_compactions_or_sizes_leaves_the_size_out(self):
        base = [self.row(47, comp=1), self.row(48, comp=1)]
        sized = [self.sized(47, comp=1, size=[367000]), self.sized(48, comp=1, size=[369000])]
        for before, extra in ((sized, {"calls": 3000, "comp": 3, "size": [366000]}),    # 크기 기록은 있지만 압축은 그대로
                              (base, {"comp": 10})):                                    # 압축은 늘었는데 크기 기록이 없음
            alert = hr.trend_alerts(hr.weekly_trend(before + [self.sized(49, model="claude-opus-5-6", **extra)]))[0]
            self.assertIn("주 모델이 바뀌었다(opus-5-5 → opus-5-6)", alert)
            self.assertNotIn("압축 직전 크기", alert)

    def test_same_or_unknown_model_reads_as_before(self):
        base = [self.row(47, comp=1), self.row(48, comp=1)]
        for models in ({"claude-opus-5-5": 600, "claude-opus-5-6": 400}, {}, {"claude-opus-5-6": 0}):
            alert = hr.trend_alerts(hr.weekly_trend(base + [self.row(49, comp=10, models=models)]))[0]
            self.assertIn("압축만 늘었다 — Claude Code 판·설정", alert)
            self.assertNotIn("주 모델이 바뀌었다", alert)
        bare = [self.row(w, comp=1, models={}) for w in (47, 48)]
        alert = hr.trend_alerts(hr.weekly_trend(bare + [self.row(49, comp=10)]))[0]
        self.assertIn("압축만 늘었다", alert)

    def test_model_change_does_not_explain_a_flag_one_session_carries(self):
        base = [self.row(47), self.row(48)]
        rows = base + [self.row(49, model="claude-opus-5-6"),
                       self.row(49, e=1, calls=3000, project="big", model="claude-opus-5-6")]
        alert = hr.trend_alerts(hr.weekly_trend(rows))[0]
        self.assertIn("한 세션이 끌어올렸다", alert)
        self.assertNotIn("주 모델이 바뀌었다", alert)

    def test_each_project_compares_its_own_models(self):
        rows = [self.row(w, project=p, comp=1, model=m) for w in (46, 47)
                for p, m in (("p1", "claude-opus-5-6"), ("p2", "claude-opus-5-5"))]
        rows += [self.row(48, project=p, comp=10, model="claude-opus-5-6") for p in ("p1", "p2")]
        alerts = {p: a for a in hr.trend_alerts(hr.weekly_trend(rows)) for p in ("p1", "p2") if f" {p}:" in a}
        self.assertIn("압축만 늘었다", alerts["p1"])
        self.assertIn("주 모델이 바뀌었다", alerts["p2"])

    def test_flag_that_one_session_carries_is_marked_as_that_session(self):
        """W50 전체 알림(회차당 응답 237 · 기준 105)은 한 세션(응답 5,527 · Gate E 1, audit 14회)의 몫이었다 — 빼면 146 이라
        알림이 아닌데 「모델 쪽 변화 의심」으로 읽혔다(2026-12-10 받은 기록, DRIFT-LONE-1)."""
        base = [self.row(47), self.row(48)]
        rows = base + [self.row(49), self.row(49, e=1, calls=3000, project="big")]
        w = self.week(hr.weekly_trend(rows), "2026-W49")
        self.assertEqual(w["flags"], ["calls"])
        self.assertEqual(w["lone"]["calls"]["session"], rows[-1]["session"])
        self.assertAlmostEqual(w["lone"]["calls"]["without"], 100)
        alerts = hr.trend_alerts(hr.weekly_trend(rows))
        self.assertEqual(len(alerts), 1)
        self.assertIn("한 세션", alerts[0])
        self.assertIn(f"big `{rows[-1]['session']}` 75%", alerts[0])
        self.assertNotIn("모델 쪽", alerts[0])

    def test_flag_that_holds_without_its_biggest_session_reads_as_before(self):
        base = [self.row(47), self.row(48)]
        rows = base + [self.row(49, calls=2500), self.row(49, calls=3000)]
        w = self.week(hr.weekly_trend(rows), "2026-W49")
        self.assertEqual((w["flags"], w["lone"]), (["calls"], {}))
        alerts = hr.trend_alerts(hr.weekly_trend(rows))
        self.assertIn("모델 쪽", alerts[0])
        self.assertNotIn("한 세션", alerts[0])

    def test_flag_stays_when_removing_the_session_leaves_too_few_cycles(self):
        """빼면 회차가 10 아래라 판정하지 못하는 것을 「알림 아님」으로 적었다 — homepage W50(빼면 171, 기준 105)."""
        base = [self.row(47), self.row(48)]
        rows = base + [self.row(49, e=6, calls=1800), self.row(49, e=6, calls=1800)]
        w = self.week(hr.weekly_trend(rows), "2026-W49")
        self.assertEqual((w["flags"], w["lone"]), (["calls"], {}))
        self.assertNotIn("한 세션", hr.trend_alerts(hr.weekly_trend(rows))[0])

    def test_lone_compaction_flag_does_not_point_at_claude_code(self):
        """압축 알림이 한 세션 몫이면 「Claude Code 판·설정부터」의 근거가 되지 않는다 — 남은 알림만으로 까닭을 고른다."""
        base = [self.row(47, comp=1), self.row(48, comp=1)]
        rows = base + [self.row(49, calls=2500, comp=2), self.row(49, calls=2500, comp=20)]
        w = self.week(hr.weekly_trend(rows), "2026-W49")
        self.assertEqual((w["flags"], list(w["lone"])), (["calls", "compactions"], ["compactions"]))
        alert = hr.trend_alerts(hr.weekly_trend(rows))[0]
        self.assertIn("모델 쪽", alert)
        self.assertIn("한 세션", alert)

    def test_flag_that_one_project_carries_over_several_sessions_is_marked_as_that_project(self):
        """W50 전체 알림(회차당 응답 208 · 재발 0.44)은 Gate E 를 121회 중 5회 한 프로젝트가 응답 53% · 재발 58% 를 낸
        몫이었다 — 세션 17개에 흩어져 한 세션 확인에 걸리지 않았고, 빼면 102 · 0.19 라 알림이 아니다(2026-12-14 받은 기록,
        DRIFT-PROJECT-1)."""
        base = [self.row(w, project=p, e=e, calls=c) for w in (47, 48) for p, e, c in (("p", 10, 1000), ("big", 1, 100))]
        rows = base + [self.row(49)] + [self.row(49, e=1, calls=1500, project="big") for _ in range(3)]
        w = self.week(hr.weekly_trend(rows), "2026-W49")
        self.assertEqual(w["flags"], ["calls"])
        lone = w["lone"]["calls"]
        self.assertEqual((lone["session"], lone["project"], lone["cycles"]), (None, "big", 3))
        self.assertAlmostEqual(lone["share"], 4500 / 5500)
        self.assertAlmostEqual(lone["without"], 100)
        alert = hr.trend_alerts(hr.weekly_trend(rows))[0]
        self.assertIn("한 프로젝트 몫: big 82% · 회차 3 (빼면 100 · 기준 100, 알림 아님)", alert)
        self.assertIn("한 프로젝트가 끌어올렸다", alert)
        self.assertNotIn("모델 쪽", alert)
        self.assertIn("⚠ (100) 한 프로젝트 |", "\n".join(hr._trend_lines(rows)))

    def test_project_high_every_week_does_not_hide_a_rise_in_the_others(self):
        """이번 주에서만 빼면 매주 높은 프로젝트(600)가 올려 둔 기준(350)과 나머지(500)를 견주어 알림이 지워진다 — 나머지는
        제 기준(100)의 다섯 배인데. 기준 주에서도 빼고 다시 잡으므로 표시하지 않는다."""
        base = [self.row(w, project=p, calls=c) for w in (47, 48) for p, c in (("p", 1000), ("big", 6000))]
        rows = base + [self.row(49, calls=5000)] + [self.row(49, e=e, calls=c, project="big")
                                                     for e, c in ((4, 2400), (3, 1800), (3, 1800))]
        w = self.week(hr.weekly_trend(rows), "2026-W49")
        self.assertEqual((w["flags"], w["lone"]), (["calls"], {}))
        alert = hr.trend_alerts(hr.weekly_trend(rows))[0]
        self.assertIn("전체", alert)
        self.assertIn("모델 쪽", alert)
        self.assertNotIn("한 프로젝트", alert)

    def test_project_flag_stays_when_removing_the_project_leaves_too_few_cycles(self):
        """빼면 회차가 10 아래라 판정할 수 없다 — 「알림 아님」으로 적지 않고 알림을 그대로 둔다(한 세션 확인과 같은 규칙)."""
        base = [self.row(w, project=p, e=e, calls=c) for w in (47, 48) for p, e, c in (("p", 10, 1000), ("big", 1, 100))]
        rows = base + [self.row(49, e=6, calls=600)] + [self.row(49, e=3, calls=1500, project="big") for _ in range(3)]
        w = self.week(hr.weekly_trend(rows), "2026-W49")
        self.assertEqual((w["flags"], w["lone"]), (["calls"], {}))
        self.assertNotIn("한 프로젝트", hr.trend_alerts(hr.weekly_trend(rows))[0])

    def test_each_project_is_judged_on_its_own(self):
        rows = [self.row(w, project=p) for w in (46, 47) for p in ("p1", "p2")]
        rows += [self.row(48, project="p1", calls=3000), self.row(48, project="p2")]
        alerts = hr.trend_alerts(hr.weekly_trend(rows))
        self.assertTrue(any("p1" in a for a in alerts))
        self.assertFalse(any("p2" in a for a in alerts))

    def test_a_row_dated_in_the_future_goes_to_the_week_it_started(self):
        """시각이 틀린 줄 하나로 마지막 활동이 2126년인 행이 「가장 새 주」를 차지해 최근 알림이 비었다(2026-12-08 받은 기록)."""
        rows = [self.row(47), self.row(48), self.row(49, calls=3000),
                self.row(48, day="2126-11-26", first="2026-11-26T06:00:00Z"),
                self.row(49, day="2126-12-01", first="2126-12-01T06:00:00Z")]             # 둘 다 틀리면 뺀다
        trend = hr.weekly_trend(rows)
        self.assertEqual([(w["week"], w["cycles"]) for w in trend["total"]],
                         [("2026-W47", 10), ("2026-W48", 20), ("2026-W49", 10)])
        self.assertTrue(any("2026-W49" in a for a in hr.trend_alerts(trend)))

    def test_section_sits_above_projects_and_old_rows_still_render(self):
        old = {"session": "old", "project": "p", "last": "2026-11-30T00:00:00Z", "first": "", "guards": {},
               "models": {}, "skills": {}, "special": {}, "gates": "a b c d e", "engine_source": [], "user_prompts": 0,
               "cross_check_requests": 0, "auto_mode_denials": 0, "safety_check_denials": 0, "context": {},
               "max_repeat_notice": {"count": 0, "text": "", "owner": ""}, "c_to_e": 0}   # 받은 행 2736/2736 이 가진 칸
        text = self.report([self.row(47), self.row(48), self.row(49, calls=3000), old])[1]
        self.assertIn("## 주간 추이", text)
        self.assertLess(text.index("## 주간 추이"), text.index("## 프로젝트"))
        self.assertIn("2026-W49", text[:text.index("## 프로젝트")])

    def test_main_prints_the_alerts(self):
        printed = self.report([self.row(47), self.row(48), self.row(49, calls=3000)])[0]
        self.assertIn("주간 추이 알림", printed)
        self.assertIn("2026-W49", printed)
        self.assertNotIn("주간 추이 알림 없음", printed)
        printed = self.report([self.row(47), self.row(48), self.row(49)])[0]
        self.assertIn("주간 추이 알림 없음", printed)

    def report(self, rows):
        path, out = os.path.join(self.root, "rows.jsonl"), os.path.join(self.root, "out")
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            hr.main(["--sessions", path, "--out", out])
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            return buf.getvalue(), f.read()


class TestShippedVersions(unittest.TestCase):
    """결정이 실린 판을 git 에 한 번에 묻는다 (2026-12-15) — 커밋마다 `git describe` 를 따로 부르면 실제 결정 기록에서
    한 번에 1.2초(커밋 108개)였고, 이 파일의 시험 19개가 그것을 되풀이해 25초 중 24초를 썼다."""

    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t"}
        git = lambda *a: subprocess.run(["git", "-C", self.repo, *a], check=True, capture_output=True, env=env,
                                        stdin=subprocess.DEVNULL)
        git("init", "-q")
        self.log = os.path.join(self.repo, "DECISION_LOG.md")
        for day, title, tag in (("01", "가", "v1.0.0"), ("02", "나", "v1.1.0"), ("03", "다", None)):
            self.add(day, title)
            git("add", "DECISION_LOG.md")
            git("commit", "-qm", f"docs: {title}")
            if tag:
                git("tag", tag)
        self.add("04", "라")                     # 커밋하지 않은 줄

    def add(self, day, title):
        with open(self.log, "a", encoding="utf-8") as f:
            f.write(f"### [2026-12-{day}] {title}\n- **결과**:\n")

    def test_asks_git_once_for_all_commits(self):
        real = subprocess.run
        with mock.patch.object(subprocess, "run", side_effect=real) as run:
            got = hr.shipped_versions(self.log)
        self.assertEqual(got, {"### [2026-12-01] 가": "1.0.0", "### [2026-12-02] 나": "1.1.0",
                               "### [2026-12-03] 다": "", "### [2026-12-04] 라": ""})
        self.assertEqual(run.call_count, 2, "blame 한 번 · describe 한 번 — 커밋마다 부르면 보고서 시험이 다시 느려진다")

    def test_an_answer_short_by_one_line_falls_back_to_the_date_guess(self):
        real = hr._git

        def short(repo, *args):
            out = real(repo, *args)
            return "".join(out.splitlines(keepends=True)[:-1]) if args[0] == "describe" else out

        with mock.patch.object(hr, "_git", side_effect=short):
            self.assertIsNone(hr.shipped_versions(self.log))   # 짝이 밀린 판보다 결정일 짐작이 낫다


class TestReportModules(unittest.TestCase):
    """보고서를 세 파일로 나눴다(REPORT-SPLIT-1) — 가져오는 방향은 report_trend ← report_metrics ← harness_report 한쪽뿐이고,
    보고서 모듈의 글은 알림 꼬리표의 주인 후보가 아니다."""

    @staticmethod
    def imports(name):
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        return found

    def test_split_modules_import_one_way(self):
        self.assertNotIn("harness_report", self.imports("report_metrics.py"),
                         "본체를 가져오면 서로 가져오기가 돈다 — 여럿이 쓰는 이름은 쓰는 가장 아래 모듈에 둔다")
        self.assertEqual(self.imports("report_trend.py") & {"harness_report", "report_metrics"}, set())
        self.assertIs(hr.METRICS, report_metrics.METRICS, "본체에 METRICS 를 다시 만들지 않는다 — 결정의 줄은 report_metrics.py 에")

    def test_notice_scan_skips_report_modules(self):
        with tempfile.TemporaryDirectory() as d:
            for name, body in (("some-guard.py", 'print("[가짜] 막음")\n'),
                               ("report_metrics.py", 'NOTE = "[예측] 설명 글"\n'),
                               ("report_trend.py", 'NOTE = "[가짜] 설명 글"\n')):
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(body)
            names = {"some-guard.py", "report_metrics.py", "report_trend.py", "harness_report.py"}
            with mock.patch.object(hr, "HERE", d), mock.patch.object(hr, "ENGINE_HOOKS", names):
                owners = hr._notice_owners()
        self.assertEqual(owners.get("가짜"), "some-guard.py", "보고서 모듈의 글까지 훑으면 두 파일이 되어 주인을 잃는다")
        self.assertNotIn("예측", owners, "보고서 모듈에만 있는 꼬리표는 주인이 없다")

    def test_runs_as_a_script_from_another_folder(self):
        with tempfile.TemporaryDirectory() as d:
            proc = subprocess.run([sys.executable, os.path.join(HERE, "harness_report.py"), "--help"], cwd=d,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(proc.returncode, 0, "스크립트로 돌 때 옆 모듈을 가져오지 못했다:\n" + proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
