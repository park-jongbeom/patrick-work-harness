"""install.sh 끝에서 끝까지 — 로컬 원본(--source)으로 임시 HOME·프로젝트에 실제로 설치해 본다 (A1, 2026-10-22).

왜: 스킬은 `${CLAUDE_PLUGIN_ROOT}/hooks/<스크립트>` 를 부른다. 플러그인 스킬에서는 이 변수가 실제 경로로 바뀌지만,
install.sh 가 프로젝트에 복사한 스킬에서는 **빈 문자열**이다(Claude Code 2.1.307 실측: `ROOT=[]`). 그러면
Gate E 검토 카드·세션 원장, Gate D 사실 블록 명령이 `python3 "/hooks/…"` 로 실패한다. install.sh 는 스킬을 복사할 때
그 경로를 훅 설치 폴더로 바꿔 써야 한다.

install.sh 는 rsync 가 있으면 rsync 로, 없으면 python3 으로 복사한다. rsync 경로의 시험은 rsync 가 없으면 이유를 밝히고
건너뛰고, python3 경로는 `TestInstallWithoutRsync` 가 어디서나 본다.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL = os.path.join(ROOT, "install.sh")
HAS_RSYNC = shutil.which("rsync") is not None


def tree_digest(path):
    h = hashlib.sha256()
    for base, _, files in sorted(os.walk(path)):
        for name in sorted(files):
            if name.endswith(".pyc"):
                continue
            p = os.path.join(base, name)
            h.update(p[len(path):].encode())
            with open(p, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


@unittest.skipUnless(HAS_RSYNC, "rsync 가 없다 — rsync 경로의 설치는 이 환경에서 확인하지 못한다(python3 경로는 따로 돈다)")
class TestInstallFromLocalSource(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.proj = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.addCleanup(shutil.rmtree, self.proj, True)
        self.hooks_dir = os.path.join(self.home, ".claude", "hooks", "patrick-work-harness")

    def install(self, *extra):
        env = {**os.environ, "HOME": self.home}
        proc = subprocess.run(["bash", INSTALL, "--source", ROOT, "--target", self.proj, *extra],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                              stdin=subprocess.DEVNULL, timeout=120)
        return proc.returncode, proc.stdout + proc.stderr

    def skill_texts(self):
        out = {}
        for base, _, files in os.walk(os.path.join(self.proj, ".claude", "skills")):
            for name in files:
                if name.endswith(".md"):
                    with open(os.path.join(base, name), encoding="utf-8") as f:
                        out[os.path.join(base, name)] = f.read()
        return out

    def test_installed_skills_point_at_the_installed_hooks(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        texts = self.skill_texts()
        self.assertTrue(texts, "스킬이 설치되지 않음")
        # 경로로 쓰인 것(`${CLAUDE_PLUGIN_ROOT}/…`)만 본다. 「설정에 이 변수를 쓰지 말라」처럼 이름으로 부르는 문장은 그대로 남아야 맞다.
        left = [p for p, t in texts.items() if "${CLAUDE_PLUGIN_ROOT}/" in t]
        self.assertEqual(left, [], "설치된 스킬에 빈 문자열이 될 경로가 남음")
        referenced = set()
        for t in texts.values():
            referenced.update(re.findall(re.escape(self.hooks_dir) + r"/([\w.-]+)", t))
        for name in ("lane_card.py", "session_ledger.py", "report_facts.py", "plugin.json"):
            self.assertIn(name, referenced, f"스킬이 {name} 를 설치 폴더 경로로 부르지 않음")
        # `..` 는 설치 폴더 밖 — /init·/harness-update 의 플러그인 판별 줄(`<훅 폴더>/../skills/init/SKILL.md`)이다.
        # 플러그인에서는 지금 도는 스킬 자신이고, 설치본에서는 없는 곳을 가리켜야 둘이 갈린다(2026-12-08).
        outside = set(re.findall(re.escape(self.hooks_dir) + r"/\.\./([\w./-]+)", "\n".join(texts.values())))
        self.assertTrue(outside, "설치본에 플러그인 판별 줄(`<훅 폴더>/../skills/…`)이 없음")
        found = [rel for rel in outside if os.path.exists(os.path.join(self.hooks_dir, "..", rel))]
        self.assertEqual(found, [], "플러그인 판별 줄이 설치본에서 있는 곳을 가리킴 — 설치본을 플러그인으로 읽는다")
        missing = [n for n in referenced - {".."} if not os.path.isfile(os.path.join(self.hooks_dir, n))]
        self.assertEqual(missing, [], "스킬이 부르는 파일이 설치 폴더에 없음")

    def test_installed_plugin_manifest_carries_the_version(self):
        self.install()
        with open(os.path.join(ROOT, "plugin.json"), encoding="utf-8") as f:
            want = json.load(f)["version"]
        with open(os.path.join(self.hooks_dir, "plugin.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["version"], want)

    def test_source_tree_is_not_modified(self):
        before = tree_digest(os.path.join(ROOT, "skills"))
        self.install()
        self.assertEqual(tree_digest(os.path.join(ROOT, "skills")), before, "설치가 원본 스킬을 바꿨다")

    def test_dry_run_writes_nothing(self):
        rc, out = self.install("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertFalse(os.path.exists(os.path.join(self.proj, ".claude")))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude")))
        self.assertIn("경로", out)

    def test_no_hooks_warns_that_skill_commands_need_the_scripts(self):
        rc, out = self.install("--no-hooks")
        self.assertEqual(rc, 0, out)
        self.assertIn("--no-hooks", out)
        self.assertFalse(os.path.isdir(self.hooks_dir))

    def test_hooks_are_still_registered(self):
        self.install()
        with open(os.path.join(self.home, ".claude", "settings.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        commands = [h["command"] for groups in cfg["hooks"].values() for g in groups for h in g["hooks"]]
        self.assertTrue(any("lane-scope-guard.py" in c for c in commands))
        for c in commands:
            script = c.split()[-1].strip('"')
            self.assertTrue(os.path.isfile(script), f"등록된 훅 파일이 없음: {script}")


class TestInstallWithoutRsync(unittest.TestCase):
    """rsync 가 없는 곳(Git Bash, 최소 컨테이너)에서도 설치한다 — python3 으로 같은 규칙(제외·삭제)을 따른다.

    `HARNESS_INSTALL_NO_RSYNC=1` 로 rsync 가 있어도 대체 경로를 강제한다. 이 시험은 어디서나 돈다(건너뛰지 않는다).
    """

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.proj = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.addCleanup(shutil.rmtree, self.proj, True)
        self.hooks_dir = os.path.join(self.home, ".claude", "hooks", "patrick-work-harness")

    def install(self):
        env = {**os.environ, "HOME": self.home, "HARNESS_INSTALL_NO_RSYNC": "1"}
        proc = subprocess.run(["bash", INSTALL, "--source", ROOT, "--target", self.proj], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env, stdin=subprocess.DEVNULL, timeout=120)
        return proc.returncode, proc.stdout + proc.stderr

    def test_fallback_copy_installs_skills_and_hooks(self):
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("rsync 없이", out)
        gate_e = open(os.path.join(self.proj, ".claude", "skills", "gate-e", "SKILL.md"), encoding="utf-8").read()
        self.assertIn(self.hooks_dir + "/lane_card.py", gate_e)
        names = set(os.listdir(self.hooks_dir))
        self.assertIn("lane_card.py", names)
        self.assertIn("plugin.json", names)
        self.assertFalse([n for n in names if n.startswith("test_")], "시험 파일은 설치하지 않는다")
        self.assertNotIn("__pycache__", names)
        with open(os.path.join(self.home, ".claude", "settings.json"), encoding="utf-8") as f:
            self.assertIn("lane-scope-guard.py", f.read())

    def test_fallback_reinstall_removes_stale_hooks_but_keeps_the_owner_mark(self):
        self.install()
        stale = os.path.join(self.hooks_dir, "old-retired-guard.py")
        with open(stale, "w") as f:
            f.write("# 옛 훅\n")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertFalse(os.path.exists(stale), "배포본에 없는 옛 훅은 지운다(rsync --delete 와 같은 규칙)")
        self.assertTrue(os.path.exists(os.path.join(self.hooks_dir, ".harness-owned")))
        self.assertTrue(os.path.exists(os.path.join(self.hooks_dir, "plugin.json")))

    def test_reinstall_removes_old_test_files_from_the_harness_folder(self):
        """제외 패턴은 지우기에서도 빠져 한 번 들어간 시험 파일이 남았다 — 하네스 폴더면 지운다 (INSTALL-OLD-TESTS-1)."""
        self.install()
        old = [os.path.join(self.hooks_dir, "test_old_guard.py"), os.path.join(self.hooks_dir, "fixtures", "test_nested.py")]
        for path in old:
            with open(path, "w") as f:
                f.write("# 옛 시험\n")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertEqual([p for p in old if os.path.exists(p)], [])
        self.assertIn("옛 시험 파일 2개 지움", out)
        self.assertTrue(os.path.exists(os.path.join(self.hooks_dir, ".harness-owned")))
        self.assertTrue(os.path.exists(os.path.join(self.hooks_dir, "lane_card.py")))

    def test_old_test_files_stay_in_a_folder_the_harness_did_not_make(self):
        """표식 없는 폴더는 덮어쓰기만 한다 — 사용자 파일을 지우지 않는다."""
        os.makedirs(self.hooks_dir)
        mine = os.path.join(self.hooks_dir, "test_mine.py")
        with open(mine, "w") as f:
            f.write("# 사용자 시험\n")
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("하네스가 만든 폴더가 아니다", out)
        self.assertTrue(os.path.exists(mine))
        self.assertNotIn("옛 시험 파일", out)

    # 훅 파일은 복사의 삭제 단계로 사라지는데 배선이 남으면, Stop 은 응답마다 훅 오류를 남기고 PreToolUse 는 막는다.
    def prepare(self):
        hooks_dir = self.hooks_dir
        self.settings = os.path.join(self.home, ".claude", "settings.json")
        self.retired = f"python3 {hooks_dir}/comprehension-ledger-stale-guard.py"
        self.other_copy = "python3 /w/plans/hooks/comprehension-ledger-stale-guard.py"
        self.mine = "python3 /w/my-hook.py"
        old_guard = f"python3 {hooks_dir}/claude-gate-guard.py"
        usage = f"python3 {hooks_dir}/skill-usage-auto.py"
        os.makedirs(os.path.dirname(self.settings), exist_ok=True)
        with open(self.settings, "w", encoding="utf-8") as f:
            json.dump({"theme": "dark", "hooks": {
                "Stop": [{"hooks": [{"type": "command", "command": self.retired}, {"type": "command", "command": self.mine}]},
                         {"hooks": [{"type": "command", "command": self.other_copy}]},
                         {"matcher": ".*", "hooks": [{"type": "command", "command": usage}]}],
                "PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": old_guard}]}],
            }}, f)

    def commands(self):
        with open(self.settings, encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg, [h["command"] for groups in cfg["hooks"].values() for g in groups for h in g["hooks"]]

    def test_reinstall_removes_only_the_wiring_of_this_install(self):
        self.prepare()
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        cfg, commands = self.commands()
        self.assertEqual(cfg["theme"], "dark")
        self.assertNotIn(self.retired, commands)
        self.assertFalse([c for c in commands if "claude-gate-guard" in c or "skill-usage-auto" in c])
        self.assertIn(self.mine, commands, "같은 항목에 있던 사용자 훅이 함께 지워짐")
        self.assertIn(self.other_copy, commands, "다른 사본을 가리키는 배선은 이 설치의 몫이 아님")

    def test_reinstall_moves_the_commit_guard_to_the_wider_matcher(self):
        """v1.17.6 까지는 commit-msg-guard 를 Bash 에만 걸었다. 다시 설치하면 옛 항목을 지우고 PowerShell 까지 건다 —
        옛 항목이 남으면 Bash 커밋을 두 번 검사한다 (2026-11-06)."""
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.settings = os.path.join(self.home, ".claude", "settings.json")
        cfg, _ = self.commands()
        for entry in cfg["hooks"]["PreToolUse"]:
            if any("commit-msg-guard.py" in h["command"] for h in entry["hooks"]):
                entry["matcher"] = "Bash"            # 옛 설치의 배선
        with open(self.settings, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        cfg, _ = self.commands()
        wired = [e["matcher"] for e in cfg["hooks"]["PreToolUse"] for h in e["hooks"] if "commit-msg-guard.py" in h["command"]]
        self.assertEqual(wired, ["Bash|PowerShell"])

    def test_removal_is_backed_up_and_reported(self):
        self.prepare()
        rc, out = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("은퇴한 훅 배선 제거", out)
        names = os.listdir(os.path.dirname(self.settings))
        self.assertTrue([n for n in names if n.startswith("settings.json.bak-")], names)


RETIRED = ("claude-gate-guard.py", "comprehension-ledger-stale-guard.py", "comprehension-pending-guard.py", "skill-usage-auto.py")


class TestRetiredHooksWiredInProjects(unittest.TestCase):
    """훅을 전역이 아니라 프로젝트 설정에 등록해 둔 PC (INSTALL-RETIRED-WIRING-1, 2026-12-22).

    설치는 훅 파일을 지우는데 등록은 전역 설정에서만 지웠다. 없는 스크립트는 python 이 2 로 끝나고, PreToolUse·UserPromptExpansion 의
    2 는 차단이라 `/harness-update` 까지 막힌다. 대상 프로젝트의 등록은 지우고, 설치가 모르는 다른 프로젝트의 등록은 막지 않게 한다.
    """

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.proj = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.addCleanup(shutil.rmtree, self.proj, True)
        self.hooks_dir = os.path.join(self.home, ".claude", "hooks", "patrick-work-harness")
        self.settings = os.path.join(self.proj, ".claude", "settings.json")
        os.makedirs(os.path.dirname(self.settings))

    def install(self, *extra):
        env = {**os.environ, "HOME": self.home, "HARNESS_INSTALL_NO_RSYNC": "1"}
        proc = subprocess.run(["bash", INSTALL, "--source", ROOT, "--target", self.proj, *extra],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                              stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("완료", proc.stdout)
        return proc.stdout + proc.stderr

    def write(self, text, name="settings.json"):
        with open(os.path.join(self.proj, ".claude", name), "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def read(self, name="settings.json"):
        with open(os.path.join(self.proj, ".claude", name), encoding="utf-8", newline="") as f:
            return f.read()

    def backups(self):
        return [n for n in os.listdir(os.path.join(self.proj, ".claude")) if ".bak-" in n]

    def test_a_leftover_entry_does_not_block(self):
        self.install()
        self.install()                                   # 다시 설치해도 남는다(복사의 삭제 단계 뒤에 둔다)
        for name in RETIRED:
            proc = subprocess.run([sys.executable, os.path.join(self.hooks_dir, name)], input='{"tool_name": "Skill"}',
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""), name)

    def test_entries_of_this_folder_are_removed_from_the_target_project(self):
        folder = ".claude/hooks/patrick-work-harness"
        mine = 'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/comprehension-pending-guard.py"'     # 프로젝트 자기 사본
        live = f'python "C:/Users/me/{folder}/lane-scope-guard.py"'
        cfg = {"permissions": {"allow": ["한글"]}, "hooks": {
            "PreToolUse": [{"matcher": "Skill", "hooks": [
                {"type": "command", "command": f'PYTHONIOENCODING=utf-8 python "C:/Users/me/{folder}/comprehension-pending-guard.py"', "timeout": 10},
                {"type": "command", "command": live}, {"type": "command", "command": mine}]}],
            "UserPromptExpansion": [{"hooks": [{"type": "command", "command":
                f'h="$HOME/{folder}/comprehension-pending-guard.py"; [ -f "$h" ] || exit 0; python3 "$h"'}]}],
            "Stop": [{"hooks": [{"type": "command", "command": f"py C:\\Users\\me\\{folder}/skill-usage-auto.py".replace("/", "\\")}]},
                     {"hooks": [{"type": "command", "command": "python3 /w/mine.py"}]}]}}
        self.write(json.dumps(cfg, ensure_ascii=False, indent=4).replace("\n", "\r\n") + "\r\n")
        self.write(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"python3 {self.hooks_dir}/claude-gate-guard.py"}]}]}}),
                   "settings.local.json")
        out = self.install()
        want = {"permissions": {"allow": ["한글"]}, "hooks": {
            "PreToolUse": [{"matcher": "Skill", "hooks": [{"type": "command", "command": live}, {"type": "command", "command": mine}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "python3 /w/mine.py"}]}]}}
        # 들여쓰기·줄바꿈까지 그대로 — 저장소에 커밋된 파일이라 지운 줄만 바뀌어야 한다
        self.assertEqual(self.read(), json.dumps(want, ensure_ascii=False, indent=4).replace("\n", "\r\n") + "\r\n")
        self.assertEqual(json.loads(self.read("settings.local.json")), {"hooks": {}})
        self.assertEqual(len(self.backups()), 2, self.backups())
        self.assertIn("프로젝트에 남은 은퇴한 훅 등록 3건 지움", out)

    def test_settings_without_retired_entries_are_left_alone(self):
        text = '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 /w/mine.py"}]}]}}'
        self.write(text)
        self.install()
        self.assertEqual((self.read(), self.backups()), (text, []))

    def test_unreadable_settings_do_not_stop_the_install(self):
        self.write("{ // 주석\n}")
        out = self.install()
        self.assertEqual((self.read(), self.backups()), ("{ // 주석\n}", []))
        self.assertIn("읽지 못해", out)

    def test_dry_run_and_no_hooks_change_nothing(self):
        text = json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"python3 {self.hooks_dir}/skill-usage-auto.py"}]}]}})
        self.write(text)
        self.assertIn("은퇴한 훅 등록 1건", self.install("--dry-run"))
        self.assertEqual((self.read(), self.backups()), (text, []))
        self.install("--no-hooks")
        self.assertEqual((self.read(), self.backups()), (text, []))


class TestKeepsPerProjectWiring(unittest.TestCase):
    """훅을 프로젝트마다 등록한 PC 에는 전역 등록을 더하지 않는다 (INSTALL-WIRING-KEEP-1, 2026-12-22).

    전역과 프로젝트에 다른 꼴로 적힌 같은 훅은 두 번 돈다. 하네스가 깔려 있는데 전역 등록이 없으면 그 배치로 보고 건너뛴다.
    훅이 필요한 PC 를 잘못 건너뛰면 훅이 하나도 돌지 않으므로, 첫 등록이 죽은 PC 는 표식의 `wiring: pending` 줄로 가려 다시 등록한다.
    """

    FOLDER = ".claude/hooks/patrick-work-harness"

    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.proj = os.path.join(self.home, "proj")
        os.makedirs(os.path.join(self.proj, ".claude"))
        os.makedirs(os.path.join(self.home, ".claude"))
        self.hooks_dir = os.path.join(self.home, ".claude", "hooks", "patrick-work-harness")
        self.settings = os.path.join(self.home, ".claude", "settings.json")
        self.mark = os.path.join(self.hooks_dir, ".harness-owned")

    def install(self, *extra, rc=0, target=None, **env):
        env = {**os.environ, "HOME": self.home, "HARNESS_INSTALL_NO_RSYNC": "1", **env}
        proc = subprocess.run(["bash", INSTALL, "--source", ROOT, "--target", target or self.proj, "--no-skills", *extra],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                              stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(proc.returncode, rc, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def write(self, cfg, path=None):
        text = cfg if isinstance(cfg, str) else json.dumps(cfg, ensure_ascii=False)
        with open(path or self.settings, "w", encoding="utf-8") as f:
            f.write(text)

    def read_bytes(self):
        with open(self.settings, "rb") as f:
            return f.read()

    def wired(self):
        """전역 설정의 하네스 훅 — [(이벤트, matcher, 스크립트 이름)]."""
        if not os.path.exists(self.settings):
            return []
        hooks = json.loads(self.read_bytes().decode("utf-8")).get("hooks", {})
        found = [(ev, e.get("matcher"), re.search(r"patrick-work-harness[/\\]([\w-]+\.py)", h["command"]))
                 for ev, entries in hooks.items() for e in entries for h in e["hooks"]]
        return [(ev, matcher, m.group(1)) for ev, matcher, m in found if m]

    def marker(self):
        with open(self.mark, encoding="utf-8") as f:
            return f.read()

    def per_project(self):
        """깔려 있고 전역 등록은 없는 PC — 한 번 깐 뒤 전역 설정을 지운다."""
        self.install()
        os.remove(self.settings)

    def entry(self, name, matcher=None):
        e = {"hooks": [{"type": "command", "command": f'python "{self.home}/{self.FOLDER}/{name}"'}]}
        return e if matcher is None else {"matcher": matcher, **e}

    def test_per_project_layout_is_kept(self):
        self.per_project()
        stale = os.path.join(self.hooks_dir, "gate-a-sync-guard.py")
        with open(stale, "w") as f:
            f.write("# 옛 판\n")
        self.write("patrick-work-harness install marker.\nversion: 1.35.2\ninstalled_at: 2026-12-01T00:00:00Z\n", self.mark)
        out = self.install()
        self.assertFalse(os.path.exists(self.settings), "전역 설정을 새로 만들었다")
        self.assertIn("전역 등록 건너뜀", out)
        self.assertIn("--wire-global", out)
        self.assertIn("훅이 돌지 않는다", out, "어디에도 등록이 없는 프로젝트인데 경고가 없음")
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks 는 " + self.hooks_dir, out, "hooks.json 을 그대로 옮기면 없는 파일을 부른다")
        with open(stale, encoding="utf-8") as f:
            self.assertNotEqual(f.read(), "# 옛 판\n", "훅 파일이 갱신되지 않음")
        self.assertNotIn("1.35.2", self.marker())
        self.assertNotIn("pending", self.marker())
        # 대상 프로젝트에 등록이 있으면 경고가 아니라 그대로 쓴다고 말한다 — settings.local.json 도 본다
        self.write({"hooks": {"Stop": [self.entry("gate-a-sync-guard.py")]}}, os.path.join(self.proj, ".claude", "settings.local.json"))
        out = self.install()
        self.assertFalse(os.path.exists(self.settings))
        self.assertIn("이 프로젝트 설정에 등록된 훅을 그대로 쓴다", out)
        self.assertNotIn("훅이 돌지 않는다", out)
        # 홈 폴더가 대상이면 어느 프로젝트에 등록했는지 알 수 없다
        out = self.install(target=self.home)
        self.assertFalse(os.path.exists(self.settings))
        self.assertIn("여기서 알 수 없다", out)
        self.assertNotIn("훅이 돌지 않는다", out)

    def test_wire_global_registers_anyway(self):
        self.per_project()
        self.install("--wire-global")
        first = self.read_bytes()
        self.assertIn(("Stop", ".*", "gate-a-sync-guard.py"), self.wired())
        self.install()                                   # 이제 전역 배치다 — 옵션 없이 다시 깔아도 그대로
        self.assertEqual(self.read_bytes(), first)

    def test_a_path_in_permissions_is_not_wiring(self):
        self.per_project()
        self.write({"permissions": {"allow": [f"Bash(python3 {self.hooks_dir}/lane_card.py:*)"]},
                    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 /w/mine.py"}]}]}})
        before = self.read_bytes()
        self.assertIn("전역 등록 건너뜀", self.install())
        self.assertEqual(self.read_bytes(), before)

    def test_same_hook_in_another_form_is_registered_once(self):
        self.write({"hooks": {
            "Stop": [self.entry("gate-a-sync-guard.py"), self.entry("gate-e-sync-guard.py", "*"), self.entry("error-topics-guard.py", ".*")],
            "PreToolUse": [self.entry("commit-msg-guard.py", "Bash"), self.entry("lane-scope-guard.py", "Skill")]}})
        self.install()
        first = self.read_bytes()
        seen = [(ev, name) for ev, _, name in self.wired()]
        for name in ("gate-a-sync-guard.py", "gate-e-sync-guard.py", "error-topics-guard.py", "master-plan-stale-guard.py"):
            self.assertEqual(seen.count(("Stop", name)), 1, name)
        self.assertEqual([m for _, m, name in self.wired() if name == "commit-msg-guard.py"], ["Bash|PowerShell"])
        self.assertEqual(sorted(m for ev, m, name in self.wired() if (ev, name) == ("PreToolUse", "lane-scope-guard.py")),
                         ["Edit|Write|MultiEdit|NotebookEdit", "Skill"])
        self.install()
        self.assertEqual(self.read_bytes(), first)

    DASHBOARD = "session-dashboard-sync.py"

    def dashboard(self):
        return sorted((ev, m) for ev, m, name in self.wired() if name == self.DASHBOARD)

    def test_the_dashboard_hook_is_wired_as_in_hooks_json(self):
        """플러그인과 설치가 같은 두 자리에 건다 — 편집 직후와 응답 끝 (DASH-STOP-SYNC-1, 2026-12-24)."""
        with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
            listed = sorted((ev, e.get("matcher")) for ev, entries in json.load(f)["hooks"].items()
                            for e in entries for h in e["hooks"] if self.DASHBOARD in h["command"])
        self.assertEqual(listed, [("PostToolUse", "Edit|Write"), ("Stop", ".*")])
        self.install()
        self.assertEqual(self.dashboard(), listed)

    def test_the_continuous_run_rules_are_wired_as_in_hooks_json(self):
        """플러그인과 설치가 같은 두 자리에 건다 (CONTINUOUS-RUN-1, 2026-12-24 · 확인 창의 두 자리는 뺐다 FRESH-CYCLE-3)."""
        name = "fresh-cycle-notice.py"
        with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
            listed = sorted(((ev, e.get("matcher")) for ev, entries in json.load(f)["hooks"].items()
                             for e in entries for h in e["hooks"] if name in h["command"]), key=str)
        self.assertEqual(listed, [("SessionStart", "compact"), ("UserPromptSubmit", None)])
        self.install()
        self.assertEqual(sorted(((ev, m) for ev, m, script in self.wired() if script == name), key=str), listed)

    def test_reinstall_removes_the_two_dropped_places_of_the_notice(self):
        """v2.11.0 까지의 등록 네 자리 중 확인 창의 두 자리만 지운다. 같은 항목의 사용자 훅 · 다른 사본의 등록은 남긴다 (FRESH-CYCLE-3)."""
        name = "fresh-cycle-notice.py"
        self.install()
        clean = self.wired()
        cfg = json.loads(self.read_bytes())
        ours = next(h["command"] for e in cfg["hooks"]["UserPromptSubmit"] for h in e["hooks"] if name in h["command"])
        folder = ours.split(" ", 1)[1].strip('"')
        hook = lambda command: {"type": "command", "command": command}
        mine, other = "python3 /w/mine.py", f"python3 /w/plans/hooks/{name}"
        joined = [f"{ours}; {mine}", f"{mine} && {ours}"]        # 이어 붙인 사용자 명령까지 지우면 안 된다
        for quoted in (ours, f'python3 "{folder}"'):
            old = json.loads(json.dumps(cfg))
            old["hooks"]["PreToolUse"].append({"matcher": "Skill", "hooks": [hook(quoted), hook(mine), *map(hook, joined)]})
            old["hooks"]["UserPromptExpansion"] += [{"hooks": [hook(quoted)]}, {"hooks": [hook(other)]}]
            self.write(old)
            before = self.read_bytes()
            self.install("--dry-run")
            self.assertEqual(self.read_bytes(), before, "미리 보기가 설정을 고쳤다")
            self.install()
            after = json.loads(self.read_bytes())
            self.assertEqual(after["hooks"]["PreToolUse"][-1], {"matcher": "Skill", "hooks": [hook(mine), *map(hook, joined)]})
            self.assertEqual(after["hooks"]["UserPromptExpansion"][-1], {"hooks": [hook(other)]})
            del after["hooks"]["PreToolUse"][-1], after["hooks"]["UserPromptExpansion"][-1]
            self.assertEqual(after, cfg, "다른 등록이 바뀌었다")
            first = self.read_bytes()
            self.install()
            self.assertEqual(self.read_bytes(), first)
        self.write(cfg)
        self.assertEqual(self.wired(), clean)

    def test_nothing_new_is_wired_where_a_missing_file_blocks_every_prompt(self):
        """`UserPromptSubmit` 에서 종료 코드 2 는 차단이고, 없는 파일을 부른 python 은 2 로 끝난다. 옛 판을 다시 깔면 새 파일은 지워지고
        등록은 남는다 — 이 이벤트에는 v1.31.0 부터 있던 파일만 건다."""
        self.install()
        self.assertEqual([script for ev, _, script in self.wired() if ev == "UserPromptSubmit"], ["fresh-cycle-notice.py"])

    def test_an_older_global_wiring_gains_only_the_end_of_response(self):
        self.install()
        cfg = json.loads(self.read_bytes())
        cfg["Stop"] = "사용자 값"
        cfg["hooks"]["Stop"] = [e for e in cfg["hooks"]["Stop"] if self.DASHBOARD not in e["hooks"][0]["command"]]
        cfg["hooks"]["Stop"].insert(0, {"hooks": [{"type": "command", "command": "python3 /w/mine.py"}]})
        self.write(cfg)
        before = self.wired()
        self.install()
        self.assertEqual(self.dashboard(), [("PostToolUse", "Edit|Write"), ("Stop", ".*")])
        self.assertEqual(sorted(self.wired(), key=str), sorted(before + [("Stop", ".*", self.DASHBOARD)], key=str))
        after = json.loads(self.read_bytes())
        self.assertEqual((after["Stop"], after["hooks"]["Stop"][0]), (cfg["Stop"], cfg["hooks"]["Stop"][0]))
        first = self.read_bytes()
        self.install()
        self.assertEqual(self.read_bytes(), first, "다시 깔 때마다 등록이 는다")

    def test_an_unfinished_first_registration_is_retried(self):
        self.write("{ // 깨진 설정")
        self.install(rc=1)
        self.assertIn("wiring: pending", self.marker())
        self.write("{}")
        out = self.install()
        self.assertIn(("Stop", ".*", "gate-a-sync-guard.py"), self.wired())
        self.assertNotIn("하네스가 만든 폴더가 아니다", out)
        self.assertNotIn("pending", self.marker())
        # 프로젝트별 배치에서 올리다 죽으면 다음 설치도 건너뛴다
        self.write("{ // 깨진 설정")
        self.install(rc=1)
        self.assertNotIn("pending", self.marker())
        self.write("{}")
        self.assertIn("전역 등록 건너뜀", self.install())
        self.assertEqual(self.wired(), [])

    def test_paths_reach_python_as_arguments(self):
        """윈도 python 은 Git Bash 가 바꿔 준 인수의 경로만 알아본다 — 인수의 경로만 다른 꼴로 바꾸는 python3 로 흉내 낸다."""
        native = self.home + "-native"
        os.symlink(self.home, native)
        self.addCleanup(os.remove, native)
        bin_dir = os.path.join(self.home, "bin")
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, "python3"), "w") as f:
            f.write(f'#!/bin/bash\na=()\nfor x in "$@"; do case "$x" in "{self.home}"/*) x="{native}${{x#{self.home}}}";; esac; a+=("$x"); done\n'
                    f'exec "{sys.executable}" "${{a[@]}}"\n')
        os.chmod(os.path.join(bin_dir, "python3"), 0o755)
        self.install(PATH=bin_dir + os.pathsep + os.environ["PATH"])
        commands = [h["command"] for es in json.loads(self.read_bytes())["hooks"].values() for e in es for h in e["hooks"]]
        self.assertTrue(commands)
        self.assertEqual([c for c in commands if native not in c], [], "바뀌지 않은 경로가 등록됨 — 윈도 python 이 찾지 못한다")

    def test_settings_are_utf8_whatever_the_locale(self):
        legacy = {"PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C", "PYTHONIOENCODING": "cp1252"}
        for text in ('{"env": {"NOTE": "한글"}}', '\ufeff{"env": {"NOTE": "한글"}}', '{"env": {"NOTE": "\\ud55c\\uae00"}}'):
            with self.subTest(text):
                shutil.rmtree(self.hooks_dir, True)
                self.write(text)
                self.install(**legacy)
                self.assertEqual(json.loads(self.read_bytes().decode("utf-8"))["env"], {"NOTE": "한글"})
                self.assertIn(("Stop", ".*", "gate-a-sync-guard.py"), self.wired())

    def test_dry_run_makes_the_same_call_and_writes_nothing(self):
        self.assertIn("훅 등록 예정", self.install("--dry-run"))
        self.assertFalse(os.path.exists(self.hooks_dir))
        self.per_project()
        before = tree_digest(self.home)
        out = self.install("--dry-run")
        self.assertIn("전역 등록 건너뜀", out)
        self.assertNotIn("훅 등록 예정", out)
        self.assertIn("훅 등록 예정", self.install("--dry-run", "--wire-global"))
        self.assertEqual(tree_digest(self.home), before)
        self.write("{ // 깨진 설정")
        before = tree_digest(self.home)
        self.assertIn("읽지 못해", self.install("--dry-run"))
        self.assertEqual(tree_digest(self.home), before)

    def test_retired_hooks_do_not_count_as_wiring(self):
        self.per_project()
        retired = {"hooks": {"Stop": [self.entry("skill-usage-auto.py")]}}
        self.write(retired, os.path.join(self.proj, ".claude", "settings.json"))
        self.assertIn("훅이 돌지 않는다", self.install())       # 곧 지울 등록을 「그대로 쓴다」고 말하지 않는다
        self.write(retired)
        self.assertIn("전역 등록 건너뜀", self.install())

    def test_an_entry_for_another_home_does_not_replace_a_working_one(self):
        """다른 PC 에서 옮겨 온 설정 — 전역 배치지만 여기서는 돌지 않는 등록이라 돌 등록을 더한다."""
        self.install()
        other = f'python3 "/home/other-pc/{self.FOLDER}/gate-a-sync-guard.py"'
        self.write({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": other}]}]}})
        self.install()
        commands = [h["command"] for e in json.loads(self.read_bytes())["hooks"]["Stop"] for h in e["hooks"]]
        self.assertIn(f"python3 {self.hooks_dir}/gate-a-sync-guard.py", commands)
        self.write({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": other}]}]}},
                   os.path.join(self.proj, ".claude", "settings.json"))
        os.remove(self.settings)
        self.assertIn("훅이 돌지 않는다", self.install())

    def test_home_forms_are_the_same_hook(self):
        for path in ("$HOME", "${HOME}", "~"):
            with self.subTest(path):
                shutil.rmtree(self.hooks_dir, True)
                command = f'h="{path}/{self.FOLDER}/gate-a-sync-guard.py"; [ -f "$h" ] || exit 0; python3 "$h"'
                self.write({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": command}]}]}})
                self.install()
                self.assertEqual([name for _, _, name in self.wired()].count("gate-a-sync-guard.py"), 1)

    def test_a_home_with_a_space_is_wired(self):
        self.home = os.path.join(self.home, "a b")
        self.proj = os.path.join(self.home, "proj")
        os.makedirs(os.path.join(self.proj, ".claude"))
        os.makedirs(os.path.join(self.home, ".claude"))
        self.settings = os.path.join(self.home, ".claude", "settings.json")
        self.write({"hooks": {"PreToolUse": [self.entry("commit-msg-guard.py", "Bash")]}})
        self.install()
        first = self.read_bytes()
        self.assertEqual([m for _, m, name in self.wired() if name == "commit-msg-guard.py"], ["Bash|PowerShell"])
        command = next(h["command"] for e in json.loads(first)["hooks"]["PreToolUse"] for h in e["hooks"] if "commit-msg" in h["command"])
        proc = subprocess.run(["bash", "-c", command], input="{}", capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.install()
        self.assertEqual(self.read_bytes(), first)

    def test_registering_nothing_is_a_failure(self):
        src = os.path.join(self.home, "src")
        for name in ("skills", "hooks"):
            os.makedirs(os.path.join(src, name))
        shutil.copy(os.path.join(ROOT, "plugin.json"), src)
        env = {**os.environ, "HOME": self.home, "HARNESS_INSTALL_NO_RSYNC": "1"}
        proc = subprocess.run(["bash", INSTALL, "--source", src, "--target", self.proj, "--no-skills"], capture_output=True,
                              text=True, encoding="utf-8", env=env, stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("하나도 찾지 못했다", proc.stderr)
        self.assertIn("wiring: pending", self.marker())
        self.install()
        self.assertIn(("Stop", ".*", "gate-a-sync-guard.py"), self.wired())

    def test_going_back_to_a_version_without_a_hook_removes_its_wiring(self):
        """그 판에 없는 훅 파일은 지워지는데 등록이 남으면, 없는 파일을 부른 python 이 2 로 끝나 모든 입력이 막힌다 (INSTALL-LOST-FILE-1)."""
        name = "fresh-cycle-notice.py"
        old = os.path.join(self.home, "old")
        shutil.copytree(os.path.join(ROOT, "hooks"), os.path.join(old, "hooks"), ignore=shutil.ignore_patterns("__pycache__", "test_*", name))
        os.makedirs(os.path.join(old, "skills"))
        shutil.copy(os.path.join(ROOT, "plugin.json"), old)
        self.install()
        clean = self.read_bytes()
        cfg = json.loads(clean)
        script = f"{self.hooks_dir}/{name}"
        hook = lambda command: {"type": "command", "command": command}
        # 사용자가 이어 붙인 명령 · 파일이 있는지 먼저 보는 명령 · 다른 사본의 등록은 파일이 없어도 사용자 것이다
        mine = [hook(c) for c in ("python3 /w/mine.py", f"python3 {script}; python3 /w/mine.py", f"[ ! -f {script} ] || python3 {script}",
                                  f"python3 /w/plans/hooks/{name}")]
        cfg["hooks"]["UserPromptSubmit"][0]["hooks"] += mine
        cfg["hooks"]["Stop"].append({"hooks": [hook(f'python "{script}"')]})     # 따옴표 · 다른 인터프리터로 적힌 등록
        self.write(cfg)
        before = self.read_bytes()
        self.install("--source", old, "--dry-run")
        self.assertEqual(self.read_bytes(), before, "미리 보기가 설정을 고쳤다")
        out = self.install("--source", old)
        self.assertFalse(os.path.exists(script))
        for event in ("SessionStart", "UserPromptSubmit", "Stop"):
            self.assertIn(f"파일 없는 훅 배선 제거: {event} {name}", out)
        want = json.loads(clean)
        want["hooks"]["SessionStart"] = [e for e in want["hooks"]["SessionStart"] if name not in e["hooks"][0]["command"]]
        want["hooks"]["UserPromptSubmit"] = [{"hooks": mine}]
        self.assertEqual(json.loads(self.read_bytes()), want, "다른 등록이 바뀌었다")
        first = self.read_bytes()
        self.assertNotIn("배선 제거", self.install("--source", old))
        self.assertEqual(self.read_bytes(), first)
        self.write(clean.decode("utf-8"))                  # 손대지 않은 설정이면 되돌렸다 다시 올려도 처음과 같은 훅이 걸린다
        wired = sorted(self.wired(), key=str)
        self.install("--source", old)
        self.install()
        self.assertEqual(sorted(self.wired(), key=str), wired)

    def test_settings_that_cannot_be_encoded_stay_as_they_were(self):
        self.write('{"env": {"NOTE": "\\ud83d"}}')         # 짝 없는 글자 — UTF-8 로 쓸 수 없다
        before = self.read_bytes()
        self.install(rc=1)
        self.assertEqual(self.read_bytes(), before)

    # ── 설치가 끝나면 대상 프로젝트의 겹친 훅과 빠진 훅을 알린다. 설정은 고치지 않는다 (HOOK-WIRING-NOTICE-1, 2026-12-23)

    HEAD = "훅 등록 점검"

    def project_settings(self, cfg):
        path = os.path.join(self.proj, ".claude", "settings.json")
        self.write(cfg, path)
        return path

    def test_overlap_is_said_and_nothing_is_changed(self):
        path = self.project_settings({"hooks": {"Stop": [self.entry("gate-a-sync-guard.py")]}})
        with open(path, "rb") as f:
            before = f.read()
        out = self.install()
        self.assertIn(f"{self.HEAD}: 겹침 1 · 빠짐 0 · 못 도는 등록 0", out)
        self.assertRegex(out, r"전역 설정\(.*\) \+ 프로젝트 settings\.json\(.*\): Stop gate-a-sync-guard\.py")
        self.assertIn("완료", out[out.index(self.HEAD):])
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        # 전역 등록이 아직 없거나 바뀌지 않는 실행은 말하지 않는다
        for option in ("--dry-run", "--no-hooks"):
            self.assertNotIn(self.HEAD, self.install(option), option)

    def test_quiet_when_every_hook_is_wired_once(self):
        self.project_settings({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 /w/mine.py"}]}]}})
        self.assertNotIn(self.HEAD, self.install())
        # Claude Code 가 다른 설정 폴더를 쓰게 돼 있어도, 이 설치가 등록한 파일을 본다
        elsewhere = {"CLAUDE_CONFIG_DIR": os.path.join(self.home, "elsewhere")}
        self.assertNotIn(self.HEAD, self.install(**elsewhere))
        self.project_settings({"hooks": {"Stop": [self.entry("gate-a-sync-guard.py")]}})
        self.assertIn(f"{self.HEAD}: 겹침 1 · 빠짐 0", self.install(**elsewhere))

    def test_quiet_when_the_target_is_the_home_folder(self):
        self.install()
        self.write({"hooks": {"Stop": [self.entry("gate-a-sync-guard.py")]}}, os.path.join(self.home, ".claude", "settings.local.json"))
        self.assertNotIn(self.HEAD, self.install(target=self.home))

    def test_hooks_missing_from_a_per_project_layout_are_named(self):
        self.per_project()
        self.project_settings({"hooks": {"Stop": [self.entry("gate-a-sync-guard.py")]}})
        out = self.install()
        self.assertRegex(out, self.HEAD + r": 겹침 0 · 빠짐 \d+")
        self.assertIn("SessionStart vault-context.py", out)

    def test_a_dying_check_does_not_stop_the_install(self):
        copy = os.path.join(self.home, "engine")
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", ".claude", "*.html"))
        script = os.path.join(copy, "hooks", "hook_wiring.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write("raise SystemExit(3)\n")
        out = self.install("--source", copy)
        self.assertIn("훅 등록을 점검하지 못했다", out)
        self.assertIn("완료", out)
        os.remove(script)                                # 이 스크립트가 없던 판을 설치할 때
        out = self.install("--source", copy)
        self.assertNotIn("점검하지 못했다", out)
        self.assertIn("완료", out)


class TestUnknownSourceFails(unittest.TestCase):

    def test_missing_source_directory_is_an_error(self):
        proc = subprocess.run(["bash", INSTALL, "--source", "/nonexistent-harness-src", "--dry-run"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, timeout=60)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("/nonexistent-harness-src", proc.stdout + proc.stderr)


FAKE_CURL = """#!/bin/sh
# 가짜 curl — URL 의 마지막 조각을 FAKE_SERVER 폴더에서 찾는다. 없으면 `curl -f` 처럼 22 로 끝난다.
out=""; head=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o|-w) [ "$1" = "-o" ] && out="$2"; shift 2;;
    --head|-I) head=1; shift;;
    -*) shift;;
    *) url="$1"; shift;;
  esac
