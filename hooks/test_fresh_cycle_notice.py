"""fresh-cycle-notice.py 시험 — 앞 회차를 마친 큰 대화에서 Gate A 를 부르면 시작 전에 한 번 멈춰 새 대화로 옮길지 묻는다 (FRESH-CYCLE-1·2)."""

import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "fresh-cycle-notice.py")
sys.path.insert(0, HERE)

import continuous_run  # noqa: E402
import gate_transcript  # noqa: E402

MODEL = "claude-opus-5-5"


def typed(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def skill_call(skill, tid):
    return {"type": "assistant", "message": {"model": MODEL, "content": [
        {"type": "tool_use", "id": tid, "name": "Skill", "input": {"skill": skill}}]}}


def tool_ok(tid):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}}


def reply(tokens, model=MODEL, sidechain=False):
    event = {"type": "assistant", "message": {"model": model, "content": [{"type": "text", "text": "끝"}],
             "usage": {"input_tokens": 10, "cache_creation_input_tokens": 990, "cache_read_input_tokens": tokens - 1000}}}
    if sidechain:
        event["isSidechain"] = True
    return event


def finished_cycle(tokens):
    """Gate A~E 를 마치고 문맥이 `tokens` 인 대화."""
    return [typed("<command-name>/gate-a</command-name>"), reply(20_000),
            skill_call("gate-e", "e1"), tool_ok("e1"), reply(tokens)]


TYPED_A = {"hook_event_name": "UserPromptExpansion", "expansion_type": "slash_command",
           "command_name": "gate-a", "prompt": "/gate-a"}
MODEL_A = {"hook_event_name": "PreToolUse", "tool_name": "Skill", "tool_input": {"skill": "gate-a"}}


