"""project_tools.py 시험 — 볼트의 도구 대장에서 설치할 수 있는 도구만, 설치 · 연결 여부와 함께 찍는다 (PROJECT-TOOLS-1)."""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gate_areas  # noqa: E402
import project_tools as t  # noqa: E402

ROOT = Path(HERE).parent
HEAD = "| id | 종류 | 자리 | 무엇 | 정본 · 출처 | 판 | 확인 | 상태 |\n|---|---|---|---|---|---|---|---|\n"


def row(name, kind="스킬", check=None, status="적용", what="설명", source="`owner/repo` `skills/x`", version="커밋 `abc1234`"):
    return f"| `{name}` | {kind} | 코딩 | {what} | {source} | {version} | `{check or 'skill:' + name}` | {status} |\n"


class Case(unittest.TestCase):

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.config, self.project, self.vault = self.dir / "설정", self.dir / "프로젝트", self.dir / "볼트"
        for d in (self.config, self.project, self.vault):
            d.mkdir()
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config), "HOME": str(self.dir / "집"),
                                           "PATH": os.environ.get("PATH", "")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("VAULT_REF_PATH", None)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def skill(self, name):
        self.write(self.config / "skills" / name / "SKILL.md", "---\nname: x\n---\n")

    def answers(self, text):
        self.write(self.project / ".claude" / "harness-answers.yml", text)

    def register(self, rows, name="20 노트/도구.md"):
        return self.write(self.vault / name, "# 대장\n\n" + HEAD + "".join(rows) + "\n끝\n")

    def out(self, vault=True):
        return "\n".join(t.report(str(self.project), str(self.vault) if vault else None))

    def line(self, name, text=None):
        return next(ln for ln in (text or self.out()).splitlines() if ln.startswith(f"- `{name}`"))


class TestRegister(Case):

    def test_only_installable_ready_rows_are_listed(self):
        self.register([row("good"), row("cmd", "명령", "command:cmd-x"), row("srv", "MCP", "none"), row("plug", "플러그인", "none"),
                       row("trial", status="시험"), row("later", status="남은 일"), row("idea", status="후보"),
                       row("policy", "방침", "none"), row("script", "스크립트", "vault:_scripts/a.py"), row("setting", "설정", "setting:a=b")])
        text = self.out()
        self.assertEqual(re.findall(r"^- `([\w-]+)`", text, re.M), ["good", "cmd-x", "srv", "plug", "trial"])
        self.assertIn("설치할 수 있는 도구 5개 · 그 밖 5줄", text)
        self.assertIn("시험 중", self.line("trial", text))
        self.assertNotIn("시험 중", self.line("good", text))

    def test_source_and_version_come_only_with_what_is_not_installed(self):
        self.skill("have")
        self.register([row("have"), row("need"), row("bare", source="", version="")])
        text = self.out()
        self.assertIn("설치됨", self.line("have", text))
        self.assertIn("설치 안 됨", self.line("need", text))
        lines = text.splitlines()
        self.assertFalse(lines[lines.index(self.line("have", text)) + 1].startswith("  출처"))
        self.assertEqual(lines[lines.index(self.line("need", text)) + 1], "  출처: `owner/repo` `skills/x` | 판: 커밋 `abc1234`")
        self.assertEqual(lines[lines.index(self.line("bare", text)) + 1], "  출처: 적히지 않음 | 판: 적히지 않음")

    def test_a_pipe_inside_code_or_escaped_does_not_shift_the_cells(self):
        self.register([row("pipe", what="`a | b` 와 c \\| d")])
        self.assertIn("`a | b` 와 c | d", self.line("pipe"))

    def test_a_long_description_is_cut(self):
        self.register([row("long", what="가" * 900)])
        self.assertLess(len(self.line("long")), 260)

    def test_the_register_is_found_by_its_header_and_private_folders_are_not_opened(self):
        self.write(self.vault / "90 Private" / "비밀.md", HEAD + "".join(row(f"secret{i}") for i in range(9)))
        self.write(self.vault / ".trash" / "옛것.md", HEAD + "".join(row(f"old{i}") for i in range(9)))
        self.write(self.vault / "다른 표.md", "| id | 상태 |\n|---|---|\n| `x` | 확인 |\n")
        self.register([row("good"), row("two")])
        self.register([row("copy")], "사본.md")
        text = self.out()
        self.assertIn("도구.md (설치할 수 있는 도구 2개", text)
        self.assertIn("같은 꼴의 다른 노트 — 사본.md", text)
        self.assertNotRegex(text, "secret|old0")

    def test_a_named_note_wins_and_cannot_leave_the_vault(self):
        self.register([row("good"), row("two")])
        self.register([row("copy")], "사본.md")
        outside = self.write(self.dir / "밖.md", HEAD + row("outside"))
        self.answers('vault_ref:\n  tools_note: "사본.md"\n')
        self.assertIn("- `copy`", self.out())
        self.assertNotIn("- `good`", self.out())
        for bad in ("../" + outside.name, "90 Private/x.md", "없음.md"):
            self.write(self.vault / "90 Private" / "x.md", HEAD + row("secret"))
            self.answers(f'vault_ref:\n  tools_note: "{bad}"\n')
            self.assertIn("에 없음(tools_note", self.out(), bad)
            self.assertNotRegex(self.out(), "outside|secret")


