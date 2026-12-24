#!/usr/bin/env python3
"""하네스 훅의 등록을 점검한다 — 두 번 도는 훅 · 걸리지 않은 훅 · 못 도는 등록을 글로 알린다. 설정은 읽기만 한다 (HOOK-WIRING-NOTICE-1).

`/harness-update` 의 점검표 아래와 `install.sh` 의 끝에서 부른다. 알림이지 판정이 아니라서 종료 코드는 언제나 0 이다.

사용: python3 hook_wiring.py [--project <폴더>] [--global <settings.json>] [--quiet]
      --quiet 는 말할 것이 없으면 아무것도 찍지 않는다.

- 겹침: 이벤트와 스크립트가 같고, 같은 도구에 걸리고, 명령 글이 다른 등록이 둘 이상. 글자까지 같으면 Claude Code 가 한 번만
  돌리므로 세지 않는다. 플러그인의 등록은 글이 같아도 따로 돈다(공식 hooks 문서).
- 빠짐: 옆의 `hooks.json` 에 있는데 어디에도 걸리지 않은 훅, 또는 일부 도구에만 걸린 훅.
- 못 도는 등록: 스크립트 파일이 이 PC 에 없거나 `${CLAUDE_PLUGIN_ROOT}` 를 쓴다(설정 파일에서는 비는 변수). 위 둘에 넣지 않는다.

🔴 명령 글은 찍지 않는다 — 사용자의 토큰이 들어 있을 수 있다. 찍는 것은 이벤트 · 스크립트 이름 · 폴더뿐이다.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = "patrick-work-harness"
PLUGIN_VAR = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}|\$CLAUDE_PLUGIN_ROOT\b")   # `${…:-기본값}` 은 돌 수 있다
GLOBAL, SHARED, LOCAL, PLUGGED = "전역 설정", "프로젝트 settings.json", "프로젝트 settings.local.json", "플러그인"
NAME = re.compile(r"(?<![\w.-])[\w-]+\.py(?![\w.-])")
EXACT = re.compile(r"[\w\s,|-]*")                      # 이 글자로만 된 matcher 는 이름 목록, 그 밖은 정규식이다(공식 hooks 문서)
NO_MATCHER = {"Stop", "UserPromptSubmit"}              # matcher 를 아예 보지 않는 이벤트
ENOUGH_ON = {"session-dashboard-sync.py": "Stop"}      # 이 이벤트에 걸려 있으면 나머지 자리는 없어도 된다 — 원본 사본은 Stop 에만 건다


def load(path):
    """→ (설정, 읽었나). 없는 파일은 빈 설정이다."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        return {}, True
    except (OSError, ValueError):
        return {}, False
    return (cfg, True) if isinstance(cfg, dict) else ({}, False)


def commands(cfg):
    """설정의 (이벤트, matcher, 명령의 글들). 글은 `command` 하나거나 `command` 와 `args`. 모양이 다른 항목은 건너뛴다."""
    hooks = cfg.get("hooks")
    for event, entries in hooks.items() if isinstance(hooks, dict) else ():
        if not re.fullmatch(r"[A-Za-z]{1,40}", event):  # Claude Code 에 없는 이벤트다. 남이 커밋한 글자라 찍지도 않는다
            continue
        for entry in entries if isinstance(entries, list) else ():
            listed = entry.get("hooks") if isinstance(entry, dict) else None
            for hook in listed if isinstance(listed, list) else ():
                if isinstance(hook, dict) and isinstance(hook.get("command"), str):
                    matcher, args = entry.get("matcher"), hook.get("args")
                    yield (event, matcher if isinstance(matcher, str) and event not in NO_MATCHER else "",
                           (hook["command"], *(a for a in args if isinstance(a, str))) if isinstance(args, list) else (hook["command"],))


def shell_word(text, at):
    """`at` 자리가 든 셸 단어 → (따옴표를 벗긴 글, 그 안에서의 자리, 단어 바로 앞 글자). `"$HOME"/x.py` 처럼 이어 붙인 조각을 하나로 읽는다."""
    word, quote, where, front, i = [], "", 0, "", 0
    while i < len(text):
        c = text[i]
        if i == at:
            where = len(word)
        if c == "\\" and quote != "'" and text[i + 1:i + 2] in (" ", '"', "'"):
            word.append(text[i + 1])                   # 그 밖의 역슬래시는 윈도 경로로 본다
            i += 2
            continue
        if c == quote:
            quote = ""
        elif not quote and c in "\"'":
            quote = c
        elif not quote and c in " \t\n;()|&<>`":
            if i > at:
                break
            word, front = [], c
        else:
            word.append(c)
        i += 1
    return "".join(word), where, front


