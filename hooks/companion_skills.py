#!/usr/bin/env python3
"""설치된 외부 스킬 가운데 계획의 영역에 맞는 것을 고른다 — `gate_areas.py` 가 「보조 스킬 —」 한 줄로 찍는다 (COMPANION-SKILL-1, 2026-12-21).

왜: 점검표에 「문서 행은 문서 검증 스킬이 있으면 그걸로 돌린다」고 적어 두었지만 Gate D 는 점검표가 아니라 세션 문서를 읽어,
문서 행을 켠 회차 6개에서 그 스킬을 한 번도 부르지 않았다. Gate B 블록에 이 줄이 있어야 Gate C·D 가 스킬을 부른다. 모델이 옮겨 적지
않은 줄은 `gate_b_trigger.py` 가 블록에 넣는다(COMPANION-LINE-1 — 한 제품 프로젝트의 41회차 중 37회차에서 빠졌다).
설치하지 않은 스킬은 말하지 않는다 — 권하는 줄이 매 회차 나오면 읽지 않게 된다.

`KNOWN` 의 출처·설치법·고른 이유는 `skills/gate-b/COMPANIONS.md` 에 있다(엔진 린트 규칙 51 이 둘을 맞댄다).
프로젝트는 `.claude/harness-answers.yml` 에 영역별로 바꿔 적는다 — 적은 영역은 기본 목록 대신 그 목록을 쓰고, `[]` 면 부르지 않는다:

  companion_skills:
    docs: ["our-doc-check"]
    mobile: ["flutter-rules(Gate C 화면 코드)"]
    web: []

부르는 때는 출력과 같은 꼴로 이름 뒤에 적는다. 적지 않으면 `KNOWN` 의 때, 그것도 없으면 Gate D 에서 그 영역의 행을 돌리기 전이다.

찾는 곳: 사용자(`~/.claude/skills`)·프로젝트(`.claude/skills`) 스킬 폴더와, 켜져 있는 플러그인. 부르는 이름은 폴더 이름이고
(머리말의 `name` 이 아니다) 플러그인의 것은 `플러그인:스킬` 이다 — 2026-12-21 Claude Code 2.1.328 의 노출 목록으로 확인했다.
"""

import json
import os
import re

#: (같은 일을 하는 스킬 이름들 — 먼저 찾은 하나만, 영역, 부르는 때). 행 ID 는 `skills/gate-b/CHECKLIST.md` 의 것이다.
KNOWN = (
    (("systematic-debugging", "diagnosing-bugs"), "common", "Gate D 2-B 진전 없음"),
    (("react-best-practices", "vercel-react-best-practices"), "web", "Gate C React·Next.js 코드"),
    (("web-design-guidelines",), "web", "Gate D W5"),
    (("webapp-testing",), "web", "Gate D W1·W2"),
    (("supabase-postgres-best-practices",), "db", "Gate C PostgreSQL 스키마·질의"),
    (("gha-security-review",), "deploy", "Gate D I4"),
    (("doc-verification",), "docs", "Gate D DOC1·DOC3"),
)


def _json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:        # Windows 편집기·PowerShell 이 BOM 을 붙인다
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _same(path):
    return os.path.normcase(os.path.realpath(path))


def _head(folder):
    """스킬 폴더의 SKILL.md 머리말 글. 스킬 폴더가 아니거나 모델이 부를 수 없으면(`disable-model-invocation: true`) None."""
    try:
        with open(os.path.join(folder, "SKILL.md"), encoding="utf-8-sig", errors="replace") as f:
            text = f.read(8192)
    except OSError:
        return None
    head = text.split("\n---", 1)[0] if text.startswith("---") else ""
    return None if re.search(r"^disable-model-invocation:\s*[\"']?true\b", head, re.M | re.I) else head


def _skills_in(base):
    """폴더 아래의 스킬 이름들 — 이때 부르는 이름은 폴더 이름이다."""
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    return [n for n in names if _head(os.path.join(base, n)) is not None]


def _plugin_skills(root, entry):
    """플러그인이 내놓는 스킬 이름들. `entry` 는 그것을 설치한 마켓플레이스의 항목.

    2.1.328 의 실제 노출 목록에 맞춘 규칙: `skills/` 아래 전부에 매니페스트·항목의 `skills` 가 더해진다. 플러그인이 마켓플레이스
    저장소 그 자체(`source: "./"`)이고 항목에 목록이 있으면 그 목록만이다(한 저장소를 여러 플러그인이 나눠 쓰는 꼴).
    목록이 스킬 폴더를 바로 가리키면 이름은 머리말의 `name` 이다.
    """
    def listed(data):
        got = data.get("skills")
        return [p for p in (got if isinstance(got, list) else [got]) if isinstance(p, str)]

    whole_repo = entry.get("source") in (".", "./") and listed(entry)
    names = [] if whole_repo else _skills_in(os.path.join(root, "skills"))
    for path in listed(entry) + ([] if whole_repo else listed(_json(os.path.join(root, ".claude-plugin", "plugin.json")))):
        folder = os.path.normpath(os.path.join(root, path))
        if not os.path.isfile(os.path.join(folder, "SKILL.md")):
            names += _skills_in(folder)
            continue
        head = _head(folder)
        if head is not None:
            own = re.search(r"^name:\s*[\"']?([^\s\"']+)", head, re.M)
            names.append(own.group(1) if own else os.path.basename(folder))
    return names


