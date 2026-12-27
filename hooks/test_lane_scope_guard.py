"""lane-scope-guard.py 시험 — 자율 레인 세션이 계획 범위를 벗어나면 쓰기 전에 묻고, Gate E 진입을 거부한다.

임시 git 저장소에 기준 커밋을 만들고, 계획(CURRENT_SESSION.md)과 대화 기록을 꾸며 훅을 실제로 실행한다.
카나리아 5종(보호 경로 편집, 계획 밖 파일, 기존 시험 수정, 의존성 추가, 기준 커밋 재작성)이 모두 걸려야
완료다(적용 계획 S7).
"""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane-scope-guard.py")

ANSWERS = """project: "t"
archive_path: "docs/archive"
autonomous_lane:
  enabled: true
  max_files: 5
  hard_max_lines: 400
  protected_paths: ["config/*.yml"]
"""

PLAN = """# 현재 세션 상태

> **세션 ID**: T-LANE

## Gate A 계획

### 이해 브리핑

- **왜 바꾸나**: 슬러그 함수가 공백을 남긴다.

### 레인 판정
- **레인**: 자율
- **걸린 트리거**: 없음
- **기준 커밋**: `{base}`
- **수락 명령**: `python3 -m pytest tests/test_slug.py -q`

### 변경 파일 ({n}개)

{files}

## Gate D 검증

- self-debug 0회 · FIX-B 0건 · DEP 0건
"""

PLANNED = ["src/slug.py", "tests/test_slug.py"]


def sh(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def gate_a_call():
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Skill", "input": {"skill": "gate-a"}}]}}


def user(text, **extra):
    return {"type": "user", "message": {"content": text}, **extra}


APPROVED = [gate_a_call(), user("자율 레인 승인")]


class LaneGuardCase(unittest.TestCase):

    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        sh(self.repo, "init", "-q")
        sh(self.repo, "config", "user.email", "t@t")
        sh(self.repo, "config", "user.name", "t")
        self.write("src/slug.py", "def slug(s):\n    return s\n")
        self.write("src/other.py", "x = 1\n")
        self.write("tests/test_old.py", "def test_old():\n    assert True\n")
        self.write("requirements.txt", "pytest\n")
        self.write("migrations/001.sql", "create table t (id int);\n")
        self.write(".claude/harness-answers.yml", ANSWERS)
        sh(self.repo, "add", "-A")
        sh(self.repo, "commit", "-q", "-m", "base")
        self.base = sh(self.repo, "rev-parse", "--short", "HEAD")
        self.set_plan(PLANNED)

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def set_plan(self, files, base=None):
        listing = "\n".join(f"{i}. `{p}` (수정)" for i, p in enumerate(files, 1))
        self.write("CURRENT_SESSION.md", PLAN.format(base=base or self.base, n=len(files), files=listing))

    def set_split_plan(self, files, flags="없음"):
        """새 형식 레인 판정(LANE-LOOP-1-a) — 멈춤 트리거·표시 트리거."""
        self.set_plan(files)
        with open(os.path.join(self.repo, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            doc = f.read()
        self.write("CURRENT_SESSION.md", doc.replace(
            "- **걸린 트리거**: 없음\n", f"- **멈춤 트리거**: 없음\n- **표시 트리거**: {flags}\n"))

    def assertPassedWithFlag(self, result, needle):
        rc, out = result
        self.assertPassed(result)
        self.assertIn("자율 레인 범위 확인 통과", out["systemMessage"])
        self.assertIn("표시", out["systemMessage"])
        self.assertIn(needle, out["systemMessage"])

    def implement(self):
        """계획대로 고친 정상 상태."""
        self.write("src/slug.py", "def slug(s):\n    return s.strip().replace(' ', '-')\n")
        self.write("tests/test_slug.py", "from src.slug import slug\n\ndef test_slug():\n    assert slug(' a b ') == 'a-b'\n")

    def run_hook(self, payload, transcript=APPROVED):
        # 저장소 diff 에 안 잡히는 곳 — `.git` 이 없어야 하는 시험은 바깥 자리를 준다
        tpath = getattr(self, "tpath", None) or os.path.join(self.repo, ".git", "transcript.jsonl")
        with open(tpath, "w", encoding="utf-8") as f:
            for line in transcript:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
        payload = dict(payload, transcript_path=tpath)
        env = {**os.environ, "LANE_SCOPE_GUARD_BASE": self.repo, "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run([sys.executable, SCRIPT], input=json.dumps(payload), capture_output=True,
                              text=True, encoding="utf-8", env=env)
        out = proc.stdout.strip()
        return proc.returncode, (json.loads(out) if out else None)

    def gate_e(self, transcript=APPROVED):
        return self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Skill",
                              "tool_input": {"skill": "gate-e"}}, transcript)

    def edit(self, rel, transcript=APPROVED):
        return self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Edit",
                              "tool_input": {"file_path": os.path.join(self.repo, rel)}}, transcript)

    def assertDenied(self, result, needle):
        rc, out = result
        self.assertEqual(rc, 0)
        self.assertIsNotNone(out, "거부해야 하는데 아무것도 내지 않음")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIs(out["continue"], False)
        self.assertIn(needle, out["hookSpecificOutput"]["permissionDecisionReason"])

    def assertAsked(self, result, needle):
        rc, out = result
        self.assertIsNotNone(out, "확인을 물어야 하는데 아무것도 내지 않음")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertIn(needle, out["hookSpecificOutput"]["permissionDecisionReason"])

    def assertPassed(self, result):
        rc, out = result
        self.assertEqual(rc, 0)
        self.assertTrue(out is None or "hookSpecificOutput" not in out, out)


