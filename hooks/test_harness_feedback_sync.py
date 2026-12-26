"""harness-feedback-sync.py 시험 — 작업 PC 의 사용 기록 요약을 조건이 차면 SSH 로 보내고, 받는 쪽은 겹친 세션을 한 번만 센다.

`ssh`·`scp` 는 PATH 앞에 둔 가짜 명령이 대신한다 — 받는 서버의 홈 대신 임시 폴더에 쓰고, 받은 인자를 기록한다.
"""

import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "harness-feedback-sync.py")
ENGINE_HOOK = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/test-tampering-guard.py"'

FAKE_SSH = """#!/bin/sh
echo "ssh $*" >> "$FAKE_LOG"
[ -n "$FAKE_FAIL" ] && { echo "ssh: connect to host x port 22: Connection timed out" >&2; exit 255; }
for last; do :; done
cd "$FAKE_REMOTE" && sh -c "$last"
"""
FAKE_SCP = """#!/bin/sh
echo "scp $*" >> "$FAKE_LOG"
[ -n "$FAKE_FAIL" ] && exit 1
for last; do :; done
src=""
for a; do case "$a" in -*|BatchMode=*|ConnectTimeout=*) ;; *) [ "$a" != "$last" ] && src="$a";; esac; done
cp "$src" "$FAKE_REMOTE/${last#*:}"
"""