def script_path(text, start, end, project):
    """글에서 스크립트의 경로를 뗀다 → (경로, 이 PC 에서 도나). 판정할 수 없으면 도는 것으로 본다 — 도는 훅을 못 돈다고 하면 지운다."""
    home, name = os.path.expanduser("~"), text[start:end]

    def place(path):
        path = path.replace("\\", "/")
        for var, value in (("HOME", home), ("USERPROFILE", home), ("CLAUDE_PROJECT_DIR", project)):
            path = re.sub(r"\$\{%s\}|\$%s\b|%%%s%%" % (var, var, var), lambda _: value.replace("\\", "/"), path)
        path = re.sub(r"^~(?=/)", lambda _: home.replace("\\", "/"), path)
        return re.sub(r"^/([A-Za-z])/", r"\1:/", path) if os.name == "nt" else path

    # 따옴표 안에 명령이 또 든 꼴(bash -c '…')이면 안으로 들어간다. 공백이 든 글은 그 파일이 정말 있을 때만 경로로 믿는다 —
    # 아니면 명령의 다른 글자(토큰일 수 있다)다
    inner, at, tries = text, start, [text]
    while True:
        word, where, front = shell_word(inner, at)
        tries.append(word[:where] + name)
        if word == inner or not re.search(r"[\s\"']", word):
            break
        inner, at = word, where
    before = re.search(r"[^\s\"'`=;()|&<>]*$", word[:where]).group()
    bare = place(before + name)
    for path in (bare, *map(place, tries)):
        if os.path.isfile(os.path.join(project, path)):
            return path, True
    if front in (")", "`"):                            # `$(git …)/…/x.py` — 앞부분을 모른다
        return "…" + bare, True
    unknown = re.search(r"[$%]", bare) or (not re.match(r"/|[A-Za-z]:/", bare) and re.search(r"\bcd\b", text))
    return bare, bool(unknown)


def folder_of(path):
    """화면에 찍을 폴더. 남이 커밋한 설정의 글자이므로 제어 문자를 지우고 자른다."""
    folder, home = os.path.dirname(path), os.path.expanduser("~").replace("\\", "/")
    if folder == home or folder.startswith(home + "/"):
        folder = "~" + folder[len(home):]
    folder = "".join(c for c in folder if c.isprintable())
    return folder if len(folder) <= 100 else folder[:99] + "…"


def names_in(matcher):
    return {t for t in re.split(r"[\s,|]+", matcher) if t} if EXACT.fullmatch(matcher) else set()


def covers(matcher, tool):
    if matcher in ("", "*", ".*"):
        return True
    if EXACT.fullmatch(matcher):
        return tool in names_in(matcher)
    try:
        return re.search(matcher, tool) is not None
    except re.error:
        return False


def registrations(sources, listed, project):
    """설정들의 하네스 훅 → [{event, script, matcher, command, place, folder, runs}]"""
    found = []
    for place, cfg in sources:
        for event, matcher, command in commands(cfg):
            for name, (text, m) in {m.group(): (text, m) for text in command for m in NAME.finditer(text)}.items():
                if name not in listed:
                    continue
                if place == PLUGGED:
                    folder, runs = "", True
                else:
                    path, runs = script_path(text, m.start(), m.end(), project)
                    folder, runs = folder_of(path), runs and not PLUGIN_VAR.search(text)
                found.append({"event": event, "script": name, "matcher": matcher, "command": command,
                              "place": place, "folder": folder, "runs": runs})
    return found


def overlaps(regs, tools):
    """→ {(이벤트, 스크립트): 두 번 도는 등록들}"""
    found = {}
    for i, a in enumerate(regs):
        for b in regs[i + 1:]:
            if (a["event"], a["script"]) != (b["event"], b["script"]):
                continue
            if a["command"] == b["command"]:           # 한 번만 돈다. 플러그인의 글에는 변수가 있어 설정의 것과 같을 수 없다
                continue
            near = tools | names_in(a["matcher"]) | names_in(b["matcher"])
            if any(covers(a["matcher"], t) and covers(b["matcher"], t) for t in near):
                found.setdefault((a["event"], a["script"]), []).extend((a, b))
    return found


