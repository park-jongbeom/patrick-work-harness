"""run_all_tests.py 시험 — 건너뛴 시험을 「통과」 속에 숨기지 않는다 (2026-10-22). 파일을 동시에 돌리고 입력을 비운다 (2026-12-29).

왜: 깨끗한 컨테이너에는 rsync 가 없어 설치 끝에서 끝까지 시험 6건이 건너뛰어졌는데, 러너는 「449건 전건 통과」라고만
말했다. 건너뜀은 실패가 아니지만(환경 탓) 그만큼 확인하지 않았다는 뜻이라 끝줄에 수와 이유를 함께 보여야 한다.
러너는 자기 폴더의 test_*.py 를 돌리므로, 임시 폴더에 러너를 복사하고 그 옆에 시험 파일을 만들어 돌린다.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_all_tests.py")

PLAIN = '''import unittest

class T(unittest.TestCase):
    def test_a(self):
        self.assertTrue(True)
'''

SKIPPING = '''import unittest

class T(unittest.TestCase):
    def test_runs(self):
        self.assertTrue(True)

    @unittest.skipUnless(False, "rsync 가 없다")
    def test_needs_rsync(self):
        self.fail("돌면 안 된다")
'''


class TestSkipReporting(unittest.TestCase):

    def run_runner(self, files, *args, stdin=subprocess.DEVNULL, timeout=120, edit=None):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(RUNNER, encoding="utf-8") as f:
            source = f.read()
        if edit:
            self.assertEqual(source.count(edit[0]), 1, "러너에서 바꿀 줄을 못 찾음")
            source = source.replace(*edit)
        with open(os.path.join(d, "run_all_tests.py"), "w", encoding="utf-8") as f:
            f.write(source)
        for name, text in files.items():
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
        proc = subprocess.run([sys.executable, os.path.join(d, "run_all_tests.py"), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", stdin=stdin, timeout=timeout)
        return proc.returncode, proc.stdout

    def test_files_run_at_the_same_time_and_print_in_name_order(self):
        """두 파일이 서로를 기다린다 — 하나씩 돌리면 먼저 도는 쪽이 상대를 못 만나 실패한다."""
        meet = PLAIN.replace("import unittest\n", "import os, time, unittest\n", 1).replace("self.assertTrue(True)", '''here = os.path.dirname(__file__)
        open(os.path.join(here, "ME"), "w").close()
        end = time.time() + 8
        while not os.path.exists(os.path.join(here, "OTHER")):
            self.assertLess(time.time(), end, "다른 파일이 함께 돌지 않았다")
            time.sleep(0.02)''')
        files = {"test_a.py": meet.replace("ME", "a").replace("OTHER", "b"),
                 "test_b.py": meet.replace("ME", "b").replace("OTHER", "a") + "\n# 더 긴 파일이 먼저 시작한다\n"}
        rc, out = self.run_runner(files, "--jobs", "2")
        self.assertEqual(rc, 0, out)
        self.assertLess(out.index("test_a.py"), out.index("test_b.py"))

    def test_a_test_that_reads_stdin_does_not_hang_the_runner(self):
        """러너의 표준 입력이 열린 파이프여도 시험은 빈 입력을 본다 — 물려주면 끝나지 않는다."""
        reads = PLAIN.replace("import unittest\n", "import sys, unittest\n", 1).replace("self.assertTrue(True)", 'self.assertEqual(sys.stdin.read(), "")')
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, read_end)
        self.addCleanup(os.close, write_end)
        rc, out = self.run_runner({"test_reads.py": reads}, stdin=read_end, timeout=20)
        self.assertEqual(rc, 0, out)

    def test_a_file_that_never_ends_is_a_failure_not_a_crash(self):
        slow = PLAIN.replace("import unittest\n", "import time, unittest\n", 1).replace("self.assertTrue(True)", "time.sleep(30)")
        rc, out = self.run_runner({"test_plain.py": PLAIN, "test_slow.py": slow}, edit=("FILE_TIMEOUT = 600", "FILE_TIMEOUT = 2"))
        self.assertEqual(rc, 1, out)
        self.assertIn("2초 안에 끝나지 않았다", out)
        self.assertRegex(out, r"test_plain\.py .* OK")

    def test_no_skips_keeps_the_usual_last_line(self):
        rc, out = self.run_runner({"test_plain.py": PLAIN})
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.strip().splitlines()[-1], "✅ 1건 전건 통과 · 수집 누락 0")

    def test_skips_are_counted_and_explained(self):
        rc, out = self.run_runner({"test_plain.py": PLAIN, "test_skip.py": SKIPPING})
        self.assertEqual(rc, 0, out)                        # 건너뜀은 실패가 아니다
        last = out.strip().splitlines()
        self.assertNotIn("전건 통과", "\n".join(last[-3:]))
        self.assertIn("건너뜀 1건", out)
        self.assertIn("rsync 가 없다", out)
        self.assertIn("2건 통과", out)

    def test_same_reason_is_grouped_and_kept_to_one_line(self):
        long_reason = SKIPPING.replace('"rsync 가 없다"', '"네트워크 없음\\n[1/5] 설치 버전 v1\\n[2/5] 대상 /tmp/x"')
        rc, out = self.run_runner({"test_skip.py": long_reason.replace("def test_runs", "@unittest.skip('네트워크 없음\\n잡음')\n    def test_runs")})
        reasons = [l for l in out.splitlines() if l.strip().startswith("· test_skip.py")]
        self.assertEqual(len(reasons), 1, out)
        self.assertIn("(2건)", reasons[0])
        self.assertNotIn("[2/5]", out.split("건너뛴 시험")[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
