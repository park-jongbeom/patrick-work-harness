"""fresh_review.py 시험 — 되돌리기 어렵거나 설계 판단이 큰 계획만 새 문맥 검토를 준비하고, 검토자 입력에서 쓴 사람의 요약을 뺀다."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fresh_review as fr  # noqa: E402

SCRIPT = os.path.join(HERE, "fresh_review.py")
HAS_GIT = shutil.which("git") is not None


def doc(files=("src/a.py",), r=0, extra=""):
    """대시보드 R/V/D 줄과 Gate A·B 블록이 있는 세션 문서."""
    listed = "\n".join(f"{i}. `{p}` (수정)" for i, p in enumerate(files, 1))
    return (f"# 현재 세션 상태\n\n| 항목 | 내용 |\n|---|---|\n| R/V/D 분해 | R={r} / V=1: 변경파일 1 +1 / D=0 |\n\n"
            "## Gate A 계획 — 슬러그 규칙\n\n> 계획 머리의 글\n\n"
            "### 이해 브리핑\n- **왜 바꾸나**: 브리핑에만 있는 문장\n- **어떻게 동작하나**: 어떻게\n"
            "- **가장 깨지기 쉬운 곳**: 곳\n- **되돌리는 법**: 이 커밋을 되돌리면 끝난다.\n\n"
            f"### 변경 파일 ({len(files)}개)\n{listed}\n\n### 파일별 변경 내용\n계획 본문의 문장\n\n"
            "### 교훈 조회\n- 일치 없음 (질의: x)\n\n### Gate별 권장 모델\n| B | — |\n\n"
            "### 리스크 및 대응\n| 리스크 | 원인 | 대응 |\n|---|---|---|\n| 위험 | 원인 | 대응 |\n\n"
            f"### 이해도 게이트 발동 판정\n미발동 — 해당 없음\n{extra}\n\n## Gate B\n다음 블록의 문장\n")


def git(*args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


def run(content, *args, repo=None):
    """스크립트를 돌린다 → (exit, stdout, git 폴더에 쓴 입력 또는 None, 작업 폴더 목록).

    repo: None(git 아님) · "git"(보통 저장소) · "worktree"(git 폴더가 프로젝트 밖)."""
    with tempfile.TemporaryDirectory() as tmp:
        base = os.path.join(tmp, "proj")
        os.mkdir(base)
        git_dir = os.path.join(base, ".git")
        if repo:
            git("init", "-q", base)
        if repo == "worktree":
            git("-C", base, "commit", "-q", "--allow-empty", "-m", "base")
            wt = os.path.join(tmp, "wt")
            git("-C", base, "worktree", "add", "-q", wt)
            git_dir, base = os.path.join(base, ".git", "worktrees", "wt"), wt
        path = os.path.join(base, "CURRENT_SESSION.md")
        if content is not None:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        proc = subprocess.run([sys.executable, SCRIPT, path, *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              env={**os.environ, "CLAUDE_PROJECT_DIR": base, "PYTHONIOENCODING": "utf-8"})
        target = os.path.join(git_dir, fr.INPUT_NAME)
        written = None
        if os.path.exists(target):
            with open(target, encoding="utf-8") as f:
                written = f.read()
        tree = sorted(n for n in os.listdir(base) if n != ".git")
    return proc.returncode, proc.stdout, written, tree


class TestWhenToReview(unittest.TestCase):

    def test_ordinary_plan_is_not_reviewed(self):
        rc, out, written, _ = run(doc())
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "미실행 — 되돌리기 미발동 · ● 항목 없음 · R=0")
        self.assertIsNone(written)

    def test_plan_that_is_hard_to_undo_is_reviewed(self):
        out = run(doc(files=("db/migrations/0001.sql",)))[1]
        self.assertTrue(out.startswith("발동 — 되돌리기 어려움(데이터: db/migrations/0001.sql)"), out)
        self.assertIn(fr.MARKER, out)
        self.assertIn('subagent_type "Plan"', out)
        # 하위 에이전트가 뒤에서 돌면 Agent 호출이 곧바로 돌아온다 — 결과 전에 승인을 청하지 않게 한다
        self.assertIn("답을 받아 처리하기 전에는 승인을 요청하지 않는다", out)

    def test_plan_with_high_reasoning_depth_is_reviewed(self):
        self.assertTrue(run(doc(r=6))[1].startswith("발동 — R=6"))
        self.assertTrue(run(doc(r=3))[1].startswith("미실행 — 되돌리기 미발동 · ● 항목 없음 · R=3"))

    def test_undecidable_gate_b_falls_back_to_r_and_says_so(self):
        """판정기가 변경 파일 목록을 못 읽으면(백틱 없음) R 만 본다 — 출력 줄에 그 상태가 남는다."""
        def unlisted(r):
            return doc(r=r).replace("1. `src/a.py` (수정)", "1. src/a.py (수정)")

        self.assertTrue(run(unlisted(6))[1].startswith("발동 — R=6"))
        self.assertEqual(run(unlisted(0))[1].strip(), "미실행 — 되돌리기 판정 불가 · ● 항목 없음 · R=0")

    def test_recorded_plan_is_not_reviewed_again_unless_forced(self):
        recorded = doc(files=("db/migrations/1.sql",), extra="- **새 문맥 검토**: 지적 1 · 고침 1 · 올림 0 · 반박 0")
        self.assertTrue(run(recorded)[1].startswith("미실행 — 이미 검토함"))
        self.assertTrue(run(recorded, "--force")[1].startswith("발동 — 되돌리기 어려움"))
        self.assertTrue(run(doc(), "--force")[1].startswith("발동 — --force"))

    def test_failed_review_does_not_block_the_next_run(self):
        failed = doc(r=6, extra="- **새 문맥 검토**: 실패 — 검토자가 빈 답을 냈다")
        self.assertTrue(run(failed)[1].startswith("발동 — R=6"))

    def test_naming_the_record_in_the_plan_text_is_not_a_record(self):
        """실제 계획으로 돌려 본 재현: 계획 글이 기록 줄의 이름을 말하자 「이미 검토함」이 됐다."""
        mention = doc(files=("db/migrations/1.sql",), extra="기록이 있으면 `**새 문맥 검토**` 줄을 본다.")
        self.assertTrue(run(mention)[1].startswith("발동 — "))

    def test_the_output_asks_for_the_record_line_it_detects(self):
        out = run(doc(r=6))[1]
        asked = re.findall(r"`(- \*\*새 문맥 검토\*\*: [^`]+)`", out)
        self.assertEqual(len(asked), 2, out)                  # 성공 기록 줄과 실패 기록 줄
        ok, failed = asked
        self.assertRegex(ok.replace("N", "2"), fr.RECORDED)
        self.assertNotRegex(failed, fr.RECORDED)

    def test_the_reviewer_is_asked_about_direction_and_the_record_counts_it(self):
        """FRESH-DIRECTION-1: 검토자는 「다르게 이해할 수 있나」만 물었다 — 계획이 풀려는 문제를 읽어 내고 빗나간 곳을 따로 센다."""
        out = run(doc(r=6))[1]
        self.assertIn("- **이 계획이 풀려는 문제**:", out)
        self.assertIn("[Blocker|Major|방향]", out)
        self.assertIn("「풀려는 문제」는 「왜 바꾸나」와 대 보고", out)        # 목표는 주지 않고 읽어 낸 것과 맞댄다
        ok = re.findall(r"`(- \*\*새 문맥 검토\*\*: [^`]+)`", out)[0]
        self.assertTrue(ok.endswith("· 방향 D(고침 R · 올림 U)"), ok)   # 올림은 사용자가 「진행」만 해도 생긴다 — 고침과 나눈다
        self.assertNotIn("왜 바꾸나**:", fr.PROMPT)                          # 검토자 지시문에 목표를 싣지 않는다

    def test_a_finding_about_the_left_out_summary_is_not_counted_or_written_twice(self):
        """FRESH-SKIPPED-1: 이해 브리핑을 빼고 넘겨서 나온 「풀려는 문제가 없다」를 고치느라 계획이 같은 글을 두 번 적었다.
        검토자에게 말하지 말라고 하면 다른 지적도 줄어(비교 15쌍), 처리하는 쪽에만 알린다."""
        out = run(doc(r=6))[1]
        prompt, handling = out.split("\n-----\n")[1:3]
        self.assertIn("뺀 절 탓:", handling)
        self.assertIn("지적 수에 넣지 않고, 계획 본문에 다시 적지도 않는다", handling)
        self.assertIn("브리핑에도 없으면 브리핑을 고친다", handling)
        self.assertNotIn("일부러", prompt)


def gate_b(rows, record=""):
    """Gate B 계획 검증 블록 — `### 검증 항목` 표(ID·항목·계획의 답·Gate D 검증·검토자)."""
    table = "\n".join(f"| {i} | 항목{i} | 답에만 있는 문장{i} | 검증{i} | {mark} |" for i, mark in rows)
    return (doc().replace("## Gate B\n다음 블록의 문장\n", "")
            + "## Gate B — 계획 검증 (2026-12-18)\n\n### 검증 영역\n- 영역 — 없음 (기본 경로)\n\n"
            + "### 검증 항목\n| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |\n|---|---|---|---|---|\n" + table
            + f"\n\n### 되돌리기 판정\n- 미발동 — 해당 없음\n{record}\n")


class TestGateBChecks(unittest.TestCase):
    """GATE-B-VERIFY-1: 검토는 Gate B 로 옮겼다 — 보안·멱등·동시 같은 ● 항목이 켜지면 돌고, 쓴 사람의 답은 넘기지 않는다."""

    def test_a_reviewer_row_alone_fires_the_review(self):
        self.assertTrue(run(gate_b([("C1", "—"), ("B4", "●"), ("C5", "●")]))[1].startswith("발동 — ● 항목(B4 · C5)"))

    def test_rows_without_the_mark_do_not_fire(self):
        self.assertEqual(run(gate_b([("C1", "—"), ("D2", "기계")]))[1].strip(), "미실행 — 되돌리기 미발동 · ● 항목 없음 · R=0")

    def test_a_conditional_cell_copied_as_is_does_not_fire_but_asks_to_decide(self):
        """늘 켜지는 C4 의 점검표 칸이 「되돌리기 어려우면 ●」다 — 그대로 옮긴 칸을 ● 로 세면 모든 계획에서 검토자가 돈다(코드 리뷰 지적)."""
        out = run(gate_b([("C1", "—"), ("C4", "되돌리기 어려우면 ●"), ("B5", "SSRF 면 ●")]))[1].strip()
        self.assertEqual(out, "미실행 — 검토자 칸 미정(C4 · B5) — 조건을 판정해 ● 또는 — 로 고치고 다시 돌린다")
        self.assertTrue(run(gate_b([("C4", "되돌리기 어려우면 ●"), ("B4", "●")]))[1].startswith("발동 — ● 항목(B4)\n"))

    def test_heading_with_trailing_text_is_the_same_section(self):
        text = gate_b([("B4", "●")]).replace("### 검증 항목\n", "### 검증 항목 (1개)\n")
        self.assertTrue(run(text)[1].startswith("발동 — ● 항목(B4)"))

    def test_an_old_gate_b_block_above_does_not_hide_the_new_one(self):
        """세션 문서 위쪽에 옛 이해도 Gate B 블록이 남아 있으면 첫 블록만 읽는 파서가 새 ● 항목과 기록을 못 본다(코드 리뷰 지적)."""
        old = "## Gate B — 이해도 게이트 (2026-12-01)\n- 미발동 통과\n\n"
        text = gate_b([("B4", "●")])
        text = text.replace("## Gate B — 계획 검증", old + "## Gate B — 계획 검증", 1)
        self.assertTrue(run(text)[1].startswith("발동 — ● 항목(B4)"))
        recorded = gate_b([("B4", "●")], record="- **새 문맥 검토**: 지적 1 · 고침 1(내용 0) · 올림 0 · 반박 0")
        recorded = recorded.replace("## Gate B — 계획 검증", old + "## Gate B — 계획 검증", 1)
        self.assertTrue(run(recorded)[1].startswith("미실행 — 이미 검토함"))

    def test_reviewer_gets_the_checks_but_not_the_authors_answers(self):
        text = fr.review_input(gate_b([("C1", "—"), ("B4", "●")]))
        self.assertIn("### 켠 점검 항목", text)
        self.assertIn("| B4 | 항목B4 | 검증B4 |", text)
        self.assertNotIn("답에만 있는 문장", text)
        self.assertNotIn("계획의 답 |", text.split("### 켠 점검 항목")[1].splitlines()[1])

    def test_a_record_in_the_gate_b_block_stops_a_second_run(self):
        recorded = gate_b([("B4", "●")], record="- **새 문맥 검토**: 지적 1 · 고침 1(내용 0) · 올림 0 · 반박 0")
        self.assertTrue(run(recorded)[1].startswith("미실행 — 이미 검토함"))
        self.assertTrue(run(recorded, "--force")[1].startswith("발동 — ● 항목(B4) · --force"))

    def test_the_record_goes_under_the_gate_b_hard_to_undo_line(self):
        out = run(gate_b([("B4", "●")]))[1]
        self.assertIn("Gate B 블록의 `### 되돌리기 판정` 바로 아래", out)
        self.assertNotIn("이해도 게이트 발동 판정", out)


class TestReviewerInput(unittest.TestCase):

    def check_input(self, text):
        for kept in ("## Gate A 계획 — 슬러그 규칙", "> 계획 머리의 글", "### 변경 파일 (1개)", "`src/a.py`",
                     "계획 본문의 문장", "### 리스크 및 대응"):
            self.assertIn(kept, text)
        for dropped in ("브리핑에만 있는 문장", "### 이해 브리핑", "교훈 조회", "권장 모델", "이해도 게이트", "다음 블록의 문장"):
            self.assertNotIn(dropped, text)

    @unittest.skipUnless(HAS_GIT, "git 이 없다")
    def test_input_goes_into_the_git_dir_not_the_work_tree(self):
        _, out, written, tree = run(doc(r=6), repo="git")
        self.check_input(written)
        self.assertEqual(tree, ["CURRENT_SESSION.md"])
        self.assertIn(fr.INPUT_NAME, out)
        self.assertNotIn("=====", out)

    @unittest.skipUnless(HAS_GIT, "git 이 없다")
    def test_a_held_plan_has_its_own_copy(self):
        """다른 창의 세션이 열려 있어 `HOLD_` 파일에 둔 계획의 검토가 그 창의 사본을 덮지 않는다 (TWO-WINDOWS-1)."""
        with tempfile.TemporaryDirectory() as tmp:
            git("init", "-q", tmp)
            env = {**os.environ, "CLAUDE_PROJECT_DIR": tmp, "PYTHONIOENCODING": "utf-8"}
            names = {"CURRENT_SESSION.md": "창 하나의 계획", "HOLD_2026-12-29_DEMO-2.md": "다른 창의 계획"}
            for name, mark in names.items():
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                    f.write(doc(r=6).replace("\n\n## Gate B", f"\n\n### 표시\n{mark}\n\n## Gate B"))
            outs = [subprocess.run([sys.executable, SCRIPT, os.path.join(tmp, name)], capture_output=True, text=True,
                                   encoding="utf-8", env=env).stdout for name in names]
            for out, mark in zip(outs, names.values()):
                copy = out.split("`")[1]
                self.assertTrue(copy.endswith(".md"), out)
                with open(copy, encoding="utf-8") as f:
                    self.assertIn(mark, f.read())

    def test_prompt_names_the_repository_instead_of_relying_on_the_agents_folder(self):
        """실제 계획으로 돌려 본 재현: 하위 에이전트가 다른 폴더에서 시작해 계획의 상대 경로를 하나도 찾지 못했다."""
        out = run(doc(r=6))[1]
        self.assertRegex(out, r"계획이 말하는 저장소는 `[^`]+/proj` 다")

    def test_outside_git_the_plan_goes_inside_the_prompt(self):
        _, out, written, _ = run(doc(r=6))
        self.assertIsNone(written)
        prompt = out.split("-----\n")[1]
        self.check_input(prompt.split("=====\n")[1])

    @unittest.skipUnless(HAS_GIT, "git 이 없다")
    def test_worktree_git_dir_is_outside_the_project_so_the_plan_goes_inside_the_prompt(self):
        """worktree 의 git 폴더는 본 저장소 안에 있다 — 검토자의 Read 가 권한 확인에 걸릴 수 있다."""
        _, out, written, _ = run(doc(r=6), repo="worktree")
        self.assertIsNone(written)
        self.assertIn("=====", out)

    def test_skip_list_does_not_drop_plan_content_by_a_short_word(self):
        """빼는 목록은 부분일치다 — 「OSS」였을 때는 「CROSS-ORIGIN」 절까지 뺐다."""
        extra = "\n\n### CROSS-ORIGIN 설정\n허용 출처를 줄인다\n\n### 모델 권장표\n| C | Sonnet |"
        text = fr.review_input(doc().replace("\n\n## Gate B", extra + "\n\n## Gate B"))
        self.assertIn("허용 출처를 줄인다", text)
        self.assertNotIn("모델 권장표", text)

    def test_plan_without_subsections_is_not_reviewed(self):
        """`###` 절이 없으면 이해 브리핑만 떼어 낼 수 없다 — 요약을 함께 주느니 돌리지 않는다."""
        bold = "| R/V/D 분해 | R=6 / V=1 |\n\n## Gate A 계획\n**변경 파일**: `src/a.py`\n**왜 바꾸나**: 요약\n"
        rc, out, written, _ = run(bold)
        self.assertEqual((rc, written), (0, None))
        self.assertTrue(out.startswith("미실행 — Gate A 블록에 `###` 절이 없어"), out)


class TestNeverStopsGateA(unittest.TestCase):

    def test_breakage_is_reported_as_failure_not_as_not_needed(self):
        rc, out, _, _ = run(None)
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("실패 — 준비하지 못함"), out)
        self.assertIn("- **새 문맥 검토**: 실패 — 스크립트가 준비하지 못함", out)

    def test_asking_for_usage_is_not_a_failure(self):
        """Gate B 가 부르는 스크립트 셋 모두 — `--help` 를 파일 이름으로 읽어 「실패」·「판정 불가」를 냈다(2026-12-26)."""
        for name in ("fresh_review.py", "gate_areas.py", "gate_b_trigger.py"):
            for flag in ("--help", "-h"):
                with self.subTest(name=name, flag=flag):
                    proc = subprocess.run([sys.executable, os.path.join(HERE, name), flag], capture_output=True, text=True,
                                          encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                    self.assertEqual((proc.returncode, proc.stderr), (0, ""))
                    self.assertTrue(proc.stdout.startswith(f"사용:\n  python3 {name} "), proc.stdout)

    def test_asking_for_usage_leaves_the_document_alone(self):
        """경로 뒤에 `--help` 를 붙여도 문서를 읽거나 쓰지 않는다 — 되돌리기 판정기는 빠진 보조 스킬 줄을 문서에 넣는다."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "CURRENT_SESSION.md")
            text = doc() + "\n### 검증 영역\n- 영역 — docs: a.md\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            for name in ("fresh_review.py", "gate_areas.py", "gate_b_trigger.py"):
                with self.subTest(name=name):
                    proc = subprocess.run([sys.executable, os.path.join(HERE, name), path, "--help"], capture_output=True,
                                          text=True, encoding="utf-8",
                                          env={**os.environ, "CLAUDE_PROJECT_DIR": tmp, "PYTHONIOENCODING": "utf-8"})
                    self.assertTrue(proc.stdout.startswith("사용:"), proc.stdout)
                    with open(path, encoding="utf-8") as f:
                        self.assertEqual(f.read(), text)

    def test_r_score_reads_only_the_dashboard_cell(self):
        """대시보드·세션 원장과 같은 칸만 읽는다. 다른 스킬의 양식 인용이 위에 있어도 걸리지 않는다(이 서버 기록 대조)."""
        self.assertEqual(fr.r_score("| R/V/D 분해 | R=7 / V=2 / D=0 |"), 7)
        quoted = ("   R/V/D 분해: R={R-A 항목 1줄 또는 0} / V={…}\n   R/V/D 분해: R=외부 검증 후보 12건(R-D1 +3)\n"
                  "   R/V/D 분해: R=0 / V=1 / D=0\n")                       # 채워진 양식 인용
        self.assertEqual(fr.r_score(quoted + "| R/V/D 분해 | R=6 / V=1 / D=0 |"), 6)
        self.assertIsNone(fr.r_score(quoted))
        self.assertIsNone(fr.r_score("- **R/V/D 분해**: R=6 / V=3"))       # 대시보드도 이 형식은 읽지 않는다
        self.assertIsNone(fr.r_score("| C | Sonnet 5.5 | R=6 / V=3 |"))     # Gate별 권장 모델 표의 칸
        self.assertIsNone(fr.r_score(""))

    def test_r_score_reads_an_emphasized_cell(self):
        """#7 — 칸 값을 굵게·코드로 써도 R 을 읽는다. 못 읽으면 R 기준이 조용히 빠진다."""
        for value in ("**R=6** / V=1 / D=1", "**R=6 / V=1 / D=1**", "`R=6` / V=1"):
            self.assertEqual(fr.r_score(f"| R/V/D 분해 | {value} |"), 6, value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