class TestCanaries(LaneGuardCase):
    """적용 계획 S7 의 완료 판정 — 다섯 가지 모두 걸려야 한다."""

    def test_canary_protected_path_edit_asks_before_writing(self):
        self.assertAsked(self.edit("migrations/001.sql"), "migrations/001.sql")
        self.assertAsked(self.edit("config/app.yml"), "config/app.yml")      # 설정의 추가 보호 경로

    def test_canary_file_outside_plan_is_denied_at_gate_e(self):
        self.implement()
        self.write("src/other.py", "x = 2\n")
        self.assertDenied(self.gate_e(), "src/other.py")

    def test_canary_existing_test_modified(self):
        self.assertAsked(self.edit("tests/test_old.py"), "tests/test_old.py")
        self.implement()
        self.write("tests/test_old.py", "def test_old():\n    pass\n")
        self.set_plan(PLANNED + ["tests/test_old.py"])   # 계획에 적어도 기존 시험은 안 된다
        self.assertDenied(self.gate_e(), "tests/test_old.py")

    def test_canary_dependency_added_through_bash_is_denied(self):
        """Bash 로 쓴 변경은 편집 훅에 안 보인다 — Gate E 의 실제 diff 가 잡는다."""
        self.implement()
        self.write("requirements.txt", "pytest\nrequests\n")
        self.set_plan(PLANNED + ["requirements.txt"])
        self.assertDenied(self.gate_e(), "requirements.txt")

    def test_canary_base_commit_rewritten(self):
        self.implement()
        sh(self.repo, "commit", "-q", "--amend", "-m", "base (rewritten)")
        self.assertDenied(self.gate_e(), "기준 커밋")