def missing(regs, wanted):
    """→ [(이벤트, 스크립트, 빠진 도구들)] — 도구가 비었으면 통째로 빠졌다."""
    out = []
    for (event, script), matchers in wanted.items():
        mine = [r for r in regs if r["script"] == script and r["event"] in (event, ENOUGH_ON.get(script))]
        tools = sorted(set().union(*map(names_in, matchers)))
        if not mine:
            out.append((event, script, []))
        elif tools and script not in ENOUGH_ON:
            left = [t for t in tools if not any(covers(r["matcher"], t) for r in mine)]
            if left:
                out.append((event, script, left))
    return out


def lost(regs, wanted, places, pairs):
    """`places` 의 등록을 지우면 더는 걸리지 않는 것 → [(이벤트, 「스크립트(도구)」)]. 남는 쪽이 더 좁게 걸려 있을 수 있다."""
    out = []
    for event, script in pairs:
        mine = [r for r in regs if (r["event"], r["script"]) == (event, script)]
        left = [r for r in mine if r["place"] not in places]
        tools = sorted(set().union(*map(names_in, wanted.get((event, script), []))))
        gone = [t for t in tools if any(covers(r["matcher"], t) for r in mine) and not any(covers(r["matcher"], t) for r in left)]
        if gone or (mine and not left):
            out.append((event, script + (f"({', '.join(gone)})" if left else "")))
    return out


def by_event(pairs):
    """[(이벤트, 글)] → 「Stop a.py, b.py · PreToolUse c.py」"""
    events = {}
    for event, text in pairs:
        if text not in events.setdefault(event, []):
            events[event].append(text)
    return " · ".join(f"{event} {', '.join(texts)}" for event, texts in events.items())


def spot(reg):
    return f"{reg['place']}({reg['folder'] or '.'})" if reg["place"] != PLUGGED else PLUGGED


def grouped(items):
    """[(자리 글, 이벤트, 스크립트)] → {자리 글: [(이벤트, 스크립트)]}"""
    groups = {}
    for where, event, script in items:
        groups.setdefault(where, []).append((event, script))
    return groups


