"""session_ledger.py 시험 — Gate E 가 모든 세션의 결과를 한 줄로 남긴다.

대화 기록에는 무엇이 바뀌었는지, 사람이 무엇을 바로잡았는지가 남지 않는다. 그 결과를 세션 문서·git 에서 읽어
`<archive_path>/session-ledger.jsonl` 에 덧붙인다. 임시 git 저장소로 실제 실행한다.
"""

import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "session_ledger.py")
sys.path.insert(0, HERE)
import session_ledger as sl  # noqa: E402

DOC = """# 현재 세션 상태

> **세션 ID**: T-LEDGER-1
> **현재 상태**: E (진행 중)

## 대시보드

| 항목 | 값 |
|------|-----|
| 현재 Gate | E |
| Gate 진행 | A✅ B✅ C✅ D✅ E⏳ |
| R/V/D 분해 | R=0 / V=1 / D=1 |

## Gate C 구현

> 일괄 실행: C~E (승인 문구: 「C~E 일괄」)

## Gate D 검증

- self-debug 1회 · FIX-B 2건 · DEP 0건
"""


def sh(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True).stdout.strip()


class LedgerCase(unittest.TestCase):

    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        sh(self.repo, "init", "-q")
        sh(self.repo, "config", "user.email", "t@t")
        sh(self.repo, "config", "user.name", "t")
        self.write("src/a.py", "x = 1\n")
        self.write(".claude/harness-answers.yml", '_engine_version: "1.11.0"\narchive_path: "docs/archive"\n')
        sh(self.repo, "add", "-A")
        sh(self.repo, "commit", "-q", "-m", "base")
        self.base = sh(self.repo, "rev-parse", "--short", "HEAD")
        self.write("CURRENT_SESSION.md", DOC)
        self.write("src/a.py", "x = 2\ny = 3\n")
        self.write("tests/test_a.py", "def test_a():\n    assert True\n")

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def run_cli(self, *args):
        proc = subprocess.run([sys.executable, SCRIPT, "append", "--repo", self.repo, *args], capture_output=True,
                              text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        return proc.returncode, proc.stdout + proc.stderr

    def ledger(self):
        with open(os.path.join(self.repo, "docs", "archive", "session-ledger.jsonl"), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]


class TestAppend(LedgerCase):

    def test_record_reads_the_session_document_and_the_diff(self):
        rc, out = self.run_cli("--base", self.base, "--model", "claude-sonnet-5-5",
                               "--finding", "보고서 숫자 3건을 1건으로 정정", "--finding", "경로 인용 오류")
        self.assertEqual(rc, 0, out)
        (r,) = self.ledger()
        self.assertEqual((r["kind"], r["session_id"], r["lane"]), ("session", "T-LEDGER-1", "검토"))
        self.assertEqual(r["gate_progress"], "A✅ B✅ C✅ D✅ E⏳")
        self.assertEqual(r["rvd"], "R=0 / V=1 / D=1")
        self.assertEqual(r["batch"], "C~E")
        self.assertEqual((r["self_debug"], r["fix_b"], r["dep"]), (1, 2, 0))
        self.assertEqual(r["model"], {"value": "claude-sonnet-5-5", "source": "모델 기록"})
        self.assertEqual(r["human_findings"]["count"], 2)
        self.assertEqual(r["human_findings"]["source"], "모델 기록")
        self.assertEqual(r["base"], self.base)
        self.assertEqual(r["changed"]["files"], 2)              # src/a.py, tests/test_a.py — 세션 문서는 뺀다
        self.assertEqual(r["changed"]["by_category"], {"code": 1, "tests": 1})
        self.assertEqual(r["changed"]["lines"], 5)              # a.py 1삭제+2추가, 새 시험 2줄
        self.assertEqual(r["engine_version"]["value"], sl.engine_version(self.repo)["value"])

    def test_no_findings_is_recorded_as_zero_not_missing(self):
        self.run_cli("--base", self.base)
        self.assertEqual(self.ledger()[0]["human_findings"], {"count": 0, "items": [], "source": "모델 기록"})

    def test_without_base_the_diff_is_marked_unknown(self):
        self.run_cli()
        r = self.ledger()[0]
        self.assertIsNone(r["changed"])
        self.assertIn("기준 커밋 없음", " ".join(r["flags"]))

    def test_missing_markers_are_flagged(self):
        self.write("CURRENT_SESSION.md", DOC.split("## Gate D 검증")[0])
        self.run_cli("--base", self.base)
        r = self.ledger()[0]
        self.assertIsNone(r["self_debug"])
        self.assertIn("Gate D 표지 없음", " ".join(r["flags"]))

    GATE_B = ("## Gate B — 계획 검증\n\n### 검증 영역\n- 영역 — docs: README.md (기본 경로)\n\n### 검증 항목\n| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |\n|---|---|---|---|---|\n"
              + "".join(f"| {i} | a | b | c | — |\n" for i in ("C1", "C2", "C3", "C4", "C8")) + "\n### 되돌리기 판정\n")

    def test_unfinished_plan_verification_is_flagged(self):
        """판정 자리를 비운 채 닫은 회차가 원장에 남고, 다음 회차에 할 일을 말한다 (GATE-B-GAP-NOTICE-1)."""
        self.write("CURRENT_SESSION.md", DOC.replace("## Gate C 구현", self.GATE_B + "\n## Gate C 구현"))
        rc, out = self.run_cli("--base", self.base, "--finding", "하나")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.ledger()[0]["flags"], ["계획 검증 빠짐 — 되돌리기 판정 없음"])
        self.assertIn("다음 회차는 구현하기 전에", out)
        import harness_report as hr      # 사용 보고서가 이 출력 줄에서 지적 수와 크기를 읽는다
        self.assertEqual(hr.LEDGER_OUT.search(out).group(1), "1")
        self.assertEqual(hr.LEDGER_CYCLE.search(out).groups(), ("검토", "2", "5", "1"))

    def test_notice_does_not_mix_into_the_output_line(self):
        """표준 출력은 회차 문서에 붙이는 한 줄이다 — 알림이 섞이면 문서와 사용 보고서로 들어간다."""
        self.write("CURRENT_SESSION.md", DOC.replace("## Gate C 구현", self.GATE_B + "\n## Gate C 구현"))
        proc = subprocess.run([sys.executable, SCRIPT, "append", "--repo", self.repo, "--base", self.base], capture_output=True,
                              text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.assertEqual((proc.returncode, len(proc.stdout.splitlines())), (0, 1), proc.stdout)
        self.assertNotIn("다음 회차는", proc.stdout)
        self.assertIn("다음 회차는 구현하기 전에", proc.stderr)

    def test_finished_plan_verification_is_not_flagged(self):
        block = self.GATE_B + "- 미발동 — 변경 파일 2개, 해당 없음\n"
        self.write("CURRENT_SESSION.md", DOC.replace("## Gate C 구현", block + "\n## Gate C 구현"))
        rc, out = self.run_cli("--base", self.base)
        self.assertEqual((rc, self.ledger()[0]["flags"]), (0, []))
        self.assertEqual(len(out.splitlines()), 1, out)

    def test_closed_cycle_is_recorded_from_its_archive(self):
        """다음 회차로 넘어간 뒤에는 세션 문서가 아니라 `--doc` 의 아카이브를 읽는다. 읽지 못하면 줄을 남기지 않는다(LEDGER-ASK-1)."""
        self.write("docs/archive/ARCHIVE_2026-12-24_T-PAST-1.md", DOC.replace("T-LEDGER-1", "T-PAST-1"))
        code, _ = self.run_cli("--doc", os.path.join(self.repo, "docs/archive/ARCHIVE_2026-12-24_T-PAST-1.md"))
        self.assertEqual((code, self.ledger()[-1]["session_id"]), (0, "T-PAST-1"))
        self.assertIsNone(self.ledger()[-1]["head"], "지금 HEAD 는 다른 회차의 커밋일 수 있다")
        before = len(self.ledger())
        code, out = self.run_cli("--doc", os.path.join(self.repo, "없는파일.md"))
        self.assertEqual((code, len(self.ledger())), (1, before), out)

    def test_archive_of_a_continuous_run_keeps_its_lane(self):
        """맡긴 시간이 지난 뒤에 적어도 닫은 때를 기준으로 「연속」이다."""
        rel = "docs/archive/ARCHIVE_2026-12-24_T-PAST-1.md"
        self.write(rel, DOC.replace("> **현재 상태**", "> **연속 실행**: 2026-12-24 06:00 까지 (「6시까지 계속」)\n> **현재 상태**"))
        path = os.path.join(self.repo, rel)
        closed = datetime.datetime(2026, 12, 24, 5).timestamp()
        os.utime(path, (closed, closed))
        self.run_cli("--doc", path)
        self.assertEqual(self.ledger()[-1]["lane"], "연속")

    def test_same_cycle_with_the_date_on_one_side(self):
        self.assertTrue(sl.same_cycle("T-1", "2026-12-24_T-1"))
        self.assertFalse(sl.same_cycle("2026-12-23_T-1", "2026-12-24_T-1"))
        self.assertFalse(sl.same_cycle("T-1", "2026-12-24_T-10"))
        self.assertFalse(sl.same_cycle("2026-12-24", "T-1"))

    def test_append_only(self):
        self.run_cli("--base", self.base)
        self.run_cli("--base", self.base)
        self.assertEqual(len(self.ledger()), 2)

    def test_missing_archive_path_fails_loudly(self):
        self.write(".claude/harness-answers.yml", "project: t\n")
        rc, out = self.run_cli("--base", self.base)
        self.assertNotEqual(rc, 0)
        self.assertIn("archive_path", out)

    def test_autonomous_session_links_its_card_verdict(self):
        lane_ledger = os.path.join(self.repo, "docs", "archive", "lane-ledger.jsonl")
        os.makedirs(os.path.dirname(lane_ledger), exist_ok=True)
        with open(lane_ledger, "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "card", "card_id": "T-LEDGER-1@x", "session_id": "T-LEDGER-1"}) + "\n")
            f.write(json.dumps({"kind": "verdict", "card_id": "T-LEDGER-1@x", "session_id": "T-LEDGER-1", "verdict": "경미"}) + "\n")
        self.run_cli("--base", self.base)
        self.assertEqual(self.ledger()[0]["lane_card"], {"card_id": "T-LEDGER-1@x", "verdict": "경미"})

    DATE_FIRST = DOC.replace("T-LEDGER-1", "2026-12-24_TURN-2 (둘째 회차)")

    def test_date_first_session_id_is_kept_whole(self):
        """원장 43줄에 날짜만 남아 어느 회차인지 알 수 없었다 (SESSION-ID-DATE-1)."""
        self.write("CURRENT_SESSION.md", self.DATE_FIRST)
        rc, out = self.run_cli("--base", self.base)
        self.assertEqual((rc, self.ledger()[0]["session_id"]), (0, "2026-12-24_TURN-2"), out)
        self.assertIn("세션 원장 기록: 2026-12-24_TURN-2 · 레인", out)

    def test_cycle_closed_in_a_continuous_run_is_not_called_reviewed(self):
        """사람이 계획을 승인하지 않은 회차다. 보고서도 그 이름 그대로 읽는다 (CONTINUOUS-RUN-1)."""
        import harness_report as hr
        now = datetime.datetime.now()
        for hours, lane in ((1, "연속"), (-1, "연속"), (-3, "검토")):
            end = now + datetime.timedelta(hours=hours)
            self.write("CURRENT_SESSION.md", DOC.replace(
                "> **현재 상태**", f"> **연속 실행**: {end:%Y-%m-%d %H:%M} 까지 — 맡긴 말: 「…」\n> **현재 상태**", 1))
            rc, out = self.run_cli("--base", self.base)
            self.assertEqual((rc, self.ledger()[-1]["lane"]), (0, lane), out)
            self.assertEqual(hr.LEDGER_CYCLE.search(out).group(1), lane)

    def test_output_line_stays_readable_for_the_report(self):
        """사용 보고서는 출력 줄에서 지적 수와 크기를 읽는다 — 이름이 길어져도 같다."""
        import harness_report as hr
        for doc in (DOC, self.DATE_FIRST):
            self.write("CURRENT_SESSION.md", doc)
            _, out = self.run_cli("--base", self.base, "--finding", "하나")
            self.assertEqual(hr.LEDGER_OUT.search(out).group(1), "1", out)
            self.assertEqual(hr.LEDGER_CYCLE.search(out).groups(), ("검토", "2", "5", "1"), out)

    def test_same_day_sessions_do_not_share_a_lane_card(self):
        """날짜만 읽으면 같은 날의 회차가 한 이름이 되어 카드를 못 찾거나 남의 카드를 잇는다."""
        self.write("CURRENT_SESSION.md", self.DATE_FIRST)
        rows = [{"kind": "card", "card_id": f"{sid}@x", "session_id": sid} for sid in ("2026-12-24_TURN-2", "2026-12-24_TURN-3", "2026-12-24")]
        rows.append({"kind": "verdict", "card_id": "2026-12-24_TURN-2@x", "session_id": "2026-12-24_TURN-2", "verdict": "경미"})
        self.write("docs/archive/lane-ledger.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
        self.run_cli("--base", self.base)
        self.assertEqual(self.ledger()[0]["lane_card"], {"card_id": "2026-12-24_TURN-2@x", "verdict": "경미"})


class TestLessonQuestion(LedgerCase):
    """회차를 닫을 때 교훈이 빠졌으면 묻는다 — 한 응답에서 회차를 이으면 응답 끝의 가드가 돌지 않는다 (LESSON-GUARD-NONE-1)."""

    ENTRY = ("## [2026-12-24] {0} — 한 줄\n- **적용 조건**: 시험을 고칠 때\n- **근거**: {0} · 출력\n")

    def answers(self, extra):
        self.write(".claude/harness-answers.yml", 'archive_path: "docs/archive"\n' + extra)

    def close(self, env=None, script=SCRIPT):
        """(종료 코드, 표준 출력, 표준 오류, 새 원장 줄)"""
        child = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "ERROR_TOPICS_PATH", "ERROR_TOPICS_CODE_REPOS",
                                                                  "ERROR_TOPICS_GUARD_BASE", "ERROR_TOPICS_GUARD_REPO_ROOT")}
        proc = subprocess.run([sys.executable, script, "append", "--repo", self.repo, "--base", self.base], capture_output=True,
                              text=True, encoding="utf-8", stdin=subprocess.DEVNULL, env={**child, "PYTHONIOENCODING": "utf-8", **(env or {})})
        return proc.returncode, proc.stdout, proc.stderr, self.ledger()[-1]

    def sibling(self):
        """옆 저장소를 교훈 자리로 쓰는 프로젝트(`code_repos`)."""
        path = self.repo + "-api"
        os.makedirs(os.path.join(path, "docs", "rules", "error_topics"))
        self.addCleanup(shutil.rmtree, path, True)
        name = os.path.basename(path)
        self.answers(f"code_repos:\n  - {name}\n")
        self.write("CURRENT_SESSION.md", DOC.replace("| 현재 Gate | E |", f"| 현재 Gate | E |\n| 저장소 | {name} |"))
        return os.path.join(path, "docs", "rules", "error_topics", "testing.md")

    def assert_asked(self, result, sid):
        rc, out, err, row = result
        self.assertEqual((rc, len(out.splitlines()), row["flags"]), (0, 1, ["교훈 되물음"]), out + err)
        self.assertIn(f"- 오류 기록: 다시 봐도 없음({sid}) — <이유>", err)
        self.assertNotIn("다시 봐도 없음", out)

    def test_missing_lesson_is_asked_when_the_cycle_closes(self):
        self.answers('error_topics_path: "docs/lessons"\n')
        for doc, sid in ((DOC, "T-LEDGER-1"), (TestAppend.DATE_FIRST, "2026-12-24_TURN-2")):
            self.write("CURRENT_SESSION.md", doc)
            self.assert_asked(self.close(), sid)

    def test_entry_with_empty_fields_is_asked_to_be_filled(self):
        """항목이 있으니 「다시 봐도 없음」은 답이 아니다 — 빈 칸을 채우라고만 묻는다."""
        self.answers('error_topics_path: "docs/lessons"\n')
        self.write("docs/lessons/testing.md", "## [2026-12-24] T-LEDGER-1 — 한 줄\n- **증상**: 실패\n")
        rc, out, err, row = self.close()
        self.assertEqual((rc, len(out.splitlines()), row["flags"]), (0, 1, ["교훈 되물음"]), out + err)
        self.assertRegex(err, r"'T-LEDGER-1' 항목.*적용 조건.*근거")
        self.assertNotIn("다시 봐도 없음", err)

    def test_question_fits_the_closing_script(self):
        """가드의 횟수와 「자동 해제」는 여기 맞지 않는다. 답한 뒤 원장을 다시 돌리면 줄이 하나 더 생긴다."""
        self.answers('error_topics_path: "docs/lessons"\n')
        err = self.close()[2]
        self.assertNotRegex(err, r"\d/3|자동 해제")
        self.assertIn("다시 돌리지 않는다", err)
        self.assertIn(os.path.join(self.repo, "docs/lessons"), err)

    def test_sibling_repository_without_a_lesson_is_asked(self):
        self.sibling()
        self.assert_asked(self.close(), "T-LEDGER-1")

    def test_sibling_repository_is_found_from_the_repo_argument(self):
        """셸에는 `CLAUDE_PROJECT_DIR` 이 없거나 다른 곳을 가리킬 수 있다 — 교훈이 있는데 묻지 않는다."""
        with open(self.sibling(), "w", encoding="utf-8") as f:
            f.write(self.ENTRY.format("T-LEDGER-1"))
        for env in ({}, {"CLAUDE_PROJECT_DIR": "/nowhere/else"}):
            rc, out, err, row = self.close(env)
            self.assertEqual((rc, row["flags"], err), (0, [], ""), out + err)

    def test_recorded_answered_or_unconfigured_is_quiet(self):
        self.answers('error_topics_path: "docs/lessons"\n')
        self.write("docs/lessons/testing.md", self.ENTRY.format("T-LEDGER-1"))
        self.assertEqual(self.close()[2:3] + (self.ledger()[-1]["flags"],), ("", []))
        self.write("docs/lessons/testing.md", "# 비었다\n")
        self.write("CURRENT_SESSION.md", DOC + "- 오류 기록: 다시 봐도 없음(T-LEDGER-1) — 시험 입력의 오타\n")
        self.assertEqual(self.close()[2:3] + (self.ledger()[-1]["flags"],), ("", []))
        self.answers("")            # 교훈 자리를 정하지 않은 프로젝트
        self.write("CURRENT_SESSION.md", DOC)
        self.assertEqual(self.close()[2:3] + (self.ledger()[-1]["flags"],), ("", []))

    def test_broken_check_is_flagged_and_the_line_is_kept(self):
        """확인하지 못한 것이 「빠진 것 없음」으로 보이지 않고, 원장 줄도 사라지지 않는다."""
        hooks = os.path.join(self.repo + "-hooks", "hooks")
        shutil.copytree(HERE, hooks, ignore=shutil.ignore_patterns("test_*", "__pycache__"))
        self.addCleanup(shutil.rmtree, os.path.dirname(hooks), True)
        self.answers('error_topics_path: "docs/lessons"\n')
        guard = os.path.join(hooks, "error-topics-guard.py")
        for breakage in ("raise ValueError('고장')\n", None):
            if breakage is None:
                os.remove(guard)
            else:
                with open(guard, "w", encoding="utf-8") as f:
                    f.write(breakage)
            rc, out, err, row = self.close(script=os.path.join(hooks, "session_ledger.py"))
            self.assertEqual((rc, row["session_id"], len(row["flags"])), (0, "T-LEDGER-1", 1), out + err)
            self.assertIn("교훈 기록을 확인하지 못함", row["flags"][0])
        self.assertEqual(len(self.ledger()), 2)


class TestEngineVersion(unittest.TestCase):

    def test_falls_back_to_the_answers_file_when_no_manifest_is_shipped(self):
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo, True)
        os.makedirs(os.path.join(repo, ".claude"))
        with open(os.path.join(repo, ".claude", "harness-answers.yml"), "w", encoding="utf-8") as f:
            f.write('_engine_version: "1.8.0"\n')
        v = sl.engine_version(repo, manifest_dirs=[repo])
        self.assertEqual(v, {"value": "1.8.0", "source": "harness-answers.yml"})

    def test_reads_the_manifest_install_sh_puts_next_to_the_scripts(self):
        """install.sh 는 plugin.json 을 훅 폴더 안에 둔다. 그 위 폴더만 보면 설치된 판을 못 읽고 프로젝트 설정의 옛 값을
        낸다(2026-11-11 — 대시보드에 버전을 넣으며 확인: 전송 스크립트는 훅 폴더도 보는데 이 함수만 보지 않았다)."""
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        hooks = os.path.join(base, "hooks", "patrick-work-harness")
        os.makedirs(hooks)
        for name in ("session_ledger.py", "lane_card.py"):
            shutil.copy(os.path.join(HERE, name), hooks)
        with open(os.path.join(hooks, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"version": "9.9.9"}, f)
        repo = os.path.join(base, "project")
        os.makedirs(os.path.join(repo, ".claude"))
        with open(os.path.join(repo, ".claude", "harness-answers.yml"), "w", encoding="utf-8") as f:
            f.write('_engine_version: "1.8.0"\n')
        code = "import json, sys; sys.path.insert(0, sys.argv[1]); import session_ledger as m; print(json.dumps(m.engine_version(sys.argv[2])))"
        p = subprocess.run([sys.executable, "-c", code, hooks, repo], capture_output=True, text=True, encoding="utf-8",
                           stdin=subprocess.DEVNULL)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), {"value": "9.9.9", "source": "plugin.json"})

    def test_says_when_the_project_still_uses_older_skill_copies(self):
        """훅은 PC 에 한 벌, 스킬은 프로젝트마다 사본이다. 제품 프로젝트 셋이 2.9.4 · 2.8.1 · 1.28.0 스킬로 돌면서 화면과 원장에는
        훅의 판만 적혔다 (2026-12-30, SKILL-COPY-STALE-1)."""
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        with open(os.path.join(base, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"version": "2.16.5"}, f)

        def version(recorded, copies=True):
            repo = tempfile.mkdtemp(dir=base)
            os.makedirs(os.path.join(repo, ".claude"))
            if copies:
                os.makedirs(os.path.join(repo, ".claude", "skills", "gate-a"))
                open(os.path.join(repo, ".claude", "skills", "gate-a", "SKILL.md"), "w").close()
            if recorded is not None:
                with open(os.path.join(repo, ".claude", "harness-answers.yml"), "w", encoding="utf-8") as f:
                    f.write(f'_engine_version: "{recorded}"\n')
            return sl.engine_version(repo, manifest_dirs=[base])

        installed = {"value": "2.16.5", "source": "plugin.json"}
        self.assertEqual(version("2.9.4"), dict(installed, skills="2.9.4"), "글자로 견주면 2.9.4 가 더 새것이 된다")
        self.assertEqual(version("v2.16.4"), dict(installed, skills="2.16.4"))
        for recorded in ("2.16.5", "2.17.0", "모름", "", None):
            self.assertEqual(version(recorded), installed, recorded)
        self.assertEqual(version("2.9.4", copies=False), installed, "플러그인으로 깔면 스킬 사본이 없다")


if __name__ == "__main__":
    unittest.main(verbosity=2)