def write(lines, folder):
    path = os.path.join(folder, "transcript.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        for line in lines:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return path


def run_raw(payload, lines, stdin_encoding="utf-8", doc=None, script=SCRIPT, name="CURRENT_SESSION.md"):
    """doc: 그 프로젝트의 세션 문서 글. None 이면 세션 문서가 없는 폴더다."""
    with tempfile.TemporaryDirectory() as d:
        if doc is not None:
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(doc)
        payload = {**payload, "transcript_path": write(lines, d)}
        return subprocess.run([sys.executable, script], input=json.dumps(payload, ensure_ascii=False), capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env={**os.environ, "PYTHONIOENCODING": stdin_encoding, "CLAUDE_PROJECT_DIR": d})


def run_hook(payload, lines, stdin_encoding="utf-8", doc=None, script=SCRIPT):
    proc = run_raw(payload, lines, stdin_encoding, doc, script)
    out = proc.stdout.strip()
    return proc.returncode, (json.loads(out) if out else None), proc.stderr


class TestStopsOnce(unittest.TestCase):

    def test_typed_gate_a_after_a_large_finished_cycle_is_blocked_with_both_ways(self):
        """직접 친 명령에는 묻기가 없다 — 막고, 이어 가는 말과 옮기는 말을 모두 보인다."""
        rc, out, err = run_hook(TYPED_A, finished_cycle(150_000))
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(set(out), {"decision", "reason"})
        self.assertEqual(out["decision"], "block")
        self.assertTrue(out["reason"].startswith("[새대화]"))
        for part in ("150K", "/clear", "`/gate-a 이어서`"):
            self.assertIn(part, out["reason"])

    def test_model_called_gate_a_asks(self):
        lines = finished_cycle(150_000) + [skill_call("gate-a", "a2")]
        rc, out, err = run_hook(MODEL_A, lines)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(set(out), {"hookSpecificOutput"})
        spec = out["hookSpecificOutput"]
        self.assertEqual((spec["hookEventName"], spec["permissionDecision"]), ("PreToolUse", "ask"))
        self.assertTrue(spec["permissionDecisionReason"].startswith("[새대화]"))
        for part in ("150K", "허용", "거부", "/clear", "다시 부르지"):
            self.assertIn(part, spec["permissionDecisionReason"])

    def test_typed_with_other_arguments_is_still_blocked(self):
        _, out, _ = run_hook({**TYPED_A, "command_args": "로그인 고치기", "prompt": "/gate-a 로그인 고치기"}, finished_cycle(150_000))
        self.assertEqual(out["decision"], "block")

    def test_korean_arguments_on_korean_windows(self):
        """한국어 윈도 파이썬의 표준 입력은 cp949 다 — 그래도 인자의 한글을 제대로 읽는다."""
        for args, stops in (("로그인 고치기", True), ("이어서", False), ("이어서 고치기", False)):
            _, out, _ = run_hook({**TYPED_A, "command_args": args}, finished_cycle(150_000), stdin_encoding="cp949")
            self.assertEqual(out is not None, stops, args)

    def test_plugin_prefixed_names(self):
        _, out, _ = run_hook({**TYPED_A, "command_name": "patrick-work-harness:gate-a"}, finished_cycle(150_000))
        self.assertIsNotNone(out)
        _, out, _ = run_hook({**MODEL_A, "tool_input": {"skill": "patrick-work-harness:gate-a"}}, finished_cycle(150_000))
        self.assertIsNotNone(out)


class TestSilent(unittest.TestCase):

    def test_first_cycle_of_a_conversation(self):
        """앞 회차(Gate E)가 없으면 문맥이 커도 알리지 않는다 — Gate A 앞의 조사는 계획의 재료다."""
        self.assertIsNone(run_hook(TYPED_A, [typed("조사"), reply(300_000)])[1])
        mid = [typed("<command-name>/gate-a</command-name>"), skill_call("gate-c", "c1"), tool_ok("c1"), reply(300_000)]
        self.assertIsNone(run_hook(MODEL_A, mid + [skill_call("gate-a", "a2")])[1])

    def test_typed_continue_word_passes(self):
        """막힌 뒤 `/gate-a 이어서 …` 로 다시 치면 그대로 시작한다 — 따로 기억하는 파일이 없다."""
        for args in ("이어서", "이어서 로그인 고치기"):
            payload = {**TYPED_A, "command_args": args, "prompt": "/gate-a " + args}
            self.assertIsNone(run_hook(payload, finished_cycle(150_000))[1], args)

    def test_small_context(self):
        self.assertIsNone(run_hook(TYPED_A, finished_cycle(99_000))[1])

    def test_context_after_compaction_is_what_counts(self):
        lines = finished_cycle(350_000) + [{"type": "user", "isCompactSummary": True,
                                            "message": {"role": "user", "content": "요약"}}, reply(40_000)]
        self.assertIsNone(run_hook(TYPED_A, lines)[1])

    def test_blocked_gate_e_is_not_a_finished_cycle(self):
        lines = [typed("<command-name>/gate-a</command-name>"), skill_call("gate-e", "e1"),
                 {"type": "user", "message": {"role": "user", "content": [
                     {"type": "tool_result", "tool_use_id": "e1", "is_error": True, "content": "막힘"}]}},
                 reply(200_000)]
        self.assertIsNone(run_hook(TYPED_A, lines)[1])

    def test_autonomous_loop_with_phase_target(self):
        """「자율 레인 승인: Phase N 까지」는 모델이 다음 사이클로 부른 gate-a 로 풀리지 않는다 — 사용자가 연속 실행을 골랐다."""
        lines = finished_cycle(150_000)
        lines.insert(2, typed("자율 레인 승인: Phase 2 까지"))
        lines.append(skill_call("gate-a", "a2"))
        self.assertIsNone(run_hook(MODEL_A, lines)[1])

    def test_other_gates_and_tools(self):
        lines = finished_cycle(150_000)
        self.assertIsNone(run_hook({**TYPED_A, "command_name": "gate-c"}, lines)[1])
        self.assertIsNone(run_hook({**MODEL_A, "tool_input": {"skill": "gate-b"}}, lines)[1])
        self.assertIsNone(run_hook({"hook_event_name": "PreToolUse", "tool_name": "Edit",
                                    "tool_input": {"file_path": "a"}}, lines)[1])

    def test_bad_input_and_missing_transcript(self):
        proc = subprocess.run([sys.executable, SCRIPT], input="not json", capture_output=True, text=True)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))
        proc = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True,
                              input=json.dumps({**TYPED_A, "transcript_path": "/nonexistent/t.jsonl"}))
        self.assertEqual((proc.returncode, proc.stdout.strip(), proc.stderr), (0, "", ""))


ASK = "내일 오전 10시까지는 멈추지 말고 계속 진행해라"
PROMPT = {"hook_event_name": "UserPromptSubmit", "prompt": ASK}
COMPACT = {"hook_event_name": "SessionStart", "source": "compact"}


def doc(hours=1):
    """머리에 「연속 실행」 줄이 있는 세션 문서 — 끝 시각은 지금부터 `hours` 시간 뒤."""
    end = datetime.datetime.now() + datetime.timedelta(hours=hours)
    return f"# 현재 세션 상태\n\n> **세션 ID**: S-1\n> **연속 실행**: {end:%Y-%m-%d %H:%M} 까지 — 맡긴 말: 「…」\n\n## 대시보드\n"


