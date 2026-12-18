#!/usr/bin/env python3
"""commit-msg-guard.py 시험 (HARNESS-TEST-GAP-1, 2026-09-24).

이 훅은 `hooks.json` 에 PreToolUse 로 등록돼 **실제로 차단(exit 2)하는데**
시험이 하나도 없었다. 차단형 가드가 조용히 망가지면 「통과시켜야 할 것을
막거나」·「막아야 할 것을 통과시키거나」 둘 다 눈에 띄지 않는다.

계약:
  - exit 0 = 통과, exit 2 = 차단(사유는 stderr)
  - 판정 불가(메시지 추출 실패·JSON 파싱 실패)는 **통과**한다 — 오탐 차단 회피
"""

import json
import os
import subprocess
import tempfile
import sys
import unittest

SCRIPT = os.path.join(os.path.dirname(__file__), "commit-msg-guard.py")


def run_hook(command=None, tool_name="Bash", raw_stdin=None, io_encoding="utf-8"):
    """훅을 서브프로세스로 실행, (returncode, stderr) 반환."""
    if raw_stdin is None:
        payload = {"tool_name": tool_name, "tool_input": {"command": command or ""}}
        raw_stdin = json.dumps(payload)
    proc = subprocess.run(
        [sys.executable, SCRIPT],
        input=raw_stdin,
        capture_output=True, text=True,
        encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONIOENCODING": io_encoding},
    )
    return proc.returncode, proc.stderr


