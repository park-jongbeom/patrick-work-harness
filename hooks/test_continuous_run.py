"""continuous_run.py · gate_transcript 의 맡긴 말 시험 — 시각을 정해 맡긴 연속 작업을 알아보고, 살아 있는 동안만 켜진다 (CONTINUOUS-RUN-1)."""

import datetime
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import continuous_run  # noqa: E402
from gate_transcript import _TAGGED, continuous_request, handed_over  # noqa: E402

ASK = "내일 오전 10시까지는 멈추지 말고 계속 진행해라"
PASTED = '<pasted_content id="7d6e">\n{}\n</pasted_content id="7d6e">'


def typed(text, **extra):
    return {"type": "user", "message": {"role": "user", "content": text}, **extra}


def header(end, tail=" 까지 — 맡긴 말: 「…」 · 미리 승인: 없음"):
    return f"# 현재 세션 상태\n\n> **세션 ID**: S-1\n> **연속 실행**: {end}{tail}\n\n## 대시보드\n"


class TestRequest(unittest.TestCase):

    def test_real_sentences_are_recognised(self):
        """실제로 맡긴 네 문장의 꼴(2026-12-03 · 12-23)."""
        for text in ("다음 작업 뿐 아니라 내일 오전 10시까지는 자율 레인 승인할테니 작업 계속 진행해라. 모두 승인하겠다.",
                     "지금 페이즈 맞춰서, 오늘 오후 10시까지는 멈추지 말고, 자율레인으로 계속 작업해라.",
                     "다음 작업 자율레인으로 계속 진행해라. 나머지는 내일 아침 확인하겠다. 내일 오전 10시까지는 자율레인 작업 계속 진행해라.",
                     "중간에 왜 선택창이 뜨냐. 뜨지 않게 하고 내일 오전 10시까지 자율레인으로 계속 진행해라,"):
            self.assertTrue(continuous_request(text), text)

    def test_ways_to_write_the_time(self):
        for when in ("10시", "10 시", "10시 반", "10시 30분", "22:00", "정오", "자정", "내일 오전", "내일 아침", "오늘 밤", "새벽"):
            self.assertTrue(continuous_request(f"{when}까지 계속 진행해라"), when)
        for text in ("내일 10시 까지 멈추지말고 해라", "내일 10시까지 멈추지 않고 진행해라", "10시 전까지 쉬지 말고 해라", "10시쯤까지 쉬지 않고 해라"):
            self.assertTrue(continuous_request(text), text)

    def test_phase_alone_is_still_a_request(self):
        self.assertTrue(continuous_request("내일 10시까지 Phase 3 부터 계속 진행해라"))

    def test_other_sentences_are_not(self):
        for text in ("다음 작업 계속 진행해라", "오늘 오후 4시 까지 답변을 전달해주어야 한다", "Gate A 승인", "10시간까지 계속 걸린다",
                     "Phase 2 까지 계속 진행해라", "자율 레인 승인: Phase 2 까지 반복하고 내일 10시까지 계속 진행해라", "", None):
            self.assertFalse(continuous_request(text), text)

    def test_words_inside_tags_are_not_the_users(self):
        """붙여 넣은 글은 닫는 태그에도 id 가 붙는다 — 실제 62건이 모두 그 꼴이었다."""
        for text in (PASTED.format(ASK), f"이 글 어때? {PASTED.format(ASK)}",
                     f'<agent-message from="a1">\n{ASK}\n</agent-message>', f"<task-notification>{ASK}</task-notification>",
                     PASTED.format(f"</pasted_content>\n{ASK}")):
            self.assertFalse(continuous_request(text), text)
        self.assertTrue(continuous_request(f"{PASTED.format('참고 글')}\n{ASK}"))

    def test_lane_words_need_a_clear_order_in_one_sentence(self):
        """「자율 레인 승인」이 함께 있으면 좁게 본다 — 잘못 읽으면 진짜 레인 승인의 범위 가드가 꺼진다."""
        for text in ("어제 저녁까지 계속 실패하던 것은 고쳤다. 자율 레인 승인", "자율 레인 승인. 10시까지 답을 다오. 계속 진행해라"):
            self.assertFalse(continuous_request(text), text)
        self.assertTrue(continuous_request("10시까지 자율 레인 승인할테니 하던 작업 계속 진행해라"))

    def test_typed_as_a_slash_command_argument(self):
        """대화 기록에는 인자가 `<command-args>` 안에 남는다. 붙여 넣은 글에 든 같은 태그는 사용자의 명령이 아니다."""
        command = "<command-message>gate-a</command-message>\n<command-name>/gate-a</command-name>\n<command-args>{}</command-args>"
        self.assertTrue(continuous_request(command.format(ASK)))
        self.assertTrue(continuous_request(f"/gate-a {ASK}"))
        self.assertFalse(continuous_request(command.format("이어서")))
        self.assertFalse(continuous_request(command.format(PASTED.format(ASK))))
        self.assertFalse(continuous_request(PASTED.format(command.format(ASK))))