class TestContinuousRun(unittest.TestCase):
    """시각을 정해 연속 작업을 맡기면 묻는 대신 이어 가는 규칙을 건넨다 (CONTINUOUS-RUN-1)."""

    def rules(self, payload, lines=(), **kw):
        proc = run_raw(payload, list(lines), **kw)
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        return proc.stdout

    def test_handing_over_gives_the_rules(self):
        for name in ("CURRENT_SESSION.md", "SESSION_INDEX.md"):
            self.assertEqual(self.rules(PROMPT, doc="# 문서\n", name=name), continuous_run.RULES)

    def test_korean_windows_reads_the_request_and_answers_in_utf8(self):
        self.assertEqual(self.rules(PROMPT, doc="# 문서\n", stdin_encoding="cp949"), continuous_run.RULES)

    def test_other_prompts_and_projects_without_session_documents_are_silent(self):
        self.assertEqual(self.rules(PROMPT), "")
        for text in ("다음 작업 계속 진행해라", "Gate A 승인", "자율 레인 승인: Phase 2 까지", "",
                     f'<agent-message from="a1">\n{ASK}\n</agent-message>',
                     f'<pasted_content id="7d6e">\n{ASK}\n</pasted_content id="7d6e">'):
            self.assertEqual(self.rules({**PROMPT, "prompt": text}, doc=doc()), "", text)

    def test_rules_come_back_after_compaction_only_in_the_conversation_that_took_it(self):
        self.assertEqual(self.rules(COMPACT, [typed(ASK)], doc=doc()), continuous_run.RULES)
        self.assertEqual(self.rules(COMPACT, [typed("Gate A start")], doc=doc()), "")
        self.assertEqual(self.rules(COMPACT, [typed(ASK)], doc=doc(hours=-3)), "")
        self.assertEqual(self.rules(COMPACT, [typed(ASK)], doc="# 문서\n"), "")
        for source in ("startup", "resume", "clear"):
            self.assertEqual(self.rules({**COMPACT, "source": source}, [typed(ASK)], doc=doc()), "", source)

    def test_gate_a_starts_the_next_cycle_without_asking(self):
        """앞 회차를 마친 큰 대화라도 맡은 동안에는 확인 창을 띄우지 않는다 — 답할 사람이 없다."""
        handed = [typed(ASK)] + finished_cycle(150_000) + [skill_call("gate-a", "a2")]
        self.assertIsNone(run_hook(MODEL_A, handed, doc=doc())[1])
        for lines, text in ((handed, doc(hours=-3)), (handed, "# 문서\n"), (handed[1:], doc())):
            out = run_hook(MODEL_A, lines, doc=text)[1]
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_broken_rules_module_never_blocks_a_prompt(self):
        """규칙 모듈이 없거나 깨져도 입력은 막히지 않고(종료 코드 0), 새 대화 확인은 그대로 묻는다."""
        with tempfile.TemporaryDirectory() as d:
            for name in ("fresh-cycle-notice.py", "gate_transcript.py"):
                shutil.copy(os.path.join(HERE, name), d)
            script = os.path.join(d, "fresh-cycle-notice.py")
            for broken in (None, "raise RuntimeError('깨짐')\n"):
                if broken:
                    with open(os.path.join(d, "continuous_run.py"), "w", encoding="utf-8") as f:
                        f.write(broken)
                self.assertEqual(self.rules(PROMPT, doc=doc(), script=script), "")
                out = run_hook(MODEL_A, [typed(ASK)] + finished_cycle(150_000), doc=doc(), script=script)[1]
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")


class TestContextTokens(unittest.TestCase):

    def tokens(self, lines, **kw):
        with tempfile.TemporaryDirectory() as d:
            return gate_transcript.context_tokens(write(lines, d), **kw)

    def test_last_main_reply_sum(self):
        self.assertEqual(self.tokens([reply(50_000), reply(120_000)]), 120_000)

    def test_sidechain_and_synthetic_replies_are_skipped(self):
        self.assertEqual(self.tokens([reply(80_000), reply(5_000, sidechain=True), reply(1_000, model="<synthetic>")]),
                         80_000)

    def test_reads_only_the_tail(self):
        """끝부분만 읽는다 — 잘린 첫 줄은 버리고, 끝부분에 응답이 없으면 None."""
        filler = [typed("x" * 2000) for _ in range(20)]
        self.assertEqual(self.tokens([reply(70_000)] + filler + [reply(90_000)], tail_bytes=5000), 90_000)
        self.assertIsNone(self.tokens([reply(70_000)] + filler, tail_bytes=5000))

    def test_missing(self):
        self.assertIsNone(gate_transcript.context_tokens(None))
        self.assertIsNone(gate_transcript.context_tokens("/nonexistent/t.jsonl"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
