#!/usr/bin/env python3
"""자율 레인 범위 가드 — 자율 레인 세션이 계획 범위를 벗어나면 사람에게 넘긴다 (S7, 2026-10-22).

자율 레인은 사람 정지 없이 구현·검증한다(gate-a §0-Lane). 그 대신 범위를 이 훅이 결정적으로 지킨다.

켜지는 조건: 대화 기록에서 마지막 gate-a 뒤에 사용자가 「자율 레인 승인」을 썼을 때
(`gate_transcript.autonomous_approved`). 그 밖에는 아무것도 하지 않는다 — 검토 레인의 작업을
막지 않는다.

두 시점을 본다.
  ① 쓰기 전 (PreToolUse Edit|Write|MultiEdit|NotebookEdit): 대상이 보호 경로면 `ask`.
     PostToolUse 는 되돌리지 못하므로 쓰기 전에 묻는다.
  ② Gate E 진입 (PreToolUse Skill gate-e · UserPromptExpansion /gate-e): 기준 커밋부터의 실제
     변경(커밋 + 작업 트리 + 새 파일, 이름 바꾸기는 양쪽 경로)을 계획과 대조한다. 하나라도 어기면
     거부하고 `continue: false` 로 세션을 멈춘다. Bash 로 쓴 변경은 ①에 안 보이므로 여기서 잡는다.
     기준 커밋보다 먼저 있던 추적 안 된 파일은 이 작업의 변경이 아니라 빼고 표시 한 줄로 알린다(LANE-UNTRACKED-1).

극성: 다른 가드와 달리 **fail-closed** 다. 승인은 있는데 레인 판정을 못 읽거나, git·설정을 확인할 수
없으면 막는다. 해제 카운터(몇 번 뒤 통과)는 두지 않는다 — 안전 승격이 세 번 뒤 조용히 풀리면 안 된다.
예외 하나 — 레인이 꺼진 프로젝트(LANE-OFF-PASS-1, 2026-12-27): 계획이 자율이라고 하지 않고, `HEAD` 에 커밋된 설정에서
레인이 꺼진 것을 읽어 확인했으면 검토 레인으로 보고 알림 한 줄과 함께 지나간다. 읽지 못했거나 값이 이상하면 전처럼 막는다.

새 형식 계획(레인 판정에 `멈춤 트리거` 라벨, LANE-LOOP-1-a 2026-11-23)은 자율 레인을 「목표 Phase 까지 반복」으로
돌리는 계획이다. 이때는 멈춤 범주 경로(`STOP_PROTECTED`·설정의 `protected_paths`)와 계획 밖 파일만 막고, 기존 시험
변경·`FLAG_PROTECTED`·파일 수·줄 상한·여러 최상위 모듈은 막지 않고 「표시」로 알린다. 옛 형식은 지금처럼 모두 막는다
— 프로젝트는 옛 스킬 사본을 돈다. Gate 절차가 채우는 문서(`LAYER2_DOCS`)를 계획에 없이 고친 것은 두 형식 모두 표시만 한다.

설정은 기준 커밋의 `.claude/harness-answers.yml` 에서 읽는다(`git show`). 실행 중인 세션이 작업
트리에서 자기 정책을 풀지 못하게 하려는 것이다. 위 예외만 `HEAD` 를 본다 — 레인 블록이 없는 계획에는 기준 커밋이 없다. 키·기본값·근거 → skills/SKILL_DETAIL.md §Lane Routing.
"""

import ast
import fnmatch
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = os.path.abspath(
    os.environ.get("LANE_SCOPE_GUARD_BASE") or os.environ.get("CLAUDE_PROJECT_DIR") or "."
)