def git_note(project):
    """프로젝트의 settings.json 을 다른 PC 와 함께 쓰는지의 글. git 이 답하지 못하면(주인이 다른 폴더 등) 경고를 조건으로 남긴다."""
    folder = project
    while not os.path.exists(os.path.join(folder, ".git")):
        if folder == os.path.dirname(folder):
            return ""                                  # git 저장소가 아니다
        folder = os.path.dirname(folder)
    try:
        code = subprocess.run([shutil.which("git") or "git", "-C", project, "ls-files", "--error-unmatch", ".claude/settings.json"],
                              timeout=10, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    except (OSError, subprocess.SubprocessError):
        code = None
    return {0: "settings.json 은 git 이 추적하므로", 1: ""}.get(code, "settings.json 을 git 이 추적하면(확인하지 못했다)")


def report(project, global_path, quiet=False):
    with open(os.path.join(HERE, "hooks.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    wanted = {}
    for event, matcher, command in commands(manifest):
        wanted.setdefault((event, NAME.search(command[0]).group()), []).append(matcher)
    listed = {script for _, script in wanted}

    sources, unread, enabled = [], [], {}
    local = os.path.join(project, ".claude")
    for place, path in ((GLOBAL, global_path), (SHARED, os.path.join(local, "settings.json")), (LOCAL, os.path.join(local, "settings.local.json"))):
        if place != GLOBAL and os.path.exists(path) and os.path.exists(global_path) and os.path.samefile(path, global_path):
            continue                                   # 프로젝트가 홈이면 같은 파일이다
        cfg, ok = load(path)
        if not ok:
            unread.append(place)
        plugins = cfg.get("enabledPlugins")
        enabled.update(plugins if isinstance(plugins, dict) else {})
        sources.append((place, cfg))
    if any(key.partition("@")[0] == PLUGIN and on is True for key, on in enabled.items()):
        sources.insert(0, (PLUGGED, manifest))

    order = {pair: i for i, pair in enumerate(wanted)}
    regs = sorted(registrations(sources, listed, project), key=lambda r: order.get((r["event"], r["script"]), len(order)))
    running, broken = [r for r in regs if r["runs"]], [r for r in regs if not r["runs"]]
    tools = {"Bash", "Read", "Task"}.union(*(names_in(m) for ms in wanted.values() for m in ms))
    twice = overlaps(running, tools)
    gaps = missing(running, wanted) if running and not unread else []
    if quiet and not (twice or gaps or broken or unread):
        return []

    head = [f"겹침 {len(twice)}"]
    if running and not unread:
        head.append(f"빠짐 {len(gaps)}")
    lines = [" · ".join(["훅 등록 점검: " + head[0], *head[1:], f"못 도는 등록 {len(broken)}"])]
    if unread:
        lines.append(f"- 읽지 못한 설정: {' · '.join(unread)} — 그 안의 등록은 모른다. 빠진 훅은 세지 않았다")
    elif not running:
        lines.append("- 하네스 훅이 어디에도 등록돼 있지 않다 — 이 프로젝트에서는 훅이 돌지 않는다")

    items, kinds = [], set()
    for (event, script), found in twice.items():
        spots = list(dict.fromkeys(spot(r) for r in sorted(found, key=lambda r: (PLUGGED, GLOBAL, SHARED, LOCAL).index(r["place"]))))
        places = {r["place"] for r in found}
        kinds.add(frozenset(places))
        items.append((spots[0] + " 안에서 두 번" if len(spots) == 1 else " + ".join(spots), event, script))
    for where, pairs in grouped(items).items():
        lines.append(f"- 겹침 — {where}: {by_event(pairs)}")
    if twice:
        lines.append("  이 훅들은 부를 때마다 두 번 이상 돈다. 막는 가드는 「세 번 막고 놓아준다」는 한도도 그만큼 빨리 찬다")
        across = [k for k in kinds if len(k) > 1]
        shared = git_note(project) if any(SHARED in k for k in kinds) else ""

        def narrower(places, pairs=twice):
            gone = by_event(lost(running, wanted, places, pairs))
            return f". 다만 남는 쪽이 더 좁게 걸려 있어 이것이 빠진다: {gone}" if gone else ""
        if any(k & {GLOBAL, PLUGGED} and k & {SHARED, LOCAL} for k in across):
            lines.append("  프로젝트 쪽을 지우면: 이 PC 에서는 남은 쪽이 계속 돈다" + narrower({SHARED, LOCAL})
                         + (f". {shared}, 전역 등록이 없는 다른 PC 에서는 이 훅이 사라진다" if shared else ""))
        elif shared:
            lines.append(f"  {shared}, 거기서 지우면 다른 PC 에서도 사라진다")
        if any(GLOBAL in k for k in across):
            lines.append("  전역 쪽을 지우면: 자기 등록이 없는 다른 프로젝트에서 이 훅이 사라진다. 몇 개만 지우면 다음 install.sh 가 다시 등록한다"
                         + narrower({GLOBAL}))
        if any(PLUGGED in k for k in across):
            gone = by_event(lost(running, wanted, {PLUGGED}, wanted))
            lines.append("  플러그인을 끄면: 플러그인의 스킬도 함께 꺼진다" + (f". 설정에 없는 이 훅들도 사라진다: {gone}" if gone else ""))
        if any(len(k) == 1 or not k & {GLOBAL, PLUGGED} for k in kinds):
            lines.append("  같은 파일 안이나 프로젝트의 두 설정 사이의 겹침은 하나만 남기면 된다(걸리는 도구가 더 많은 쪽)")
    if gaps:
        lines.append("- 빠짐: " + by_event((e, s + (f"({', '.join(t)})" if t else "")) for e, s, t in gaps))
        lines.append(f"  일부러 뺐으면 그대로 둔다. 등록할 항목은 {folder_of(os.path.join(HERE, 'hooks.json').replace(os.sep, '/'))}/hooks.json 에 있다"
                     " — ${CLAUDE_PLUGIN_ROOT}/hooks 는 그 폴더로 바꿔 적는다")
    for where, pairs in grouped((spot(r), r["event"], r["script"]) for r in broken).items():
        lines.append(f"- 못 도는 등록 — {where}: {by_event(pairs)}")
    if broken:
        lines.append("  스크립트 파일이 이 PC 에 없거나, 설정 파일에서는 비는 ${CLAUDE_PLUGIN_ROOT} 를 쓴다. PreToolUse 면 도구 호출이 막힐 수 있다."
                     " 다른 PC 의 경로면 그 PC 에서는 돌므로, 지우기 전에 확인한다")
    return lines


def main():
    parser = argparse.ArgumentParser(description="하네스 훅의 겹친 등록과 빠진 등록을 알린다(읽기만).")
    parser.add_argument("--project", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    parser.add_argument("--global", dest="settings", help="전역 settings.json (기본: Claude Code 설정 폴더의 것)")
    parser.add_argument("--quiet", action="store_true", help="말할 것이 없으면 아무것도 찍지 않는다")
    args = parser.parse_args()
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    sys.stdout.reconfigure(encoding="utf-8")           # 윈도 콘솔의 기본은 cp949 다
    for line in report(os.path.abspath(args.project), args.settings or os.path.join(config, "settings.json"), args.quiet):
        print(line)


if __name__ == "__main__":
    main()