done
echo "$url" >> "$FAKE_LOG"
f="$FAKE_SERVER/${url##*/}"
[ -f "$f" ] || exit 22
if [ -n "$head" ]; then printf 'HTTP/2 302\\r\\n\\r\\nHTTP/2 200\\r\\n'; exit 0; fi
if [ -n "$out" ]; then cp "$f" "$out"; else cat "$f"; fi
"""


@unittest.skipIf(os.name == "nt", "가짜 curl 이 sh 스크립트다")
class TestReleaseDownload(unittest.TestCase):
    """릴리스 내려받기 — 자산 압축 파일을 먼저 받고 `.sha256` 으로 검증한다. 전에는 어느 릴리스에도 체크섬이 없어
    검증이 한 번도 돌지 않았다(2026-11-10, 릴리스 30개 모두 자산 0개)."""

    TAG = "v1.19.0"

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home, self.proj, self.server, self.bin = (os.path.join(self.root, n) for n in ("home", "proj", "server", "bin"))
        for d in (self.home, self.proj, self.server, self.bin):
            os.makedirs(d)
        with open(os.path.join(self.bin, "curl"), "w") as f:
            f.write(FAKE_CURL)
        os.chmod(os.path.join(self.bin, "curl"), 0o755)
        self.log = os.path.join(self.root, "fetched.log")

    def tarball(self, name):
        import tarfile
        path = os.path.join(self.server, name)
        prefix = "patrick-work-harness-" + self.TAG[1:]
        with tarfile.open(path, "w:gz") as tar:
            for item in ("plugin.json", ".claude-plugin", "skills", "hooks"):
                tar.add(os.path.join(ROOT, item), arcname=f"{prefix}/{item}",
                        filter=lambda t: None if "__pycache__" in t.name else t)
        return path

    def checksum(self, path, wrong=False):
        with open(path, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        with open(os.path.join(self.server, f"patrick-work-harness-{self.TAG}.tar.gz.sha256"), "w") as f:
            f.write(("0" * 64 if wrong else digest) + f"  patrick-work-harness-{self.TAG}.tar.gz\n")

    def install(self):
        env = {**os.environ, "HOME": self.home, "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""),
               "FAKE_SERVER": self.server, "FAKE_LOG": self.log}
        proc = subprocess.run(["bash", INSTALL, "--version", self.TAG, "--target", self.proj], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=env, stdin=subprocess.DEVNULL, timeout=120)
        with open(self.log, encoding="utf-8") as f:
            fetched = f.read()
        return proc.returncode, proc.stdout + proc.stderr, fetched

    def installed(self):
        return os.path.isfile(os.path.join(self.home, ".claude", "hooks", "patrick-work-harness", "harness_report.py"))

    def test_release_asset_is_checked_and_installed(self):
        self.checksum(self.tarball(f"patrick-work-harness-{self.TAG}.tar.gz"))
        rc, out, fetched = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("SHA256 검증 완료", out)
        self.assertIn(f"releases/download/{self.TAG}/patrick-work-harness-{self.TAG}.tar.gz", fetched)
        self.assertNotIn("archive/refs/tags", fetched)
        self.assertTrue(self.installed())

    def test_mismatch_stops_before_anything_is_installed(self):
        self.checksum(self.tarball(f"patrick-work-harness-{self.TAG}.tar.gz"), wrong=True)
        rc, out, _ = self.install()
        self.assertEqual(rc, 1)
        self.assertIn("SHA256 체크섬 불일치", out)
        self.assertFalse(self.installed())

    def test_old_release_without_assets_falls_back_and_says_the_check_was_skipped(self):
        self.tarball(f"{self.TAG}.tar.gz")                    # GitHub 소스 압축본 이름(archive/refs/tags/<태그>.tar.gz)
        rc, out, fetched = self.install()
        self.assertEqual(rc, 0, out)
        self.assertIn("자산 압축 파일이 없다", out)
        self.assertIn("체크섬 파일 없음", out)
        self.assertIn(f"archive/refs/tags/{self.TAG}.tar.gz", fetched)
        self.assertTrue(self.installed())


@unittest.skipUnless(shutil.which("git") and shutil.which("gzip") and shutil.which("sha256sum"), "git·gzip·sha256sum 이 없다")
class TestReleaseAssetsScript(unittest.TestCase):
    """release-assets.sh — 같은 태그는 다시 만들어도 같은 바이트여야 올린 체크섬을 누구나 대조할 수 있다."""

    def setUp(self):
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        git = ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        with open(os.path.join(self.repo, "plugin.json"), "w") as f:
            f.write('{"version": "0.0.1"}\n')
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-qm", "init"], check=True)
        subprocess.run(git + ["tag", "v0.0.1"], check=True)

    def build(self, tag="v0.0.1"):
        proc = subprocess.run(["bash", os.path.join(ROOT, "release-assets.sh"), tag], cwd=self.repo, capture_output=True,
                              text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
        out = proc.stdout.strip().splitlines()
        return proc.returncode, (out[-1] if out else ""), proc.stdout + proc.stderr

    def test_same_tag_builds_the_same_bytes_and_a_checksum_that_verifies(self):
        hashes = []
        for _ in range(2):
            rc, folder, out = self.build()
            self.addCleanup(shutil.rmtree, folder, True)
            self.assertEqual(rc, 0, out)
            # 체크섬 이름은 `<압축 파일>.sha256` 뿐이다 — `…-v0.0.1.sha256` 이 생기면 옛 install.sh 가 소스 압축본과 비교해 멈춘다
            self.assertEqual(sorted(os.listdir(folder)), ["patrick-work-harness-v0.0.1.tar.gz",
                                                          "patrick-work-harness-v0.0.1.tar.gz.sha256"])
            with open(os.path.join(folder, "patrick-work-harness-v0.0.1.tar.gz.sha256"), encoding="utf-8") as f:
                line = f.read()
            self.assertTrue(line.endswith("  patrick-work-harness-v0.0.1.tar.gz\n"), line)
            with open(os.path.join(folder, "patrick-work-harness-v0.0.1.tar.gz"), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), line.split()[0])
            hashes.append(line.split()[0])
        self.assertEqual(hashes[0], hashes[1])

    def test_bad_tag_is_refused(self):
        self.assertEqual(self.build("1.0")[0], 2)
        self.assertEqual(self.build("v9.9.9")[0], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