#: 기본 보호 경로. `/` 가 없으면 파일 이름에, 있으면 저장소 경로에 맞춘다(SKILL_DETAIL §Lane Routing).
#: 멈춤 범주 — 새 형식 계획에서도 막는다: 스키마·마이그레이션, 비밀, 세션이 자기 절차·정책을 바꾸는 길.
STOP_PROTECTED = (
    "*/migrations/*", "*/migrate/*", "*/alembic/*", "*.sql", "schema.prisma",
    ".env*",
    "/.claude/*", "/.husky/*", "/.git/hooks/*",
)
#: 표시 범주 — 새 형식 계획에서는 막지 않고 알린다(옛 형식에서는 막는다).
FLAG_PROTECTED = (
    # 의존성 매니페스트·잠금 파일
    "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "requirements*.txt",
    "pyproject.toml", "poetry.lock", "Pipfile", "Pipfile.lock", "setup.py", "setup.cfg",
    "go.mod", "go.sum", "Cargo.toml", "Cargo.lock", "Gemfile", "Gemfile.lock",
    "composer.json", "composer.lock", "pom.xml", "build.gradle", "build.gradle.kts", "*.csproj",
    # 인증·보안 코드
    "*/auth/*", "*/security/*",
    # CI
    "/.github/*", "/.gitlab-ci.yml", "Jenkinsfile", "/.circleci/*",
)
DEFAULT_PROTECTED = STOP_PROTECTED + FLAG_PROTECTED
#: Gate 절차가 스스로 쓰는 문서 — 계획에 없어도 된다. 저장소 맨 위 이름만 맞춘다.
#: `FEATURE_SPEC.md`·`DOC_INDEX.md` 는 `/init` Layer 2 — Gate A 가 채우는 기능 명세와 Gate 마다 고치는 상태표다
#: (LANE-SPECDOC-1: 계획에 안 적은 세션이 Gate E 에서 「계획 밖 파일」로 멈췄다).
SESSION_DOCS = ("CURRENT_SESSION.md", "SESSION_INDEX.md", "session-dashboard.html", "FEATURE_SPEC.md", "DOC_INDEX.md")
#: Gate C·D 절차가 채우는 나머지 `/init` Layer 2 문서(맨 위 이름만) — 계획에 없이 고쳐도 멈추지 않고 표시한다(LANE-LAYER2-1).
#: 왜: 2026-12-16 Gate D 절차대로 `DECISION_LOG.md` 에 결정을 덧붙인 세션이 Gate E 에서 「계획 밖 파일」로 멈췄다.
#: SESSION_DOCS 에 넣지 않는다 — 검토 카드의 파일 목록에서도 사라져, 모델이 혼자 쓴 결정을 사람이 못 본다.
LAYER2_DOCS = ("API_SPEC.md", "TEST_PLAN.md", "ERROR_HANDLING.md", "DECISION_LOG.md")
DOC_PATH_KEYS = ("archive_path", "worklog_path", "learning_path", "process_evolution_path",
                 "error_topics_path", "master_plan_file", "detail_plan_file", "single_plan_file")
#: 키가 없을 때의 기본 경로. 옛 프로젝트에는 은퇴한 집계 훅이 남긴 기록이 있다.
#: 빠뜨리면 하네스가 스스로 쓴 기록이 「계획 밖 파일」로 잡힌다(S8c 실사용에서 발견).
#: 교훈 폴더는 gate-e 가 검토 카드 뒤에 쓰는 기본 자리다 — 빠지면 교훈을 쓴 사이클마다 반복이 멈춘다(SEC-FIX-2).
DOC_PATH_DEFAULTS = {"learning_path": "plans/learning", "process_evolution_path": "plans/process_evolution",
                     "error_topics_path": "docs/rules/error_topics"}
#: max_cycles — 목표 Phase 까지 반복할 때 사이클 상한(LANE-LOOP-1-b, `lane_card.py next` 가 읽는다).
LIMIT_DEFAULTS = {"max_files": 5, "max_lines": 200, "hard_max_lines": 400, "max_cycles": 10}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


class Unverifiable(Exception):
    """확인할 수 없음 — fail-closed 로 막는다."""