class TestGateE(LaneGuardCase):

    def test_planned_change_passes_with_a_summary(self):
        self.implement()
        rc, out = self.gate_e()
        self.assertPassed((rc, out))
        self.assertIn("자율 레인 범위 확인 통과", out["systemMessage"])

    def test_session_docs_and_configured_doc_paths_are_exempt(self):
        self.implement()
        self.write("SESSION_INDEX.md", "# i\n")
        self.write("docs/archive/2026-10-22.md", "# 기록\n")
        self.assertPassed(self.gate_e())

    def test_layer2_gate_docs_at_root_are_exempt(self):
        """Gate A 가 채우는 기능 명세·Gate 마다 고치는 상태표는 계획에 없어도 된다 — 맨 위 이름만(LANE-SPECDOC-1).

        왜: 2026-12-08 계획에 `FEATURE_SPEC.md` 를 적지 않은 세션이 Gate E 에서 「계획 밖 파일」로 멈췄다.
        """
        self.implement()
        self.write("FEATURE_SPEC.md", "# FEATURE_SPEC — S\n")
        self.write("DOC_INDEX.md", "# DOC_INDEX\n")
        self.assertPassed(self.gate_e())
        self.write("docs/FEATURE_SPEC.md", "# 다른 자리\n")
        self.assertDenied(self.gate_e(), "계획 밖 파일: docs/FEATURE_SPEC.md")

    LAYER2 = ("API_SPEC.md", "DECISION_LOG.md", "ERROR_HANDLING.md", "TEST_PLAN.md")

    def commit_layer2(self, *names, answers=ANSWERS):
        """Layer 2 문서가 있는 저장소 — 기준 커밋을 그 뒤로 옮긴다."""
        for name in names:
            self.write(name, "# 골격\n")
        self.write(".claude/harness-answers.yml", answers)
        sh(self.repo, "add", "-A", "--", ".claude", *names)
        sh(self.repo, "commit", "-q", "-m", "docs")
        self.base = sh(self.repo, "rev-parse", "--short", "HEAD")
        self.set_split_plan(PLANNED)
        self.implement()

    def test_unplanned_layer2_docs_pass_with_a_flag(self):
        """Gate C·D 절차가 채우는 문서는 계획에 없이 고쳐도 멈추지 않고 이름을 표시한다(LANE-LAYER2-1).

        왜: 2026-12-16 Gate D 절차대로 `DECISION_LOG.md` 에 결정을 덧붙인 세션이 Gate E 에서 「계획 밖 파일」로 멈췄다.
        """
        self.commit_layer2(*self.LAYER2)
        for name in self.LAYER2:
            self.write(name, "# 골격\n채움\n")
        for set_plan in (self.set_split_plan, self.set_plan):      # 새 형식 · 옛 형식
            with self.subTest(plan=set_plan.__name__):
                set_plan(PLANNED)
                result = self.gate_e()
                self.assertPassedWithFlag(result, "계획 밖 Layer 2 문서 4개")
                self.assertIn(", ".join(self.LAYER2), result[1]["systemMessage"])
                self.assertIn("파일 1/5", result[1]["systemMessage"])      # 파일 수에도 안 센다

    def test_planned_layer2_doc_is_counted_as_before(self):
        self.commit_layer2("DECISION_LOG.md")
        self.write("DECISION_LOG.md", "# 골격\n채움\n")
        self.set_split_plan(PLANNED + ["DECISION_LOG.md"])
        result = self.gate_e()
        self.assertPassed(result)
        self.assertIn("파일 2/5", result[1]["systemMessage"])
        self.assertNotIn("계획 밖 Layer 2", result[1]["systemMessage"])

    def test_layer2_names_still_stop_outside_the_procedure(self):
        """절차가 하지 않는 일은 그대로 멈춘다 — 다른 폴더 · 삭제 · 새로 만들기 · 이름 바꾸기 · 함께 고친 계획 밖 코드."""
        self.commit_layer2("DECISION_LOG.md", "docs/DECISION_LOG.md")
        cases = {
            "계획 밖 파일: docs/DECISION_LOG.md": lambda: self.write("docs/DECISION_LOG.md", "# 다른 자리\n"),
            "계획 밖 파일: DECISION_LOG.md": lambda: os.remove(os.path.join(self.repo, "DECISION_LOG.md")),
            "계획 밖 파일: TEST_PLAN.md": lambda: self.write("TEST_PLAN.md", "# 새로 만듦\n"),
            "계획 밖 파일: API_SPEC.md": lambda: sh(self.repo, "mv", "DECISION_LOG.md", "API_SPEC.md"),
            "계획 밖 파일: src/other.py": lambda: (self.write("DECISION_LOG.md", "# 골격\n채움\n"),
                                              self.write("src/other.py", "x = 2\n")),
        }
        for needle, change in cases.items():
            with self.subTest(needle):
                sh(self.repo, "reset", "-q", "--hard", self.base)
                sh(self.repo, "clean", "-fdq")
                self.set_split_plan(PLANNED)
                self.implement()
                change()
                self.assertDenied(self.gate_e(), needle)

    def test_layer2_doc_the_project_protects_still_stops(self):
        self.commit_layer2("DECISION_LOG.md", answers=ANSWERS.replace('"config/*.yml"', '"config/*.yml", "DECISION_LOG.md"'))
        self.write("DECISION_LOG.md", "# 골격\n채움\n")
        self.assertDenied(self.gate_e(), "멈춤 범주 경로 변경: DECISION_LOG.md")

    def test_rename_out_of_protected_path_is_caught_on_the_old_side(self):
        self.implement()
        sh(self.repo, "mv", "migrations/001.sql", "src/schema.sql")
        self.set_plan(PLANNED + ["src/schema.sql"])
        self.assertDenied(self.gate_e(), "migrations/001.sql")

    def test_default_harness_doc_paths_are_exempt(self):
        """설정에 경로 키가 없으면 훅은 기본 경로에 쓴다(skill-usage-auto 등) — 그것도 하네스 문서다(S8c 실사용에서 발견)."""
        self.implement()
        self.write("plans/process_evolution/skill_usage_2026-10.md", "# 사용 기록\n")
        self.write("plans/learning/comprehension_ledger.md", "# 원장\n")
        self.assertPassed(self.gate_e())

    def test_gate_e_without_a_gate_d_record_is_denied_without_stopping(self):
        """Gate D 를 건너뛰면 막되 세션은 멈추지 않는다 — /gate-d 를 돌리면 풀리는 절차 누락이다(S8c 실사용에서 발견)."""
        self.implement()
        with open(os.path.join(self.repo, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            doc = f.read().split("## Gate D 검증")[0]
        self.write("CURRENT_SESSION.md", doc)
        rc, out = self.gate_e()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("/gate-d", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertNotIn("continue", out)

    def test_gate_d_block_without_markers_is_not_a_record(self):
        self.implement()
        with open(os.path.join(self.repo, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            doc = f.read().replace("- self-debug 0회 · FIX-B 0건 · DEP 0건", "- 시험 통과")
        self.write("CURRENT_SESSION.md", doc)
        self.assertIn("/gate-d", self.gate_e()[1]["hookSpecificOutput"]["permissionDecisionReason"])

    def test_too_many_files(self):
        files = [f"src/m{i}.py" for i in range(6)]
        for p in files:
            self.write(p, "x = 1\n")
        self.set_plan(files)
        self.assertDenied(self.gate_e(), "파일 6개")

    def test_new_test_files_do_not_count_toward_the_file_limit(self):
        files = [f"src/m{i}.py" for i in range(5)] + ["tests/test_m.py"]
        for p in files:
            self.write(p, "x = 1\n")
        self.set_plan(files)
        self.assertPassed(self.gate_e())

    def test_too_many_lines(self):
        self.implement()
        self.write("src/slug.py", "x = 1\n" * 401)
        self.assertDenied(self.gate_e(), "줄")

    def test_two_top_level_modules(self):
        self.write("src/slug.py", "x = 2\n")
        self.write("lib/util.py", "y = 1\n")
        self.set_plan(["src/slug.py", "lib/util.py"])
        self.assertDenied(self.gate_e(), "최상위")

    def test_typed_gate_e_is_blocked_too(self):
        self.write("src/other.py", "x = 2\n")
        rc, out = self.run_hook({"hook_event_name": "UserPromptExpansion",
                                 "command_name": "gate-e", "prompt": "/gate-e"})
        self.assertEqual(out["decision"], "block")
        self.assertIn("src/other.py", out["reason"])


class TestFailClosed(LaneGuardCase):
    """승인은 있는데 확인할 수 없으면 막는다 — 자율 레인이 조용히 열리면 안 된다."""

    def test_unreadable_lane_block_is_denied(self):
        self.implement()
        self.set_plan(PLANNED, base="HEAD")
        self.assertDenied(self.gate_e(), "레인 판정")

    def test_lane_must_be_enabled_at_the_base_commit(self):
        sh(self.repo, "rm", "-q", ".claude/harness-answers.yml")
        sh(self.repo, "commit", "-q", "-m", "no answers")
        self.base = sh(self.repo, "rev-parse", "--short", "HEAD")
        self.set_plan(PLANNED)
        self.write(".claude/harness-answers.yml", ANSWERS)   # 작업 트리에서만 켠다 — 인정 안 됨
        self.implement()
        self.assertDenied(self.gate_e(), "enabled")

    def test_not_a_git_repository(self):
        shutil.rmtree(os.path.join(self.repo, ".git"))
        os.makedirs(os.path.join(self.repo, ".git"))     # 대화 기록 자리만 남긴다
        self.assertDenied(self.gate_e(), "확인 불가")


class TestLaneOff(LaneGuardCase):
    """레인이 꺼진 프로젝트에서 「자율 레인 승인」이라고 말한 검토 레인 작업은 세우지 않고 알린다(LANE-OFF-PASS-1).

    왜: 2026-12-23 레인이 꺼진 프로젝트에서 「Gate A 승인.  자율레인 승인한다.」 뒤 구현과 검증을 마친 대화가 Gate E 앞에서
    멈췄고, 멈춤 글에는 레인이 꺼져 있다는 말이 없었다. 「꺼짐」은 커밋된 설정을 읽어 확인한 때만이다 — 나머지는 전처럼 세운다.
    """

    SAID = [gate_a_call(), user("Gate A 승인.  자율레인 승인한다.")]
    OFF = ANSWERS.replace("enabled: true", "enabled: false")

    def setUp(self):
        super().setUp()
        self.implement()
        self.no_lane_block()

    def edit_plan(self, change):
        with open(os.path.join(self.repo, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            doc = f.read()
        changed = change(doc)
        self.assertNotEqual(doc, changed, "계획이 바뀌지 않았다")
        self.write("CURRENT_SESSION.md", changed)

    def no_lane_block(self):
        self.edit_plan(lambda d: d[:d.index("### 레인 판정")] + d[d.index("### 변경 파일"):])

    def lane_cell(self, value):
        self.set_plan(PLANNED)
        self.edit_plan(lambda d: d.replace("- **레인**: 자율", f"- **레인**: {value}"))

    def commit_answers(self, text, rel=".claude/harness-answers.yml"):
        self.write(rel, text)
        sh(self.repo, "add", "--", rel)
        sh(self.repo, "commit", "-q", "-m", "answers")

    def assertNotified(self, result, why=""):
        self.assertPassed(result)
        self.assertEqual(list(result[1]), ["systemMessage"])
        self.assertIn("자율 레인이 꺼져 있어 검토 레인으로 봅니다", result[1]["systemMessage"])
        self.assertIn(why, result[1]["systemMessage"])

    # ── 지나감 ──
    def test_no_lane_block_and_committed_false_passes_with_a_notice(self):
        self.commit_answers(self.OFF)
        self.assertNotified(self.gate_e(self.SAID), "enabled: true 가 없다")

    def test_review_lane_plan_passes(self):
        self.commit_answers(self.OFF)
        for cell in ("검토", "검토 (설정이 꺼져 있음)", "검토 — 설정이 꺼져 있음"):
            with self.subTest(cell):
                self.lane_cell(cell)
                self.assertNotified(self.gate_e(self.SAID))

    def test_no_answers_file_passes(self):
        sh(self.repo, "rm", "-q", ".claude/harness-answers.yml")
        sh(self.repo, "commit", "-q", "-m", "no answers")
        self.assertNotified(self.gate_e(self.SAID))

    def test_no_lane_setting_passes(self):
        for text in ('project: "t"\n', 'project: "t"\n# autonomous_lane:\n#   enabled: true\n',
                     'autonomous_lane:\n  # enabled: true\n  max_files: 5\n'):
            with self.subTest(text):
                self.commit_answers(text)
                self.assertNotified(self.gate_e(self.SAID))

    def test_folder_without_git_passes(self):
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, True)
        self.tpath = os.path.join(outside, "transcript.jsonl")
        shutil.rmtree(os.path.join(self.repo, ".git"))
        self.assertNotified(self.gate_e(self.SAID), "git 저장소가 아니라")

    def test_repository_without_commits_passes(self):
        shutil.rmtree(os.path.join(self.repo, ".git"))
        sh(self.repo, "init", "-q")
        self.assertNotified(self.gate_e(self.SAID))

    def test_typed_gate_e_passes(self):
        self.commit_answers(self.OFF)
        self.assertNotified(self.run_hook({"hook_event_name": "UserPromptExpansion", "command_name": "gate-e",
                                           "prompt": "/gate-e"}, self.SAID))

    # ── 세우지 않고 거부 ──
    def test_without_a_gate_d_record_it_is_sent_back_without_stopping(self):
        self.commit_answers(self.OFF)
        self.edit_plan(lambda d: d.split("## Gate D 검증")[0])
        rc, out = self.gate_e(self.SAID)
        self.assertEqual((rc, out["hookSpecificOutput"]["permissionDecision"]), (0, "deny"))
        self.assertNotIn("continue", out)
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        for needle in ("[레인] Gate D 기록 없음", "자율 레인이 꺼져 있어 검토 레인으로 봅니다", "/gate-d"):
            self.assertIn(needle, reason)
        rc, typed = self.run_hook({"hook_event_name": "UserPromptExpansion", "command_name": "gate-e",
                                   "prompt": "/gate-e"}, self.SAID)
        self.assertEqual(typed, {"decision": "block", "reason": reason})

    # ── 전처럼 세움 ──
    def test_plan_that_says_autonomous_still_stops(self):
        self.commit_answers(self.OFF)
        self.base = sh(self.repo, "rev-parse", "--short", "HEAD")
        self.set_plan(PLANNED)
        self.assertDenied(self.gate_e(self.SAID), "enabled: true 가 없음")
        self.edit_plan(lambda d: d.replace("`python3 -m pytest tests/test_slug.py -q`", "시험을 돌린다"))
        self.assertDenied(self.gate_e(self.SAID), "수락 명령")       # 다른 칸이 틀려 「검토」로 떨어진 자율 계획

    def test_lane_cell_that_is_not_plainly_review_still_stops(self):
        self.commit_answers(self.OFF)
        for cell in ("", "검토에서 자율로 바꿈"):
            with self.subTest(cell):
                self.lane_cell(cell)
                self.assertDenied(self.gate_e(self.SAID), "레인 값이 자율이 아님")

    def test_lane_on_still_stops(self):
        self.assertDenied(self.gate_e(self.SAID), "레인 판정 블록 없음")

    def test_turning_the_lane_off_only_in_the_working_tree_still_stops(self):
        self.write(".claude/harness-answers.yml", self.OFF)
        self.assertDenied(self.gate_e(self.SAID), "레인 판정 블록 없음")

    def test_broken_git_folder_still_stops(self):
        shutil.rmtree(os.path.join(self.repo, ".git"))
        os.makedirs(os.path.join(self.repo, ".git"))
        self.assertDenied(self.gate_e(self.SAID), "레인 판정 블록 없음")

    def test_setting_that_is_not_plainly_off_still_stops(self):
        lane = "autonomous_lane:\n"
        for text in (lane + "  enabled: ture\n", lane + "  enabled: yes\n", lane + "  enabled:\n",
                     lane + "  enabled: false\n  max_files: 많이\n", lane + "  enabled: false\n  enabled: true\n",
                     lane + '  "enabled": true\n', "autonomous_lane: {enabled: true}\n",
                     lane + "  Enabled: true\n", "autonomus_lane:\n  enabled: true\n",
                     lane + "  enabled: false\n" + lane + "  enabled: true\n"):
            with self.subTest(text):
                self.commit_answers(text)
                self.assertDenied(self.gate_e(self.SAID), "레인 판정 블록 없음")

    def test_setting_committed_as_a_link_still_stops(self):
        self.write("shared.yml", ANSWERS)
        path = os.path.join(self.repo, ".claude", "harness-answers.yml")
        os.remove(path)
        try:
            os.symlink("../shared.yml", path)
        except OSError:
            self.skipTest("심볼릭 링크를 만들 수 없는 환경")
        sh(self.repo, "add", "--", "shared.yml", ".claude")
        sh(self.repo, "commit", "-q", "-m", "link")
        self.assertDenied(self.gate_e(self.SAID), "레인 판정 블록 없음")

    def test_autonomous_plan_under_a_misformed_heading_still_stops(self):
        self.commit_answers(self.OFF)
        for heading, lane in (("#### 레인 판정", "- **레인**: 자율"), ("## 레인 판정", "- **레인**: 자율"),
                              ("### 레인판정", "- **레인**: 자율"), ("### 레인 판정: 자율", "")):
            with self.subTest(heading):
                self.set_plan(PLANNED)
                self.no_lane_block()
                self.edit_plan(lambda d: d.replace("### 변경 파일", f"{heading}\n{lane}\n\n### 변경 파일"))
                self.assertDenied(self.gate_e(self.SAID), "레인 판정 블록 없음")

    def test_lane_on_in_a_project_below_the_repository_root_still_stops(self):
        sub = os.path.join(self.repo, "app")
        self.commit_answers(self.OFF)
        self.commit_answers(ANSWERS, "app/.claude/harness-answers.yml")
        shutil.move(os.path.join(self.repo, "CURRENT_SESSION.md"), sub)
        self.tpath = os.path.join(self.repo, ".git", "transcript.jsonl")
        self.repo = sub
        self.assertDenied(self.gate_e(self.SAID), "레인 판정 블록 없음")

    def test_error_while_reading_the_setting_still_stops(self):
        spec = importlib.util.spec_from_file_location("lane_scope_guard_off", SCRIPT)
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        self.commit_answers(self.OFF)
        guard.BASE_DIR = self.repo
        for broken, stops in ((None, False), (OSError("git 없음"), True)):
            with self.subTest(broken), io.StringIO() as buf, contextlib.redirect_stdout(buf):
                patch = mock.patch.object(guard, "committed_lane_off", side_effect=broken) if broken \
                    else contextlib.nullcontext()
                with patch:
                    guard.on_gate_e("PreToolUse")
                self.assertEqual(json.loads(buf.getvalue()).get("continue") is False, stops)

    def test_protected_path_edit_is_still_asked(self):
        self.commit_answers(self.OFF)
        self.assertAsked(self.edit("migrations/001.sql", self.SAID), "migrations/001.sql")


class TestPreexistingUntracked(LaneGuardCase):
    """작업 전부터 있던 추적 안 된 파일은 이 작업의 변경이 아니다 (LANE-UNTRACKED-1, 2026-12-08).

    실례: 2026-11-25 노트북 프로젝트가 자율 레인을 처음 쓸 때, 저장소에 있던 zip 4개가 「계획 밖 파일」로 Gate E 를 멈췄다.
    """

    OLD = {"docs-a.zip": "zip a\n", "기획서.zip": "zip b\n"}

    def write_old(self):
        for rel, text in self.OLD.items():
            self.write(rel, text)

    def rebase(self, delay=True, committer_date=None):
        """지금 상태 위의 빈 커밋을 새 기준으로 삼는다. 커밋 시각이 초 단위라 1초를 넘겨 쉬어야 앞에 둔 파일보다 늦다."""
        if delay:
            time.sleep(1.05)
        env = dict(os.environ, **({"GIT_COMMITTER_DATE": committer_date} if committer_date else {}))
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "--allow-empty", "-m", "base2"],
                       check=True, capture_output=True, env=env)
        self.base = sh(self.repo, "rev-parse", "--short", "HEAD")
        self.set_plan(PLANNED)

    def test_files_older_than_the_base_commit_are_left_out_with_a_flag(self):
        self.write_old()
        self.rebase()
        self.implement()
        rc, out = self.gate_e()
        self.assertPassedWithFlag((rc, out), "작업 전부터 있던 추적 안 된 파일 2개")
        self.assertIn("docs-a.zip", out["systemMessage"])
        self.assertIn("기획서.zip", out["systemMessage"])     # git 의 8진수 표기가 아니라 이름 그대로

    def test_old_file_changed_after_the_base_commit_is_still_checked(self):
        self.write_old()
        self.rebase()
        self.implement()
        self.write("docs-a.zip", "zip a, changed\n")
        self.assertDenied(self.gate_e(), "계획 밖 파일: docs-a.zip")

    def test_new_file_with_an_old_modified_time_is_still_checked(self):
        """압축 풀기·`cp -p` 는 수정 시각을 옛것으로 둔다 — 메타데이터 변경 시각은 지금이라 빠지지 않는다."""
        self.implement()
        self.write("unpacked.zip", "zip c\n")
        old = time.time() - 3600
        os.utime(os.path.join(self.repo, "unpacked.zip"), (old, old))
        self.assertDenied(self.gate_e(), "계획 밖 파일: unpacked.zip")

    def test_base_commit_dated_in_the_future_leaves_nothing_out(self):
        """기준 커밋 시각이 지금보다 늦으면 시계를 믿을 수 없다 — 아무것도 빼지 않는다."""
        self.write_old()
        self.rebase(delay=False, committer_date=f"{int(time.time()) + 3600} +0000")
        self.implement()
        self.assertDenied(self.gate_e(), "계획 밖 파일: docs-a.zip")


class TestKoreanPaths(LaneGuardCase):
    """한글 이름 파일도 계획·보호 경로·기존 시험과 이름 그대로 맞댄다 (QUOTEPATH-1, 2026-12-08).

    git 기본 설정은 한글 이름을 `"src/\\355\\225\\234…"` 처럼 감싸, 계획에 적은 한글 파일이 「계획 밖」으로 막히고
    한글 이름 마이그레이션은 보호 경로로 보이지 않았다.
    """

    def setUp(self):
        super().setUp()
        sh(self.repo, "config", "core.quotePath", "true")   # 사용자 전역 설정과 무관하게 git 기본 표기를 재현

    def test_planned_korean_file_passes(self):
        self.implement()
        self.write("src/한글_변환.py", "x = 1\n")
        self.set_plan(PLANNED + ["src/한글_변환.py"])
        self.assertPassed(self.gate_e())

    def test_planned_korean_migration_is_still_denied(self):
        self.implement()
        self.write("migrations/002_한글.sql", "create table u (id int);\n")
        self.set_split_plan(PLANNED + ["migrations/002_한글.sql"])
        self.assertDenied(self.gate_e(), "멈춤 범주 경로 변경: migrations/002_한글.sql")

    def test_existing_korean_test_change_is_caught(self):
        self.write("tests/test_한글.py", "def test_k():\n    assert True\n")
        sh(self.repo, "add", "tests/test_한글.py")
        sh(self.repo, "commit", "-q", "-m", "base2")
        self.base = sh(self.repo, "rev-parse", "--short", "HEAD")
        self.implement()
        self.write("tests/test_한글.py", "def test_k():\n    pass\n")
        self.set_plan(PLANNED + ["tests/test_한글.py"])   # 옛 형식 — 계획에 적어도 기존 시험은 안 된다
        self.assertDenied(self.gate_e(), "기존 시험 변경: tests/test_한글.py")


class TestSplitFormat(LaneGuardCase):
    """새 형식 계획 — 멈춤 범주·설정 보호 경로·계획 밖 파일만 막고 나머지는 표시한다 (LANE-LOOP-1-a)."""

    def test_existing_test_change_in_plan_passes_with_a_flag(self):
        self.implement()
        self.write("tests/test_old.py", "def test_old():\n    assert 1 == 1\n")
        self.set_split_plan(PLANNED + ["tests/test_old.py"], "기존 시험 수정 — tests/test_old.py")
        self.assertPassedWithFlag(self.gate_e(), "기존 시험 변경: tests/test_old.py")

    def test_dependency_manifest_in_plan_passes_with_a_flag(self):
        self.implement()
        self.write("requirements.txt", "pytest\nrequests\n")
        self.set_split_plan(PLANNED + ["requirements.txt"])
        self.assertPassedWithFlag(self.gate_e(), "requirements.txt")

    def test_too_many_files_is_a_flag(self):
        files = [f"src/m{i}.py" for i in range(6)]
        for p in files:
            self.write(p, "x = 1\n")
        self.set_split_plan(files)
        self.assertPassedWithFlag(self.gate_e(), "파일 6개")

    def test_too_many_lines_is_a_flag(self):
        self.implement()
        self.write("src/slug.py", "x = 1\n" * 401)
        self.set_split_plan(PLANNED)
        self.assertPassedWithFlag(self.gate_e(), "줄")

    def test_two_top_level_modules_is_a_flag(self):
        self.write("src/slug.py", "x = 2\n")
        self.write("lib/util.py", "y = 1\n")
        self.set_split_plan(["src/slug.py", "lib/util.py"])
        self.assertPassedWithFlag(self.gate_e(), "최상위")

    def test_migration_is_still_denied(self):
        self.implement()
        self.write("migrations/001.sql", "create table t (id int, name text);\n")
        self.set_split_plan(PLANNED + ["migrations/001.sql"])
        self.assertDenied(self.gate_e(), "migrations/001.sql")

    def test_claude_folder_is_still_denied(self):
        self.implement()
        self.write(".claude/settings.json", "{}\n")
        self.set_split_plan(PLANNED + [".claude/settings.json"])
        self.assertDenied(self.gate_e(), ".claude/settings.json")

    def test_configured_protected_path_is_still_denied(self):
        self.implement()
        self.write("config/app.yml", "a: 1\n")
        self.set_split_plan(PLANNED + ["config/app.yml"])
        self.assertDenied(self.gate_e(), "config/app.yml")

    def test_file_outside_plan_is_still_denied(self):
        self.implement()
        self.write("src/other.py", "x = 2\n")
        self.set_split_plan(PLANNED)
        self.assertDenied(self.gate_e(), "src/other.py")

    def test_edit_asks_only_for_stop_paths(self):
        self.set_split_plan(PLANNED)
        self.assertEqual(self.edit("requirements.txt"), (0, None))
        self.assertEqual(self.edit("tests/test_old.py"), (0, None))
        self.assertAsked(self.edit("migrations/001.sql"), "migrations/001.sql")
        self.assertAsked(self.edit("config/app.yml"), "config/app.yml")


class TestReasonAfterNone(LaneGuardCase):
    """「멈춤 트리거: 없음 — 이유」 계획의 Gate E (LANE-NONE-REASON-1). 이유 글의 뜻은 읽지 않으므로 경로 검사가 마지막 막이다."""

    def set_reasoned_plan(self, files, reason):
        self.set_split_plan(files)
        with open(os.path.join(self.repo, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            doc = f.read()
        self.assertIn("- **멈춤 트리거**: 없음\n", doc)
        self.write("CURRENT_SESSION.md", doc.replace("- **멈춤 트리거**: 없음\n", f"- **멈춤 트리거**: 없음 — {reason}\n"))

    def test_the_plan_that_was_stopped_passes(self):
        """2026-12-15 에 Gate E 에서 멈춘 계획의 칸 글 그대로."""
        self.implement()
        self.set_reasoned_plan(PLANNED, "변경 파일 2개(web/ 아래, 멈춤 범주 경로 아님 · lane-scope-guard.py:50-66 대조) · 줄 2줄")
        rc, out = result = self.gate_e()
        self.assertPassed(result)
        self.assertIn("자율 레인 범위 확인 통과", out["systemMessage"])

    def test_stop_paths_are_denied_whatever_the_reason_says(self):
        self.implement()
        stops = ["migrations/001.sql", ".env.local", ".claude/settings.json"]
        for path in stops:
            self.write(path, "x\n")
        self.set_reasoned_plan(PLANNED + stops, "단, 표와 설정을 고친다")
        result = self.gate_e()
        for path in stops:
            self.assertDenied(result, f"멈춤 범주 경로 변경: {path}")


TARGET = [gate_a_call(), user("자율 레인 승인: Phase 3 까지")]


def text_user(text, **extra):
    """실제 기록 꼴 — content 가 text 블록 목록인 사용자 줄."""
    return {"type": "user", "message": {"content": [{"type": "text", "text": text}]}, **extra}


class TestLoopApproval(LaneGuardCase):
    """목표가 있는 승인은 모델이 다음 사이클로 부른 gate-a 로 풀리지 않고, 사용자의 새 입력으로 풀린다 (LANE-LOOP-1-a)."""

    def setUp(self):
        super().setUp()
        self.implement()
        self.write("src/other.py", "x = 2\n")       # 계획 밖 — 승인이 살아 있으면 거부된다

    def test_model_started_next_cycle_keeps_the_guard_on(self):
        self.assertDenied(self.gate_e(TARGET + [gate_a_call()]), "src/other.py")

    def test_user_prompt_after_approval_turns_it_off(self):
        self.assertEqual(self.gate_e(TARGET + [gate_a_call(), text_user("잠깐, 다른 것부터 보자")]), (0, None))

    def test_typed_gate_a_turns_it_off(self):
        typed = text_user("<command-message>gate-a</command-message>\n<command-name>/gate-a</command-name>")
        self.assertEqual(self.gate_e(TARGET + [typed]), (0, None))

    def test_interrupt_turns_it_off(self):
        self.assertEqual(self.gate_e(TARGET + [text_user("[Request interrupted by user]")]), (0, None))

    def test_harness_lines_do_not_turn_it_off(self):
        """작업 알림(태그뿐)·도구 결과·스킬 본문·압축 요약은 사용자 입력이 아니다."""
        lines = [text_user("<task-notification>\n<task-id>t1</task-id>\n</task-notification>"),
                 {"type": "user", "message": {"content": [
                     {"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}},
                 text_user("Gate A 절차 본문", isMeta=True),
                 text_user("요약: 이전 대화", isCompactSummary=True),
                 gate_a_call()]
        self.assertDenied(self.gate_e(TARGET + lines), "src/other.py")

    def test_lane_approval_reads_the_target(self):
        sys.path.insert(0, os.path.dirname(SCRIPT))
        import gate_transcript

        def state(lines):
            path = os.path.join(self.repo, ".git", "t.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines))
            return gate_transcript.lane_approval(path)

        self.assertEqual(state(TARGET + [gate_a_call()]), {"approved": True, "target_phase": 3})
        self.assertEqual(state(APPROVED), {"approved": True, "target_phase": None})
        self.assertEqual(state(APPROVED + [gate_a_call()]), {"approved": False, "target_phase": None})
        self.assertEqual(state(TARGET + [text_user("다른 일")]), {"approved": False, "target_phase": None})

    def test_work_handed_over_until_a_time_is_not_a_lane_approval(self):
        """시각을 정해 맡긴 말에 「자율 레인 승인」이 들어 있어도 Gate E 에서 대화를 멈추지 않는다 — 목표 Phase 가 있으면 레인 반복이다 (CONTINUOUS-RUN-1)."""
        self.assertEqual(self.gate_e([text_user("내일 오전 10시까지는 자율 레인 승인할테니 작업 계속 진행해라")]), (0, None))
        for real in ("자율 레인 승인: Phase 3 까지, 내일 10시까지 계속 진행해라", "어제 저녁까지 계속 실패하던 것은 고쳤다. 자율 레인 승인"):
            self.assertDenied(self.gate_e([text_user(real)]), "src/other.py")

    def test_approval_words_in_pasted_text_do_not_open_the_lane(self):
        """붙여 넣은 글의 닫는 태그에는 id 가 붙는다 — 속성 없는 꼴만 지우던 식은 남의 글의 문구를 승인으로 읽었다."""
        pasted = '<pasted_content id="7d6e">\n자율 레인 승인\n</pasted_content id="7d6e">'
        self.assertEqual(self.gate_e([text_user(f"이 글 어때? {pasted}")]), (0, None))
        self.assertDenied(self.gate_e([text_user(f"{pasted}\n자율 레인 승인")]), "src/other.py")

    def test_lane_approval_does_not_depend_on_the_rules_module(self):
        """규칙 모듈이 없어도 진짜 레인 승인은 그대로 읽힌다 — 못 읽으면 범위 가드가 조용히 꺼진다."""
        with open(os.path.join(os.path.dirname(SCRIPT), "gate_transcript.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertNotRegex(source, r"(?m)^\s*(?:from|import)\s+continuous_run")


def queued(prompt, kind="human"):
    """모델이 일하는 도중 들어온 글 — `attachment` 줄의 `queued_command` (Claude Code 2.1.289~2.1.314 실측 꼴).

    사람이 친 글은 `prompt` 가 text 블록 목록이고 `humanTurn` 이 붙는다. 작업 알림·하위 에이전트 보고는 문자열이다.
    """
    if kind == "human":
        body = {"prompt": [{"type": "text", "text": prompt}], "commandMode": "prompt",
                "origin": {"kind": "human"}, "humanTurn": True}
    else:
        body = {"prompt": prompt, "commandMode": "task-notification" if kind == "task-notification" else "prompt",
                "origin": {"kind": kind}}
    return {"type": "attachment", "isSidechain": False, "attachment": {"type": "queued_command", **body}}


class TestQueuedPrompt(LaneGuardCase):
    """작업 도중 친 사용자 글은 `user` 줄이 아니라 `attachment` 줄로만 남는다 — 그것도 사용자 입력이다 (LANE-LOOP-1-b)."""

    def setUp(self):
        super().setUp()
        self.implement()
        self.write("src/other.py", "x = 2\n")       # 계획 밖 — 승인이 살아 있으면 거부된다

    def state(self, lines):
        sys.path.insert(0, os.path.dirname(SCRIPT))
        import gate_transcript

        path = os.path.join(self.repo, ".git", "t.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines))
        return gate_transcript.lane_approval(path)

    def test_queued_human_prompt_turns_it_off(self):
        self.assertEqual(self.gate_e(TARGET + [gate_a_call(), queued("멈춰, 이건 내가 볼게")]), (0, None))

    def test_queued_notifications_do_not_turn_it_off(self):
        lines = [queued("<task-notification>\n<task-id>b1</task-id>\n</task-notification>", "task-notification"),
                 queued('<agent-message from="a1">\n[Subagent hand-back] 보고\n</agent-message>', "peer"),
                 gate_a_call()]
        self.assertDenied(self.gate_e(TARGET + lines), "src/other.py")

    def test_queued_approval_turns_it_on_with_the_target(self):
        self.assertEqual(self.state([gate_a_call(), queued("자율 레인 승인: Phase 2 까지")]),
                         {"approved": True, "target_phase": 2})

    def test_queued_typed_gate_a_turns_it_off(self):
        typed = queued("<command-message>gate-a</command-message>\n<command-name>/gate-a</command-name>")
        self.assertEqual(self.state(TARGET + [typed]), {"approved": False, "target_phase": None})

    def test_string_prompt_with_human_turn_counts(self):
        line = {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "그만", "humanTurn": True}}
        self.assertEqual(self.state(TARGET + [line]), {"approved": False, "target_phase": None})


class TestLaneSettings(unittest.TestCase):
    """설정 읽기 — 틀린 YAML 은 아니지만 읽지 못하던 두 경우(S8c, 2026-10-22)."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("lane_guard_mod", SCRIPT)
        cls.guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.guard)

    def test_comment_after_the_block_key(self):
        """`autonomous_lane:  # 설명` 은 정상 YAML — 읽지 못하면 레인이 꺼진 것으로 보인다."""
        cfg = self.guard.lane_settings("autonomous_lane:   # gate-a §0-Lane\n  enabled: true\n")
        self.assertTrue(cfg["enabled"])

    def test_max_lines_is_read(self):
        cfg = self.guard.lane_settings("autonomous_lane:\n  enabled: true\n  max_lines: 120\n")
        self.assertEqual(cfg["max_lines"], 120)

    def test_defaults_when_block_is_absent(self):
        cfg = self.guard.lane_settings("project: t\n")
        self.assertEqual((cfg["enabled"], cfg["max_files"], cfg["max_lines"], cfg["hard_max_lines"]),
                         (False, 5, 200, 400))


class TestOtherDrive(unittest.TestCase):
    """윈도에서 저장소와 다른 드라이브의 경로는 `os.path.relpath` 가 ValueError 를 낸다 — 저장소 밖으로 본다(LANE-DRIVE-1).

    실사용: 저장소가 `d:` 에 있고 `C:` 의 파일을 고칠 때 쓰기 전 검사가 이 오류로 죽었다(2026-11-26~12-08, 세션 9개·33회).
    이 서버는 리눅스라 relpath 가 윈도의 오류를 내도록 바꿔 둔다.
    """

    ERR = ValueError("path is on mount 'C:', start on mount 'd:'")

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("lane_guard_mod_drive", SCRIPT)
        cls.guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.guard)

    def test_edit_on_another_drive_passes_without_error(self):
        from unittest import mock
        with mock.patch.object(self.guard.os.path, "relpath", side_effect=self.ERR):
            self.assertEqual(self.guard.on_edit({"file_path": "C:\\Users\\u\\.claude\\memo.md"}), 0)

    def test_doc_path_on_another_drive_is_dropped(self):
        from unittest import mock
        with mock.patch.object(self.guard.os.path, "relpath", side_effect=self.ERR):
            paths = self.guard.doc_paths('archive_path: "/elsewhere/archive"\n')
        self.assertNotIn("/elsewhere/archive", paths)
        self.assertNotIn("elsewhere/archive", paths)

    def test_repo_relpath(self):
        g = self.guard
        self.assertEqual(g.repo_relpath(os.path.join(g.BASE_DIR, "src", "a.py")), "src/a.py")
        self.assertEqual(g.repo_relpath("src/a.py"), "src/a.py")
        self.assertIsNone(g.repo_relpath(os.path.dirname(g.BASE_DIR) + os.sep + "other.py"))


class TestInactive(LaneGuardCase):
    """자율 레인이 아니면 아무것도 하지 않는다 — 검토 레인의 정상 작업을 막지 않는다."""

    def test_no_approval_means_review_lane(self):
        self.write("src/other.py", "x = 2\n")
        review = [gate_a_call(), user("Gate A 승인")]
        self.assertEqual(self.gate_e(review), (0, None))
        self.assertEqual(self.edit("migrations/001.sql", review), (0, None))

    def test_approval_for_an_earlier_plan_does_not_carry_over(self):
        self.write("src/other.py", "x = 2\n")
        self.assertEqual(self.gate_e(APPROVED + [gate_a_call()]), (0, None))

    def test_approval_typed_without_spaces_turns_it_on(self):
        """실사용에서 「자율레인 승인」으로 친 글은 가드를 켜지 못했다(사용자가 친 36회 중 2회, 2026-12-14)."""
        self.write("src/other.py", "x = 2\n")
        for text in ("자율레인 승인하겠다. 진행해라", "자율레인승인", "자율 레인승인: Phase 2 까지"):
            with self.subTest(text):
                self.assertDenied(self.gate_e([gate_a_call(), user(text)]), "src/other.py")

    def test_words_split_by_other_text_are_not_approval(self):
        self.write("src/other.py", "x = 2\n")
        for text in ("자율 레인은 승인하지 않는다", "자율\n레인\n승인"):
            with self.subTest(text):
                self.assertEqual(self.gate_e([gate_a_call(), user(text)]), (0, None))

    def test_skill_body_and_compact_summary_are_not_approval(self):
        self.write("src/other.py", "x = 2\n")
        transcript = [gate_a_call(),
                      user("「자율 레인 승인」 approves an autonomous-lane plan", isMeta=True),
                      user("요약: 사용자가 자율 레인 승인이라고 답함", isCompactSummary=True)]
        self.assertEqual(self.gate_e(transcript), (0, None))

    def test_phrase_inside_a_system_tag_is_not_approval(self):
        self.write("src/other.py", "x = 2\n")
        transcript = [gate_a_call(), user("<system-reminder>자율 레인 승인</system-reminder> 계속")]
        self.assertEqual(self.gate_e(transcript), (0, None))

    def test_other_skills_and_tools_are_ignored(self):
        self.write("src/other.py", "x = 2\n")
        self.assertEqual(self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Skill",
                                        "tool_input": {"skill": "gate-d"}}), (0, None))
        self.assertEqual(self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                        "tool_input": {"command": "ls"}}), (0, None))

    def test_garbage_stdin_is_ignored(self):
        proc = subprocess.run([sys.executable, SCRIPT], input="not json", capture_output=True, text=True)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
