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

맞춤은 fnmatch 다(`*` 가 `/` 도 넘는다). `**/` 로 시작하는 패턴은 최상위 파일에도 맞게 앞을 뗀 패턴으로 한 번 더 본다.
한 파일이 여러 영역에 맞으면 모두 고른다. 선언이 없거나 선언에 빠진 영역은 경로만으로 뜻이 분명한 것(DEFAULT_GLOBS)만 기본
경로로 보고 나머지는 미분류로 남긴다 — 백엔드·웹·배치·CLI·AI 는 경로로 가를 수 없다.

출력은 몇 줄이고 항상 exit 0 이다 — 판정기가 고장 나서 Gate 를 멈추면 안 된다.

사용:
  python3 gate_areas.py [CURRENT_SESSION.md 경로] [--add 영역,영역]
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


def companions(areas, project):
    """맞은 영역의 보조 스킬 줄. 여기가 고장 나도 영역 줄은 그대로 나와야 해서 따로 감싼다."""
    try:
        from companion_skills import lines
        own = _vault_parser()(project, "companion_skills") or {}
        unknown = [a for a in own if a not in ("common", *AREAS)]
        return lines(areas, project, own) + (
            ["companion_skills 의 모르는 영역 이름 — " + ", ".join(unknown)] if unknown else [])
    except Exception as e:
        return [f"보조 스킬 확인 못 함 — {type(e).__name__}: {e}"]


def report(content, project, added=()):
    """세션 문서·프로젝트 폴더·손으로 더한 영역 → 출력 줄 목록."""
    files, has_section = changed_files(content)
    if not files:
        if not has_section:
            return ["판정 불가 — 세션 문서의 Gate A 블록에 변경 파일 절이 없음(계획을 문서에 쓴 뒤 다시 돌린다)"]
        return ["판정 불가 — 변경 파일 목록을 읽지 못함"]
    own, unknown = declared(project)
    if own is None:
        areas, source, fallback_areas = DEFAULT_GLOBS, "기본 경로", set()
    else:
        # 선언하지 않은 영역은 기본 경로로 본다 — 웹만 선언한 프로젝트에 나중에 생긴 마이그레이션이 미분류로 빠지지 않게
        fallback_areas = set(DEFAULT_GLOBS) - set(own)
        areas, source = {**{a: DEFAULT_GLOBS[a] for a in fallback_areas}, **own}, "선언"
    hit, unmatched = classify(files, areas)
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


def _args(argv):
    """→ (세션 문서 경로, 더한 영역들). `--add` 뒤에 온 것은 모두 영역 이름이다."""
    at = next((i for i, a in enumerate(argv) if a.split("=")[0] == "--add"), len(argv))
    return argv[0] if at else "", [n for n in re.split(r"[\s,=]+", " ".join(argv[at:]))[1:] if n]


def main(argv=None):
    given, added = _args(sys.argv[1:] if argv is None else argv)
    project = os.environ.get("CLAUDE_PROJECT_DIR") or "."
    path = given or os.path.join(project, "CURRENT_SESSION.md")
    try:
        with open(path, encoding="utf-8") as f:
            content = f.read()
        if not os.environ.get("CLAUDE_PROJECT_DIR"):
            project = os.path.dirname(os.path.abspath(path))
        lines = report(content, project, added)
    except OSError:
        lines = [f"판정 불가 — 읽지 못함: {path}"]
    except Exception as e:          # 고장을 「영역 없음」과 구별해 남긴다
        lines = [f"판정 불가 — {type(e).__name__}: {e}"]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
