"""lane_card.py 시험 — 자율 레인 검토 카드가 사실로 채워지고, 카드와 사람의 판정이 원장에 빠짐없이 남는다.

임시 git 저장소에 기준 커밋·계획(CURRENT_SESSION.md)·설정을 만들고 스크립트를 실제로 실행한다.
적용 계획 S8a 의 완료 판정은 「카드 판정이 원장에 100% 남음」이다.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane_card.py")

ANSWERS = """project: "t"
archive_path: "docs/archive"
autonomous_lane:
  enabled: true
  max_lines: 200
"""

PLAN = """# 현재 세션 상태

> **세션 ID**: T-CARD-1

## Gate A 계획

### 레인 판정
- **레인**: 자율
- **걸린 트리거**: 없음
- **기준 커밋**: `{base}`
- **수락 명령**: `{accept}`

### 변경 파일 (2개)

1. `src/slug.py` (수정)
2. `tests/test_slug.py` (생성)

## Gate D 검증

- 루프: self-debug {sd}회 · 수렴
- FIX-B {fb}건 · DEP 0건
"""


def sh(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True,
                          text=True).stdout.strip()


class CardCase(unittest.TestCase):
    ANSWERS = ANSWERS
    BASE_FILES = {}

    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        sh(self.repo, "init", "-q")
        sh(self.repo, "config", "user.email", "t@t")
        sh(self.repo, "config", "user.name", "t")
        self.write("src/slug.py", "def slug(s):\n    return s\n")
        self.write(".claude/harness-answers.yml", self.ANSWERS)
        for rel, text in self.BASE_FILES.items():
            self.write(rel, text)
        sh(self.repo, "add", "-A")
        sh(self.repo, "commit", "-q", "-m", "base")
        self.base = sh(self.repo, "rev-parse", "--short", "HEAD")
        self.set_plan()
        self.write("src/slug.py", "def slug(s):\n    return s.strip()\n")
        self.write("tests/test_slug.py", "def test_slug():\n    assert True\n")

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def set_plan(self, accept="python3 -c 'print(1)'", sd=0, fb=0, base=None):
        self.write("CURRENT_SESSION.md", PLAN.format(base=base or self.base, accept=accept, sd=sd, fb=fb))

    def run_card(self, *args):
        proc = subprocess.run([sys.executable, SCRIPT, *args, "--repo", self.repo], capture_output=True,
                              text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        return proc.returncode, proc.stdout, proc.stderr

    def ledger(self):
        path = os.path.join(self.repo, "docs", "archive", "lane-ledger.jsonl")
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]


class TestCard(CardCase):

    def test_card_is_written_to_the_ledger_as_pending(self):
        rc, out, _ = self.run_card("card", "--run")
        self.assertEqual(rc, 0)
        (entry,) = self.ledger()
        self.assertEqual((entry["kind"], entry["session_id"], entry["verdict"]), ("card", "T-CARD-1", "대기"))
        self.assertEqual(entry["base"], self.base)
        self.assertEqual(sorted(entry["files"]), ["src/slug.py", "tests/test_slug.py"])
        self.assertEqual(entry["acceptance"], [{"cmd": "python3 -c 'print(1)'", "rc": 0}])
        self.assertEqual(entry["scope_problems"], [])
        self.assertEqual(entry["flags"], [])
        self.assertIn("검토 카드", out)
        self.assertIn("「카드 승인」", out)

    def test_new_files_the_diff_command_leaves_out_are_named(self):
        """DIFF-NEWFILE-1: 「볼 곳: git diff <기준>」은 추적 안 된 새 파일을 보여 주지 않는다 — 카드가 말하지 않으면 다 본 줄 안다."""
        self.write("src/한글 이름.py", "x = 1\n")
        out = self.run_card("card", "--run")[1]
        line = next(ln for ln in out.splitlines() if ln.startswith("새 파일은 위 명령에"))
        self.assertIn("`tests/test_slug.py`", line)
        self.assertIn("`src/한글 이름.py`", line)
        self.assertNotIn("`src/slug.py`", line)              # 고친 파일은 git diff 에 나온다
        self.assertNotIn("CURRENT_SESSION.md", line)         # 세션 문서는 카드의 파일이 아니다
        self.assertNotIn("test_slug", sh(self.repo, "diff", "--name-only", self.base))
        sh(self.repo, "add", "-A")                           # 추가하면 `git diff <기준>` 에 나온다
        self.assertNotIn("새 파일은 위 명령에", self.run_card("card", "--run")[1])

    def test_files_older_than_the_base_commit_are_not_on_the_card(self):
        """작업 전부터 있던 추적 안 된 파일은 가드처럼 카드에서도 뺀다 (LANE-UNTRACKED-1)."""
        self.write("docs-a.zip", "zip a\n")
        time.sleep(1.05)                     # 커밋 시각이 초 단위 — 앞에 둔 파일보다 늦은 기준
        sh(self.repo, "commit", "-q", "--allow-empty", "-m", "base2")
        self.set_plan(base=sh(self.repo, "rev-parse", "--short", "HEAD"))
        self.write("tests/test_slug.py", "def test_slug():\n    assert True\n")   # 기준 뒤에 다시 쓴다 — 작업이 만든 파일
        rc, out, _ = self.run_card("card", "--run")
        self.assertEqual(rc, 0)
        (entry,) = self.ledger()
        self.assertEqual(sorted(entry["files"]), ["src/slug.py", "tests/test_slug.py"])
        self.assertEqual(entry["scope_problems"], [])
        self.assertTrue(any("작업 전부터 있던 추적 안 된 파일 1개" in f for f in entry["scope_flags"]), entry["scope_flags"])
        self.assertIn("docs-a.zip", out)

    def test_acceptance_command_is_rerun_and_failure_is_flagged(self):
        self.set_plan(accept="python3 -c 'import sys; sys.exit(3)'")
        rc, out, _ = self.run_card("card", "--run")
        entry = self.ledger()[0]
        self.assertEqual(entry["acceptance"][0]["rc"], 3)
        self.assertIn("수락 명령 실패", " ".join(entry["flags"]))
        self.assertIn("실패", out)

    def test_without_run_the_card_says_so(self):
        self.run_card("card")
        entry = self.ledger()[0]
        self.assertIsNone(entry["acceptance"][0]["rc"])
        self.assertIn("수락 명령 재실행 안 함", entry["flags"])

    def test_scope_violation_is_flagged(self):
        self.write("src/other.py", "x = 1\n")
        self.run_card("card", "--run")
        entry = self.ledger()[0]
        self.assertIn("계획 밖 파일: src/other.py", entry["scope_problems"])
        self.assertIn("범위 위반", " ".join(entry["flags"]))

    def test_markers_and_no_new_test_are_flagged(self):
        self.set_plan(sd=2, fb=1)
        os.remove(os.path.join(self.repo, "tests", "test_slug.py"))
        self.run_card("card", "--run")
        entry = self.ledger()[0]
        self.assertEqual((entry["self_debug"], entry["fix_b"], entry["dep"]), (2, 1, 0))
        flags = " ".join(entry["flags"])
        for needle in ("self-debug 2회", "FIX-B 1건", "새 시험 없음"):
            self.assertIn(needle, flags)

    def test_missing_markers_are_flagged(self):
        """표지가 없으면 error-topics 가드가 조용히 꺼진다 — 카드가 알린다."""
        with open(os.path.join(self.repo, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            doc = f.read().split("## Gate D 검증")[0]
        self.write("CURRENT_SESSION.md", doc)
        self.run_card("card", "--run")
        self.assertIn("Gate D 표지 없음", " ".join(self.ledger()[0]["flags"]))

    def test_rerun_gate_d_block_values_are_on_the_card(self):
        """Gate D 를 다시 돌면 재검증 블록의 표지가 카드·원장에 실린다 — 첫 블록의 낡은 FIX-B 가 남지 않는다 (GATE-D-LAST-1)."""
        self.set_plan(sd=2, fb=1)
        with open(os.path.join(self.repo, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            doc = f.read()
        self.write("CURRENT_SESSION.md", doc + "\n## Gate D 재검증\n\n- self-debug 0회 · FIX-B 0건 · DEP 0건\n")
        self.run_card("card", "--run")
        entry = self.ledger()[0]
        self.assertEqual((entry["self_debug"], entry["fix_b"], entry["dep"]), (0, 0, 0))
        flags = " ".join(entry["flags"])
        for needle in ("self-debug", "FIX-B", "Gate D 표지 없음"):
            self.assertNotIn(needle, flags)

    def test_planned_line_budget_overrun_is_flagged(self):
        self.write("src/slug.py", "x = 1\n" * 250)
        self.run_card("card", "--run")
        self.assertIn("계획 줄 수 초과", " ".join(self.ledger()[0]["flags"]))

    def test_unreadable_lane_block_still_leaves_a_card(self):
        self.set_plan(base="HEAD")
        rc, out, _ = self.run_card("card", "--run")
        self.assertEqual(rc, 0)
        entry = self.ledger()[0]
        self.assertEqual(entry["lane"], "검토")
        self.assertIn("레인 판정을 자율로 읽지 못함", " ".join(entry["flags"]))

    def test_missing_ledger_path_is_an_error_not_a_skip(self):
        self.write(".claude/harness-answers.yml", "project: \"t\"\n")
        rc, out, err = self.run_card("card", "--run")
        self.assertNotEqual(rc, 0)
        self.assertIn("archive_path", out + err)


class TestVerdict(CardCase):

    def test_verdict_is_appended_and_pending_is_cleared(self):
        self.run_card("card", "--run")
        rc, out, _ = self.run_card("pending")
        self.assertIn("T-CARD-1", out)
        rc, out, _ = self.run_card("verdict", "--verdict", "경미", "--note", "이름이 모호함")
        self.assertEqual(rc, 0)
        card, verdict = self.ledger()
        self.assertEqual((verdict["kind"], verdict["verdict"], verdict["note"]), ("verdict", "경미", "이름이 모호함"))
        self.assertEqual(verdict["card_id"], card["card_id"])
        rc, out, _ = self.run_card("pending")
        self.assertNotIn("T-CARD-1", out)

    def test_unknown_verdict_is_rejected(self):
        self.run_card("card", "--run")
        rc, _, _ = self.run_card("verdict", "--verdict", "좋음")
        self.assertNotEqual(rc, 0)
        self.assertEqual(len(self.ledger()), 1)

    def test_verdict_without_a_card_is_an_error(self):
        os.makedirs(os.path.join(self.repo, "docs", "archive"), exist_ok=True)
        rc, out, err = self.run_card("verdict", "--verdict", "승인")
        self.assertNotEqual(rc, 0)
        self.assertIn("카드", out + err)

    def test_earlier_pending_card_is_flagged_on_the_next_card(self):
        self.run_card("card", "--run")
        self.write("CURRENT_SESSION.md", PLAN.replace("T-CARD-1", "T-CARD-2").format(
            base=self.base, accept="python3 -c 'print(1)'", sd=0, fb=0))
        self.run_card("card", "--run")
        second = self.ledger()[1]
        self.assertIn("이전 카드 미판정 1건", " ".join(second["flags"]))
        self.assertEqual(sorted(second["files"]), ["src/slug.py", "tests/test_slug.py"])  # 원장 자신은 빠진다


# ── 반복 (LANE-LOOP-1-b) ─────────────────────────────────────────────

PLAN_DOC = """# 계획

