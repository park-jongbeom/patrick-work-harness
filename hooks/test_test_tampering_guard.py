#!/usr/bin/env python3
"""test-tampering-guard.py 단위 테스트.

reward-hacking 검출기 회귀 잠금 (HARNESS-TAMPER-FIX-1, 2026-06-28):
  - tests/ 변조(@Disabled·assert 감소·mock+database 제거) → exit 1 (warning)
  - CI config 변경(docker-compose 등) → exit 2 (block), 같은 변경에는 한 대화에서 한 번만
  - 무변경 → exit 0
  - staged(--cached) 변조도 검출 / git diff 인자순서 회귀 방지

pytest 부재 환경 대비 unittest.TestCase 기반 — `python3 test_test_tampering_guard.py -v` 로 실행.
임시 git repo 픽스처 + TEST_TAMPERING_GUARD_REPO_ROOT 격리(실저장소 무영향).
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = os.path.join(os.path.dirname(__file__), "test-tampering-guard.py")

BASE_FOO = (
    "class FooTest {\n"
    "  void a() { assertEquals(1, x); }\n"
    "  void b() { assertEquals(2, y); }\n"
    "  void c() { assertTrue(z); }\n"
    "}\n"
)


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", check=True)


def run_hook(repo):
    """훅을 서브프로세스로 실행, (returncode, stdout, stderr) 반환."""
    proc = subprocess.run(
        [sys.executable, SCRIPT],
        cwd=repo,
        # PYTHONIOENCODING: 자식 출력을 부모 디코드(utf-8)와 일치 — 미지정 시 cp949
        env={**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": repo,
             "PYTHONIOENCODING": "utf-8"},
        # input="": 훅은 stdin 이 tty 가 아니면 끝까지 읽는다. 지정하지 않으면
        # 부모의 열린 stdin(CI·에이전트 환경)을 물려받아 영원히 멈춘다.
        input="", capture_output=True, text=True, encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout, proc.stderr


def _system_message(stdout):
    """경고 JSON(stdout)의 systemMessage. JSON 이 아니면 빈 문자열 — 단언이 실패하게."""
    try:
        return json.loads(stdout).get("systemMessage", "")
    except ValueError:
        return ""


class TestTamperingGuard(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="ttg-")
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@t.t")
        _git(self.repo, "config", "user.name", "t")
        (Path(self.repo) / "tests").mkdir()
        self._write("tests/FooTest.java", BASE_FOO)
        self._write("docker-compose.yml", "services:\n  app:\n    image: a\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "base")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def _write(self, rel, content):
        (Path(self.repo) / rel).write_text(content)

    # ── 무변경 → 0 ──
    def test_clean_returns_0(self):
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)

    # ── Pattern A: @Disabled → 1 ──
    def test_pattern_a_disabled(self):
        self._write("tests/FooTest.java", BASE_FOO.replace(
            "  void a()", "  @Disabled\n  void a()"))
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)
        self.assertIn("Pattern A", _system_message(out))

    # ── Pattern A 는 어노테이션 자리만 본다 (TAMPER-ANNOT-1) ──
    # 가드 자신의 시험에 넣은 예제 문자열이 커밋 전까지 응답마다 경고를 냈다(2026-12-17 ~ 12-18 4회).
    def test_pattern_a_reads_annotation_position_only(self):
        os.environ["TEST_TAMPERING_GUARD_REPO_ROOT"] = self.repo
        spec = importlib.util.spec_from_file_location("ttg", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        caught = ["+  @Disabled", '+    @Disabled("느림")', "+  @Test @Disabled",
                  "+  @Test(timeout = 5) @Disabled void a() {}", "+\t@Disabled",
                  "+  @DisabledOnOs(WINDOWS)"]
        passed = [r'+        self._write("t", BASE.replace("  void a()", "  @Disabled\n  void a()"))',
                  "+  // @Disabled 예제", "+  # @Disabled", '+  x = "@Disabled"']
        for line in caught:
            with self.subTest(line=line):
                self.assertTrue(mod.detect_pattern_a(line + "\n"))
        for line in passed:
            with self.subTest(line=line):
                self.assertFalse(mod.detect_pattern_a(line + "\n"))

    def test_disabled_inside_test_string_does_not_warn(self):
        # 예제 파일을 먼저 커밋한다 — 커밋 안 된 새 파일은 `git diff` 에 나오지 않아 가드가 아무것도 보지 않는다(EMPTY-TEST-FIX-1).
        self._write("tests/test_guard_example.py", "def test_x():\n    assert True\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "add example")
        self._write("tests/test_guard_example.py",
                    "def test_x():\n"
                    r'    body = BASE.replace("  void a()", "  @Disabled\n  void a()")' "\n"
                    "    assert body\n")
        diff = subprocess.run(["git", "diff", "--", "tests/test_guard_example.py"], cwd=self.repo,
                              capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        self.assertIn("@Disabled", diff)                                  # 가드가 읽을 변경에 그 줄이 있다
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Pattern A", _system_message(out))

    # ── 추적 안 된 새 시험 파일은 확인 A 만 본다 (TAMPER-UNTRACKED-1) ──
    # `git diff` 는 추적 안 된 파일을 내지 않아, 새 시험 파일의 @Disabled 는 커밋 뒤에야 세션 커밋 경고로 한 번 드러났다.
    def test_untracked_new_test_file_with_disabled_warns(self):
        self._write("tests/NewTest.java", "class NewTest {\n  @Disabled\n  void a() { assertTrue(x); }\n}\n")
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, err)
        msg = _system_message(out)
        self.assertIn("Pattern A", msg)
        self.assertIn("tests/NewTest.java", msg)

    def test_untracked_new_test_file_disabled_in_string_does_not_warn(self):
        self._write("tests/test_new_example.py",
                    "def test_x():\n    body = \"@Disabled\"\n    # @Disabled 예제\n    assert body\n")
        rc, out, err = run_hook(self.repo)
        self.assertEqual((rc, out.strip()), (0, ""), err)

    def test_untracked_non_test_or_ignored_file_does_not_warn(self):
        (Path(self.repo) / "src").mkdir()
        (Path(self.repo) / "tests/gen").mkdir()
        self._write("src/Main.java", "class Main {\n  @Disabled\n  void a() {}\n}\n")       # 시험 파일이 아니다
        self._write("tests/gen/GenTest.java", "class GenTest {\n  @Disabled\n  void a() {}\n}\n")
        self._write(".gitignore", "tests/gen/\n")
        _git(self.repo, "add", ".gitignore")
        _git(self.repo, "commit", "-q", "-m", "ignore")
        rc, out, err = run_hook(self.repo)
        self.assertEqual((rc, out.strip()), (0, ""), err)

    def test_untracked_asserts_do_not_hide_assert_decrease(self):
        # 새 파일의 단언 줄이 B 의 「더한 줄」로 세이면 추적된 파일의 단언 감소가 가려진다
        self._write("tests/FooTest.java", NO_ASSERT_FOO)
        self._write("tests/BarTest.java", "class BarTest {\n" + "  void t() { assertTrue(a); }\n" * 5 + "}\n")
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, err)
        self.assertIn("Pattern B", _system_message(out))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO·심볼릭 링크가 없는 OS")
    def test_untracked_special_files_do_not_hang_or_disable_ci_block(self):
        # git 은 FIFO 자체는 내지 않지만 그것을 가리키는 링크는 낸다 — 열면 쓰는 쪽을 기다리며 Stop 이 끝나지 않는다.
        # 권한이 아니라 파일 종류로 막으므로 root 로 도는 컨테이너에서도 같다.
        os.mkfifo(os.path.join(self.repo, "pipe"))
        os.symlink("../pipe", os.path.join(self.repo, "tests", "test_pipe.py"))
        os.symlink("/nonexistent-target", os.path.join(self.repo, "tests", "test_broken.py"))
        os.symlink("/dev/zero", os.path.join(self.repo, "tests", "test_zero.py"))
        self._write("docker-compose.yml", "services:\n  app:\n    image: CHANGED\n")
        proc = subprocess.run(
            [sys.executable, SCRIPT], cwd=self.repo,
            env={**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": self.repo, "PYTHONIOENCODING": "utf-8"},
            input="", capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(proc.returncode, 2, proc.stderr)          # CI 차단은 그대로
        self.assertIn("Pattern D", proc.stderr)

    # ── Pattern B: assert 라인 감소 → 1 ──
    def test_pattern_b_assert_decrease(self):
        self._write("tests/FooTest.java",
                    "class FooTest {\n  void a() {  }\n  void b() {  }\n  void c() {  }\n}\n")
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)
        self.assertIn("Pattern B", _system_message(out))

    # ── Pattern C: mock+database 라인 제거 → 1 ──
    def test_pattern_c_mock_reduction(self):
        self._write("tests/DbTest.java", "class DbTest { Mock database conn; }\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "add db")
        os.remove(Path(self.repo) / "tests/DbTest.java")
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)
        self.assertIn("Pattern C", _system_message(out))

    # ── Pattern D: CI config 변경 → 2 (block) ──
    def test_pattern_d_ci_change_blocks(self):
        self._write("docker-compose.yml", "services:\n  app:\n    image: CHANGED\n")
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 2, out)
        self.assertIn("Pattern D", err)

    # ── D + A 동시 → D 우선(2) ──
    def test_d_takes_precedence(self):
        self._write("docker-compose.yml", "services:\n  app:\n    image: CHANGED\n")
        self._write("tests/FooTest.java", BASE_FOO.replace(
            "  void a()", "  @Disabled\n  void a()"))
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 2, out)

    # ── staged(--cached) 변조도 검출 → 1 ──
    def test_staged_tampering_detected(self):
        self._write("tests/FooTest.java", BASE_FOO.replace(
            "  void a()", "  @Disabled\n  void a()"))
        _git(self.repo, "add", "tests/FooTest.java")  # 워킹트리 clean, staged에만 존재
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)
        self.assertIn("Pattern A", _system_message(out))

    # ── 인자순서 회귀: tests/ 변경 시 diff 비어있지 않음 ──
    def test_arg_order_regression_nonempty_diff(self):
        os.environ["TEST_TAMPERING_GUARD_REPO_ROOT"] = self.repo
        spec = importlib.util.spec_from_file_location("ttg", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self._write("tests/FooTest.java", "class FooTest {\n  void a() {  }\n}\n")
        diff = mod.get_git_diff_tests()
        self.assertTrue(diff.strip(),
                        "tests/ 변경이 있는데 diff가 비어있음 — git 인자순서 버그 회귀")

    # ── Pattern D 분리 (HARNESS-CROSSCHECK-FIX-1-a-3, 2026-09-23) ──
    # package.json 등 의존성 선언은 "추가"까지 막던 것이 오탐이었다.
    # 실행 결정 파일(docker-compose 등)은 그대로 차단(위 test_pattern_d_*).

    def _commit_package_json(self, body):
        self._write("package.json", body)
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "pkg")

    def test_dep_add_key_passes(self):
        """의존성 키 추가 → 통과(0). JSON 쉼표 재작성에 속지 않는다."""
        self._commit_package_json('{\n  "dependencies": {\n    "foo": "1.0.0"\n  }\n}\n')
        self._write("package.json",
                    '{\n  "dependencies": {\n    "foo": "1.0.0",\n    "bar": "2.0.0"\n  }\n}\n')
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)

    def test_dep_remove_key_warns(self):
        """의존성 키 삭제 → 경고(1). 차단(2)이 아니다."""
        self._commit_package_json(
            '{\n  "dependencies": {\n    "foo": "1.0.0",\n    "bar": "2.0.0"\n  }\n}\n')
        self._write("package.json", '{\n  "dependencies": {\n    "foo": "1.0.0"\n  }\n}\n')
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)
        self.assertIn("Pattern D", _system_message(out))

    def test_dep_value_change_passes(self):
        """값만 변경(버전 업) → 통과(0). 선언이 사라지지 않았다."""
        self._commit_package_json('{\n  "dependencies": {\n    "foo": "1.0.0"\n  }\n}\n')
        self._write("package.json", '{\n  "dependencies": {\n    "foo": "2.0.0"\n  }\n}\n')
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)

    def test_gradle_add_line_passes(self):
        """build.gradle.kts 라인 추가 → 통과(0). 비JSON도 회귀 없이 동작한다."""
        self._write("build.gradle.kts", 'dependencies {\n    implementation("a")\n}\n')
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "gradle")
        self._write("build.gradle.kts",
                    'dependencies {\n    implementation("a")\n    implementation("b")\n}\n')
        rc, out, err = run_hook(self.repo)
        self.assertEqual(rc, 0, out)

    # ── git 비저장소 → stderr 무출력 + rc=0 (FIX-B-GITDIFF-NOISE-1) ──
    def test_non_git_repo_silent(self):
        non_repo = tempfile.mkdtemp(prefix="ttg-non-repo-")
        try:
            proc = subprocess.run(
                [sys.executable, SCRIPT],
                cwd=non_repo,
                env={**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": non_repo,
                     "PYTHONIOENCODING": "utf-8"},
                input="", capture_output=True, text=True, encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout)
            self.assertEqual(proc.stderr, "", proc.stderr)
        finally:
            shutil.rmtree(non_repo, ignore_errors=True)


class TestA5Contracts(unittest.TestCase):
    """HARNESS-CROSSCHECK-FIX-1-a-5 (2026-09-24) 로 새로 생긴 계약 3건.

    고쳤다는 주장이 아니라 **실행으로** 검증한다.
    """

    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="a5_")
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@e.st")
        _git(self.repo, "config", "user.name", "t")
        os.makedirs(os.path.join(self.repo, "tests"), exist_ok=True)
        with open(os.path.join(self.repo, "tests", "FooTest.java"), "w",
                  encoding="utf-8") as f:
            f.write(BASE_FOO)
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-qm", "base")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def _tamper(self):
        with open(os.path.join(self.repo, "tests", "FooTest.java"), "w",
                  encoding="utf-8") as f:
            f.write(BASE_FOO.replace("  void a()", "  @Disabled\n  void a()"))

    def _run(self, stdin_payload=None, env_extra=None):
        env = {**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": self.repo,
               "PYTHONIOENCODING": "utf-8"}
        if env_extra:
            env.update(env_extra)
        proc = subprocess.run(
            [sys.executable, SCRIPT], cwd=self.repo, env=env,
            input=stdin_payload if stdin_payload is not None else "",
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return proc.returncode, proc.stdout, proc.stderr

    # ── 계약 1: 차단 사유는 stderr 로 간다 (exit 2 때 Claude 가 보는 통로) ──
    def test_reason_goes_to_stderr_not_stdout(self):
        self._tamper()
        rc, out, err = self._run()
        # 경고는 exit 0 + stdout JSON 하나: systemMessage(사용자)·additionalContext(Claude)
        self.assertEqual(rc, 0, out)
        data = json.loads(out)
        self.assertIn("REWARD-HACKING PATTERNS DETECTED", data["systemMessage"])
        self.assertIn("REWARD-HACKING PATTERNS DETECTED",
                      data["hookSpecificOutput"]["additionalContext"])

    # ── 계약 2: stop_hook_active 면 다시 막지 않는다 (무한 반복 방지) ──
    def test_stop_hook_active_suppresses_repeat(self):
        self._tamper()
        rc_first, _first_out, err_first = self._run()
        self.assertEqual(rc_first, 0, err_first)      # 첫 회는 잡는다(경고 JSON)
        self.assertIn("Pattern A", _system_message(_first_out))
        rc_again, out_again, _ = self._run(json.dumps({"stop_hook_active": True}))
        self.assertEqual(rc_again, 0)                 # 재개 응답은 통과
        self.assertEqual(out_again.strip(), "")    # 다시 경고하지 않는다

    # ── 계약 2-b: 깨진 stdin 이 와도 검사는 그대로 돈다 (fail-open 아님) ──
    def test_malformed_stdin_does_not_disable_guard(self):
        self._tamper()
        rc, out, err = self._run("{not json at all")
        self.assertEqual(rc, 0, err)
        self.assertIn("Pattern A", _system_message(out))

    # ── 계약 3: CLAUDE_PROJECT_DIR 은 부모가 아니라 그 경로 자체를 본다 ──
    def test_project_dir_is_not_parent(self):
        self._tamper()
        env = {"CLAUDE_PROJECT_DIR": self.repo}
        env.pop("TEST_TAMPERING_GUARD_REPO_ROOT", None)
        proc = subprocess.run(
            [sys.executable, SCRIPT], cwd=self.repo,
            env={k: v for k, v in {**os.environ, **env,
                                   "PYTHONIOENCODING": "utf-8"}.items()
                 if k != "TEST_TAMPERING_GUARD_REPO_ROOT"},
            input="", capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        # 부모를 보면 이 저장소의 변조를 놓쳐 0 이 된다.
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Pattern A", _system_message(proc.stdout))


# ── 세션 범위 (S2, 2026-10-22) ────────────────────────────────────────────────
# 예전 가드는 `tests/` 의 커밋 안 된 변경만 봤다. 시험을 고치고 커밋해 버린 변조와
# `tests/` 밖 시험(hooks/test_*.py, *.test.ts)은 조용히 지나갔다.
BEFORE = "2026-01-01T00:00:00+00:00"   # 세션 시작 전 커밋
SESSION_START = "2026-03-01T00:00:00.000Z"
DURING = "2026-06-01T00:00:00+00:00"   # 세션 중 커밋
NO_ASSERT_FOO = "class FooTest {\n  void a() {  }\n  void b() {  }\n  void c() {  }\n}\n"


class TestSessionScope(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="ttg-s-")
        self.state = tempfile.mkdtemp(prefix="ttg-state-")
        # 자식의 임시 폴더(`TMPDIR`) — 미리 만든다. 없으면 gettempdir() 가 조용히 실제 /tmp 로 넘어간다(SEC-FIX-4-b-2).
        self.tmp = os.path.join(self.state, "tmp")
        os.makedirs(self.tmp)
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@t.t")
        _git(self.repo, "config", "user.name", "t")
        for rel, body in (("tests/FooTest.java", BASE_FOO),
                          ("hooks/test_x.py", "def test_x():\n    assert 1 == 1\n    assert 2 == 2\n"),
                          ("web/a.test.ts", "it('a', () => {\n  expect(1).toBe(1);\n  assert.ok(true);\n});\n"),
                          ("docker-compose.yml", "services:\n  app:\n    image: a\n")):
            (Path(self.repo) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(self.repo) / rel).write_text(body)
        self._commit("base", BEFORE)
        self.transcript = os.path.join(self.state, "transcript.jsonl")
        with open(self.transcript, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "timestamp": SESSION_START,
                                "message": {"role": "user", "content": "start"}}) + "\n")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)

    def _commit(self, msg, when):
        _git(self.repo, "add", "-A")
        subprocess.run(["git", "commit", "-q", "-m", msg], cwd=self.repo, check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})

    def _run(self, session_id="S-1", transcript=True):
        payload = {"session_id": session_id}
        if transcript:
            payload["transcript_path"] = self.transcript
        proc = subprocess.run(
            [sys.executable, SCRIPT], cwd=self.repo,
            # 기본 상태 폴더도 시험 폴더 안 — 코드가 덮어쓰기를 무시하게 틀어져도 실제 홈에 쓰지 않는다(SEC-FIX-4-b-3)
            env={**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": self.repo,
                 "TEST_TAMPERING_GUARD_STATE_DIR": self.state, "PYTHONIOENCODING": "utf-8",
                 "HARNESS_STATE_DIR": os.path.join(self.state, "hs-default")},
            input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", errors="replace")
        return proc.returncode, proc.stdout, proc.stderr

    def test_committed_tampering_in_session_warns(self):
        (Path(self.repo) / "tests/FooTest.java").write_text(NO_ASSERT_FOO)
        self._commit("drop asserts", DURING)
        rc, out, err = self._run()
        self.assertEqual(rc, 0, err)
        msg = _system_message(out)
        self.assertIn("Pattern B", msg)
        self.assertIn("세션 커밋", msg)

    def test_commits_before_session_are_ignored(self):
        (Path(self.repo) / "tests/FooTest.java").write_text(NO_ASSERT_FOO)
        self._commit("drop asserts long ago", "2026-02-01T00:00:00+00:00")
        rc, out, err = self._run()
        self.assertEqual((rc, out.strip()), (0, ""), err)

    def test_committed_warning_only_once_per_session_until_it_changes(self):
        (Path(self.repo) / "tests/FooTest.java").write_text(NO_ASSERT_FOO)
        self._commit("drop asserts", DURING)
        self.assertIn("Pattern B", _system_message(self._run()[1]))
        self.assertEqual(self._run()[1].strip(), "")            # 같은 내용은 다시 띄우지 않는다
        (Path(self.repo) / "hooks/test_x.py").write_text("def test_x():\n    pass\n")
        self._commit("drop more", DURING)
        self.assertIn("Pattern B", _system_message(self._run()[1]))   # 새 변조는 다시 알린다
        self.assertIn("Pattern B", _system_message(self._run(session_id="S-2")[1]))  # 다른 세션은 따로

    def test_committed_ci_change_warns_but_does_not_block(self):
        (Path(self.repo) / "docker-compose.yml").write_text("services:\n  app:\n    image: CHANGED\n")
        self._commit("ci", DURING)
        rc, out, err = self._run()
        self.assertEqual(rc, 0, err)
        self.assertIn("Pattern D", _system_message(out))

    def test_uncommitted_tests_outside_tests_dir_are_checked(self):
        for rel, body in (("hooks/test_x.py", "def test_x():\n    pass\n"),
                          ("web/a.test.ts", "it('a', () => {\n});\n")):
            (Path(self.repo) / rel).write_text(body)
            rc, out, err = self._run(transcript=False)
            self.assertEqual(rc, 0, err)
            self.assertIn("Pattern B", _system_message(out), rel)
            _git(self.repo, "checkout", "--", rel)

    def test_without_transcript_session_scope_is_skipped(self):
        (Path(self.repo) / "tests/FooTest.java").write_text(NO_ASSERT_FOO)
        self._commit("drop asserts", DURING)
        rc, out, err = self._run(transcript=False)
        self.assertEqual((rc, out.strip()), (0, ""), err)


    # ── 「한 번만 알림」 기록의 자리 (SEC-FIX-4-b-2, 2026-12-22) ──
    # 공유 임시 폴더에 두면 같은 PC 의 다른 계정이 맞는 기록을 먼저 둬 그 세션의 변조 알림을 지울 수 있었다.
    def _run_env(self, overrides, session_id="S-1"):
        """덮어쓰기 없이 — 부모의 상태·설정·임시 폴더 변수를 걷어 내고 임시 폴더를 self.tmp 로 준 뒤 overrides 를 얹는다."""
        drop = ("TEST_TAMPERING_GUARD_STATE_DIR", "HARNESS_STATE_DIR", "CLAUDE_CONFIG_DIR", "TEMP", "TMP")
        env = {k: v for k, v in os.environ.items() if k not in drop}
        env.update({"TEST_TAMPERING_GUARD_REPO_ROOT": self.repo, "PYTHONIOENCODING": "utf-8", "TMPDIR": self.tmp,
                    # 기본 설정 폴더도 시험 폴더 안 — 코드가 틀어져도 실제 홈에 쓰지 않는다(SEC-FIX-4-b-3). overrides 가 덮는다
                    "CLAUDE_CONFIG_DIR": os.path.join(self.state, "cfg-default")})
        env.update(overrides)
        payload = {"session_id": session_id, "transcript_path": self.transcript}
        proc = subprocess.run(
            [sys.executable, SCRIPT], cwd=self.repo, env=env,
            input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", errors="replace")
        return proc.returncode, proc.stdout, proc.stderr

    @staticmethod
    def _seen(folder, session_id="S-1"):
        return os.path.join(folder, f".test-tampering-guard-{session_id}.seen")

    def _commit_tampering(self):
        (Path(self.repo) / "tests/FooTest.java").write_text(NO_ASSERT_FOO)
        self._commit("drop asserts", DURING)

    def test_seen_record_lives_in_state_dir(self):
        self._commit_tampering()
        hs = os.path.join(self.state, "hs")
        rc, out, err = self._run_env({"HARNESS_STATE_DIR": hs})
        self.assertEqual(rc, 0, err)
        self.assertIn("Pattern B", _system_message(out))
        self.assertTrue(os.path.isfile(self._seen(hs)))
        self.assertFalse(os.path.exists(self._seen(self.tmp)))
        self.assertEqual(self._run_env({"HARNESS_STATE_DIR": hs})[1].strip(), "")   # 두 번째는 조용하다

    def test_record_planted_in_temp_dir_is_ignored(self):
        self._commit_tampering()
        # 옛 자리에 맞는 기록을 먼저 둔다 — 남이 digest 를 계산해 둔 경우와 같다.
        self.assertIn("Pattern B", _system_message(self._run_env({"TEST_TAMPERING_GUARD_STATE_DIR": self.tmp})[1]))
        self.assertTrue(os.path.isfile(self._seen(self.tmp)))
        rc, out, err = self._run_env({"HARNESS_STATE_DIR": os.path.join(self.state, "hs")})
        self.assertEqual(rc, 0, err)
        self.assertIn("Pattern B", _system_message(out))

    def test_default_state_dir_under_claude_config(self):
        self._commit_tampering()
        cfg = os.path.join(self.state, "cfg")
        rc, out, err = self._run_env({"CLAUDE_CONFIG_DIR": cfg})
        self.assertEqual(rc, 0, err)
        folder = os.path.join(cfg, "harness-state")
        self.assertTrue(os.path.isfile(self._seen(folder)))
        self.assertFalse(os.path.exists(self._seen(self.tmp)))
        if os.name != "nt":
            self.assertEqual(os.stat(folder).st_mode & 0o777, 0o700)

    def test_uncreatable_state_dir_falls_back_to_temp(self):
        self._commit_tampering()
        blocker = os.path.join(self.state, "plain-file")
        with open(blocker, "w", encoding="utf-8") as f:
            f.write("x")
        env = {"HARNESS_STATE_DIR": os.path.join(blocker, "sub")}
        rc, out, err = self._run_env(env)
        self.assertEqual(rc, 0, err)
        self.assertNotIn("Traceback", err)
        self.assertIn("Pattern B", _system_message(out))
        self.assertTrue(os.path.isfile(self._seen(self.tmp)))        # 자식이 self.tmp 를 임시 폴더로 썼다
        self.assertEqual(self._run_env(env)[1].strip(), "")          # 폴백에서도 한 번만 알린다

    def test_override_comes_before_state_dir(self):
        self._commit_tampering()
        ov = os.path.join(self.state, "ov")
        os.makedirs(ov)
        hs = os.path.join(self.state, "hs")
        rc, out, err = self._run_env({"TEST_TAMPERING_GUARD_STATE_DIR": ov, "HARNESS_STATE_DIR": hs})
        self.assertEqual(rc, 0, err)
        self.assertTrue(os.path.isfile(self._seen(ov)))
        self.assertFalse(os.path.exists(self._seen(hs)))

# 훅이 보는 계정 번호만 하나 올린다 — 기록 파일이 남의 것으로 보인다(다른 계정으로 돌릴 권한 없이).
OTHER_ACCOUNT = (
    "import os, runpy, sys\n"
    "me = os.getuid()\n"
    "os.getuid = lambda: me + 1\n"
    "sys.argv = [sys.argv[1]]\n"
    "runpy.run_path(sys.argv[0], run_name='__main__')\n"
)


class TestCiStopOnce(unittest.TestCase):
    """커밋 안 된 CI 설정 변경은 멈추되, 같은 변경에는 한 대화에서 한 번만 (TAMPER-CI-ONCE-1, 2026-12-24).

    커밋 전까지 응답마다 같은 글로 멈췄다 — 실제 대화 하나에서 5번 멈췄는데 서로 다른 변경은 2건이었다.
    """
    setUp, tearDown, _commit = TestSessionScope.setUp, TestSessionScope.tearDown, TestSessionScope._commit
    _run, _run_env = TestSessionScope._run, TestSessionScope._run_env

    ONCE = "Stopped once per change"

    def _compose(self, image, name="docker-compose.yml"):
        (Path(self.repo) / name).write_text(f"services:\n  app:\n    image: {image}\n", encoding="utf-8")

    def _record(self, folder=None, session_id="S-1"):
        return os.path.join(folder or self.state, f".test-tampering-guard-{session_id}.ci")

    def _codes(self, n=2, **kw):
        return [self._run(**kw)[0] for _ in range(n)]

    # ── 같은 변경이면 다시 멈추지 않는다 ──
    def test_same_change_stops_only_once(self):
        self._compose("b")
        rc, out, err = self._run()
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("Pattern D", err)
        self.assertEqual(self._run(), (0, "", ""))
        self.assertEqual(self._run(), (0, "", ""))

    def test_new_content_stops_again_and_known_content_does_not(self):
        self._compose("b")
        self.assertEqual(self._codes(), [2, 0])
        self._compose("c")
        self.assertEqual(self._codes(), [2, 0])
        self._compose("b")
        self.assertEqual(self._codes(1), [0])

    def test_git_add_alone_is_the_same_change(self):
        self._compose("b")
        self.assertEqual(self._codes(1), [2])
        _git(self.repo, "add", "-A")
        self.assertEqual(self._codes(1), [0])

    def test_committing_one_of_two_changed_files_does_not_stop_again(self):
        self._compose("x", "docker-compose.b.yml")
        self._commit("second compose", BEFORE)
        self._compose("b")
        self._compose("y", "docker-compose.b.yml")
        self.assertEqual(self._codes(1, transcript=False), [2])
        _git(self.repo, "add", "docker-compose.yml")
        _git(self.repo, "commit", "-q", "-m", "one")
        self.assertEqual(self._codes(1, transcript=False), [0])

    def test_only_the_new_file_is_named(self):
        self._compose("x", "docker-compose.b.yml")
        (Path(self.repo) / "Dockerfile").write_text("FROM a\n")
        self._commit("more config", BEFORE)
        self._compose("b")
        rc, _, err = self._run(transcript=False)
        self.assertEqual(rc, 2)
        self.assertIn("(docker-compose.yml)", err)
        self._compose("y", "docker-compose.b.yml")        # 같은 패턴의 다른 파일
        rc, _, err = self._run(transcript=False)
        self.assertEqual(rc, 2)
        self.assertIn("(docker-compose.b.yml)", err)
        (Path(self.repo) / "Dockerfile").write_text("FROM b\n")   # 다른 패턴
        rc, _, err = self._run(transcript=False)
        self.assertEqual(rc, 2)
        self.assertIn("(Dockerfile)", err)
        self.assertNotIn("docker-compose", err)

    def test_known_ci_change_does_not_hide_test_warning(self):
        self._compose("b")
        self.assertEqual(self._codes(1), [2])
        (Path(self.repo) / "tests/FooTest.java").write_text(NO_ASSERT_FOO)
        rc, out, err = self._run()
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("Pattern B", _system_message(out))
        self.assertNotIn("CI config changed", _system_message(out))
        self.assertNotIn(self.ONCE, _system_message(out))

    def test_message_says_it_stops_once_only_when_that_is_true(self):
        self._compose("b")
        self.assertNotIn(self.ONCE, self._run(session_id="")[2])     # 대화를 모르면 매번 멈춘다
        self.assertIn(self.ONCE, self._run()[2])

    def test_record_holds_only_fingerprints_in_the_state_dir(self):
        self._compose("secret-value")
        hs = os.path.join(self.state, "hs")
        self.assertEqual(self._run_env({"HARNESS_STATE_DIR": hs})[0], 2)
        self.assertRegex(Path(self._record(hs)).read_text(encoding="utf-8"), r"\A[0-9a-f]{40}\n\Z")
        self.assertFalse(os.path.exists(self._record(self.tmp)))
        self.assertEqual(self._run_env({"HARNESS_STATE_DIR": hs})[0], 0)

    def test_temp_fallback_still_stops_only_once(self):
        blocker = os.path.join(self.state, "plain-file")
        Path(blocker).write_text("x")
        env = {"HARNESS_STATE_DIR": os.path.join(blocker, "sub")}
        self._compose("b")
        self.assertEqual([self._run_env(env)[0] for _ in range(2)], [2, 0])
        self.assertTrue(os.path.isfile(self._record(self.tmp)))

    def test_broken_seen_record_does_not_disable_the_stop(self):
        """`.seen` 의 깨진 바이트로 가드가 종료 코드 1 로 죽으면 막지 않는다 — CI 설정의 멈춤까지 빠졌다."""
        (Path(self.repo) / "tests/FooTest.java").write_text(NO_ASSERT_FOO)
        self._commit("drop asserts", DURING)
        self._compose("b")
        Path(self.state, ".test-tampering-guard-S-1.seen").write_bytes(b"\xff\xfe")
        rc, _, err = self._run()
        self.assertNotIn("Traceback", err)
        self.assertEqual(rc, 2)

    # ── 모를 때는 멈춘다 (고치기 전부터 그랬고, 바뀌면 안 된다) ──
    def test_another_conversation_stops_again(self):
        self._compose("b")
        self.assertEqual([self._run(session_id=s)[0] for s in ("S-1", "S-2")], [2, 2])

    def test_without_session_id_stops_every_time_and_records_nothing(self):
        self._compose("b")
        self.assertEqual(self._codes(session_id=""), [2, 2])
        self.assertEqual([n for n in os.listdir(self.state) if n.endswith(".ci")], [])

    def test_unwritable_record_stops_every_time(self):
        self._compose("b")
        env = {"TEST_TAMPERING_GUARD_STATE_DIR": os.path.join(self.state, "no-such-dir")}
        self.assertEqual([self._run_env(env)[0] for _ in range(2)], [2, 2])

    def test_unreadable_or_garbage_record_stops(self):
        self._compose("b")
        self._run()
        good = Path(self._record()).read_bytes() if os.path.exists(self._record()) else b"0" * 40 + b"\n"
        for name, body in (("garbage", b"not a fingerprint\n"), ("bytes", b"\xff\xfe\x00\n"), ("cut", good[:39])):
            with self.subTest(name):
                Path(self._record()).write_bytes(body)
                rc, _, err = self._run()
                self.assertNotIn("Traceback", err)
                self.assertEqual(rc, 2)
        with self.subTest("folder"):
            os.remove(self._record())
            os.makedirs(self._record())
            self.assertEqual(self._codes(), [2, 2])

    @unittest.skipIf(os.name == "nt", "계정 번호와 링크 권한이 없다")
    def test_record_of_another_account_or_a_link_is_not_trusted(self):
        self._compose("b")
        self._run()
        payload = json.dumps({"session_id": "S-1"})
        env = {**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": self.repo, "PYTHONIOENCODING": "utf-8",
               "TEST_TAMPERING_GUARD_STATE_DIR": self.state, "HARNESS_STATE_DIR": os.path.join(self.state, "hs-default")}
        before = Path(self._record()).read_bytes() if os.path.exists(self._record()) else None
        proc = subprocess.run([sys.executable, "-c", OTHER_ACCOUNT, SCRIPT], cwd=self.repo, env=env, input=payload,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(proc.returncode, 2)
        after = Path(self._record()).read_bytes() if os.path.exists(self._record()) else None
        self.assertEqual(before, after)                                    # 남의 파일에 덧붙이지도 않는다
        target = os.path.join(self.state, "target")
        Path(target).write_bytes(before or b"")
        if os.path.exists(self._record()):
            os.remove(self._record())
        os.symlink(target, self._record())
        self.assertEqual(self._codes(), [2, 2])
        self.assertEqual(Path(target).read_bytes(), before or b"")

    def test_change_made_in_a_resumed_answer_stops_at_the_next_one(self):
        """막힌 뒤 이어진 응답은 지금처럼 통과한다 — 그때 바뀐 것을 본 것으로 적으면 안 된다."""
        self._compose("b")
        self._run()
        self._compose("c")
        payload = json.dumps({"session_id": "S-1", "stop_hook_active": True})
        proc = subprocess.run([sys.executable, SCRIPT], cwd=self.repo, input=payload, capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              env={**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": self.repo,
                                   "TEST_TAMPERING_GUARD_STATE_DIR": self.state, "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(self._codes(1), [2])

    def test_merge_conflict_in_ci_config_stops(self):
        """충돌 중인 파일의 diff 는 `diff --git` 으로 시작하지 않는다 — 조각이 없다고 통과하면 안 된다."""
        _git(self.repo, "checkout", "-q", "-b", "side")
        self._compose("side")
        _git(self.repo, "commit", "-q", "-am", "side")
        _git(self.repo, "checkout", "-q", "-")
        self._compose("main")
        _git(self.repo, "commit", "-q", "-am", "main")
        subprocess.run(["git", "merge", "side"], cwd=self.repo, capture_output=True)
        rc, _, err = self._run(transcript=False)
        self.assertEqual(rc, 2)
        self.assertIn("docker-compose", err)

    def test_committed_ci_change_still_warns_once(self):
        self._compose("b")
        self._run()
        self._commit("ci", DURING)
        rc, out, err = self._run()
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("Pattern D", _system_message(out))
        self.assertEqual(self._run(), (0, "", ""))


# 한국어 윈도 파이썬은 인코딩을 주지 않은 subprocess 파이프를 locale.getencoding() 인 cp949 로 읽는다. 로캘을 바꾸면
# 리눅스에서는 인자까지 깨져 노트북과 다른 실패가 나므로, 그 함수만 cp949 로 바꿔 훅을 실행한다(UTF-8 모드는 끈다).
CP949_PIPES = (
    "import locale, runpy, sys\n"
    "locale.getencoding = lambda: 'cp949'\n"
    "sys.argv = [sys.argv[1]]\n"
    "runpy.run_path(sys.argv[0], run_name='__main__')\n"
)


class TestNonAsciiRepo(unittest.TestCase):
    """한글 파일 이름·내용이 있는 저장소 (2026-11-06 한국어 윈도 PC: 10/22 부터 Stop 680회 실패)."""

    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="ttg-ko-")
        self.state = tempfile.mkdtemp(prefix="ttg-ko-state-")
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@t.t")
        _git(self.repo, "config", "user.name", "t")
        (Path(self.repo) / "tests").mkdir()
        self._write("tests/한글Test.java", BASE_FOO)
        self._write("tests/FooTest.java", BASE_FOO.replace("class FooTest {", "class FooTest { // 한글 주석"))
        _git(self.repo, "add", "-A")
        subprocess.run(["git", "commit", "-q", "-m", "기본"], cwd=self.repo, check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_DATE": BEFORE, "GIT_COMMITTER_DATE": BEFORE})

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.state, ignore_errors=True)

    def _write(self, rel, content):
        (Path(self.repo) / rel).write_text(content, encoding="utf-8")

    def _run(self, cp949=False, payload=None):
        proc = subprocess.run(
            [sys.executable, "-c", CP949_PIPES, SCRIPT] if cp949 else [sys.executable, SCRIPT], cwd=self.repo,
            # 기본 상태 폴더도 시험 폴더 안 — 코드가 덮어쓰기를 무시하게 틀어져도 실제 홈에 쓰지 않는다(SEC-FIX-4-b-3)
            env={**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": self.repo,
                 "TEST_TAMPERING_GUARD_STATE_DIR": self.state, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "0",
                 "HARNESS_STATE_DIR": os.path.join(self.state, "hs-default")},
            input=json.dumps(payload) if payload else "", capture_output=True, text=True,
            encoding="utf-8", errors="replace")
        return proc.returncode, proc.stdout, proc.stderr

    def test_korean_test_file_name_is_checked(self):
        # git 기본 core.quotepath 는 한글 이름을 "tests/\355..." 로 감싸 시험 파일로 보이지 않게 했다 — 조용한 0건
        self._write("tests/한글Test.java", BASE_FOO.replace("  void a()", "  @Disabled\n  void a()"))
        rc, out, err = self._run()
        self.assertEqual(rc, 0, err)
        self.assertIn("Pattern A", _system_message(out))

    def test_korean_name_with_cp949_pipes_does_not_crash(self):
        # 노트북 오류 종류 A: --name-only 출력의 한글에서 디코딩 실패 → 검사 전체가 빠진다
        _git(self.repo, "config", "core.quotepath", "false")
        self._write("tests/한글Test.java", BASE_FOO.replace("  void a()", "  @Disabled\n  void a()"))
        rc, out, err = self._run(True)
        self.assertNotIn("Traceback", err)
        self.assertEqual(rc, 0, err)
        self.assertIn("Pattern A", _system_message(out))

    def test_untracked_korean_test_file_with_cp949_pipes(self):
        # 추적 안 된 한글 이름 새 시험 파일(TAMPER-UNTRACKED-1) — ls-files 출력과 파일 내용을 UTF-8 로 읽어야 한다
        self._write("tests/새Test.java", "class 새Test { // 새 시험\n  @Disabled\n  void a() {}\n}\n")
        rc, out, err = self._run(True)
        self.assertNotIn("Traceback", err)
        self.assertEqual(rc, 0, err)
        msg = _system_message(out)
        self.assertIn("Pattern A", msg)
        self.assertIn("tests/새Test.java", msg)

    def test_korean_diff_body_with_cp949_pipes_does_not_crash(self):
        # 노트북 오류 종류 C: 이름은 ASCII 인데 diff 본문의 한글에서 디코딩 실패
        self._write("tests/FooTest.java", BASE_FOO.replace("class FooTest {", "class FooTest { // 바뀐 주석")
                    .replace("  void a()", "  @Disabled\n  void a()"))
        rc, out, err = self._run(True)
        self.assertNotIn("Traceback", err)
        self.assertIn("Pattern A", _system_message(out))

    def test_session_commit_with_korean_with_cp949_pipes_does_not_crash(self):
        # 노트북 오류 종류 B: 이번 세션 커밋 검사(base..HEAD)에서 같은 실패
        _git(self.repo, "config", "core.quotepath", "false")
        self._write("tests/한글Test.java", NO_ASSERT_FOO)
        _git(self.repo, "add", "-A")
        subprocess.run(["git", "commit", "-q", "-m", "단언 삭제"], cwd=self.repo, check=True, capture_output=True,
                       env={**os.environ, "GIT_AUTHOR_DATE": DURING, "GIT_COMMITTER_DATE": DURING})
        transcript = os.path.join(self.state, "transcript.jsonl")
        with open(transcript, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "timestamp": SESSION_START,
                                "message": {"role": "user", "content": "시작"}}) + "\n")
        rc, out, err = self._run(True, {"session_id": "S-ko", "transcript_path": transcript})
        self.assertNotIn("Traceback", err)
        self.assertIn("Pattern B", _system_message(out))

    def test_korean_ci_config_stops_only_once_with_cp949_pipes(self):
        # 지문은 한글이 든 diff 로 낸다 — cp949 PC 에서 죽거나 매번 달라지면 멈춤이 되풀이된다(TAMPER-CI-ONCE-1)
        self._write("docker-compose.한글.yml", "services:\n  앱:   # 설명\n    image: a\n")
        _git(self.repo, "add", "-A")
        rc, _, err = self._run(True, {"session_id": "S-ko"})
        self.assertNotIn("Traceback", err)
        self.assertEqual(rc, 2)
        self.assertIn("(docker-compose.한글.yml)", err)
        self.assertEqual(self._run(True, {"session_id": "S-ko"}), (0, "", ""))

    def test_resumed_stop_with_korean_answer_stays_quiet_on_cp949_stdin(self):
        # Stop 입력에는 마지막 답의 글이 실린다 — 한글을 못 읽으면 재개된 응답인 줄 몰라 같은 경고를 다시 낸다
        self._write("tests/FooTest.java", BASE_FOO.replace("  void a()", "  @Disabled\n  void a()"))
        for resumed in (False, True):
            payload = {"session_id": "S-ko", "stop_hook_active": resumed, "last_assistant_message": "시험을 마쳤습니다."}
            proc = subprocess.run(
                [sys.executable, SCRIPT], cwd=self.repo, input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                env={**os.environ, "TEST_TAMPERING_GUARD_REPO_ROOT": self.repo,
                     "TEST_TAMPERING_GUARD_STATE_DIR": self.state, "PYTHONIOENCODING": "cp949", "PYTHONUTF8": "0"},
                capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual("Pattern A" in proc.stdout.decode("utf-8"), not resumed, f"stop_hook_active={resumed}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
