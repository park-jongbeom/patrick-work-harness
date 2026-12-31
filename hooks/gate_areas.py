#!/usr/bin/env python3
"""계획의 변경 파일이 어느 작업 영역인지 고른다 — Gate B 계획 검증 Step 0 (GATE-B-VERIFY-1, 2026-12-18).

왜: Gate D 의 고정 점검표는 백엔드 모양이라, 기록이 남은 아카이브 183개에서 SQL 항목의 76% 가 「해당 없음」이었다.
Gate B 는 영역에 맞는 항목만 켠다(`skills/gate-b/CHECKLIST.md`). 영역을 모델이 짐작하면 React Native 의 `.tsx` 를
웹으로 읽는다 — 그래서 프로젝트가 영역과 경로를 선언하고(`/init`·`/harness-update`), 이 스크립트가 경로로 고른다.

읽는 것: Gate A 블록의 변경 파일 절(`gate_b_trigger.py` 와 같은 함수)과 `.claude/harness-answers.yml` 의 `verify_areas:` 블록
(`vault-context.py` 와 같은 해석기):

  verify_areas:
    backend: ["server/**", "api/**"]
    web:
      - "web/**"

마지막 줄 「보조 스킬 —」은 맞은 영역에 쓸 수 있는 설치된 외부 스킬이다(`companion_skills.py`, COMPANION-SKILL-1). 없으면 찍지 않는다.
Gate B 가 손으로 더한 영역은 `--add` 로 넘겨야 그 영역의 스킬이 나온다 — 웹·백엔드는 선언이 없으면 경로로 고르지 못한다.

모델이 그 줄을 블록에 옮기지 않으면 Gate C·D 가 스킬을 부르지 못한다. 그래서 블록을 쓴 뒤에 도는 `gate_b_trigger.py` 가
`fill_companions` 로 빠진 줄을 문서에 넣는다(COMPANION-LINE-1). 이 스크립트를 직접 돌리면 읽기만 한다.

맞춤은 fnmatch 다(`*` 가 `/` 도 넘는다). `**/` 로 시작하는 패턴은 최상위 파일에도 맞게 앞을 뗀 패턴으로 한 번 더 본다.
한 파일이 여러 영역에 맞으면 모두 고른다. 선언이 없거나 선언에 빠진 영역은 경로만으로 뜻이 분명한 것(DEFAULT_GLOBS)만 기본
경로로 보고 나머지는 미분류로 남긴다 — 백엔드·웹·배치·CLI·AI 는 경로로 가를 수 없다.

출력은 몇 줄이고 항상 exit 0 이다 — 판정기가 고장 나서 Gate 를 멈추면 안 된다.

점검표(27KB)에서 켜진 영역만 찍는 것은 `--checks` 다(CHECKS-PRINT-1, 2026-12-29). 통째로 읽으면 절반 넘게 이 계획과 상관없는 표가 대화가
끝날 때까지 문맥에 남는다. 찍지 않은 영역은 항목 제목만 알린다 — 경로가 보여 주지 못한 항목을 놓치지 않게.

세션 문서 머리에 `> **세션 ID**:` 줄이 없으면 맨 먼저 그것을 알린다(SESSION-ID-LINE-1, 2026-12-31). 가드 · 대시보드 · 원장은 그 줄로만 회차를
찾고, 없으면 막지도 알리지도 않고 지나간다 — 제품 프로젝트 넷 중 둘이 ID 를 표 칸에만 적어 원장 20줄이 모두 이름 없이 남았다. 이 스크립트는
계획을 문서에 쓴 바로 뒤에 매번 돌아서, 그 회차 안에 고칠 수 있다.

사용:
  python3 gate_areas.py [CURRENT_SESSION.md 경로] [--add 영역,영역]
  python3 gate_areas.py --checks <CHECKLIST.md 경로> common [영역 ...]
"""