## Phase 1 — 기반
- [x] 저장소를 만든다

## Phase 2 — 슬러그
- [ ] 슬러그가 공백을 지운다
- [ ] 슬러그가 소문자로 바꾼다

## Phase 3 — 문서
- [ ] 사용법을 적는다
"""

PLAN_LOOP = """# 현재 세션 상태

> **세션 ID**: {sid}

## Gate A 계획

### 레인 판정
- **레인**: 자율
- **멈춤 트리거**: 없음
- **표시 트리거**: 기존 시험 변경 — tests/test_old.py
- **기준 커밋**: `{base}`
- **수락 명령**: `{accept}`

### 변경 파일 (3개)

1. `src/slug.py` (수정)
2. `tests/test_slug.py` (생성)
3. `tests/test_old.py` (수정)

### 결정
- **결정**: 공백은 strip 으로 지운다 — 근거: DECISION_LOG 2026-11-01
- **결정**: 빈 문자열은 그대로 돌려준다 — 근거 없음 (권장안)

```markdown
- **결정**: 코드 블록 안의 예시 — 근거 없음
```

## Gate D 검증

- 루프: self-debug 0회 · 수렴
- FIX-B 0건 · DEP 0건
"""

LOOP_ANSWERS = ANSWERS + 'plan_tier: "1"\nsingle_plan_file: "docs/PLAN.md"\n'


class LoopCase(CardCase):
    """plan_tier 1 계획 문서가 있는 저장소. 한 사이클 = 기준 체크 → `card --run --target N` → 사이클 커밋."""
    ANSWERS = LOOP_ANSWERS
    BASE_FILES = {"docs/PLAN.md": PLAN_DOC, "tests/test_old.py": "def test_old():\n    assert True\n"}

    def setUp(self):
        super().setUp()
        self.write("tests/test_old.py", "def test_old():\n    assert 1 == 1\n")

    def set_plan(self, accept="python3 -c 'print(1)'", sd=0, fb=0, base=None, sid="T-LOOP-1"):
        self.write("CURRENT_SESSION.md", PLAN_LOOP.format(sid=sid, base=base or self.base, accept=accept))

    def edit_doc(self, old, new, rel="docs/PLAN.md"):
        with open(os.path.join(self.repo, rel), encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text)
        self.write(rel, text.replace(old, new))

    def check(self, *criteria):
        for c in criteria:
            self.edit_doc(f"- [ ] {c}", f"- [x] {c}")

    def commit(self, message="cycle"):
        sh(self.repo, "add", "-A")
        sh(self.repo, "commit", "-q", "-m", message)
        return sh(self.repo, "rev-parse", "--short", "HEAD")

    def cycle(self, *criteria, target=2):
        self.check(*criteria)
        _, out, _ = self.run_card("card", "--run", "--target", str(target))
        return out, self.commit()

    def next_cycle(self, base, sid="T-LOOP-2"):
        """다음 사이클의 계획 — 직전 사이클 커밋이 기준이다."""
        self.set_plan(base=base, sid=sid)
        self.write("src/slug.py", "def slug(s):\n    return s.strip().lower()\n")

    def next(self, target=2):
        return self.run_card("next", "--target", str(target))

    def assertStopped(self, out, needle):
        self.assertTrue(out.startswith("반복 판정: 멈춤 — "), out)
        self.assertIn(needle, out)
        self.assertIn("lane_card.py pending", out)

    @staticmethod
    def capped(n):
        return LOOP_ANSWERS.replace("  max_lines: 200\n", f"  max_lines: 200\n  max_cycles: {n}\n")


class TestLoopCard(LoopCase):

    def test_loop_card_carries_flags_decisions_and_checked_criteria(self):
        self.check("슬러그가 공백을 지운다")
        rc, out, _ = self.run_card("card", "--run", "--target", "2")
        self.assertEqual(rc, 0)
        (entry,) = self.ledger()
        self.assertEqual((entry["target"], entry["cycle"]), (2, 1))
        self.assertEqual(entry["scope_problems"], [])
        self.assertEqual(entry["scope_flags"], ["기존 시험 변경: tests/test_old.py"])
        self.assertEqual(entry["flag_triggers"], "기존 시험 변경 — tests/test_old.py")
        self.assertEqual(entry["decisions"], {"sourced": 1, "unsourced": ["빈 문자열은 그대로 돌려준다 — 근거 없음 (권장안)"]})
        self.assertEqual(entry["criteria_checked"], ["Phase 2: 슬러그가 공백을 지운다"])
        self.assertEqual(entry["criteria_removed"], [])
        self.assertEqual(entry["flags"], [])
        self.assertIn("반복 Phase 2 까지 · 사이클 1", out)
        self.assertIn("표시(진행함): 기존 시험 변경: tests/test_old.py", out)
        self.assertIn("근거 없음: 빈 문자열은 그대로 돌려준다", out)
        self.assertIn("next --target 2", out)
        self.assertNotIn("「카드 승인」", out)       # 판정은 반복이 끝난 뒤

    def test_removed_criterion_is_flagged(self):
        self.edit_doc("- [ ] 사용법을 적는다\n", "")
        self.run_card("card", "--run", "--target", "2")
        entry = self.ledger()[0]
        self.assertEqual(entry["criteria_removed"], ["Phase 3: 사용법을 적는다"])
        self.assertIn("완료 기준이 지워지거나 바뀜 1건", entry["flags"])

    def test_reworded_criterion_counts_as_removed(self):
        self.edit_doc("- [ ] 슬러그가 소문자로 바꾼다", "- [x] 소문자")
        self.run_card("card", "--run", "--target", "2")
        entry = self.ledger()[0]
        self.assertEqual(entry["criteria_removed"], ["Phase 2: 슬러그가 소문자로 바꾼다"])
        self.assertEqual(entry["criteria_checked"], ["Phase 2: 소문자"])

    def test_cards_of_the_same_loop_are_not_earlier_pending(self):
        _, first = self.cycle("슬러그가 공백을 지운다")
        self.next_cycle(first)
        _, out, _ = self.run_card("card", "--run", "--target", "2")
        second = self.ledger()[1]
        self.assertEqual(second["cycle"], 2)
        self.assertNotIn("이전 카드 미판정", " ".join(second["flags"]))
        self.assertEqual(second["files"], ["src/slug.py"])     # 직전 사이클 커밋이 기준
        self.assertIn("이 반복의 앞 카드 1장: T-LOOP-1", out)

    def test_pending_card_outside_the_loop_is_still_flagged(self):
        self.run_card("card", "--run")                          # 목표 없는 카드 — 반복 밖
        self.run_card("card", "--run", "--target", "2")
        self.assertIn("이전 카드 미판정 1건", self.ledger()[1]["flags"])


class TestNext(LoopCase):

    def test_continue_lists_the_remaining_criteria(self):
        self.cycle("슬러그가 공백을 지운다")
        rc, out, _ = self.next()
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("반복 판정: 계속 — Phase 2 까지 완료 기준 2/3 · 사이클 1/10"), out)
        self.assertIn("- Phase 2: 슬러그가 소문자로 바꾼다", out)
        self.assertNotIn("Phase 3", out)
        self.assertNotIn("pending", out)

    def test_goal_reached(self):
        self.cycle("슬러그가 공백을 지운다", "슬러그가 소문자로 바꾼다")
        _, out, _ = self.next()
        self.assertTrue(out.startswith("반복 판정: 목표 도달 — Phase 2 까지 완료 기준 3/3 · 사이클 1/10"), out)
        self.assertIn("lane_card.py pending", out)

    def test_cycle_cap(self):
        self.write(".claude/harness-answers.yml", self.capped(1))     # 상한은 반복을 시작한 커밋의 것 (SEC-FIX-2)
        sh(self.repo, "add", ".claude")
        sh(self.repo, "commit", "-q", "-m", "cap")
        self.set_plan(base=sh(self.repo, "rev-parse", "--short", "HEAD"))
        self.cycle("슬러그가 공백을 지운다")
        _, out, _ = self.next()
        self.assertTrue(out.startswith("반복 판정: 상한 도달 — Phase 2 까지 완료 기준 2/3 · 사이클 1/1"), out)
        self.assertIn("- Phase 2: 슬러그가 소문자로 바꾼다", out)

    def test_stops_without_a_plan_document_setting(self):
        self.write(".claude/harness-answers.yml", ANSWERS)
        self.commit("no plan")
        _, out, _ = self.next()
        self.assertStopped(out, "plan_tier 1 계획 문서")

    def test_stops_when_the_target_phase_is_missing(self):
        _, out, _ = self.next(7)
        self.assertStopped(out, "Phase 7 이 없음")

    def test_stops_when_the_phases_have_names_only(self):
        with open(os.path.join(self.repo, "docs/PLAN.md"), encoding="utf-8") as f:
            text = f.read()
        self.write("docs/PLAN.md", re.sub(r"^## Phase \d+", "## Phase 이름", text, flags=re.M))
        self.commit("named phases")
        rc, out, err = self.next(2)
        self.assertEqual((rc, err), (0, ""))
        self.assertStopped(out, "Phase 2 이 없음")

    def test_stops_on_a_phase_without_criteria(self):
        self.edit_doc("- [ ] 사용법을 적는다", "사용법을 적는다")
        self.commit("no criteria")
        _, out, _ = self.next(3)
        self.assertStopped(out, "체크박스)이 없는 Phase 3")

    def test_stops_without_a_card_of_this_loop(self):
        self.commit("no card")
        _, out, _ = self.next()
        self.assertStopped(out, "이 반복의 카드가 없음")

    def test_stops_when_the_last_cycle_failed(self):
        self.set_plan(accept="python3 -c 'import sys; sys.exit(3)'")
        self.cycle("슬러그가 공백을 지운다")
        _, out, _ = self.next()
        self.assertStopped(out, "막힘 — T-LOOP-1: 수락 명령 실패")

    def test_stops_when_a_criterion_was_removed(self):
        self.edit_doc("- [ ] 사용법을 적는다\n", "")
        self.cycle()
        _, out, _ = self.next()
        self.assertStopped(out, "완료 기준 지움·바뀜 1건")

    def test_stops_on_uncommitted_changes(self):
        self.check("슬러그가 공백을 지운다")
        self.run_card("card", "--run", "--target", "2")        # 사이클 커밋을 빠뜨림
        _, out, _ = self.next()
        self.assertStopped(out, "커밋 안 된 변경")

    def test_untracked_files_from_before_the_base_do_not_stop_the_loop(self):
        """작업 전부터 있던 추적 안 된 파일(폴더 안 · 한글 이름)은 카드·가드처럼 뺀다 (LANE-NEXT-UNTRACKED-1)."""
        self.write("old/notes-1.zip", "zip\n")
        self.write("기획서.zip", "zip\n")
        time.sleep(1.05)                     # 커밋 시각이 초 단위 — 앞에 둔 파일보다 늦은 기준
        sh(self.repo, "commit", "-q", "--allow-empty", "-m", "base2")
        self.set_plan(base=sh(self.repo, "rev-parse", "--short", "HEAD"))
        self.write("tests/test_slug.py", "def test_slug():\n    assert True\n")   # 기준 뒤에 다시 쓴다 — 작업이 만든 파일
        self.check("슬러그가 공백을 지운다")
        self.run_card("card", "--run", "--target", "2")
        sh(self.repo, "add", "-A", "--", ".", ":(exclude)old", ":(exclude)기획서.zip")   # 사이클 커밋에 작업 전 파일은 넣지 않는다
        sh(self.repo, "commit", "-q", "-m", "cycle")
        _, out, _ = self.next()
        self.assertEqual(out.splitlines()[0], "반복 판정: 계속 — Phase 2 까지 완료 기준 2/3 · 사이클 1/10 · 작업 전부터 있던 "
                                              "추적 안 된 파일 2개 — 커밋 안 된 변경에서 뺌: old/notes-1.zip, 기획서.zip")

    def test_untracked_file_made_in_the_cycle_still_stops(self):
        """이번 사이클이 만들고 커밋을 빠뜨린 파일은 작업 전 파일이 아니다 — 기준은 사이클 커밋(HEAD)이 아니라 카드의 기준 커밋."""
        self.check("슬러그가 공백을 지운다")
        self.run_card("card", "--run", "--target", "2")
        self.write("new/notes.txt", "memo\n")
        time.sleep(1.05)                     # 사이클 커밋이 이 파일보다 늦다 — HEAD 를 기준으로 잡으면 빠진다
        sh(self.repo, "add", "-A", "--", ".", ":(exclude)new")
        sh(self.repo, "commit", "-q", "-m", "cycle")
        _, out, _ = self.next()
        self.assertStopped(out, "커밋 안 된 변경 1개 — new/notes.txt")    # 폴더 `new/` 가 아니라 파일 이름


class TestNextChecksWhatCameAfterTheCard(LoopCase):
    """범위 검사는 사이클 커밋 전에 한 번이다 — 그 뒤 커밋에 들어간 것은 이어 갈지 정할 때 본다 (SEC-FIX-2)."""

    def after_card(self, rel, text, *criteria):
        """카드를 남긴 뒤 파일 하나를 더 쓰고 사이클 커밋에 함께 넣는다 → next 의 출력."""
        self.check(*(criteria or ("슬러그가 공백을 지운다",)))
        self.run_card("card", "--run", "--target", "2")
        self.write(rel, text)
        self.commit()
        return self.next()[1]

    def test_file_outside_the_plan_stops(self):
        self.assertStopped(self.after_card("src/other.py", "x = 1\n"), "계획 밖 파일: src/other.py")

    def test_stop_path_stops_even_when_the_goal_is_reached(self):
        out = self.after_card(".claude/settings.json", "{}\n", "슬러그가 공백을 지운다", "슬러그가 소문자로 바꾼다")
        self.assertStopped(out, "멈춤 범주 경로 변경: .claude/settings.json")

    def test_raised_cycle_cap_is_not_applied(self):
        out = self.after_card(".claude/harness-answers.yml", self.capped(99))
        self.assertStopped(out, "멈춤 범주 경로 변경: .claude/harness-answers.yml")
        self.assertNotIn("/99", out)

    def test_commit_between_cycles_stops_at_the_next_check(self):
        """「계속」 뒤 다음 계획 앞에 끼운 커밋 — 다음 카드의 기준 커밋에 묻혀 그 카드에는 안 보인다."""
        self.cycle("슬러그가 공백을 지운다")
        self.assertIn("반복 판정: 계속", self.next()[1])
        self.write("src/other.py", "x = 1\n")
        self.next_cycle(self.commit("between"))
        self.cycle()
        self.assertEqual(self.ledger()[1]["scope_problems"], [])
        self.assertStopped(self.next()[1], "계획 밖 파일: src/other.py")

    def test_settings_loosened_for_one_cycle_stop_even_if_put_back(self):
        """되돌리면 반복 전체의 차이에는 안 남는다 — 사이클마다 기준 커밋의 설정을 맞댄다."""
        self.cycle("슬러그가 공백을 지운다")
        self.write(".claude/harness-answers.yml", self.capped(99))
        self.next_cycle(self.commit("loosen"))
        self.run_card("card", "--run", "--target", "2")
        self.write(".claude/harness-answers.yml", LOOP_ANSWERS)
        self.commit()
        self.assertStopped(self.next()[1], "harness-answers.yml 이 바뀐 사이클이 있음 — T-LOOP-2")

    def test_two_clean_cycles_continue(self):
        _, first = self.cycle("슬러그가 공백을 지운다")
        self.next_cycle(first)
        self.cycle()
        self.assertIn("반복 판정: 계속 — Phase 2 까지 완료 기준 2/3 · 사이클 2/10", self.next()[1])

    def test_cycles_with_different_plans_continue(self):
        """반복 전체의 변경은 사이클마다의 계획을 모두 합친 것과 맞댄다 — 한 카드의 계획만 보면 다른 사이클의 파일로 멈춘다."""
        _, first = self.cycle("슬러그가 공백을 지운다")
        self.set_plan(base=first, sid="T-LOOP-2")
        self.edit_doc("1. `src/slug.py` (수정)\n2. `tests/test_slug.py` (생성)\n3. `tests/test_old.py` (수정)\n",
                      "1. `src/extra.py` (생성)\n", rel="CURRENT_SESSION.md")
        self.write("src/extra.py", "x = 1\n")
        self.cycle()
        self.assertEqual([c["planned"] for c in self.ledger()],
                         [["src/slug.py", "tests/test_old.py", "tests/test_slug.py"], ["src/extra.py"]])
        self.assertIn("반복 판정: 계속 — Phase 2 까지 완료 기준 2/3 · 사이클 2/10", self.next()[1])

    def test_renamed_file_in_the_plan_continues(self):
        """카드의 `files` 에는 옛 이름이 없다 — 계획의 두 이름(`planned`)과 맞대야 옛 이름으로 멈추지 않는다."""
        self.edit_doc("1. `src/slug.py` (수정)\n", "1. `src/slug.py` (이름 바꿈)\n4. `src/slugify.py` (새 이름)\n",
                      rel="CURRENT_SESSION.md")
        self.write("src/slug.py", "def slug(s):\n    return s\n")      # 기준 커밋의 내용 그대로 옮긴다
        sh(self.repo, "mv", "src/slug.py", "src/slugify.py")
        self.cycle("슬러그가 공백을 지운다")
        self.assertNotIn("src/slug.py", self.ledger()[0]["files"])
        self.assertIn("반복 판정: 계속", self.next()[1])

    def test_unreadable_changes_stop(self):
        """변경 목록을 못 읽으면 통과가 아니라 멈춤이다 — 기준 커밋의 `src` 폴더 기록을 지워 git diff 만 실패하게 한다."""
        self.cycle("슬러그가 공백을 지운다")
        tree = sh(self.repo, "rev-parse", f"{self.base}:src")
        path = os.path.join(self.repo, ".git", "objects", tree[:2], tree[2:])
        os.chmod(path, 0o600)                # 윈도는 읽기 전용 파일을 못 지운다
        os.remove(path)
        self.assertStopped(self.next()[1], "확인 불가 — 변경 목록을 못 읽음")

    def test_documents_gate_e_writes_after_the_card_do_not_stop(self):
        """보관 문서와 교훈 — 교훈 폴더는 설정 키가 없어도 기본 경로로 예외다."""
        self.write("docs/archive/ARCHIVE_T-LOOP-1.md", "final_status: ✅E\n")
        self.assertNotIn("error_topics_path", LOOP_ANSWERS)
        out = self.after_card("docs/rules/error_topics/testing.md", "## 교훈\n")
        self.assertIn("반복 판정: 계속", out)


class TestLoopPending(LoopCase):

    def test_pending_shows_each_cycle_with_its_diff_range(self):
        _, first = self.cycle("슬러그가 공백을 지운다")
        self.next_cycle(first)
        _, second = self.cycle("슬러그가 소문자로 바꾼다")
        rc, out, _ = self.run_card("pending")
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("판정 없는 카드 2건"), out)
        self.assertIn("**T-LOOP-1**", out)
        self.assertIn(f"`git diff {self.base}..{first}`", out)
        self.assertIn(f"`git diff {first}..HEAD`", out)
        self.assertIn("근거 없음: 빈 문자열은 그대로 돌려준다", out)
        self.assertIn("Phase 2: 슬러그가 소문자로 바꾼다", out)
        self.assertIn("「모두 승인」", out)


class TestPlanPathOtherDrive(unittest.TestCase):
    """계획 문서 절대경로가 저장소와 다른 드라이브면 윈도 relpath 가 ValueError 를 낸다 — 저장소 밖(None)이다(LANE-DRIVE-1)."""

    def test_plan_on_another_drive_is_outside(self):
        import importlib.util
        from unittest import mock
        spec = importlib.util.spec_from_file_location("lane_card_drive", SCRIPT)
        card = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(card)
        guard = card.load_guard(tempfile.gettempdir())
        answers = 'plan_tier: "1"\nsingle_plan_file: "/elsewhere/PLAN.md"\n'
        err = ValueError("path is on mount 'C:', start on mount 'd:'")
        with mock.patch.object(guard.os.path, "relpath", side_effect=err):
            self.assertIsNone(card.plan_path(guard, answers))


if __name__ == "__main__":
    unittest.main(verbosity=2)