def load_module():
    spec = importlib.util.spec_from_file_location("harness_feedback_sync", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def now_ts(minutes=0):
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


@unittest.skipIf(os.name == "nt", "가짜 ssh·scp 가 sh 스크립트다")
class FeedbackCase(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home, self.projects, self.remote = (os.path.join(self.root, n) for n in ("home", "projects", "remote"))
        self.bin, self.log = os.path.join(self.root, "bin"), os.path.join(self.root, "calls.log")
        for d in (self.home, self.projects, self.remote, self.bin):
            os.makedirs(d)
        for name, body in (("ssh", FAKE_SSH), ("scp", FAKE_SCP)):
            path = os.path.join(self.bin, name)
            with open(path, "w") as f:
                f.write(body)
            os.chmod(path, 0o755)

    def env(self, fail=False):
        env = {**os.environ, "HARNESS_FEEDBACK_HOME": self.home, "HARNESS_FEEDBACK_PROJECTS": self.projects,
               "HARNESS_FEEDBACK_FOREGROUND": "1", "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""),
               "FAKE_LOG": self.log, "FAKE_REMOTE": self.remote, "PYTHONIOENCODING": "utf-8"}
        env.pop("FAKE_FAIL", None)
        if fail:
            env["FAKE_FAIL"] = "1"
        return env

    def run_script(self, *args, fail=False, stdin='{"hook_event_name": "Stop"}'):
        p = subprocess.run([sys.executable, SCRIPT, *args], input=stdin, capture_output=True, text=True,
                           encoding="utf-8", env=self.env(fail))
        return p.returncode, p.stdout.strip()

    def write(self, name, data):
        with open(os.path.join(self.home, name), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def read(self, name):
        try:
            with open(os.path.join(self.home, name), encoding="utf-8") as f:
                return f.read() if name.endswith(".log") else json.load(f)
        except OSError:
            return None

    def session(self, sid, lines, project="-w-proj"):
        d = os.path.join(self.projects, project)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + ".jsonl"), "w", encoding="utf-8") as f:
            for line in lines:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")

    def plain(self, sid, minutes=5):
        self.session(sid, [{"type": "user", "timestamp": now_ts(minutes), "cwd": "/w/proj", "message": {"content": "일"}}])

    def errored(self, sid):
        att = {"type": "hook_non_blocking_error", "hookName": "Stop", "hookEvent": "Stop", "command": ENGINE_HOOK,
               "stderr": "Traceback", "durationMs": 40}
        self.session(sid, [{"type": "user", "timestamp": now_ts(), "cwd": "/w/proj", "message": {"content": "일"}},
                           {"type": "attachment", "timestamp": now_ts(), "attachment": att}])

    def configured(self, set_up_days_ago=0, **state):
        self.write("config.json", {"address": "me@server:harness-inbox"})
        t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=set_up_days_ago)
        self.write("state.json", {"set_up": t.strftime("%Y-%m-%dT%H:%M:%SZ"), **state})

    def received(self):
        folder = os.path.join(self.remote, "harness-inbox")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class TestHookDecides(FeedbackCase):

    def test_without_an_address_the_hook_does_nothing(self):
        self.errored("s1")
        self.assertEqual(self.run_script(), (0, ""))
        self.assertIsNone(self.read("state.json"))
        self.assertFalse(os.path.exists(self.log))

    def test_checks_at_most_once_every_six_hours(self):
        self.errored("s1")
        recent = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.configured(last_check=recent)
        self.assertEqual(self.run_script(), (0, ""))
        self.assertEqual(self.received(), [])
        self.assertIsNone(self.read("send.log"))

    def test_an_internal_error_sends_and_the_server_gets_meta_and_rows(self):
        self.errored("s1")
        self.plain("s2")
        self.configured()
        self.assertEqual(self.run_script(), (0, ""))              # 훅은 아무것도 출력하지 않는다
        files = self.received()
        self.assertEqual(len(files), 1)
        with open(os.path.join(self.remote, "harness-inbox", files[0]), encoding="utf-8") as f:
            lines = [json.loads(x) for x in f if x.strip()]
        self.assertEqual(lines[0]["_meta"]["reason"], "내부 오류 1건")
        self.assertEqual(sorted(r["session"] for r in lines[1:]), ["s1", "s2"])
        state = self.read("state.json")
        self.assertTrue(state["last_sent"])
        self.assertEqual(sorted(state["sent"]), ["s1", "s2"])
        self.assertIn("보냄 — 내부 오류 1건", self.read("send.log"))
        with open(self.log) as f:
            calls = f.read()
        self.assertIn("BatchMode=yes", calls)                     # 암호를 묻지 않는다 — 응답 뒤에서 멈추지 않게

    def test_sent_sessions_do_not_trigger_again(self):
        self.errored("s1")
        self.configured()
        self.run_script()
        state = self.read("state.json")
        state["last_check"] = "2000-01-01T00:00:00Z"
        self.write("state.json", state)
        self.run_script()
        self.assertEqual(len(self.received()), 1)
        self.assertIn("보낼 조건 아님(바뀐 세션 0개)", self.read("send.log"))

    def test_ten_changed_sessions_send(self):
        for i in range(10):
            self.plain(f"s{i}")
        self.configured()
        self.run_script()
        self.assertIn("보냄 — 바뀐 세션 10개", self.read("send.log"))

    def test_errors_already_sent_do_not_send_again(self):
        """오류가 난 세션을 이어 쓰면 6시간마다 같은 오류로 다시 보냈다 — 마지막 전송 뒤 새 오류만 센다(2026-11-10)."""
        self.errored("s1")
        self.configured()
        self.run_script()
        with open(os.path.join(self.projects, "-w-proj", "s1.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "timestamp": now_ts(-1), "message": {"content": "이어서"}}) + "\n")
        state = self.read("state.json")
        state["last_check"] = "2000-01-01T00:00:00Z"
        self.write("state.json", state)
        self.run_script()
        self.assertEqual(len(self.received()), 1)
        self.assertIn("보낼 조건 아님(바뀐 세션 1개)", self.read("send.log"))
        att = {"type": "hook_non_blocking_error", "hookName": "Stop", "hookEvent": "Stop", "command": ENGINE_HOOK,
               "stderr": "Traceback", "durationMs": 40}
        with open(os.path.join(self.projects, "-w-proj", "s1.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "attachment", "timestamp": now_ts(-2), "attachment": att}) + "\n")
        state = self.read("state.json")
        state["last_check"] = "2000-01-01T00:00:00Z"
        self.write("state.json", state)
        self.run_script()                                         # 같은 초에 보내면 파일 이름이 같아 덮어쓴다 — 기록으로 센다
        self.assertEqual(self.read("send.log").count("보냄 — 내부 오류 1건"), 2)

    def test_an_error_sent_from_an_updated_session_does_not_send_again(self):
        """갱신을 넘겨 이어 쓴 세션은 판마다 부분 행이 붙는다. 오류가 없는 부분 행의 0 이 보낸 오류 수를 덮어, 이어 쓰는 동안
        6시간마다 같은 오류로 다시 보냈다(2026-12-25 — 전송 3번)."""
        now = datetime.datetime.now(datetime.timezone.utc)
        early, mid = ((now - datetime.timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ") for d in (3, 1))
        att = {"type": "hook_non_blocking_error", "hookName": "Stop", "hookEvent": "Stop", "command": ENGINE_HOOK,
               "stderr": "Traceback", "durationMs": 40}
        self.session("long", [{"type": "user", "timestamp": early, "cwd": "/w/proj", "message": {"content": "일"}},
                              {"type": "attachment", "timestamp": early, "attachment": att},
                              {"type": "user", "timestamp": now_ts(), "cwd": "/w/proj", "message": {"content": "뒤"}}])
        self.configured(versions_seen={"0.9.0": "2000-01-01T00:00:00Z", "0.9.5": mid})
        self.run_script()
        self.assertIn("보냄 — 내부 오류 1건", self.read("send.log"))
        with open(os.path.join(self.projects, "-w-proj", "long.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "timestamp": now_ts(-1), "message": {"content": "이어서"}}) + "\n")
        state = self.read("state.json")
        self.assertEqual(state["sent_errors"], {"long": 1})
        state["last_check"] = "2000-01-01T00:00:00Z"
        self.write("state.json", state)
        self.run_script()
        self.assertIn("보낼 조건 아님(바뀐 세션 1개)", self.read("send.log"))

    def test_engine_version_first_seen_is_kept_and_sent(self):
        """갱신 시각 — 예측은 「갱신 뒤 세션」으로 판정해야 하는데 결정일로는 갈리지 않았다(2026-11-10)."""
        self.plain("s1")
        recent = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.configured(last_check=recent, versions_seen={"0.9.0": "2000-01-01T00:00:00Z"})
        self.run_script()                                         # 판정은 6시간 뒤지만 버전은 그때그때 적는다
        seen = self.read("state.json")["versions_seen"]
        version = load_module()._engine_version()
        self.assertEqual(sorted(seen), sorted({"0.9.0", version}))
        first = seen[version]
        self.run_script()
        self.assertEqual(self.read("state.json")["versions_seen"][version], first)
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            lines = [json.loads(x) for x in f if x.strip()]
        self.assertEqual(lines[0]["_meta"]["versions_seen"], seen)
        self.assertEqual(lines[1]["engine_at_start"], "0.9.0")    # 세션이 시작할 때 이미 깔려 있던 버전

    def test_a_session_spanning_an_update_also_sends_the_part_after_it(self):
        """갱신 전에 열어 갱신 뒤에도 이어 쓴 대화는 갱신 뒤 부분을 따로 센 행도 보낸다(2026-11-12)."""
        early = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        mid = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.session("long", [{"type": "user", "timestamp": early, "cwd": "/w/proj", "message": {"content": "일"}},
                              {"type": "user", "timestamp": now_ts(), "cwd": "/w/proj", "message": {"content": "뒤"}}])
        self.configured(versions_seen={"0.9.0": "2000-01-01T00:00:00Z", "0.9.5": mid})
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            lines = [json.loads(x) for x in f if x.strip()][1:]
        segs = [r for r in lines if r.get("segment")]
        self.assertEqual([(r["session"], r["segment"], r["engine_at_start"], r["user_prompts"], r["folder"]) for r in segs],
                         [("long", "0.9.5", "0.9.5", 1, "")])

    def test_the_part_after_an_update_keeps_the_session_project(self):
        """부분 행은 세션(전체 행)의 프로젝트 이름을 단다(2026-12-15) — 대화가 갱신 뒤 다른 폴더로 옮겨 가면 부분 행만 그 폴더
        이름을 달아, 제외 목록에 넣은 프로젝트 이름이 받은 기록에 실렸다. 제외 검사는 전체 행에만 한다."""
        early = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        mid = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.session("moved", [{"type": "user", "timestamp": early, "cwd": "/w/proj", "message": {"content": "일"}},
                               {"type": "user", "timestamp": now_ts(), "cwd": "/w/client-secret", "message": {"content": "뒤"}}])
        self.configured(versions_seen={"0.9.0": "2000-01-01T00:00:00Z", "0.9.5": mid})
        self.assertEqual(self.run_script("exclude", "*client-secret*")[0], 0)
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            text = f.read()
        rows = [json.loads(x) for x in text.splitlines() if x.strip()][1:]
        self.assertEqual([(r["session"], r.get("segment") or "", r["project"]) for r in rows],
                         [("moved", "", "proj"), ("moved", "0.9.5", "proj")])
        self.assertNotIn("client-secret", text.lower())

    def test_fewer_sessions_wait_until_fourteen_days(self):
        self.plain("s1")
        self.configured()
        self.run_script()
        self.assertEqual(self.received(), [])
        self.assertIn("보낼 조건 아님(바뀐 세션 1개)", self.read("send.log"))
        self.configured(set_up_days_ago=15)
        self.run_script()
        self.assertIn("보냄 — 마지막 전송 뒤 15일", self.read("send.log"))

    def test_failed_send_keeps_state_and_tries_again_later(self):
        self.errored("s1")
        self.configured()
        self.assertEqual(self.run_script(fail=True), (0, ""))
        self.assertNotIn("last_sent", self.read("state.json"))
        self.assertIn("실패 — 내부 오류 1건", self.read("send.log"))
        self.assertIn("Connection timed out", self.read("send.log"))

    def test_a_running_check_is_not_doubled(self):
        self.errored("s1")
        self.configured()
        open(os.path.join(self.home, "lock"), "w").close()
        self.run_script()
        self.assertEqual(self.received(), [])

    def test_real_hook_returns_at_once_and_sends_from_a_detached_process(self):
        """출력 통로를 물려받으면 Claude Code 가 그 프로세스가 끝날 때까지 기다린다 — 느린 ssh 로 확인한다."""
        import time

        slow = FAKE_SSH.replace('echo "ssh $*"', 'sleep 3; echo "ssh $*"')
        with open(os.path.join(self.bin, "ssh"), "w") as f:
            f.write(slow)
        self.errored("s1")
        self.configured()
        env = {k: v for k, v in self.env().items() if k != "HARNESS_FEEDBACK_FOREGROUND"}
        start = time.monotonic()
        p = subprocess.run([sys.executable, SCRIPT], input="{}", capture_output=True, text=True, env=env)
        took = time.monotonic() - start
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        self.assertLess(took, 2.5, "훅이 뒤쪽 전송을 기다렸다")
        for _ in range(100):
            if self.received():
                break
            time.sleep(0.2)
        self.assertEqual(len(self.received()), 1, self.read("send.log"))

    def test_broken_files_never_break_the_response(self):
        with open(os.path.join(self.home, "config.json"), "w") as f:
            f.write("{oops")
        self.assertEqual(self.run_script(stdin="not json"), (0, ""))
        self.write("config.json", {"address": "me@server"})
        with open(os.path.join(self.home, "state.json"), "w") as f:
            f.write("[]")
        self.assertEqual(self.run_script(), (0, ""))


class TestCommands(FeedbackCase):

    def test_setup_saves_the_address_and_tests_the_folder(self):
        rc, out = self.run_script("setup", "me@server:~/harness-inbox")
        self.assertEqual(rc, 0, out)
        self.assertIn("통과", out)
        self.assertEqual(self.read("config.json")["address"], "me@server:harness-inbox")
        self.assertTrue(os.path.isdir(os.path.join(self.remote, "harness-inbox")))
        rc, out = self.run_script("setup", "me@server", fail=True)
        self.assertEqual(rc, 1)
        self.assertIn("실패", out)
        self.assertEqual(self.run_script("setup", "me@server:'; rm -rf ~'")[0], 2)    # 따옴표·공백이 든 폴더는 받지 않는다

    def test_send_now_and_dry_run(self):
        self.plain("s1")
        self.assertEqual(self.run_script("send")[0], 2)                          # 주소 없음
        self.configured()
        rc, out = self.run_script("send", "--dry-run")
        self.assertEqual((rc, self.received()), (0, []))
        self.assertIn("보낼 예정", out)
        rc, out = self.run_script("send")
        self.assertEqual(rc, 0, out)
        self.assertIn("보냄 — 직접 실행 · 세션 1개", out)
        self.assertEqual(len(self.received()), 1)

    def test_status_reports_the_condition(self):
        self.errored("s1")
        self.configured()
        rc, out = self.run_script("status")
        self.assertEqual(rc, 0)
        self.assertIn("지금 보낼 조건: 내부 오류 1건", out)

    def test_sent_rows_carry_no_customer_names(self):
        """받은 행의 알림 문구에 고객 문서 이름이, folder 칸에 PC 사용자·고객 폴더 이름이 실려 왔다(2026-11-10) — 보낼 때 지운다."""
        other = 'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/verify_gate.py"'
        notice = lambda cmd, text: {"type": "attachment", "timestamp": now_ts(), "attachment": {
            "type": "hook_system_message", "hookName": "Stop", "hookEvent": "Stop", "command": cmd, "content": text}}
        start = {"type": "user", "timestamp": now_ts(), "cwd": "/w/proj", "message": {"content": "일"}}
        self.session("s1", [start] + [notice(other, "[검증 게이트] 문서 1개(01_고객사_PoC_보고서_261105.md)")] * 3,
                     project="d--Users-someone-work-client-proj")
        self.session("s2", [start] + [notice(ENGINE_HOOK, "[TAMPER] D:\\Users\\someone\\work\\client\\tests\\고객_시험.py "
                                                          "· CURRENT_SESSION.md 확인")] * 3)
        self.configured()
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            text = f.read()
        rows = {r["session"]: r for r in (json.loads(x) for x in text.splitlines()[1:])}
        self.assertNotIn("고객", text)
        self.assertNotIn("someone", text)
        self.assertEqual(rows["s1"]["folder"], "")
        self.assertEqual(rows["s1"]["max_repeat_notice"], {"count": 3, "text": "", "owner": "verify_gate.py"})
        self.assertEqual(rows["s2"]["max_repeat_notice"]["text"], "[TAMPER] <경로> · CURRENT_SESSION.md 확인")
        self.assertEqual(rows["s2"]["project"], "proj")                      # 프로젝트 이름(폴더 끝 이름)은 남긴다

    def test_hook_error_texts_and_lane_reasons_leave_without_paths(self):
        """FEEDBACK-DETAIL-1-a(2026-12-03) — 엔진 훅 오류 글과 레인 가드 사유도 보낸다. 경로·파일 이름은 지운다."""
        lane = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/lane-scope-guard.py"'
        reason = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                    "permissionDecisionReason": "[레인] 보호 경로를 고치려 합니다: "
                                                    "docs/고객_계약.md"}}, ensure_ascii=False)
        events = [{"type": "user", "timestamp": now_ts(), "cwd": "D:\\work\\proj", "message": {"content": "자율 레인 승인"}},
                  {"type": "assistant", "timestamp": now_ts(), "message": {"content": [
                      {"type": "tool_use", "id": "e1", "name": "Edit", "input": {"file_path": "C:\\Users\\someone\\a.md"}}]}},
                  {"type": "attachment", "timestamp": now_ts(), "attachment": {
                      "type": "hook_non_blocking_error", "hookName": "PreToolUse:Edit", "command": lane, "toolUseID": "e1",
                      "stderr": "Traceback\nValueError: C:\\Users\\someone\\고객_보고서.md is on mount 'C:'"}},
                  {"type": "attachment", "timestamp": now_ts(), "attachment": {
                      "type": "hook_success", "hookName": "PreToolUse:Edit", "command": lane, "toolUseID": "e1",
                      "stdout": reason}}]
        self.session("s1", events)
        self.configured()
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            text = f.read()
        row = json.loads(text.splitlines()[1])
        self.assertNotIn("고객", text)
        self.assertNotIn("someone", text)
        self.assertEqual(row["hook_errors"], {"lane-scope-guard.py": {
            "heads": ["ValueError: <경로> is on mount 'C:'"], "places": {"다른 드라이브": 1}}})
        self.assertEqual(row["lane_reasons"], ["[레인] 보호 경로를 고치려 합니다: docs/<파일>"])
        self.assertEqual(row["lane_approvals"], [{"prompts_after": 0, "verdict": False, "phase": False}])

    def test_project_guard_reasons_leave_without_paths(self):
        """GUARD-REASONS-1(사용자 선택 2026-12-08) — 다른 훅의 글 가운데 차단 사유 첫 줄만 보낸다. 경로·파일 이름은 지운다."""
        own = 'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/doc_guard.py"'
        deny = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                  "permissionDecisionReason": "D:\\Users\\someone\\client\\고객_계약.md 는 "
                                                  "고치지 않는다\n둘째 줄 고객사"}}, ensure_ascii=False)
        events = [{"type": "user", "timestamp": now_ts(), "cwd": "/w/proj", "message": {"content": "일"}},
                  {"type": "attachment", "timestamp": now_ts(), "attachment": {
                      "type": "hook_success", "hookName": "PreToolUse:Edit", "command": own, "toolUseID": "e1",
                      "stdout": deny}}]
        self.session("s1", events)
        self.configured()
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            text = f.read()
        row = json.loads(text.splitlines()[1])
        self.assertEqual(row["guard_reasons"], {"doc_guard.py": [["<경로> 는 고치지 않는다", 1]]})
        self.assertNotIn("someone", text)
        self.assertNotIn("고객", text)

    def test_engine_candidate_reasons_leave_without_paths(self):
        """ENGINE-CAND-1-a-1(사용자 선택 2026-12-15) — 「엔진 후보」로 표시한 새 교훈의 이유 줄만 보낸다. 경로·파일 이름은 지우고,
        교훈 제목은 보내지 않는다."""
        day = now_ts()[:10]
        entry = (f"\n## [{day}] S-9 — 고객사 보고서 교훈\n- **적용 조건**: 보고서를 만들 때\n"
                 "- **범위**: 엔진 후보: D:\\Users\\someone\\client\\고객_보고서.md 를 열 때 훅이 멈춘다\n")
        events = [{"type": "user", "timestamp": now_ts(), "cwd": "/w/proj", "message": {"content": "일"}},
                  {"type": "assistant", "timestamp": now_ts(), "message": {"content": [
                      {"type": "tool_use", "id": "e1", "name": "Edit", "input": {
                          "file_path": "/w/proj/docs/rules/error_topics/runtime_env.md", "old_string": "# 실행 환경\n",
                          "new_string": "# 실행 환경\n" + entry}}]}}]
        self.session("s1", events)
        self.configured()
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            text = f.read()
        row = json.loads(text.splitlines()[1])
        self.assertEqual(row["engine_candidates"], [[day, "<경로> 를 열 때 훅이 멈춘다"]])
        self.assertNotIn("someone", text)
        self.assertNotIn("고객", text)

    def test_fresh_review_records_leave_as_counts_only(self):
        """SEC-FIX-1 — 받은 기록 155줄 중 70줄에 프로젝트의 계획 내용이 붙어 왔다. 안내(SKILL.md)대로 수만 보낸다."""
        records = ["지적 3 · 고침 2(내용 1 — 고객 주문 표 잠금) · 올림 1(고객 서버 허락) · 반박 0 · 방향 1(고침 1 · 올림 0) — `고객_결제.ts` 고침 9",
                   "지적 2건, 고침 2 · 올림 0 · 반박 0. 고객 화면 문구",
                   "지적 8 · 고침 8(내용 4) · 올림 0 · 반박 0 · 방향 2(고침 1 · 올림 1)",
                   "실패 — 고객 저장소를 읽지 못함"]
        events = [{"type": "user", "timestamp": now_ts(), "cwd": "/w/proj", "message": {"content": "일"}}]
        for i, record in enumerate(records):
            run, edit = ({"type": "assistant", "timestamp": now_ts(), "message": {"content": [
                {"type": "tool_use", "id": f"{kind}{i}", "name": name, "input": inp}]}} for kind, name, inp in (
                    ("f", "Bash", {"command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/fresh_review.py" CURRENT_SESSION.md'}),
                    ("w", "Edit", {"file_path": "/w/proj/CURRENT_SESSION.md", "old_string": "a",
                                   "new_string": f"- **새 문맥 검토**: {record}\n"})))
            result = {"type": "user", "timestamp": now_ts(), "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"f{i}", "content": "발동 — R=6\n…"}]}}
            events += [run, result, edit]
        self.session("s1", events)
        self.configured()
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            text = f.read()
        fresh = json.loads(text.splitlines()[1])["fresh_review"]
        self.assertEqual(fresh["records"], ["지적 3 · 고침 2(내용 1) · 올림 1 · 반박 0 · 방향 1(고침 1 · 올림 0)",
                                            "지적 2 · 고침 2 · 올림 0 · 반박 0", records[2], "실패"])
        self.assertEqual((fresh["fired"], fresh["recorded"]), (4, 4))            # 회차 수는 그대로다
        self.assertNotIn("고객", text)

    def test_lane_ledger_summaries_go_in_the_meta_and_reach_the_report(self):
        """FEEDBACK-DETAIL-1-b — 카드 원장 요약은 첫 줄(_meta)에 수만 싣는다. 행의 작업 폴더(전체 경로)는 보내지 않는다."""
        sys.path.insert(0, HERE)
        from test_harness_report import ledger_repo

        repo = ledger_repo(self.root, [{"card_id": "S-1@x", "ts": "2026-11-20T10:00:00+09:00", "files": ["고객_a.py"]}],
                           [("S-1@x", "승인")], [("2026-11-20T11:00:00+09:00", "feat: 회차", "고객_a.py")])
        self.session("s1", [{"type": "user", "timestamp": now_ts(), "cwd": repo, "message": {"content": "일"}}])
        self.configured()
        self.assertEqual(self.run_script("send")[0], 0)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            text = f.read()
        meta, row = (json.loads(x) for x in text.splitlines()[:2])
        ledgers = meta["_meta"]["lane_ledgers"]
        self.assertEqual([(s["project"], s["cards"], s["verdicts"]) for s in ledgers], [("repo", 1, {"승인": 1})])
        self.assertNotIn("cwd", row)
        self.assertNotIn(self.root, text)
        self.assertNotIn("고객", text)                                   # 파일 이름·카드 ID 는 싣지 않는다
        self.assertEqual(ledgers[0]["times"], ["2026-11-20T01:00:00Z"])  # 더 싣는 것은 카드 시각뿐이다(REPORT-COUNT-1)
        out = os.path.join(self.root, "out")
        rc, printed = self.run_script("receive", "--inbox", os.path.join(self.remote, "harness-inbox"), "--out", out)
        self.assertEqual(rc, 0, printed)
        with open(os.path.join(out, "report.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertRegex(md, r"\| [\w.-]+ \| repo \| 1\(0\) \| 1 \| 0 \| 0 \| 0 \|")
        self.write("config.json", {"address": "me@server:harness-inbox", "exclude": ["repo"]})
        self.session("s1", [{"type": "user", "timestamp": now_ts(), "cwd": repo, "message": {"content": "일 더"}}],
                     project="-w-other")
        self.assertEqual(self.run_script("send")[0], 0)
        newest = sorted(os.listdir(os.path.join(self.remote, "harness-inbox")))[-1]
        with open(os.path.join(self.remote, "harness-inbox", newest), encoding="utf-8") as f:
            self.assertEqual(json.loads(f.readline())["_meta"]["lane_ledgers"], [])

    def test_receive_hands_each_ledger_the_versions_its_pc_saw(self):
        """REPORT-COUNT-1 — 판 뒤의 카드만 세려면 보고서가 그 PC 의 「판을 처음 본 시각」을 알아야 한다. PC 마다 마지막 전송의 것."""
        import contextlib
        import io
        from unittest import mock

        sys.path.insert(0, HERE)
        import harness_report as hr

        inbox = os.path.join(self.root, "inbox")
        os.makedirs(inbox)
        sends = [("a-1", "a", "2026-12-08T00:00:00Z", {"1.29.0": "2026-12-03T00:00:00Z"}, [{"project": "x", "cards": 1}]),
                 ("a-2", "a", "2026-12-09T00:00:00Z", {"1.30.1": "2026-12-08T16:35:17Z"}, [{"project": "x", "cards": 2}]),
                 ("b-1", "b", "2026-12-07T00:00:00Z", {"1.28.0": "2026-11-28T00:00:00Z"}, [{"project": "y", "cards": 3}])]
        for name, pc, at, seen, ledgers in sends:
            with open(os.path.join(inbox, name + ".jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"_meta": {"pc": pc, "sent_at": at, "versions_seen": seen, "lane_ledgers": ledgers}}) + "\n")
        got = []

        def read(args):
            with open(args[args.index("--ledgers") + 1], encoding="utf-8") as f:
                got.extend(json.load(f))
            return 0

        with mock.patch.object(hr, "main", read), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(load_module().cmd_receive(inbox), 0)
        self.assertEqual(got, [{"project": "x", "cards": 2, "pc": "a", "versions_seen": {"1.30.1": "2026-12-08T16:35:17Z"}},
                               {"project": "y", "cards": 3, "pc": "b", "versions_seen": {"1.28.0": "2026-11-28T00:00:00Z"}}])

    def test_excluded_projects_are_neither_counted_nor_sent(self):
        """다른 일의 고객 프로젝트 세션이 하네스를 쓰는 프로젝트의 훅을 타고 같이 나갔다(2026-11-13) — 설정에서 뺀 프로젝트는
        판정에서도 전송에서도 빠진다."""
        for i in range(10):
            self.session(f"c{i}", [{"type": "user", "timestamp": now_ts(5), "cwd": "D:/work/client",
                                    "message": {"content": "일"}}], project="d--Users-someone-work-Client-Secret")
        self.plain("s1")
        self.configured()
        rc, out = self.run_script("exclude", "*client-secret*")              # 대소문자는 무시한다
        self.assertEqual(rc, 0, out)
        self.assertIn("세션 10개 뺌, 1개 보냄 대상", out)
        rc, out = self.run_script("status")
        self.assertIn("보내지 않는 프로젝트: *client-secret* (세션 10개 뺌)", out)
        self.assertIn("바뀐 세션 1개 · 지금 보낼 조건: 아님", out)          # 뺀 10개는 「바뀐 세션 10개」로 세지 않는다
        self.assertEqual(self.run_script(), (0, ""))
        self.assertEqual(self.received(), [])
        rc, out = self.run_script("send")
        self.assertIn("세션 1개", out)
        with open(os.path.join(self.remote, "harness-inbox", self.received()[0]), encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("client", text.lower())

    def test_exclude_matches_the_project_name_and_survives_setup(self):
        self.plain("s1")                                                      # 프로젝트 이름 proj, 폴더 -w-proj
        self.assertEqual(self.run_script("exclude", "PROJ")[0], 0)            # 주소가 없어도 저장한다
        self.assertIn("세션 1개 뺌, 0개", self.run_script("exclude")[1])
        self.run_script("setup", "me@server:harness-inbox")
        self.assertEqual(self.read("config.json")["exclude"], ["PROJ"])
        self.assertIn("세션 0개 뺌, 1개", self.run_script("exclude", "--remove", "PROJ")[1])
        self.assertEqual(self.read("config.json")["exclude"], [])

    def test_receive_strips_meta_and_counts_a_resent_session_once(self):
        sys.path.insert(0, HERE)
        import harness_report as hr

        self.plain("s1")
        row = hr.collect(self.projects)["sessions"][0]                    # 노트북의 보고서 도구가 만드는 행 그대로
        inbox, out = os.path.join(self.root, "inbox"), os.path.join(self.root, "out")
        os.makedirs(inbox)
        for i, (last, prompts) in enumerate((("2026-11-01T10:00:00Z", 1), ("2026-11-03T10:00:00Z", 4))):
            with open(os.path.join(inbox, f"pc-{i}.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"_meta": {"pc": "pc", "sent_at": f"2026-11-0{i + 1}T00:00:00Z", "reason": "r",
                                              "engine_version": "1.18.0"}}) + "\n")
                f.write(json.dumps({**row, "last": last, "user_prompts": prompts}, ensure_ascii=False) + "\n")
        rc, printed = self.run_script("receive", "--inbox", inbox, "--out", out)
        self.assertEqual(rc, 0, printed)
        self.assertIn("pc: 마지막 전송 2026-11-02T00:00:00Z", printed)
        with open(os.path.join(out, "sessions.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
        self.assertEqual([(r["session"], r["user_prompts"]) for r in rows], [("s1", 4)])


class TestAddress(unittest.TestCase):

    def test_address_forms(self):
        mod = load_module()
        self.assertEqual(mod.split_address("me@server"), ("me@server", "harness-inbox"))
        self.assertEqual(mod.split_address("server:inbox/laptop"), ("server", "inbox/laptop"))
        self.assertEqual(mod.split_address("me@server:~/harness-inbox/"), ("me@server", "harness-inbox"))
        for bad in ("", "me server", "me@server:'x'", "ssh://me@server", "me@server:a b"):
            self.assertIsNone(mod.split_address(bad), bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