import fnmatch
import importlib.util
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: `skills/gate-b/CHECKLIST.md` 의 영역 절 이름과 같다(엔진 린트가 대조한다).
AREAS = ("backend", "web", "mobile", "db", "deploy", "batch", "cli", "ai", "docs")
#: 점검표 항목 ID 의 머리글자 → 영역(엔진 린트가 대조한다). 공통 축 C 는 영역이 아니다.
ROW_AREAS = {"B": "backend", "W": "web", "M": "mobile", "D": "db", "I": "deploy", "J": "batch", "K": "cli", "L": "ai", "DOC": "docs"}
#: 선언이 없을 때만 쓰는, 경로만으로 뜻이 분명한 영역.
DEFAULT_GLOBS = {
    "docs": ("*.md", "docs/**"),
    "db": ("migrations/**", "**/migrations/**", "*.sql", "**/*.sql", "alembic/**", "prisma/schema.prisma"),
    "deploy": ("Dockerfile*", "**/Dockerfile*", "docker-compose*", ".github/workflows/**", "k8s/**", "helm/**",
               "terraform/**", "deploy/**", "*.service"),
    "mobile": ("android/**", "ios/**", "pubspec.yaml"),
}


def _vault_parser():
    """`vault-context.py` 의 블록 해석기 — 파일 이름에 하이픈이 있어 importlib 으로 읽는다."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vault-context.py")
    spec = importlib.util.spec_from_file_location("vault_context", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_config


def declared(project):
    """→ (영역 → 패턴 목록, 모르는 영역 이름들). 블록이 없으면 (None, [])."""
    cfg = _vault_parser()(project, "verify_areas")
    if not cfg:
        return None, []
    areas, unknown = {}, []
    for name, globs in cfg.items():
        if name not in AREAS:
            unknown.append(name)
            continue
        globs = globs if isinstance(globs, list) else [globs]
        areas[name] = tuple(g for g in globs if g)
    return areas, unknown


def matches(path, pattern):
    if fnmatch.fnmatchcase(path, pattern):
        return True
    return pattern.startswith("**/") and fnmatch.fnmatchcase(path, pattern[3:])


def classify(paths, areas):
    """→ (영역 → 맞은 파일들, 미분류 파일들). 영역 순서는 AREAS 순서."""
    hit, unmatched = {}, []
    for path in paths:
        found = [a for a in AREAS if any(matches(path, g) for g in areas.get(a, ()))]
        for a in found:
            hit.setdefault(a, []).append(path)
        if not found:
            unmatched.append(path)
    return {a: hit[a] for a in AREAS if a in hit}, unmatched


def changed_files(content):
    """세션 문서 → (변경 파일 목록, 변경 파일 절이 있었나)."""
    from gate_b_trigger import _normalized, listed_paths
    from session_dashboard_parsers import _find_section, _plan_block, _sections

    title, body = _find_section(_sections(_plan_block(content or "")), "files")
    return [_normalized(p) for p in listed_paths(body)], bool(title)


def _short(files, limit=2):
    head = ", ".join(files[:limit])
    return head + (f" 외 {len(files) - limit}" if len(files) > limit else "")


def _companions(areas, project, without=()):
    from companion_skills import lines

    own = _vault_parser()(project, "companion_skills") or {}
    unknown = [a for a in own if a not in ("common", *AREAS)]
    return lines(areas, project, own, without=without) + (
        ["companion_skills 의 모르는 영역 이름 — " + ", ".join(unknown)] if unknown else [])


def companions(areas, project):
    """맞은 영역의 보조 스킬 줄. 여기가 고장 나도 영역 줄은 그대로 나와야 해서 따로 감싼다."""
    try:
        return _companions(areas, project)
    except Exception as e:
        return [f"보조 스킬 확인 못 함 — {type(e).__name__}: {e}"]


def _matched(files, project):
    """변경 파일 → (맞은 영역 → 파일들, 미분류 파일들, 기준 이름, 기본 경로로 본 영역들, 모르는 영역 이름들)."""
    own, unknown = declared(project)
    if own is None:
        areas, source, fallback_areas = DEFAULT_GLOBS, "기본 경로", set()
    else:
        # 선언하지 않은 영역은 기본 경로로 본다 — 웹만 선언한 프로젝트에 나중에 생긴 마이그레이션이 미분류로 빠지지 않게
        fallback_areas = set(DEFAULT_GLOBS) - set(own)
        areas, source = {**{a: DEFAULT_GLOBS[a] for a in fallback_areas}, **own}, "선언"
    return (*classify(files, areas), source, fallback_areas, unknown)


def report(content, project, added=()):
    """세션 문서·프로젝트 폴더·손으로 더한 영역 → 출력 줄 목록."""
    files, has_section = changed_files(content)
    if not files:
        if not has_section:
            return ["판정 불가 — 세션 문서의 Gate A 블록에 변경 파일 절이 없음(계획을 문서에 쓴 뒤 다시 돌린다)"]
        return ["판정 불가 — 변경 파일 목록을 읽지 못함"]
    hit, unmatched, source, fallback_areas, unknown = _matched(files, project)
    lines = []
    if hit:
        fallback = [a for a in hit if a in fallback_areas]
        label = source + (" · 기본 경로: " + ", ".join(fallback) if fallback else "")
        lines.append("영역 — " + " · ".join(f"{a}: {_short(fs)}" for a, fs in hit.items()) + f" ({label})")
    else:
        lines.append(f"영역 — 없음 ({source})")
    if unmatched:
        lines.append(f"미분류 — {_short(unmatched, 5)} — 공통 축만 켠다. 영역을 더하면 이유 한 줄")
    if source == "기본 경로":
        lines.append("선언 없음 — /harness-update 로 .claude/harness-answers.yml 에 verify_areas 를 선언하면 웹·모바일·백엔드를 가른다")
    unknown += [a for a in added if a not in AREAS]
    if unknown:
        lines.append("모르는 영역 이름 — " + ", ".join(unknown) + " (쓸 수 있는 이름: " + ", ".join(AREAS) + ")")
    return lines + companions([a for a in AREAS if a in hit or a in added], project)


#: 블록에 이미 있는 보조 스킬 줄 — 줄 머리(목록 기호·굵게 표시 뒤)의 「보조 스킬 —」·「보조 스킬: 없음」. 옮겨 적은 오류 줄(「보조 스킬 확인 못 함」)과
#: 표 안에서 이 낱말을 말하는 것은 세지 않는다.
COMPANION_LINE = re.compile(r"^[ \t]*(?:[-*+][ \t]+)?(?:\*\*)?보조 스킬(?:\*\*)?[ \t]*(?:\([^)\n]*\)[ \t]*)?(?:[:：—–-]|없음)", re.MULTILINE)
TABLE_ROW = re.compile(r"^[ \t]*\|[^\n]*", re.MULTILINE)
AREA_SECTION = re.compile(r"^###[ \t]+검증 영역[^\n]*\n(.*?)(?=^###?[ \t]|\Z)", re.MULTILINE | re.DOTALL)
GATE_A_HEADING = re.compile(r"^##[ \t]+Gate A", re.MULTILINE)
CODE_FENCE = re.compile(r"^[ \t]*(?:```|~~~)", re.MULTILINE)
NAME = r"[\w.-]+(?::[\w.-]+)*"


def _named(prose, label):
    """「뺀 영역: 이름 — 이유 · 이름 — 이유 / 더한 영역: …」 에서 `label` 뒤의 이름들. 문장이나 이유 글 속의 이름은 읽지 않는다 —
    「없음. web 은 더하지 않음 — 이유」는 뺀 것이 없다는 글이다."""
    names = []
    for rest in re.findall(label + r"(?:\*\*)?[ \t]*[:：—–](?:\*\*)?(?=([^\n]*))", prose):
        rest = re.split(r"(?:뺀|더한) (?:영역|보조 스킬)", rest, maxsplit=1)[0]
        rest = re.sub(rf"`(?!{NAME}`)[^`]*`|\([^()]*\)", "", rest).replace("`", "")     # 코드 글자와 괄호 안의 쉼표에서 자르지 않게
        reasoned = False
        for piece in re.split(r"[·,/]", rest):
            name, *reason = re.split(r"[—–]|[:：]\s|\s-\s", piece, maxsplit=1)
            name = name.strip(" \t\r*")
            if re.fullmatch(NAME, name) and (reason or not reasoned):
                names.append(name)
            reasoned = reasoned or bool(reason)
    return names


def _missing_companions(text, project):
    """세션 문서 → (넣을 자리, 넣을 글, 넣은 줄들). 넣을 것이 없으면 None."""
    from fresh_review import CHECKS_SECTION, checks, verify_block

    block = verify_block(text)
    ids = [p for row in checks(text) for p in re.findall(r"(?<![A-Za-z])([A-Z]+)\d", row.get("ID", ""))]
    prose = TABLE_ROW.sub("", block)
    if not CHECKS_SECTION.search(block) or not ids or COMPANION_LINE.search(prose):
        return None
    on = set(_matched(changed_files(text)[0], project)[0]) | set(_named(prose, "더한 영역"))
    on = on - set(_named(prose, "뺀 영역")) | {ROW_AREAS.get(p) for p in ids}
    added = _companions([a for a in AREAS if a in on], project, _named(prose, "뺀 보조 스킬"))
    if not any(COMPANION_LINE.match(ln) for ln in added):
        return None
    start, eol = text.rfind(block), "\r\n" if "\r\n" in block else "\n"
    # 변경 파일은 첫 Gate A 에서, 블록은 마지막 Gate B 에서 읽는다 — 짝이 아닐 수 있으면 엉뚱한 곳을 고치지 않는다
    if len(GATE_A_HEADING.findall(text[:start])) > 1 or len(CODE_FENCE.findall(text[:start])) % 2:
        raise ValueError("어느 Gate B 블록에 넣을지 정하지 못함(앞에 Gate A 가 둘 이상이거나 코드 펜스 안) — 직접 옮겨 적는다")
    items = "".join(f"- {ln}{eol}" for ln in added)
    section = AREA_SECTION.search(block)
    if not section:
        return start + re.search(r"^###[ \t]", block, re.MULTILINE).start(), f"### 검증 영역{eol}{items}{eol}", added
    written = section.group(1).rstrip()
    if not written:
        return start + section.start(1), items, added
    return start + section.start(1) + len(written), eol + items[:-len(eol)], added


def fill_companions(path, project):
    """Gate B 블록에서 빠진 「보조 스킬 —」 줄을 `CURRENT_SESSION.md` 에 넣는다 → 넣은 줄 목록(넣지 않았으면 빈 목록).

    왜: Gate C·D 는 화면이 아니라 블록의 줄을 읽어 외부 스킬을 부른다. 모델이 옮겨 적게 했더니 한 제품 프로젝트의 41회차 중 37회차에서
    빠졌고, 그 줄이 필요한 14회차에서 스킬을 한 번도 부르지 않았다(COMPANION-LINE-1, 2026-12-24).

    영역은 경로로 맞은 것과 「더한 영역」에서 「뺀 영역」을 빼고 켜진 항목의 영역을 더한 것이다. 줄이 이미 있으면 낡았어도 손대지 않는다. 더하기만 하고, 새 파일로 바꾸지 않고 제자리에서 쓴다 —
    이 문서 끝에 출력을 이어 붙이는 명령(`>>`·`tee -a`)이 파일을 열고 있을 수 있다. 읽은 뒤 문서가 바뀌었거나 다 쓰지 못하면 원래
    글로 두고 오류를 올린다. 아카이브는 고치지 않는다."""
    if os.path.basename(path) != "CURRENT_SESSION.md":
        return []
    with open(path, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8")
    found = _missing_companions(text, project)
    if not found:
        return []
    at, new, added = found
    at = len(text[:at].encode("utf-8"))
    tail = new.encode("utf-8") + raw[at:]
    with open(path, "r+b", buffering=0) as f:
        if f.read() != raw:
            raise OSError("읽은 뒤 문서가 바뀌었다")
        try:
            f.seek(at)
            if f.write(tail) != len(tail):
                raise OSError("문서를 다 쓰지 못했다")
        except BaseException:
            f.seek(0)
            left = raw
            while left:
                left = left[f.write(left):]
            f.truncate(len(raw))
            raise
    return added


CHECK_SECTION = re.compile(r"^## (\w+) —", re.MULTILINE)
CHECK_ROW = re.compile(r"^\| *([A-Z]+\d+) *\| *([^|\n]+?) *\|", re.MULTILINE)


def checks(text, names):
    """점검표 글과 영역 이름들 → 찍을 글. `common` 이 있으면 쓰는 법(머리글)과 찍지 않은 영역의 항목 제목도 함께 낸다 — 뒤에 영역 하나만
    더 찍을 때 되풀이하지 않게."""
    starts = [(m.group(1), m.start()) for m in CHECK_SECTION.finditer(text)]
    if not starts:
        raise ValueError("영역 절(`## 이름 —`)이 없음")
    ends = [at for _, at in starts[1:]] + [len(text)]
    sections = {name: text[at:end].strip() for (name, at), end in zip(starts, ends)}
    out = [text[:starts[0][1]].strip()] if "common" in names else []
    out += [body for name, body in sections.items() if name in names]
    unknown = [n for n in names if n not in sections]
    if unknown:
        out.append("모르는 영역 이름 — " + ", ".join(unknown) + " (쓸 수 있는 이름: " + ", ".join(sections) + ")")
    left = [f"- {name}: " + " · ".join(f"{i} {title}" for i, title in CHECK_ROW.findall(body))
            for name, body in sections.items() if name not in names]
    if left and "common" in names:
        out.append("찍지 않은 영역의 항목 — 이 계획에 맞는 것이 있으면 그 영역을 더하고 `--checks <점검표> <영역>` 으로 찍는다\n" + "\n".join(left))
    return "\n\n".join(out)


def print_checks(argv):
    path = argv[0] if argv else ""
    try:
        with open(path, encoding="utf-8") as f:
            print(checks(f.read(), [n for n in re.split(r"[\s,]+", " ".join(argv[1:])) if n] or ["common"]))
    except (OSError, ValueError) as e:
        print(f"점검표를 찍지 못함 — {type(e).__name__}: {e} — 파일을 직접 읽는다")
    return 0


def unnamed(content):
    """세션 문서 머리에 훅이 읽는 세션 ID 줄이 없으면 알릴 줄 목록 — 읽는 식은 대시보드의 것이다."""
    from session_dashboard_parsers import parse_current_session

    if parse_current_session(content)["session_id"]:
        return []
    return ["먼저 고칠 것 — 세션 문서 머리에 `> **세션 ID**: <이 회차의 ID>` 줄이 없다(표 칸의 ID 는 읽지 않는다). 가드 · 대시보드 · 세션 원장이 이 회차를 "
            "찾지 못한다. `> **현재 상태**:` 줄 위에 넣고 이어서 한다"]


def _args(argv):
    """→ (세션 문서 경로, 더한 영역들). `--add` 뒤에 온 것은 모두 영역 이름이다."""
    at = next((i for i, a in enumerate(argv) if a.split("=")[0] == "--add"), len(argv))
    return argv[0] if at else "", [n for n in re.split(r"[\s,=]+", " ".join(argv[at:]))[1:] if n]


def main(argv=None):
    if {"-h", "--help"} & set(sys.argv[1:] if argv is None else argv):      # 사용법을 물은 것은 고장이 아니다
        print(__doc__[__doc__.index("사용:"):].strip())
        return 0
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--checks"]:
        return print_checks(argv[1:])
    given, added = _args(argv)
    project = os.environ.get("CLAUDE_PROJECT_DIR") or "."
    path = given or os.path.join(project, "CURRENT_SESSION.md")
    try:
        with open(path, encoding="utf-8") as f:
            content = f.read()
        if not os.environ.get("CLAUDE_PROJECT_DIR"):
            project = os.path.dirname(os.path.abspath(path))
        lines = unnamed(content) + report(content, project, added)
    except OSError:
        lines = [f"판정 불가 — 읽지 못함: {path}"]
    except Exception as e:          # 고장을 「영역 없음」과 구별해 남긴다
        lines = [f"판정 불가 — {type(e).__name__}: {e}"]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