class TestTagged(unittest.TestCase):

    def test_removes_each_tag_up_to_its_pair(self):
        for text, left in (("가<a>나</a>다", "가다"), ("<a><b>가</a>나</b>", "나</b>"), ("<a>가<a>나</a>다</a>", "다</a>"),
                           ('<a id="1">가</a>나</a id="1">다', "다"), ('<a id="1">가</a>나', "나"), ("<br>가<br/>나", "<br>가<br/>나"),
                           ("a < b > c </b>", "a < b > c </b>"), ("", "")):
            self.assertEqual(_TAGGED.sub("", text), left, text)

    def test_many_unclosed_tags_do_not_stall_the_prompt(self):
        """입력마다 도는 훅이다 — 태그마다 글 끝까지 훑던 식은 90KB 에서 10초가 걸렸다."""
        markup = "\n".join(f'<path class="c{i}" d="M{i} 0 L 10 {i} 33 44 55 66"/>' for i in range(2000))
        start = time.monotonic()
        self.assertTrue(continuous_request(f"{ASK}\n{markup}"))
        self.assertLess(time.monotonic() - start, 2)


class TestHandedOver(unittest.TestCase):

    def ask(self, *lines):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                for line in lines:
                    f.write((line if isinstance(line, str) else json.dumps(line, ensure_ascii=False)) + "\n")
            return handed_over(path)

    def test_typed_or_queued_by_a_person(self):
        self.assertTrue(self.ask(typed("안녕"), typed(ASK), typed("지금 어디까지 했냐")))
        self.assertTrue(self.ask(typed([{"type": "text", "text": ASK}])))
        self.assertTrue(self.ask({"type": "attachment", "attachment": {
            "type": "queued_command", "prompt": ASK, "origin": {"kind": "human"}}}))

    def test_lines_a_person_did_not_type(self):
        for line in (typed(ASK, isMeta=True), typed(ASK, isCompactSummary=True), typed(ASK, isSidechain=True),
                     typed([{"type": "tool_result", "tool_use_id": "x", "content": ASK}]),
                     {"type": "assistant", "message": {"role": "user", "content": [{"type": "text", "text": ASK}]}},
                     {"type": "attachment", "attachment": {"type": "queued_command", "prompt": ASK, "origin": {"kind": "peer"}}},
                     typed(PASTED.format(ASK))):
            self.assertFalse(self.ask(line), line)

    def test_a_short_stop_takes_it_back_until_handed_over_again(self):
        for stop in ("멈춰", "이제 그만", "여기서 멈춰라.", "작업 중단해라", "그만해 주세요"):
            self.assertFalse(self.ask(typed(ASK), typed(stop)), stop)
            self.assertTrue(self.ask(typed(stop), typed(ASK)), stop)
        for other in ("왜 멈춰?", "왜 또 멈춰", "안 멈춰", "서버가 멈춰 있으면 다시 켜라", "그만두지 말고 해라", PASTED.format("멈춰"), "멈춘 까닭이 뭐냐"):
            self.assertTrue(self.ask(typed(ASK), typed(other)), other)

    def test_unreadable(self):
        self.assertFalse(handed_over(None))
        self.assertFalse(handed_over("/nonexistent/t.jsonl"))
        self.assertTrue(self.ask('{"type":"user", 까지 깨진 줄', typed(ASK)))


