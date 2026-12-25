"""fresh-cycle-notice.py 시험 — 맡긴 연속 작업의 규칙을 건네고(CONTINUOUS-RUN-1), 큰 대화에서 부른 Gate A 는 묻지도 막지도 않는다(FRESH-CYCLE-3)."""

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

MODEL = "claude-opus-5-5"


def typed(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def skill_call(skill, tid):
    return {"type": "assistant", "message": {"model": MODEL, "content": [
        {"type": "tool_use", "id": tid, "name": "Skill", "input": {"skill": skill}}]}}


def tool_ok(tid):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}}


def reply(tokens):
    return {"type": "assistant", "message": {"model": MODEL, "content": [{"type": "text", "text": "끝"}],
            "usage": {"input_tokens": 10, "cache_creation_input_tokens": 990, "cache_read_input_tokens": tokens - 1000}}}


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


class TestGateAStartsAtOnce(unittest.TestCase):
    """옛 등록(PreToolUse · UserPromptExpansion)이 남은 PC 에서도 아무것도 내지 않고 0 으로 끝난다 (FRESH-CYCLE-3)."""

    def test_large_finished_cycle_is_neither_asked_nor_blocked(self):
        lines = finished_cycle(150_000)
        for payload in (TYPED_A, {**TYPED_A, "command_args": "로그인 고치기"}, {**TYPED_A, "command_args": "이어서"},
                        {**TYPED_A, "command_name": "patrick-work-harness:gate-a"}, MODEL_A,
                        {**MODEL_A, "tool_input": {"skill": "patrick-work-harness:gate-a"}}):
            self.assertEqual(run_hook(payload, lines), (0, None, ""), payload)

    def test_bad_input_and_missing_transcript(self):
        for text in ("not json", "", "[]", json.dumps({**TYPED_A, "transcript_path": "/nonexistent/t.jsonl"}),
                     json.dumps({**COMPACT, "transcript_path": "/nonexistent/t.jsonl"})):
            proc = subprocess.run([sys.executable, SCRIPT], input=text, capture_output=True, text=True)
            self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""), text)


ASK = "내일 오전 10시까지는 멈추지 말고 계속 진행해라"
PROMPT = {"hook_event_name": "UserPromptSubmit", "prompt": ASK}
COMPACT = {"hook_event_name": "SessionStart", "source": "compact"}


def doc(hours=1):
    """머리에 「연속 실행」 줄이 있는 세션 문서 — 끝 시각은 지금부터 `hours` 시간 뒤."""
    end = datetime.datetime.now() + datetime.timedelta(hours=hours)
    return f"# 현재 세션 상태\n\n> **세션 ID**: S-1\n> **연속 실행**: {end:%Y-%m-%d %H:%M} 까지 — 맡긴 말: 「…」\n\n## 대시보드\n"


class TestContinuousRun(unittest.TestCase):
    """시각을 정해 연속 작업을 맡기면 이어 가는 규칙을 건넨다 (CONTINUOUS-RUN-1)."""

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
        """맡은 대화든 아니든, 맡긴 시각이 지났든 다음 회차의 Gate A 앞에 확인 창이 없다."""
        handed = [typed(ASK)] + finished_cycle(150_000) + [skill_call("gate-a", "a2")]
        self.assertIsNone(run_hook(MODEL_A, handed, doc=doc())[1])
        for lines, text in ((handed, doc(hours=-3)), (handed, "# 문서\n"), (handed[1:], doc())):
            self.assertIsNone(run_hook(MODEL_A, lines, doc=text)[1])

    def test_broken_rules_module_never_blocks_a_prompt(self):
        """규칙 모듈이 없거나 깨져도 입력도 Gate A 도 막히지 않는다(종료 코드 0)."""
        with tempfile.TemporaryDirectory() as d:
            for name in ("fresh-cycle-notice.py", "gate_transcript.py"):
                shutil.copy(os.path.join(HERE, name), d)
            script = os.path.join(d, "fresh-cycle-notice.py")
            for broken in (None, "raise RuntimeError('깨짐')\n"):
                if broken:
                    with open(os.path.join(d, "continuous_run.py"), "w", encoding="utf-8") as f:
                        f.write(broken)
                self.assertEqual(self.rules(PROMPT, doc=doc(), script=script), "")
                self.assertIsNone(run_hook(MODEL_A, [typed(ASK)] + finished_cycle(150_000), doc=doc(), script=script)[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
