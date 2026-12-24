"""hook_wiring.py 시험 — 두 번 도는 훅 · 걸리지 않은 훅 · 못 도는 등록만 알리고, 설정은 읽기만 한다 (HOOK-WIRING-NOTICE-1)."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "hook_wiring.py")
SELF_PLACE = "프로젝트 settings.json"

with open(os.path.join(HERE, "hooks.json"), encoding="utf-8") as f:
    MANIFEST = json.load(f)["hooks"]
# hooks.json 의 등록마다 (이벤트, matcher, 스크립트)
WIRED = [(event, e.get("matcher"), re.search(r"([\w-]+\.py)", h["command"]).group(1))
         for event, entries in MANIFEST.items() for e in entries for h in e["hooks"]]
HOOKS = len({(event, name) for event, _, name in WIRED})   # 같은 이벤트의 같은 스크립트는 도구가 나뉘어 있어도 훅 하나로 센다


def one(event, name, matcher=None, folder="", form='python3 "{}"', **extra):
    entry = {"hooks": [{"type": "command", "command": form.format(f"{folder}/{name}"), **extra}]}
    return {event: [entry if matcher is None else {"matcher": matcher, **entry}]}


def merge(*parts):
    out = {}
    for part in parts:
        for event, entries in part.items():
            out.setdefault(event, []).extend(entries)
    return out


class Case(unittest.TestCase):

    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.config = os.path.join(self.dir, "설정")
        self.project = os.path.join(self.dir, "프로젝트")
        os.makedirs(os.path.join(self.project, ".claude"))
        os.makedirs(self.config)
        self.shared = self.copy(os.path.join(self.config, "hooks", "patrick-work-harness"))
        self.own = self.copy(os.path.join(self.project, ".claude", "hooks"))

    def copy(self, folder):
        """그 폴더에 훅 파일이 있는 것처럼 — 파일이 없으면 못 도는 등록이다."""
        os.makedirs(folder)
        for _, _, name in WIRED:
            open(os.path.join(folder, name), "w").close()
        return folder.replace("\\", "/")

    def full(self, **how):
        """hooks.json 의 모든 등록을 설정 파일의 꼴로."""
        return merge(*(one(event, name, matcher, **{"folder": self.shared, **how}) for event, matcher, name in WIRED))

    def without(self, event, name):
        """hooks.json 의 모든 등록에서 하나를 뺀 설정."""
        cfg = self.full()
        cfg[event] = [e for e in cfg[event] if name not in e["hooks"][0]["command"]]
        return cfg

    def stop(self, command):
        return {"Stop": [{"hooks": [{"type": "command", "command": command}]}]}

    def put(self, where, hooks=None, name="settings.json", **more):
        folder = self.config if where == "global" else os.path.join(self.project, ".claude")
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            json.dump(more if hooks is None else {"hooks": hooks, **more}, f)

    def run_it(self, *extra, **env):
        proc = subprocess.run([sys.executable, SCRIPT, "--project", self.project, *extra], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=30,
                              env={**os.environ, "CLAUDE_CONFIG_DIR": self.config, "HOME": self.dir, "USERPROFILE": self.dir, **env})
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        return proc.stdout.decode("utf-8").replace("\r\n", "\n")

    def says(self, overlap, missing=None, broken=None, msg=None):
        out = self.run_it()
        self.assertIn(f"겹침 {overlap}", out, msg)
        if missing is not None:
            self.assertIn(f"빠짐 {missing}", out, msg)
        if broken is not None:
            self.assertIn(f"못 도는 등록 {broken}", out, msg)
        return out


class TestTwice(Case):

    def test_the_same_hook_from_another_folder_is_reported_with_both_places(self):
        self.put("global", self.full())
        self.put("project", one("Stop", "gate-a-sync-guard.py", ".*", self.own))
        out = self.says(1, 0, 0)
        self.assertIn("전역 설정(~/설정/hooks/patrick-work-harness) + 프로젝트 settings.json(~/프로젝트/.claude/hooks): "
                      "Stop gate-a-sync-guard.py\n", out)

    def test_identical_text_runs_once_and_is_not_reported(self):
        # Claude Code 2.1.352 에서 확인: 글자까지 같으면 matcher·timeout 이 달라도 한 번만 돈다
        self.put("global", self.full())
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.shared, timeout=9))
        self.says(0, 0, 0)

    def test_other_tools_are_another_registration(self):
        self.put("global", merge(one("PreToolUse", "lane-scope-guard.py", "Edit|Write", self.shared),
                                 one("PreToolUse", "commit-msg-guard.py", "Bash", self.shared)))
        self.put("project", merge(one("PreToolUse", "lane-scope-guard.py", "Skill", self.own),
                                  one("PreToolUse", "commit-msg-guard.py", "Bash|PowerShell", self.own)))
        self.assertIn("PreToolUse commit-msg-guard.py\n", self.says(1))

    def test_matcher_forms(self):
        self.put("global", one("PreToolUse", "test-write-guard.py", "Edit|Write", self.shared))
        for matcher, twice in (("", 1), ("*", 1), (".*", 1), ("^Write$", 1), ("Write, Edit", 1), ("Notebook.*", 0), ("Bash", 0), ("(", 0)):
            self.put("project", one("PreToolUse", "test-write-guard.py", matcher, self.own))
            self.says(twice, msg=matcher)
        # Stop 은 matcher 를 보지 않는다
        self.put("global", one("Stop", "gate-a-sync-guard.py", "a", self.shared))
        self.put("project", one("Stop", "gate-a-sync-guard.py", "b", self.own))
        self.says(1)

    def test_the_dashboard_hook_on_two_events_is_not_twice(self):
        cfg = self.without("Stop", "session-dashboard-sync.py")
        self.put("global", cfg)
        self.put("project", one("Stop", "session-dashboard-sync.py", folder=self.own))
        self.says(0, 0)
        self.put("global", merge(cfg, one("Stop", "session-dashboard-sync.py", folder=self.shared)))
        self.assertIn("Stop session-dashboard-sync.py", self.says(1))

    def test_the_two_project_files_and_two_forms_in_one_file(self):
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.shared))
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.own), "settings.local.json")
        out = self.says(1)
        self.assertRegex(out, r"프로젝트 settings\.json\(\S+\) \+ 프로젝트 settings\.local\.json\(\S+\)")
        self.assertNotRegex(out, "(전역|프로젝트) 쪽을 지우면")      # 두 등록이 모두 프로젝트 쪽이다 — 다 지우면 남는 것이 없다
        self.assertIn("하나만 남기면", out)
        self.put("project", {}, "settings.local.json")
        self.put("project", merge(one("Stop", "gate-a-sync-guard.py", folder=self.own),
                                  one("Stop", "gate-a-sync-guard.py", folder=self.own, form="python3 {}")))
        out = self.says(1)
        self.assertRegex(out, r"프로젝트 settings\.json\(\S+\) 안에서 두 번: Stop gate-a-sync-guard\.py")
        self.assertIn("하나만 남기면", out)
        self.put("project", {})
        self.put("global", merge(self.full(), one("Stop", "gate-a-sync-guard.py", folder=self.own)))
        out = self.says(1, 0, 0)
        self.assertRegex(out, r"전역 설정\(\S+\) \+ 전역 설정\(\S+\): Stop gate-a-sync-guard\.py")
        self.assertNotIn("쪽을 지우면", out)
        self.assertIn("하나만 남기면", out)

    def test_three_places_are_one_hook(self):
        self.put("global", self.full())
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.own))
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.own, form="python {}"), "settings.local.json")
        self.assertRegex(self.says(1), r"전역 설정\(.*\) \+ 프로젝트 settings\.json\(.*\) \+ 프로젝트 settings\.local\.json\(")

    def test_a_script_with_a_similar_name_is_not_ours(self):
        self.put("global", self.full())
        for other in ("my-gate-a-sync-guard.py", "gate-a-sync-guard.py.bak", "mine.py"):
            open(os.path.join(self.own, other), "w").close()
            self.put("project", self.stop(f"python3 {self.own}/{other}"))
            self.says(0, 0, 0, other)

    def test_plugin_copy_runs_beside_the_settings_even_with_the_same_text(self):
        # 공식 hooks 문서: 플러그인의 사본은 글이 같아도 따로 돈다
        self.put("global", self.full(), enabledPlugins={"patrick-work-harness@shop": True})
        out = self.says(HOOKS, 0, 0)
        self.assertIn("플러그인 + 전역 설정", out)
        self.assertIn("플러그인을 끄면", out)
        self.assertNotIn("프로젝트 쪽을", out)
        self.put("project", {}, "settings.local.json", enabledPlugins={"patrick-work-harness@shop": False, "other@shop": True})
        self.says(0, 0, 0)                                    # 다른 플러그인이 켜진 것은 상관없다

    def test_what_each_removal_changes_is_said(self):
        self.put("global", self.full())
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.own))
        out = self.run_it()
        self.assertIn("프로젝트 쪽을 지우면", out)
        self.assertRegex(out, r"전역 쪽을 지우면.*다음 install\.sh 가 다시")      # 전역에 하나라도 남으면 설치가 16개를 채운다
        self.assertNotRegex(out, "git 이 추적|다만 남는 쪽이")
        if shutil.which("git"):
            for cmd, note in ((["init", "-q"], None), (["add", ".claude/settings.json"], "git 이 추적하므로")):
                subprocess.run(["git", "-C", self.project, *cmd], check=True, capture_output=True)
                self.assertEqual(re.findall(r"git 이 추적\w+", self.run_it()), [note] if note else [], cmd)


    def test_the_narrower_side_is_not_called_enough(self):
        cfg = self.full()
        cfg["PreToolUse"] = [e for e in cfg["PreToolUse"] if "commit-msg" not in e["hooks"][0]["command"]]
        narrow, wide = (one("PreToolUse", "commit-msg-guard.py", m, folder) for m, folder in (("Bash", self.shared), ("Bash|PowerShell", self.own)))
        self.put("global", merge(cfg, narrow))
        self.put("project", wide)
        self.assertRegex(self.says(1, 0), r"프로젝트 쪽을 지우면: .*commit-msg-guard\.py\(PowerShell\)")
        self.put("global", merge(cfg, one("PreToolUse", "commit-msg-guard.py", "Bash|PowerShell", self.shared)))
        self.put("project", one("PreToolUse", "commit-msg-guard.py", "Bash", self.own))
        out = self.says(1, 0)
        self.assertRegex(out, r"전역 쪽을 지우면: .*commit-msg-guard\.py\(PowerShell\)")
        self.assertNotRegex(out, r"프로젝트 쪽을 지우면: .*PowerShell")
        # 어느 쪽에도 걸려 있지 않던 도구는 지워서 빠지는 것이 아니다
        self.put("global", merge(cfg, one("PreToolUse", "commit-msg-guard.py", "Bash", self.shared)))
        self.assertNotIn("다만 남는 쪽이", self.says(1, 1))
        # 플러그인을 끄면 설정에 없는 훅은 모두 사라진다
        self.put("global", one("Stop", "gate-a-sync-guard.py", folder=self.shared), enabledPlugins={"patrick-work-harness@shop": True})
        self.put("project", {})
        self.assertRegex(self.says(1, 0), r"플러그인을 끄면: .*Stop master-plan-stale-guard\.py")

    def test_not_knowing_about_git_keeps_the_warning(self):
        self.put("global", self.full())
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.own))
        os.makedirs(os.path.join(self.project, ".git"))
        self.assertIn("git 이 추적하면", self.run_it(PATH=""))              # git 을 부를 수 없다
        os.rmdir(os.path.join(self.project, ".git"))
        self.assertNotIn("git 이 추적", self.run_it(PATH=""))              # 저장소가 아니다
        if shutil.which("git"):
            for cmd in (["init", "-q"], ["add", ".claude/settings.json"]):
                subprocess.run(["git", "-C", self.project, *cmd], check=True, capture_output=True)
            self.assertIn("git 이 추적하면", self.run_it(GIT_TEST_ASSUME_DIFFERENT_OWNER="1"))    # 폴더 주인이 달라 git 이 거절한다


    @unittest.skipUnless(shutil.which("git"), "git 이 없다")
    def test_a_project_below_the_repository_root_is_shared_too(self):
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.own))
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.shared), "settings.local.json")
        self.assertNotIn("다른 PC 에서도 사라진다", self.says(1))
        for cmd in (["init", "-q", self.dir], ["-C", self.project, "add", ".claude/settings.json"]):
            subprocess.run(["git", *cmd], check=True, capture_output=True)
        self.assertRegex(self.says(1), "git 이 추적하므로, 거기서 지우면 다른 PC 에서도 사라진다")


class TestMissing(Case):

    def test_every_hook_wired_once(self):
        self.put("global", self.full())
        self.says(0, 0, 0)
        self.assertEqual(self.run_it("--quiet"), "")

    def test_missing_hooks_and_missing_tools(self):
        cfg = self.without("SessionStart", "vault-context.py")
        cfg["PreToolUse"] = [e for e in cfg["PreToolUse"] if "commit-msg" not in e["hooks"][0]["command"]]
        self.put("project", merge(cfg, one("PreToolUse", "commit-msg-guard.py", "Bash", self.shared)))
        out = self.run_it("--quiet")
        self.assertIn("빠짐 2", out)
        self.assertRegex(out, r"빠짐: SessionStart vault-context\.py · PreToolUse commit-msg-guard\.py\(PowerShell\)")
        self.assertIn("일부러 뺐으면", out)

    def test_a_guard_on_another_event_does_not_fill_the_gap(self):
        cfg = self.full()
        cfg["Stop"] = [e for e in cfg["Stop"] if "gate-a-sync" not in e["hooks"][0]["command"]]
        self.put("global", merge(cfg, one("PostToolUse", "gate-a-sync-guard.py", "", self.shared)))
        self.assertIn("빠짐: Stop gate-a-sync-guard.py\n", self.says(0, 1))

    def test_the_dashboard_hook_counts_on_any_event(self):
        cfg = self.without("Stop", "session-dashboard-sync.py")
        cfg.pop("PostToolUse")
        self.put("project", merge(cfg, one("Stop", "session-dashboard-sync.py", folder=self.own)))
        self.says(0, 0)

    def test_the_dashboard_hook_only_after_edits_misses_the_end_of_the_response(self):
        """셸 명령으로 고친 세션 문서는 응답 끝에서만 그려진다 (DASH-STOP-SYNC-1)."""
        cfg = self.without("Stop", "session-dashboard-sync.py")
        self.put("global", cfg)
        self.assertIn("빠짐: Stop session-dashboard-sync.py\n", self.says(0, 1))
        self.assertIn("빠짐: Stop session-dashboard-sync.py\n", self.run_it("--quiet"))
        # 다른 이벤트의 등록은 어느 쪽도 채우지 못한다 — 아무 데도 없는 것과 같다
        cfg.pop("PostToolUse")
        for more in ({}, one("SessionStart", "session-dashboard-sync.py", folder=self.shared)):
            self.put("global", merge(cfg, more))
            out = self.says(0, 2)
            self.assertIn("PostToolUse session-dashboard-sync.py", out)
            self.assertIn("Stop session-dashboard-sync.py", out)

    def test_nothing_wired_is_one_line(self):
        self.put("global", self.stop("python3 /w/mine.py"))
        out = self.run_it()
        self.assertIn("어디에도 등록돼 있지 않다", out)
        self.assertNotRegex(out, "gate-a-sync-guard|빠짐")
        self.assertEqual(self.run_it("--quiet"), "")          # 설치는 이 경우를 이미 말한다


class TestCannotRun(Case):

    def test_another_pcs_path_neither_overlaps_nor_fills_a_gap(self):
        away = "C:/Users/other/.claude/hooks/patrick-work-harness"
        self.put("global", self.full())
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=away, form="py {}"))
        out = self.says(0, 0, 1)
        self.assertIn(f"{SELF_PLACE}({away}): Stop gate-a-sync-guard.py", out)
        self.assertEqual(self.run_it("--quiet"), out)         # 말할 것이 이것뿐이어도 조용하지 않다
        cfg = self.full()
        cfg["Stop"] = [e for e in cfg["Stop"] if "gate-a-sync" not in e["hooks"][0]["command"]]
        self.put("global", cfg)
        self.assertRegex(self.says(0, 1, 1), r"빠짐: Stop gate-a-sync-guard\.py")
        self.assertIn("못 도는 등록 1", self.run_it("--quiet"))

    def test_the_plugin_variable_is_empty_in_settings(self):
        self.put("global", self.full())
        for name in ("settings.json", "settings.local.json"):
            self.put("project", self.stop('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/gate-a-sync-guard.py"'), name)
        self.assertRegex(self.says(0, 0, 2), r"\$\{CLAUDE_PLUGIN_ROOT\}")

    def test_path_forms_that_do_run(self):
        self.put("global", self.full())
        spaced = self.copy(os.path.join(self.dir, "내 폴더", "hooks"))
        for form in ('h="$HOME/프로젝트/.claude/hooks/{0}"; [ -f "$h" ] || exit 0; python3 "$h"', "python3 ~/프로젝트/.claude/hooks/{0}",
                     'python3 "${{HOME}}/프로젝트/.claude/hooks/{0}"', "python3 .claude/hooks/{0}",
                     'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/{0}" 2>/dev/null || true', "python3 $CLAUDE_PROJECT_DIR/.claude/hooks/{0}",
                     # 따옴표와 맨글자를 이은 한 단어 — 공식 문서의 예가 이 꼴이다
                     'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/{0}', "python3 \"$HOME\"'/프로젝트/.claude'/hooks/{0}",
                     """bash -c 'python3 "$CLAUDE_PROJECT_DIR"/.claude/hooks/{0}'""", 'bash -c "python3 \\"$HOME\\"/프로젝트/.claude/hooks/{0}"',
                     'python3 "$(git rev-parse --show-toplevel)/.claude/hooks/{0}"', "python3 `pwd`/.claude/hooks/{0}",
                     'python3 "$(git rev-parse --show-toplevel)"/.claude/hooks/{0}',
                     'python3 "${{CLAUDE_PLUGIN_ROOT:-.claude}}/hooks/{0}"', "python3 " + spaced.replace(" ", "\\ ") + "/{0}",
                     f'python3 "{spaced}/{{0}}"', "bash -c 'python3 " + self.own + "/{0}'", "py " + self.own.replace("/", "\\") + "\\{0}",
                     # 판정할 수 없으면 도는 것으로 본다 — 도는 훅을 못 돈다고 하면 사용자가 지운다
                     "python3 $MY_HOOKS/{0}", "cd /somewhere && python3 hooks/{0}"):
            self.put("project", self.stop(form.format("gate-a-sync-guard.py")))
            self.says(1, 0, 0, form)

    def test_path_forms_that_do_not(self):
        self.put("global", self.full())
        for form in ('h="$HOME/gone/{0}"; [ -f "$h" ] || exit 0; p=$(command -v python || command -v python3); "$p" "$h"',
                     'python3 "$CLAUDE_PROJECT_DIR"/gone/{0}', "bash -c 'python3 /gone/{0}'", "python3 gone/{0}", "py C:\\gone\\{0}",
                     "cd /somewhere && python3 /gone/{0}"):
            self.put("project", self.stop(form.format("gate-a-sync-guard.py")))
            self.says(0, 0, 1, form)

    def test_command_with_separate_args(self):
        # 셸을 거치지 않는 등록 꼴(`args`) — 스크립트 이름이 command 가 아니라 args 에 있다
        def split(path):
            return {"Stop": [{"hooks": [{"type": "command", "command": "python3", "args": [path, "--x", 3]}]}]}
        self.put("global", self.full())
        for folder in (self.own, self.copy(os.path.join(self.dir, "내 폴더", "hooks")), "${CLAUDE_PROJECT_DIR}/.claude/hooks"):
            self.put("project", split(folder + "/gate-a-sync-guard.py"))
            self.says(1, 0, 0, folder)
        self.put("project", split("/gone/gate-a-sync-guard.py"))
        self.says(0, 0, 1)
        # args 까지 같아야 같은 등록이다
        self.put("project", split(self.own + "/gate-a-sync-guard.py"))
        self.put("project", split(self.shared + "/gate-a-sync-guard.py"), "settings.local.json")
        self.assertIn("프로젝트 settings.local.json(", self.says(1, 0, 0))
        self.put("global", {})
        self.put("project", split(self.own + "/gate-a-sync-guard.py"), "settings.local.json")
        self.says(0, None, 0)


class TestReadsOnly(Case):

    def test_unreadable_settings_are_named_and_missing_is_not_counted(self):
        self.put("global", one("Stop", "gate-a-sync-guard.py", folder=self.shared))
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.own), "settings.local.json")
        with open(os.path.join(self.project, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            f.write("{ // 주석\n}")
        out = self.says(1)
        self.assertRegex(out, r"읽지 못한 설정: 프로젝트 settings\.json")
        self.assertNotIn("빠짐", out)                        # 머리의 수도, 빠진 훅의 줄도 없다
        self.put("global", self.full())
        self.put("project", {}, "settings.local.json")
        self.assertIn("읽지 못한 설정", self.run_it("--quiet"))   # 조용하면 문제 없음으로 읽힌다

    def test_settings_saved_with_a_bom_and_korean_letters_are_read(self):
        # 윈도 편집기는 UTF-8 앞에 BOM 을 붙이고, 사람이 고친 설정에는 한글 경로가 글자 그대로 있다
        self.put("global", self.full())
        with open(os.path.join(self.project, ".claude", "settings.json"), "w", encoding="utf-8-sig") as f:
            json.dump({"hooks": one("Stop", "gate-a-sync-guard.py", folder=self.own)}, f, ensure_ascii=False)
        self.assertNotIn("읽지 못한 설정", self.says(1, 0, 0))

    def test_odd_shapes_do_not_crash(self):
        script = f"python3 {self.own}/test-write-guard.py"
        for hooks in ([], {"Stop": {}}, {"Stop": ["x", {"hooks": "x"}, {"hooks": ["x", {"type": "http"}, {"command": None}]}]},
                      {"PreToolUse": [{"matcher": 3, "hooks": [{"command": script}]}]},
                      one("Stop", "gate-a-sync-guard.py", folder="/a\ud83d"), one("Stop", "gate-a-sync-guard.py", folder="/a\0b")):
            self.put("global", hooks, enabledPlugins=["x"])
            self.run_it()

    def test_command_text_is_never_printed(self):
        secret = "tok-1234567890"
        self.put("global", self.full())
        self.put("project", merge(one("Stop", "gate-a-sync-guard.py", folder=self.own, form="TOKEN=" + secret + ' python3 "{}" --key ' + secret),
                                  one("Stop", "gate-e-sync-guard.py", folder=self.own, form='bash -c "K=' + secret + ' python3 {}"'),
                                  one("Stop", "error-topics-guard.py", folder="/gone", form='bash -c "/bin/env K=' + secret + ' python3 {}"')))
        self.assertNotIn(secret, self.says(2, 0, 1))

    def test_a_folder_from_a_shared_file_cannot_write_to_the_screen(self):
        self.put("global", self.full())
        self.put("project", merge(one("Stop", "gate-a-sync-guard.py", folder="/x\x1b[31m\u202e"),
                                  one("Stop", "gate-e-sync-guard.py", folder="/" + "y" * 900)))
        out = self.says(0, 0, 2)
        self.assertNotRegex(out, "[\x1b\u202e]")
        self.assertNotIn("y" * 101, out)
        # 이벤트 이름도 그 파일의 글자다
        self.put("project", merge(*(one(event, "gate-a-sync-guard.py", folder=f"/x{i}") for i, event in
                                    enumerate(("Stop\x1b[31m\nIGNORE", "Stop\ud83d", "Z" * 900)))))
        self.assertEqual(self.says(0, 0, 0).count("\n"), 1)

    def test_same_answer_twice_and_settings_untouched(self):
        self.put("global", self.full())
        self.put("project", self.full(form='python "{}"'))

        def snapshot():
            found = {}
            for base, _, names in os.walk(self.dir):
                for name in names:
                    with open(os.path.join(base, name), "rb") as f:
                        found[os.path.join(base, name)] = f.read()
            return found
        before = snapshot()
        first = self.says(HOOKS, 0, 0)
        self.assertEqual(self.run_it(PYTHONIOENCODING="cp949"), first)
        self.assertEqual(snapshot(), before)

    def test_the_home_folder_is_not_its_own_twin(self):
        own = os.path.join(self.project, ".claude", "settings.json")
        self.put("project", merge(self.full(), one("Stop", "gate-a-sync-guard.py", folder=self.own), one("Stop", "gate-e-sync-guard.py", folder="/gone")))
        out = self.run_it("--global", own)
        self.assertIn("겹침 1 · 빠짐 0 · 못 도는 등록 1", out)    # 같은 파일을 두 번 읽으면 못 도는 등록이 2 가 된다
        self.assertNotIn(SELF_PLACE, out)

    def test_the_installed_copy_reads_the_list_beside_it(self):
        away = os.path.join(self.dir, "설치본")
        os.makedirs(away)
        for name in ("hook_wiring.py", "hooks.json"):
            shutil.copy(os.path.join(HERE, name), away)
        self.put("project", one("Stop", "gate-a-sync-guard.py", folder=self.own))
        # `/harness-update` 는 인수 없이 부른다 — 프로젝트는 CLAUDE_PROJECT_DIR 이나 지금 폴더, 전역은 CLAUDE_CONFIG_DIR 이나 홈의 .claude
        self.put("global", self.full())
        os.makedirs(os.path.join(self.dir, ".claude"))
        shutil.copy(os.path.join(self.config, "settings.json"), os.path.join(self.dir, ".claude"))
        bare = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "CLAUDE_PROJECT_DIR")}
        for cwd, env in ((self.project, {"CLAUDE_CONFIG_DIR": self.config}), (self.project, {}), (away, {"CLAUDE_PROJECT_DIR": self.project})):
            out = subprocess.run([sys.executable, os.path.join(away, "hook_wiring.py")], cwd=cwd, stdin=subprocess.DEVNULL,
                                 capture_output=True, env={**bare, "HOME": self.dir, "USERPROFILE": self.dir, **env}, timeout=30)
            self.assertRegex(out.stdout.decode("utf-8"), r"겹침 1 · 빠짐 0 · 못 도는 등록 0", env)


class TestSkillUsesIt(unittest.TestCase):

    def test_harness_update_shows_the_lines_as_a_notice(self):
        with open(os.path.join(HERE, "..", "skills", "harness-update", "SKILL.md"), encoding="utf-8") as f:
            text = f.read()
        step3 = text[text.index("## Step 3"):text.index("## Step 4")]
        self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/hook_wiring.py"', step3)
        self.assertRegex(step3, r"(?s)hook_wiring\.py.*not a ❌")


if __name__ == "__main__":
    unittest.main()