class TestVaultPath(Case):

    def test_own_setting_then_another_project_on_this_pc(self):
        self.register([row("good")])
        self.assertIn("볼트를 못 찾음", self.out(vault=False))
        other = self.dir / "다른"
        self.write(other / ".claude" / "harness-answers.yml", f'vault_ref:\n  enabled: true\n  vault_paths:\n    - "{self.vault}"\n')
        self.write(self.config / ".claude.json", json.dumps({"projects": {str(self.dir / "없는 폴더"): {}, str(other): {}}}))
        text = self.out(vault=False)
        self.assertIn("- `good`", text)
        self.assertIn(f"볼트 경로는 {other} 의 설정에서 가져옴", text)
        self.answers(f'vault_ref:\n  enabled: false\n  vault_paths: ["{self.vault}"]\n')       # 발췌를 껐어도 부르면 읽는다
        text = self.out(vault=False)
        self.assertIn("- `good`", text)
        self.assertNotIn("설정에서 가져옴", text)

    def test_without_a_vault_the_harness_list_still_comes_out(self):
        text = self.out(vault=False)
        self.assertIn("하네스 목록에서 설치하지 않은 것", text)
        self.assertIn("`systematic-debugging`(common", text)
        self.assertIn("볼트를 못 찾음(본 곳: 없음)", text)


class TestInstalledAndConnected(Case):

    def test_mcp_by_name_or_address_and_only_for_this_project(self):
        self.register([row("law", "MCP", "none", source="`https://example.test/mcp`"), row("mine", "MCP", "none"), row("other", "MCP", "none")])
        self.write(self.config / ".claude.json", json.dumps({
            "mcpServers": {"다른-이름": {"type": "http", "url": "https://example.test/mcp"}},
            "projects": {str(self.project): {"mcpServers": {"mine": {"command": "x"}}}, "/elsewhere": {"mcpServers": {"other": {}}}}}))
        text = self.out()
        self.assertIn("mcp · 설치됨", self.line("law", text))
        self.assertIn("mcp · 설치됨", self.line("mine", text))
        self.assertIn("mcp · 설치 안 됨", self.line("other", text))

    def test_command_and_plugin(self):
        self.register([row("tool", "명령", "command:my-tool"), row("kit", "플러그인", "none")])
        self.assertIn("설치 안 됨", self.line("my-tool"))
        exe = self.write(self.dir / "집" / ".local" / "bin" / "my-tool", "#!/bin/sh\n")
        exe.chmod(0o755)
        self.assertIn("설치 안 됨", self.line("kit"))
        with mock.patch.object(t, "installed", return_value={"a": "kit:a"}):
            self.assertIn("plugin · 설치됨", self.line("kit"))
        self.assertIn("command · 설치됨", self.line("my-tool"))

    def test_connected_through_the_gates_or_the_project_guide(self):
        for name in ("screen", "docs-check", "docs"):
            self.skill(name)
        self.register([row("screen"), row("docs-check"), row("docs")])
        self.assertNotIn("연결됨", self.out())
        self.answers('verify_areas:\n  web: ["web/**"]\ncompanion_skills:\n  web: ["screen(Gate C 화면 코드)"]\n')
        self.write(self.project / "CLAUDE.md", "## 이 프로젝트의 도구\n- `docs-check` — 보내기 전\n")
        text = self.out()
        self.assertIn("연결됨", self.line("screen", text))
        self.assertIn("연결됨", self.line("docs-check", text))
        self.assertNotIn("연결됨", self.line("docs", text))
        self.assertIn("companion_skills 에 적힌 영역 — web", text)

    def test_areas_show_matching_files_and_a_pattern_that_matches_nothing(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.write(self.project / "web" / "src" / "a.tsx", "")
        self.write(self.project / "migrations" / "1.sql", "")
        self.answers('verify_areas:\n  web: ["web/src"]\n')
        text = self.out(vault=False)
        self.assertIn("web 0개", text)
        self.assertIn("db 1개(선언 없음 · 기본 경로)", text)
        self.assertIn("맞는 파일이 없는 선언 — web", text)
        self.answers('verify_areas:\n  web: ["web/src/**"]\n')
        text = self.out(vault=False)
        self.assertIn("web 1개 ·", text)
        self.assertNotIn("맞는 파일이 없는 선언", text)


class TestScriptAndSkill(Case):

    def test_main_reads_only(self):
        self.register([row("good")])
        before = sorted(str(p) for p in self.dir.rglob("*"))
        with mock.patch("sys.stdout", new_callable=io.StringIO) as got:
            self.assertEqual(t.main([str(self.project), "--vault", str(self.vault)]), 0)
        self.assertIn("- `good`", got.getvalue())
        self.assertEqual(sorted(str(p) for p in self.dir.rglob("*")), before)

    def test_the_skill_asks_first_and_names_what_the_script_and_gates_use(self):
        text = (ROOT / "skills" / "project-tools" / "SKILL.md").read_text(encoding="utf-8")
        for needle in ("Nothing is installed or written before the answer", "Never install by name", "do not overwrite it", "**replaces** the built-in list",
                       "Edit or commit the vault"):
            self.assertIn(needle, text)
        named = re.search(r"Area names: ([\w, ]+)\.", text).group(1).split(", ")
        self.assertEqual(sorted(named), sorted(gate_areas.AREAS))
        source = (ROOT / "hooks" / "project_tools.py").read_text(encoding="utf-8")
        for label in ("지금 Gate 가 부르는 것", "맞는 파일이 없는 선언", "설치됨", "연결됨"):
            self.assertIn(label, text)
            self.assertIn(label, source)


if __name__ == "__main__":
    unittest.main()