class TestActive(unittest.TestCase):
    NOW = datetime.datetime(2026, 12, 25, 9, 0)

    def active(self, content, now=None):
        return continuous_run.active(content, now or self.NOW)

    def test_until_two_hours_after_the_end(self):
        text = header("2026-12-25 10:00")
        self.assertTrue(self.active(text))
        self.assertTrue(self.active(text, datetime.datetime(2026, 12, 25, 12, 0)))
        self.assertFalse(self.active(text, datetime.datetime(2026, 12, 25, 12, 1)))

    def test_midnight_written_as_24(self):
        text = header("2026-12-31 24:00")
        self.assertTrue(self.active(text, datetime.datetime(2027, 1, 1, 1, 59)))
        self.assertFalse(self.active(text, datetime.datetime(2027, 1, 1, 2, 1)))

    def test_no_line_or_broken_line(self):
        for text in ("", None, "# 제목\n", header("2026-13-40 10:00"), header("2026-12-25 25:00"), header("9999-12-31 24:00"),
                     header("내일 오전 10시"), header("YYYY-MM-DD HH:MM")):
            self.assertFalse(self.active(text), text)

    def test_only_the_header_counts(self):
        """계획이나 직전 세션 요약에 인용된 줄로는 켜지지 않는다."""
        self.assertFalse(self.active("# 상태\n\n> **세션 ID**: S-1\n\n## Gate A\n> **연속 실행**: 2026-12-25 10:00 까지\n"))

    def test_running_needs_the_line_and_this_conversation(self):
        """같은 저장소에서 연 다른 대화는 문서의 줄만으로 켜지지 않는다."""
        with tempfile.TemporaryDirectory() as d:
            mine, other = os.path.join(d, "mine.jsonl"), os.path.join(d, "other.jsonl")
            for path, text in ((mine, ASK), (other, "Gate A start")):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(json.dumps(typed(text), ensure_ascii=False) + "\n")
            self.assertFalse(continuous_run.running(d, mine, self.NOW))          # 문서 없음
            doc = os.path.join(d, "CURRENT_SESSION.md")
            with open(doc, "w", encoding="utf-8") as f:
                f.write(header("2026-12-25 10:00"))
            self.assertTrue(continuous_run.running(d, mine, self.NOW))
            self.assertFalse(continuous_run.running(d, other, self.NOW))
            self.assertFalse(continuous_run.running(d, mine, datetime.datetime(2026, 12, 26)))
            with open(doc, "wb") as f:
                f.write(b"\xff\xfe\x00")
            self.assertFalse(continuous_run.running(d, mine, self.NOW))


class TestRules(unittest.TestCase):

    def test_fits_the_hook_output_limit_and_names_what_is_never_done(self):
        rules = continuous_run.RULES
        self.assertLess(len(rules), 4000)
        for part in ("삭제", "돈이 드는 일", "메시지", "비밀값", "처음 가는 곳", "남긴 일", "멈춘 것이 아님", "/commit-up", "doc-cleanup"):
            self.assertIn(part, rules)
        self.assertRegex(rules, r"비밀값\([^)]*\)이 든 파일은 .*커밋하거나 push 하지 않는다")
        self.assertRegex(rules, r"「멈춰」.*`\*\*연속 실행\*\*` 줄부터 지우고")

    def test_commit_up_is_not_called_twice(self):
        """`/gate-e` 가 스스로 `/commit-up` 까지 하므로, 규칙이 또 부르게 하면 한 회차에 두 번 돈다 (CLOSE-COMMIT-1)."""
        rule2 = next(ln for ln in continuous_run.RULES.splitlines() if ln.startswith("2. "))
        self.assertRegex(rule2, r"`/gate-e` 가 `/commit-up` 까지 했으면 다시 부르지 않는다")
        self.assertIn("커밋 앞에서 멈췄으면 그 까닭", rule2)

    def test_the_line_it_teaches_is_the_line_it_reads(self):
        """규칙이 적으라는 줄에 시각만 넣으면 그대로 읽힌다."""
        line = next(ln.strip().strip("`") for ln in continuous_run.RULES.splitlines() if "> **연속 실행**" in ln)
        filled = line.replace("YYYY-MM-DD HH:MM", "2026-12-25 10:00")
        self.assertNotEqual(line, filled)
        self.assertTrue(continuous_run.active(f"# 상태\n\n{filled}\n\n## 대시보드\n", datetime.datetime(2026, 12, 25, 9)))

    def test_prints_in_utf8_whatever_the_locale(self):
        proc = subprocess.run([sys.executable, continuous_run.__file__], capture_output=True, stdin=subprocess.DEVNULL,
                              env={**os.environ, "PYTHONIOENCODING": "cp949"})
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        self.assertEqual(proc.stdout.decode("utf-8").replace("\r\n", "\n"), continuous_run.RULES)


if __name__ == "__main__":
    unittest.main(verbosity=2)
