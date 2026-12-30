#!/usr/bin/env python3
"""볼트의 도구 대장과 하네스의 보조 스킬 목록에서 이 프로젝트에 설치할 수 있는 도구를 짧게 찍는다 — `/project-tools` 가 읽는다
(PROJECT-TOOLS-1, 2026-12-30). 읽기만 한다. 고르기 · 설치 · 연결은 스킬이 사용자 승인을 받아 한다.

왜: 사용자가 프로젝트마다 「기록해 둔 도구를 확인하고 도움이 되게 써라」를 손으로 쳤다. 대장은 한 줄이 길어 통째로 읽으면 수만 토큰인데
설치할 수 있는 도구는 그중 일부다(나머지는 볼트 전용 스크립트 · 설정 · 방침 · 아직 만들지 않은 것).

도구 대장: 머리에 「id」 · 「종류」 · 「상태」 · 「확인」 칸이 있는 표. 노트는 `vault_ref.tools_note` 에 적거나, 적지 않으면 그 머리가 있는
노트를 볼트에서 찾는다. 더 읽는 칸: 자리 · 무엇 · 「정본」이나 「출처」로 시작하는 칸 · 판. 「확인」 칸이 설치됐는지 보는 법이다 —
`skill:<이름>` · `command:<이름>`. MCP 와 플러그인은 「종류」로 안다. 상태가 `적용` · `시험` 인 줄만 고른다.
볼트 경로는 `VAULT_REF_PATH` · 이 프로젝트의 `vault_ref` · 이 PC 의 다른 프로젝트 설정 순서로 찾는다. 볼트를 못 찾거나 대장이 없으면 하네스 목록만 찍는다.

사용: python3 project_tools.py [프로젝트 폴더] [--vault <볼트 폴더>]
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from companion_skills import KNOWN, installed, lines  # noqa: E402

HEADERS = ("id", "종류", "상태", "확인")
READY = ("적용", "시험")
#: 이미 설치된 도구의 설명은 고르는 데만 쓴다 — 출처와 판은 설치할 도구만 끝까지 찍는다
WHAT_MAX = 160
SOURCE_MAX = 600
SKIP_DIRS = {"90 Private", "node_modules"}


def _vault_module():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vault-context.py")
    spec = importlib.util.spec_from_file_location("vault_context", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cells(line):
    """표 한 줄 → 칸 목록. 백틱 안의 `|` 와 `\\|` 는 칸을 나누지 않는다."""
    out, cur, code, i = [], "", False, 0
    body = line.strip().strip("|") if not line.strip().endswith("\\|") else line.strip()[1:]
    while i < len(body):
        ch = body[i]
        if ch == "\\" and body[i + 1:i + 2] == "|":
            cur, i = cur + "|", i + 2
            continue
        if ch == "`":
            code = not code
        if ch == "|" and not code:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
        i += 1
    return out + [cur.strip()]


def is_header(line):
    return line.lstrip().startswith("|") and set(HEADERS) <= set(cells(line))


def register_rows(text):
    """노트 글 → 도구 줄 목록(머리 이름 → 칸). 머리가 맞는 표가 여럿이면 모두 읽는다."""
    rows, head = [], None
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            head = None
        elif is_header(line):
            head = cells(line)
        elif head and not re.fullmatch(r"[\s|:-]+", line):
            row = dict(zip(head, cells(line)))
            if row.get("id", "").strip("` "):
                rows.append(row)
    return rows


def find_register(vault, named=None):
    """→ (노트 경로 또는 None, 머리가 맞는 노트들). 적힌 노트가 먼저다. 개인 폴더와 숨은 폴더는 열지 않는다."""
    if named:
        path = vault / named
        inside = os.path.realpath(path).startswith(os.path.realpath(vault) + os.sep)
        return (path if inside and named.replace("\\", "/").split("/", 1)[0] not in SKIP_DIRS and path.is_file() else None), []
    found = []
    for base, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS)
        for name in sorted(files):
            if name.endswith(".md"):
                path = Path(base) / name
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if "확인" in text and register_rows(text):
                    found.append((len(register_rows(text)), path))
    found.sort(key=lambda x: -x[0])
    return (found[0][1] if found else None), [p for _, p in found]


def kind_of(row):
    """→ (꼴, 이름) — 꼴은 skill · command · mcp · plugin. 설치할 수 있는 것이 아니면 None."""
    check = row.get("확인", "").strip("` ")
    m = re.match(r"(skill|command):\s*([\w.-]+)", check)
    if m:
        return m.group(1), m.group(2)
    kind = row.get("종류", "").strip().lower()
    name = row["id"].strip("` ")
    return ("mcp", name) if kind == "mcp" else ("plugin", name) if kind in ("플러그인", "plugin") else None


def _json(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def mcp_servers(project):
    """이 프로젝트에서 켜지는 MCP 서버들 → {이름: 주소나 명령}. 사용자 · 이 폴더(local) · 저장소의 `.mcp.json`."""
    user = _user_config()
    projects = user.get("projects") if isinstance(user.get("projects"), dict) else {}
    local = projects.get(os.path.abspath(project))
    out = {}
    for source in (user, local, _json(os.path.join(project, ".mcp.json"))):
        servers = source.get("mcpServers") if isinstance(source, dict) else None
        for name, spec in (servers if isinstance(servers, dict) else {}).items():
            out[name] = str(spec.get("url") or spec.get("command") or "") if isinstance(spec, dict) else ""
    return out


def _user_config():
    return _json(os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~"), ".claude.json"))


def _vault_elsewhere(vc):
    """이 PC 의 다른 프로젝트가 적어 둔 볼트 → (폴더, 그 프로젝트). 프로젝트마다 볼트 경로를 다시 적지 않게 한다."""
    projects = _user_config().get("projects")
    for other in sorted(projects if isinstance(projects, dict) else {}):
        for path in vc.as_list((vc.load_config(other) or {}).get("vault_paths")):
            folder = Path(os.path.expanduser(path))
            if folder.is_dir():
                return folder, other
    return None, ""


def present(kind, name, row, project, skills, servers):
    if kind == "skill":
        return name in skills
    if kind == "command":
        return bool(shutil.which(name)) or os.access(os.path.expanduser(f"~/.local/bin/{name}"), os.X_OK)
    if kind == "mcp":
        return name in servers or any(url.startswith("http") and url in _source(row) for url in servers.values())
    return any(call.startswith(name + ":") for call in skills.values())


def _source(row):
    return next((v for k, v in row.items() if k.startswith(("정본", "출처"))), "")


def _cut(text, limit):
    text = re.sub(r"\s+", " ", text)
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def area_counts(project):
    """→ [(영역, 맞은 파일 수, 선언했나)]. 선언했는데 0 이면 패턴이 틀렸거나 아직 없는 폴더다(`web/src` 는 아무것에도 맞지 않고 `web/src/**` 여야 한다).
    git 저장소가 아니면 수는 None."""
    from gate_areas import _matched, declared

    got = subprocess.run(["git", "-C", project, "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    own = declared(project)[0] or {}
    if got.returncode:
        return [(a, None, True) for a in own]
    hit = _matched(got.stdout.splitlines(), project)[0]
    return [(a, len(hit.get(a, ())), a in own) for a in dict.fromkeys([*own, *hit])]


def report(project, vault_arg=None):
    vc = _vault_module()
    cfg = vc.load_config(project) or {}
    borrowed = ""
    if vault_arg:
        vault, tried = (Path(vault_arg) if os.path.isdir(vault_arg) else None), [vault_arg]
    else:
        vault, tried = vc.pick_vault(cfg)
        if vault is None:
            vault, borrowed = _vault_elsewhere(vc)
    skills, servers = installed(project), mcp_servers(project)
    counts = area_counts(project)
    areas = [a for a, _, _ in counts]
    declared = vc.load_config(project, "companion_skills") or {}
    called = [ln for ln in lines(areas, project, declared) if ln.startswith("보조 스킬 —")]
    connected = set(re.findall(r"([\w.:-]+)\(", called[0])) if called else set()
    try:
        guide = (Path(project) / "CLAUDE.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        guide = ""

    shown = [f"{a} {'?' if n is None else n}개" + ("" if own else "(선언 없음 · 기본 경로)") for a, n, own in counts]
    out = ["프로젝트 영역과 맞는 파일 — " + (" · ".join(shown) or "없음") + " — 빠진 영역은 verify_areas 에 적어야 Gate B 가 켠다",
           "지금 Gate 가 부르는 것 — " + (called[0].partition("— ")[2] if called else "없음")]
    empty = [a for a, n, own in counts if own and n == 0]
    if empty:
        out.append("맞는 파일이 없는 선언 — " + ", ".join(empty) + " — 폴더는 `web/src/**` 처럼 적는다")
    if declared:
        out.append("companion_skills 에 적힌 영역 — " + ", ".join(declared) + " (적힌 영역은 기본 목록을 쓰지 않는다)")

    listed = set()
    if vault is None:
        out.append(f"도구 대장 — 볼트를 못 찾음(본 곳: {', '.join(tried) or '없음'}). `--vault <폴더>` 로 다시 돌린다")
    else:
        note, others = find_register(vault, cfg.get("tools_note") or None)
        if note is None:
            out.append(f"도구 대장 — {vault} 에 없음(" + (f"tools_note: {cfg['tools_note']}" if cfg.get("tools_note") else
                       "머리에 " + " · ".join(HEADERS) + " 칸이 있는 표를 찾았다") + ")")
        else:
            rows = register_rows(note.read_text(encoding="utf-8", errors="replace"))
            pick = [(r, kind_of(r)) for r in rows if r.get("상태", "").strip("` ") in READY and kind_of(r)]
            out.append(f"도구 대장 — {note} (설치할 수 있는 도구 {len(pick)}개 · 그 밖 {len(rows) - len(pick)}줄은 스크립트 · 설정 · 방침이거나 아직 준비되지 않음)"
                       + (f" · 볼트 경로는 {borrowed} 의 설정에서 가져옴" if borrowed else ""))
            if len(others) > 1:
                out.append("같은 꼴의 다른 노트 — " + ", ".join(str(p.relative_to(vault)) for p in others[1:]) + " (tools_note 로 고정할 수 있다)")
            for row, (kind, name) in pick:
                listed.add(name)
                here = present(kind, name, row, project, skills, servers)
                linked = skills.get(name, name) in connected or bool(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", guide))
                state = ("설치됨" if here else "설치 안 됨") + (" · 연결됨" if linked else "")
                place = f" · 자리 {row['자리']}" if row.get("자리") else ""
                trial = " · 시험 중" if row["상태"].strip("` ") == "시험" else ""
                out.append(f"- `{name}` [{kind} · {state}{place}{trial}] {_cut(row.get('무엇', ''), WHAT_MAX)}")
                if not here:
                    out.append(f"  출처: {_cut(_source(row), SOURCE_MAX) or '적히지 않음'} | 판: {_cut(row.get('판', ''), SOURCE_MAX) or '적히지 않음'}")

    more = [f"`{names[0]}`({home}, {when})" for names, home, when in KNOWN
            if (home == "common" or home in areas or not areas) and not any(n in skills or n in listed for n in names)]
    if more:
        out.append("하네스 목록에서 설치하지 않은 것 — " + ", ".join(more) + " — 출처와 설치 명령은 COMPANIONS.md")
    return out


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = list(sys.argv[1:] if argv is None else argv)
    vault = None
    if "--vault" in args:
        i = args.index("--vault")
        vault = os.path.expanduser(args[i + 1]) if i + 1 < len(args) else ""
        del args[i:i + 2]
    project = os.path.abspath(args[0] if args else os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    print("\n".join(report(project, vault)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