class TestCommitMsgGuard(unittest.TestCase):

    # ── 통과해야 하는 것 ────────────────────────────────
    def test_valid_type_and_scope(self):
        rc, err = run_hook('git commit -m "feat(school): 학교 임베딩 추가"')
        self.assertEqual(rc, 0, err)

    def test_valid_without_scope(self):
        rc, err = run_hook('git commit -m "docs: 설치 절차 정정"')
        self.assertEqual(rc, 0, err)

    def test_all_valid_types_pass(self):
        for t in ("feat", "fix", "refactor", "test", "docs", "chore", "style", "perf"):
            with self.subTest(type=t):
                rc, err = run_hook(f'git commit -m "{t}: 제목"')
                self.assertEqual(rc, 0, f"{t} 가 막혔다: {err}")

    def test_heredoc_multiline_checks_first_line_only(self):
        """본문이 여러 줄이어도 첫 줄만 본다 — 실제로 쓰는 형태다."""
        cmd = (
            'git commit -m "$(cat <<\'EOF\'\n'
            'fix(hooks): 로케일 차이로 훅 설치가 건너뛰던 문제\n'
            '\n'
            '본문 줄은 형식 검사 대상이 아니다.\n'
            'EOF\n'
            ')"'
        )
        rc, err = run_hook(cmd)
        self.assertEqual(rc, 0, err)

    # ── 차단해야 하는 것 ────────────────────────────────
    def test_missing_type_blocks(self):
        rc, err = run_hook('git commit -m "학교 임베딩 추가"')
        self.assertEqual(rc, 2, "타입 없는 메시지가 통과했다")
        self.assertIn("형식 위반", err)

    def test_unknown_type_blocks(self):
        rc, err = run_hook('git commit -m "update: 제목"')
        self.assertEqual(rc, 2, "허용되지 않은 타입이 통과했다")

    def test_missing_colon_space_blocks(self):
        rc, err = run_hook('git commit -m "feat 제목"')
        self.assertEqual(rc, 2, "구분자 없는 메시지가 통과했다")

    def test_block_reason_goes_to_stderr(self):
        """exit 2 일 때 Claude 에게 전달되는 통로는 stderr 다."""
        rc, err = run_hook('git commit -m "잘못된 형식"')
        self.assertEqual(rc, 2)
        self.assertIn("올바른 형식", err)
        self.assertIn("허용 타입", err)

    # ── 판정하지 않고 통과시켜야 하는 것 (오탐 차단 회피) ──
    def test_non_bash_tool_passes(self):
        rc, _ = run_hook('git commit -m "잘못된 형식"', tool_name="Edit")
        self.assertEqual(rc, 0, "Bash 가 아닌 도구를 판정했다")

    def test_non_commit_command_passes(self):
        rc, _ = run_hook('git status')
        self.assertEqual(rc, 0, "commit 이 아닌 명령을 판정했다")

    # ── 메시지를 넘기는 다른 형식 (2026-10-29 대조 검증에서 발견: 아래 형식은 틀린 제목도 통과했다) ──
    def test_combined_flags_are_checked(self):
        for cmd in ('git commit -am "fixed stuff"', 'git commit -qam "fixed stuff"'):
            rc, _ = run_hook(cmd)
            self.assertEqual(rc, 2, f"옵션을 붙여 쓴 형식을 검사하지 않았다: {cmd}")
        rc, err = run_hook('git commit -qam "docs(log): 결과를 남긴다"')
        self.assertEqual(rc, 0, err)

    def test_file_from_stdin_heredoc_is_checked(self):
        bad = "git commit -q -F - <<'EOF'\nfixed stuff\n\n본문\nEOF"
        good = "git commit -q -F - <<'EOF'\nfix(hooks): 형식을 지킨 제목\n\n본문\nEOF"
        unquoted = "git commit -F - <<EOF\nfixed stuff\nEOF"
        self.assertEqual(run_hook(bad)[0], 2, "-F - heredoc 의 틀린 제목을 통과시켰다")
        self.assertEqual(run_hook(unquoted)[0], 2, "따옴표 없는 heredoc 구분자를 놓쳤다")
        rc, err = run_hook(good)
        self.assertEqual(rc, 0, err)

    def test_message_file_is_checked(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "msg.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("fixed stuff\n\n본문\n")
            self.assertEqual(run_hook(f"git commit -F {path}")[0], 2, "-F <파일> 의 틀린 제목을 통과시켰다")
            with open(path, "w", encoding="utf-8") as f:
                f.write("feat(skills): 형식을 지킨 제목\n")
            rc, err = run_hook(f"git commit --file={path}")
            self.assertEqual(rc, 0, err)

    def test_unreadable_message_file_passes_quietly(self):
        """cp949 로 저장한 메시지 파일·깨진 파일 이름 — 못 읽으면 오류 없이 통과한다(오류로 죽으면 exit 1)."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "msg.txt")
            with open(path, "wb") as f:
                f.write("로그인 고침".encode("cp949"))
            for target in (path, os.path.join(d, "a\ud83d.txt")):
                self.assertEqual(run_hook(f"git commit -F {target}"), (0, ""))

    def test_commit_text_inside_data_is_not_a_commit(self):
        """명령 위치가 아닌 곳(파이썬 문자열·echo 인자)의 `git commit …` 은 커밋이 아니다 — 가드 시험을 쓰는 명령에서 오탐이 났다."""
        cmd = ("python3 - <<'PY'\n"
               "good = \"git commit -q -F - <<'EOF'\\nfixed stuff\\nEOF\"\n"
               "bad = 'git commit -m \"fixed stuff\"'\n"
               "PY")
        rc, err = run_hook(cmd)
        self.assertEqual(rc, 0, f"명령 위치가 아닌 커밋 문구를 막았다: {err}")
        q3 = "'" * 3
        edit = ("python3 - <<'EOF'\np='x.py'; s=open(p).read()\n"
                "R=[(" + q3 + "# git commit -m \"fixed\"" + q3 + ", '')]\n"
                "t = \"run_hook('cd repo && git commit -qam \\\"fixed stuff\\\"')\"\nEOF")
        rc, err = run_hook(edit)
        self.assertEqual(rc, 0, f"파이썬 heredoc 본문 안의 커밋 문구를 막았다: {err}")
        rc, _ = run_hook('GIT_AUTHOR_NAME=x git commit -m "fixed stuff"')
        self.assertEqual(rc, 2, "환경변수를 앞에 붙인 실제 커밋을 놓쳤다")
        rc, _ = run_hook('cd repo && git commit -qam "fixed stuff"')
        self.assertEqual(rc, 2, "&& 뒤의 실제 커밋을 놓쳤다")

    # ── 같은 명령에서 방금 만든 저장소 (2026-12-15: 실제 차단 3회가 모두 시험·내보내기용 새 저장소의 커밋이었다) ──
    def test_commit_into_repo_made_in_same_command_passes(self):
        shapes = (
            'cd ~/share-copy && git init -q -b main && git config user.name x && git add -A '
            '&& git commit -q -m "share: first export"',
            "T=$(mktemp -d) && cd \"$T\" && git init -q && cat > a.txt <<'EOF'\nx\nEOF\n"
            'git add -A && git commit -qm "base"',
            "set -e; R=/tmp/x/repro; rm -rf $R; mkdir -p $R\n"
            "cd $R && git init -q && git config user.email t@t && git config user.name t\n"
            "mkdir -p src && echo a > src/a.ts\n"
            'sleep 1; git add src && git commit -qm "레인 설정"; B=$(git rev-parse --short HEAD)',
        )
        for cmd in shapes:
            with self.subTest(cmd=cmd[:40]):
                rc, err = run_hook(cmd)
                self.assertEqual(rc, 0, f"같은 명령에서 git init 한 새 저장소의 커밋을 막았다: {err}")

    def test_commit_before_or_without_init_is_still_checked(self):
        for cmd in ('git commit -m "fixed stuff" && git init -q other',
                    'echo "git init" && git commit -m "fixed stuff"',
                    "cat > notes.md <<'EOF'\ngit init\nEOF\ngit commit -m \"fixed stuff\""):
            with self.subTest(cmd=cmd[:40]):
                rc, _ = run_hook(cmd)
                self.assertEqual(rc, 2, "git init 앞의 커밋이나 문구 속 git init 뒤의 커밋을 통과시켰다")

    # ── 셸이 만드는 메시지 (2026-12-15: `$(printf …)`·`$MSG` 를 글자 그대로 제목으로 읽어 맞는 제목도 막았다) ──
    def test_printf_message_is_read_from_its_first_line(self):
        for cmd, want in (
                ("git commit -q -m \"$(printf 'feat(calc): 덧셈 함수\\n\\nCo-Authored-By: x')\"", 0),
                ('git commit -m "$(printf "fix(x): 제목\\n\\n본문")"', 0),
                ("git commit -m \"$(printf 'fixed stuff')\"", 2),
                ("git commit -m \"$(printf '%s\\n' 'fixed stuff')\"", 0)):
            with self.subTest(cmd=cmd[:50]):
                rc, err = run_hook(cmd)
                self.assertEqual(rc, want, f"printf 서식 문자열의 첫 줄로 판정하지 않았다: {err}")

    def test_shell_built_message_passes_and_heredoc_is_still_read(self):
        for cmd in ('git commit -m "$MSG"',
                    'git commit -m "$(cat msg.txt)"',
                    "git commit -m \"$(cat <<'MSG'\nfix(x): 제목\nMSG\n)\"",
                    'git commit -m "`cat msg.txt`"'):
            with self.subTest(cmd=cmd[:40]):
                rc, err = run_hook(cmd)
                self.assertEqual(rc, 0, f"셸이 만드는 메시지를 글자 그대로 읽어 막았다: {err}")
        rc, _ = run_hook("git commit -m \"$(cat <<'EOF'\nfixed stuff\nEOF\n)\"")
        self.assertEqual(rc, 2, "$(cat <<'EOF' heredoc 의 틀린 제목을 통과시켰다")
        # 작은따옴표 안의 $·$(printf 는 셸이 펼치지 않는다 — 그 글자가 그대로 제목이 된다
        for cmd in ("git commit -m '$MSG'", "git commit -m '$(printf \"feat(x): 제목\")'"):
            with self.subTest(cmd=cmd):
                rc, _ = run_hook(cmd)
                self.assertEqual(rc, 2, "작은따옴표 안의 글자 그대로인 틀린 제목을 통과시켰다")

    # ── 윈도의 PowerShell 도구 (2026-11-06: 노트북 프로젝트가 PowerShell 로도 커밋하는데, 가드가 Bash 만 보고 통과시켰다) ──
    def test_powershell_tool_is_checked(self):
        rc, _ = run_hook('git commit -m "fixed stuff"', tool_name="PowerShell")
        self.assertEqual(rc, 2, "PowerShell 커밋의 틀린 제목을 통과시켰다")
        rc, err = run_hook('git add -A; git commit -m "fix(hooks): 형식을 지킨 제목"', tool_name="PowerShell")
        self.assertEqual(rc, 0, err)

    def test_powershell_here_string_is_checked(self):
        for quote in ("'", '"'):
            bad = f"git commit -m @{quote}\nfixed stuff\n\n본문\n{quote}@"
            good = f"git commit -m @{quote}\nfeat(skills): 형식을 지킨 제목\n\nCo-Authored-By: x\n{quote}@"
            self.assertEqual(run_hook(bad, tool_name="PowerShell")[0], 2, f"here-string {quote} 의 틀린 제목을 통과시켰다")
            rc, err = run_hook(good, tool_name="PowerShell")
            self.assertEqual(rc, 0, err)

    def test_unparsable_message_passes(self):
        """메시지를 못 뽑으면 통과 — 추출 실패로 막으면 오탐이 된다."""
        rc, _ = run_hook('git commit --amend --no-edit')
        self.assertEqual(rc, 0, "메시지 없는 commit 을 막았다")

    def test_malformed_stdin_passes(self):
        """깨진 stdin 에 죽지 않는다 — 가드 크래시는 곧 무력화다."""
        rc, _ = run_hook(raw_stdin="{not json")
        self.assertEqual(rc, 0, "깨진 stdin 에서 통과하지 않았다")

    def test_korean_input_on_korean_windows(self):
        """한국어 윈도 파이썬의 표준 입출력은 cp949 다 — 한글 커밋도 검사하고 차단 이유가 읽힌다.

        Claude Code 는 한글을 `\\uXXXX` 로 바꾸지 않고 UTF-8 그대로 보낸다 — 다른 시험의 도우미는 바꿔 보내 이 경우가 가려진다."""
        def korean(command):
            payload = {"tool_name": "Bash", "tool_input": {"command": command}}
            return run_hook(raw_stdin=json.dumps(payload, ensure_ascii=False), io_encoding="cp949")

        rc, err = korean('git commit -m "로그인 고침"')
        self.assertEqual(rc, 2, "형식이 틀린 한글 커밋을 통과시켰다")
        self.assertIn("형식 위반: '로그인 고침'", err)
        rc, err = korean('git commit -m "fix(login): 로그인 고침"')
        self.assertEqual(rc, 0, err)
        # 잘린 이모지(짝 없는 서로게이트)가 든 제목 — 이유를 내보내다 죽으면 exit 1 이라 통과가 된다
        rc, err = run_hook('git commit -m "로그인 고침 \ud83d"', io_encoding="cp949")
        self.assertEqual(rc, 2, err)

    def test_empty_stdin_passes(self):
        rc, _ = run_hook(raw_stdin="")
        self.assertEqual(rc, 0, "빈 stdin 에서 통과하지 않았다")


if __name__ == "__main__":
    unittest.main(verbosity=2)