def git(*args):
    proc = subprocess.run(["git", "-C", BASE_DIR, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, proc.stdout


def _scalar(value):
    return value.split(" #", 1)[0].strip().strip("'\"")


LANE_KEY = re.compile(r"^autonomous_lane:[ \t]*(?:#[^\n]*)?\n((?:[ \t]+[^\n]*\n?|[ \t]*\n)*)", re.M)


def lane_settings(text):
    """`autonomous_lane:` 블록 → dict. 블록이 없으면 enabled=False. 숫자가 틀리면 Unverifiable."""
    out = dict(LIMIT_DEFAULTS, enabled=False, protected_paths=[])
    # 키 줄 뒤의 주석(`autonomous_lane:  # 설명`)도 정상 YAML 이다 — 못 읽으면 레인이 꺼진 것으로 보인다
    m = LANE_KEY.search(text or "")
    if not m:
        return out
    key = None
    for line in m.group(1).splitlines():
        item = re.match(r"^\s+-\s+(.+)$", line)
        if item and key == "protected_paths":
            out["protected_paths"].append(_scalar(item.group(1)))
            continue
        kv = re.match(r"^\s+([\w-]+):\s*(.*)$", line)
        if not kv:
            continue
        key, value = kv.group(1), _scalar(kv.group(2))
        if key == "enabled":
            out["enabled"] = value.lower() == "true"
        elif key in LIMIT_DEFAULTS:
            if not value.isdigit():
                raise Unverifiable(f"autonomous_lane.{key} 가 숫자가 아님: {value}")
            out[key] = int(value)
        elif key == "protected_paths" and value.startswith("["):
            out["protected_paths"] += [_scalar(v) for v in value.strip("[]").split(",") if v.strip()]
    return out


def repo_relpath(path):
    """저장소 상대 경로(`/` 구분). 저장소 밖이면 None.

    윈도에서 저장소와 다른 드라이브의 경로는 `os.path.relpath` 가 ValueError 를 낸다 — 저장소 밖이다.
    그 오류로 훅이 죽으면 쓰기 전 검사가 비차단 오류로 끝나 쓰기가 그냥 지나간다(LANE-DRIVE-1).
    """
    try:
        rel = os.path.relpath(os.path.abspath(os.path.join(BASE_DIR, path)), BASE_DIR)
    except ValueError:
        return None
    return None if rel.startswith("..") else rel.replace(os.sep, "/")


def doc_paths(text):
    """harness-answers.yml 의 문서 경로들(저장소 상대). 저장소 밖 경로는 버린다."""
    out = []
    for key in DOC_PATH_KEYS:
        m = re.search(rf"^{key}:\s*(.+)$", text or "", re.M)
        value = _scalar(m.group(1)) if m else DOC_PATH_DEFAULTS.get(key, "")
        if not value or value.startswith("<"):
            continue
        if os.path.isabs(value):
            value = repo_relpath(value)
            if value is None:
                continue
        out.append(value.strip("/"))
    return out


def is_protected(path, patterns):
    name = path.rsplit("/", 1)[-1]
    for pat in patterns:
        if "/" in pat:
            full = pat if pat.startswith(("/", "*")) else "*/" + pat
            if fnmatch.fnmatch("/" + path, full):
                return True
        elif fnmatch.fnmatch(name, pat):
            return True
    return False


def existed_at(base, path):
    return git("cat-file", "-e", f"{base}:{path}")[0] == 0


def preexisting_untracked(base):
    """기준 커밋보다 먼저 있던 추적 안 된 파일 → {git 표기 경로: 실제 경로} (LANE-UNTRACKED-1, 2026-12-08).

    왜: 2026-11-25 노트북 프로젝트가 자율 레인을 처음 쓸 때, 작업 전부터 있던 zip 4개가 「계획 밖 파일」로 Gate E 를
    멈췄다 — 추적 안 된 파일은 언제 생겼든 모두 새 파일로 세었다.
    파일 시각(내용 수정·메타데이터 변경·만든 시각 중 가장 늦은 것)이 기준 커밋의 커밋 시각보다 이를 때만 넣는다. 압축 풀기·
    `cp -p` 는 내용 수정 시각을 옛것으로 두지만 메타데이터 변경 시각(리눅스·맥)과 만든 시각(윈도 `st_ctime`)은 지금이다.
    기준 커밋 시각을 못 읽거나 지금보다 늦으면(시계 어긋남) 비운다 — fail-closed. 키는 `report_facts.changed_files` 와
    같은 git 표기(`core.quotePath=false` — 한글 이름은 그대로, 따옴표·역슬래시·제어 문자가 든 이름만 감싼다)라 그대로
    맞대고, 감싼 이름은 시각을 읽을 때만 푼다(QUOTEPATH-1).
    """
    rc, out = git("show", "-s", "--format=%ct", base)
    if rc != 0 or not out.strip().isdigit() or int(out.strip()) > time.time():
        return {}
    cutoff = int(out.strip())
    rc, listing = git("-c", "core.quotePath=false", "ls-files", "--others", "--exclude-standard")
    if rc != 0:
        return {}
    old = {}
    for shown in filter(None, (p.strip() for p in listing.splitlines())):
        try:
            real = ast.literal_eval("b" + shown).decode("utf-8") if shown.startswith('"') else shown
            st = os.stat(os.path.join(BASE_DIR, real))
        except (ValueError, SyntaxError, UnicodeDecodeError, OSError):
            continue
        if max(st.st_mtime, st.st_ctime, getattr(st, "st_birthtime", 0)) < cutoff:
            old[shown] = real
    return old


def read_session():
    try:
        with open(os.path.join(BASE_DIR, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def read_plan():
    from session_dashboard_parsers import parse_lane_decision

    return parse_lane_decision(read_session())


def gate_d_recorded(content):
    """Gate D 블록에 `self-debug N회`·`FIX-B N건` 표지가 있는가 — 자율 레인도 Gate D 는 생략하지 않는다.

    대화 기록이 아니라 세션 문서로 본다. 대화 기록은 현재 턴의 최신 줄이 늦게 쓰일 수 있고, 일괄로 C→D→E 를
    한 턴에 돌면 바로 그 경우다. 표지는 error-topics 가드도 읽으므로 빠지면 그쪽도 조용히 꺼진다.
    """
    from session_dashboard_parsers import gate_d_recorded as recorded

    return recorded(content)


def answers_at(base):
    rc, text = git("show", f"{base}:.claude/harness-answers.yml")
    return text if rc == 0 else ""


def says_off(text):
    """설정 글이 레인을 끈다고 분명히 말하는가 — 켜는 줄이 없거나 값이 모두 `false` 일 때만.

    `lane_settings` 는 `true` 가 아닌 값(`ture`·`yes`)과 읽지 못한 꼴(한 줄 `{enabled: true}`)도 꺼짐으로 돌려주므로,
    그것만으로는 켜려던 프로젝트를 꺼졌다고 읽는다. 숫자 칸이 틀리면 `lane_settings` 가 Unverifiable 을 낸다.
    """
    lane_settings(text)
    live = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#")) + "\n"
    blocks = LANE_KEY.findall(live)
    if len(blocks) != len(re.findall(r"auto\w*_lane", live, re.I)):     # 한 줄 꼴·키 오타
        return False
    lines = [line for block in blocks for line in block.splitlines() if "enabled" in line.split(" #", 1)[0].lower()]
    values = [re.match(r"^\s+enabled:\s*(.*)$", line) for line in lines]
    return all(v and _scalar(v.group(1)).lower() == "false" for v in values)


def committed_lane_off():
    """`HEAD` 에 커밋된 설정에서 레인이 꺼져 있으면 까닭 한 줄, 아니면(확인하지 못한 것 포함) 빈 글.

    `answers_at` 은 읽기 실패와 파일 없음을 똑같이 빈 글로 돌려주므로 여기서는 차례로 가린다.
    """
    if git("rev-parse", "--git-dir")[0] != 0:
        here = os.path.realpath(BASE_DIR)
        while not os.path.lexists(os.path.join(here, ".git")):
            up = os.path.dirname(here)
            if up == here:
                return "git 저장소가 아니라 커밋된 설정이 없다"
            here = up
        return ""       # `.git` 은 있는데 git 이 읽지 못한다
    if git("rev-parse", "--verify", "-q", "HEAD")[0] != 0:
        rc, commits = git("rev-list", "--all", "-n", "1")
        return "커밋이 없어 커밋된 설정도 없다" if rc == 0 and not commits.strip() else ""
    rc, prefix = git("rev-parse", "--show-prefix")
    if rc != 0:
        return ""
    # 저장소 하위 폴더에서 연 프로젝트는 설정을 그 폴더에 둘 수 있다 — 어느 쪽이든 켜져 있으면 꺼짐이 아니다
    for path in {".claude/harness-answers.yml", prefix.strip() + ".claude/harness-answers.yml"}:
        rc, listed = git("ls-tree", "--full-tree", "HEAD", path)
        if rc != 0:
            return ""
        if not listed.strip():
            continue
        if not listed.startswith("100"):    # 심볼릭 링크는 내용 대신 가리키는 경로가 읽힌다
            return ""
        rc, text = git("show", f"HEAD:{path}")
        if rc != 0 or not says_off(text):
            return ""
    return "커밋된 .claude/harness-answers.yml 에 autonomous_lane.enabled: true 가 없다"


def lane_off(plan):
    """레인이 꺼진 프로젝트의 검토 레인 작업이면 까닭 한 줄, 아니면 빈 글(전처럼 막는다). LANE-OFF-PASS-1.

    왜: 2026-12-23 레인이 꺼진 프로젝트에서 사용자가 「Gate A 승인. 자율레인 승인한다」고 한 뒤, 구현과 검증을 마친 대화가
    Gate E 앞에서 멈췄다. `plan["lane"]` 은 다른 칸이 틀린 자율 계획에도 「검토」라 쓰지 않고 이유 글을 본다.
    """
    review = r"레인 값이 자율이 아님: 검토(?:\s*[(（—–-].*)?"
    if not any(r == "레인 판정 블록 없음" or re.fullmatch(review, r, re.S) for r in plan["reasons"]):
        return ""
    # 제목 단계나 띄어쓰기가 틀려 「블록 없음」이 된 자율 계획
    if re.search(r"^[ \t]*(?:[-*][ \t]+)?\**레인\**[ \t]*[:：][ \t*]*자율|^#+[ \t]*레인[ \t]*판정.*자율", read_session(), re.M):
        return ""
    try:
        return committed_lane_off()
    except Exception:   # 예상 못 한 실패도 막는 쪽
        return ""


def scope_check(plan):
    """Gate E 진입 전 대조. 반환: (위반 목록, 표시 목록, 요약 한 줄).

    새 형식 계획(`split`)은 멈춤 범주·설정 보호 경로·계획 밖 파일만 위반이고, 나머지 검사는 표시로 돌린다.
    옛 형식은 모든 검사가 위반이다.
    """
    from report_facts import category, changed_files, changed_lines

    if plan["lane"] != "자율":
        return ["레인 판정을 자율로 읽지 못함 — " + "; ".join(plan["reasons"])], [], ""
    base = plan["base_commit"]
    if git("rev-parse", "--git-dir")[0] != 0:
        raise Unverifiable("git 저장소가 아님")
    if git("cat-file", "-e", f"{base}^{{commit}}")[0] != 0:
        return [f"기준 커밋 {base} 이 저장소에 없음"], [], ""
    if git("merge-base", "--is-ancestor", base, "HEAD")[0] != 0:
        return [f"기준 커밋 {base} 이 HEAD 의 조상이 아님 — 이력이 다시 쓰였다"], [], ""
    answers = answers_at(base)
    cfg = lane_settings(answers)
    if not cfg["enabled"]:
        return [f"기준 커밋 {base} 의 .claude/harness-answers.yml 에 autonomous_lane.enabled: true 가 없음"], [], ""
    split = bool(plan.get("split"))
    stop_paths = STOP_PROTECTED + tuple(cfg["protected_paths"])
    exempt = list(SESSION_DOCS) + doc_paths(answers)
    planned = {p.lstrip("./") if p.startswith("./") else p for p in plan["files"]}

    try:
        changes = changed_files(BASE_DIR, base, both_sides=True)
        lines = changed_lines(BASE_DIR, base)
    except Exception as e:
        raise Unverifiable(f"변경 목록을 못 읽음: {e}")
    old = preexisting_untracked(base)

    problems, flags, counted, modules, total_lines, left_out, layer2 = [], [], set(), set(), 0, [], []
    soft = flags if split else problems     # 새 형식에서 막지 않고 알리는 검사
    for status, path in changes:
        if any(path == d or path.startswith(d + "/") for d in exempt):
            continue
        if path in old:                      # 작업 전부터 있던 추적 안 된 파일 — 옛 형식에서도 표시만
            left_out.append(old[path])
            continue
        # 있던 문서를 고친 것만 — 절차는 이 문서를 지우거나 새로 만들지 않는다
        if status == "M" and path in LAYER2_DOCS and path not in planned and not is_protected(path, stop_paths):
            layer2.append(path)
            continue
        is_test = category(path) == "tests"
        if is_protected(path, stop_paths):
            problems.append(f"{'멈춤 범주' if split else '보호'} 경로 변경: {path}")
        elif is_protected(path, FLAG_PROTECTED):
            soft.append(f"{'표시 범주' if split else '보호'} 경로 변경: {path}")
        if is_test and status != "A" and existed_at(base, path):
            soft.append(f"기존 시험 변경: {path}")
        if path not in planned:
            problems.append(f"계획 밖 파일: {path}")
        total_lines += lines.get(path, 0)
        if not (is_test and status == "A"):
            counted.add(path)
        if not is_test:
            modules.add(path.split("/", 1)[0] if "/" in path else "(루트)")
    if len(counted) > cfg["max_files"]:
        soft.append(f"파일 {len(counted)}개 — 한도 {cfg['max_files']}개(새 시험 제외)")
    if total_lines > cfg["hard_max_lines"]:
        soft.append(f"변경 {total_lines}줄 — 상한 {cfg['hard_max_lines']}줄")
    if len(modules) > 1:
        soft.append(f"최상위 모듈 {len(modules)}개: {', '.join(sorted(modules))}")
    if left_out:
        more = f" 외 {len(left_out) - 3}개" if len(left_out) > 3 else ""
        flags.append(f"작업 전부터 있던 추적 안 된 파일 {len(left_out)}개 — 대조에서 뺌: {', '.join(left_out[:3])}{more}")
    if layer2:
        flags.append(f"계획 밖 Layer 2 문서 {len(layer2)}개 — Gate 절차가 쓰는 문서라 통과: {', '.join(layer2)}")
    summary = (f"파일 {len(counted)}/{cfg['max_files']}, 줄 {total_lines}/{cfg['hard_max_lines']}, "
               f"기준 커밋 {base}")
    return problems, flags, summary


def stop_reason(problems):
    # 머리의 「[레인]」은 사용 보고서가 이 거부의 주인을 찾는 꼬리표다 — JSON 거부는 명령 없이 글로만 남는다(REPORT-JSON-DENY-1)
    return ("[레인] 자율 레인 범위를 벗어나 Gate E 기록을 멈춥니다 — 사람 확인이 필요합니다.\n"
            + "\n".join(f"  - {p}" for p in problems)
            + "\n  변경을 계획 범위로 되돌린 뒤 다시 /gate-e 를 부르거나, 새 /gate-a 로 검토 레인 계획을 세우세요.")


def send_back(event, reason):
    """절차 누락 — 세션을 멈추지 않고 되돌려 보낸다."""
    if event == "UserPromptExpansion":
        out = {"decision": "block", "reason": reason}
    else:
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                      "permissionDecisionReason": reason}}
    print(json.dumps(out, ensure_ascii=False))
    return 0


def on_gate_e(event):
    plan = read_plan()
    d_missing = "Gate D 기록 없음 — CURRENT_SESSION.md 에 `## Gate D` 블록과 `self-debug N회`·`FIX-B N건` 표지가 없다"
    has_d = gate_d_recorded(read_session())
    off = lane_off(plan)
    if off:
        note = "이 프로젝트는 자율 레인이 꺼져 있어 검토 레인으로 봅니다"
        if not has_d:
            return send_back(event, f"[레인] {d_missing}. {note}. 먼저 /gate-d 로 시험을 돌리고 결과를 기록한 뒤 "
                                    f"/gate-e 를 다시 부르세요.")
        print(json.dumps({"systemMessage": f"[레인] {note} — {off}"}, ensure_ascii=False))
        return 0
    flags = []
    try:
        problems, flags, summary = scope_check(plan)
    except Unverifiable as e:
        problems, summary = [f"확인 불가 — {e}"], ""
    except Exception as e:  # 예상 못 한 실패도 막는 쪽
        problems, summary = [f"확인 불가 — {type(e).__name__}: {e}"], ""
    if not problems and has_d:
        shown = f" · 표시 {len(flags)}건: " + "; ".join(flags) if flags else ""
        print(json.dumps({"systemMessage": f"[레인] 자율 레인 범위 확인 통과 ({summary}){shown}"},
                         ensure_ascii=False))
        return 0
    if not problems:
        # 범위는 지켰고 Gate D 만 건너뛴 경우
        return send_back(event, f"[레인] {d_missing}. 자율 레인도 Gate D 는 생략하지 않는다 — 먼저 /gate-d 로 시험을 "
                                f"돌리고 결과를 기록한 뒤 /gate-e 를 다시 부르세요.")
    if not has_d:
        problems = problems + [d_missing]
    reason = stop_reason(problems)
    if event == "UserPromptExpansion":
        out = {"decision": "block", "reason": reason}
    else:
        out = {"continue": False, "stopReason": reason, "hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": reason}}
    print(json.dumps(out, ensure_ascii=False))
    return 0


def on_edit(tool_input):
    target = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not target:
        return 0
    rel = repo_relpath(target)
    if rel is None:
        return 0
    plan = read_plan()
    base = plan["base_commit"] or "HEAD"
    try:
        extra = lane_settings(answers_at(base))["protected_paths"]
    except Unverifiable:
        extra = []
    from report_facts import category

    # 새 형식으로 자율이 읽힌 계획만 좁게 묻는다 — 못 읽으면 옛 범위로 넓게 묻는다
    split = plan["lane"] == "자율" and plan.get("split")
    why = ""
    if is_protected(rel, (STOP_PROTECTED if split else DEFAULT_PROTECTED) + tuple(extra)):
        why = "멈춤 범주 경로를" if split else "보호 경로를"
    elif not split and category(rel) == "tests" and existed_at(base, rel):
        why = "기준 커밋에 있던 시험을"
    if not why:
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "ask",
        "permissionDecisionReason": (
            f"[레인] 자율 레인에서 {why} 고치려 합니다: {rel}. 자율 레인은 이 경로를 바꾸지 않습니다 — "
            f"정말 필요하면 허용하되, Gate E 에서 범위 위반으로 멈추고 검토 레인으로 넘어갑니다."),
    }}, ensure_ascii=False))
    return 0


def main():
    try:
        payload = json.load(sys.stdin.buffer)  # 글자로 읽으면 한국어 윈도는 cp949
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    event = payload.get("hook_event_name", "")
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}
    if event == "UserPromptExpansion":
        target = "gate-e" if str(payload.get("command_name", "")).split(":")[-1].lstrip("/") == "gate-e" else ""
    elif event == "PreToolUse" and tool == "Skill":
        target = "gate-e" if str(tool_input.get("skill", "")).split(":")[-1] == "gate-e" else ""
    elif event == "PreToolUse" and tool in EDIT_TOOLS:
        target = "edit"
    else:
        return 0
    if not target:
        return 0

    from gate_transcript import autonomous_approved

    if not autonomous_approved(payload.get("transcript_path")):
        return 0
    return on_gate_e(event) if target == "gate-e" else on_edit(tool_input)


if __name__ == "__main__":
    sys.exit(main())