def _market_entry(config_dir, key):
    plugin, _, market = key.partition("@")
    place = _json(os.path.join(config_dir, "plugins", "known_marketplaces.json")).get(market)
    where = place.get("installLocation") if isinstance(place, dict) else None
    entries = _json(os.path.join(where, ".claude-plugin", "marketplace.json")).get("plugins") if isinstance(where, str) else None
    return next((e for e in entries if isinstance(e, dict) and e.get("name") == plugin), {}) if isinstance(entries, list) else {}


def installed(project, config_dir=None):
    """→ {스킬 이름: Skill 도구에 넘길 이름}. 같은 이름이 둘이면 플러그인보다 스킬 폴더의 것. 플러그인의 것은 `플러그인:스킬` 로도 찾는다."""
    config_dir = config_dir or os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    local = os.path.join(project, ".claude")
    found, enabled = {}, {}
    for path in (os.path.join(config_dir, "settings.json"), os.path.join(local, "settings.json"),
                 os.path.join(local, "settings.local.json")):
        plugins = _json(path).get("enabledPlugins")
        enabled.update(plugins if isinstance(plugins, dict) else {})
    records = _json(os.path.join(config_dir, "plugins", "installed_plugins.json")).get("plugins")
    for key, places in sorted((records if isinstance(records, dict) else {}).items()):
        if enabled.get(key) is not True:
            continue
        for place in places if isinstance(places, list) else ():
            if not isinstance(place, dict) or not isinstance(place.get("installPath"), str):
                continue
            home = place.get("projectPath")
            if home and _same(home) != _same(project):
                continue
            for name in _plugin_skills(place["installPath"], _market_entry(config_dir, key)):
                call = f"{key.partition('@')[0]}:{name}"
                found[name] = found[call] = call
    for base in (os.path.join(config_dir, "skills"), os.path.join(local, "skills")):
        found.update({name: name for name in _skills_in(base)})
    return found


def _when(name, area):
    """프로젝트가 때를 적지 않은 스킬의 부르는 때. 다른 영역에 적힌 스킬이면 원래 영역의 행 ID 는 켜질 일이 없어 쓰지 않는다."""
    bare = name.rsplit(":", 1)[-1]
    for names, home, when in KNOWN:
        if bare in names and (home == area or not re.search(r"\b[A-Z]+\d", when)):
            return when
    return f"Gate D {area}"


def lines(areas, project, declared=None, config_dir=None, without=()):
    """맞은 영역 이름들 → 출력 줄 목록(찍을 것이 없으면 빈 목록). `declared` 는 `companion_skills:` 블록, `without` 은 뺄 스킬 이름들
    (플러그인의 것은 `플러그인:스킬` 과 스킬 이름 어느 쪽으로 적어도 뺀다)."""
    have, declared = installed(project, config_dir), declared or {}

    def out_of(name):
        return name in without or name.rsplit(":", 1)[-1] in without

    picked, missing, odd = [], [], []
    for area in ("common", *areas):
        if area in declared:
            names = declared[area] if isinstance(declared[area], list) else [declared[area]]
            for written in filter(None, names):
                name, _, when = (part.strip() for part in written.partition("("))
                if out_of(name) or out_of(have.get(name, name)):
                    continue
                when = when.removesuffix(")").strip()
                if when and not re.match(r"Gate [CD]\b", when):
                    odd.append(written)
                    when = ""
                picked.append(f"{have.get(name, name)}({when or _when(name, area)})")
                if name not in have:
                    missing.append(name)
            continue
        for names, home, when in KNOWN:
            call = next((have[n] for n in names if n in have), None)
            if home == area and call and not out_of(call):
                picked.append(f"{call}({when})")
    out = ["보조 스킬 — " + ", ".join(dict.fromkeys(picked))] if picked else []
    if missing:
        out.append("설치 폴더에서 못 찾은 보조 스킬 — " + ", ".join(dict.fromkeys(missing)) + " (스킬 목록에 있으면 그대로 부른다)")
    if odd:
        out.append("companion_skills 의 부르는 때를 못 읽음 — " + ", ".join(odd) + " (「이름(Gate C …)」·「이름(Gate D …)」 만)")
    return out
