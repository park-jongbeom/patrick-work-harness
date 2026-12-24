#!/usr/bin/env python3
"""
error_topics 적재 강제 — Claude Code Stop Hook.

harness_runtime_charter §4: "기계가 막을 수 있는 것은 기계에 맡긴다"

배경 (HARNESS-STALE-GUARD-2, 2026-05-22):
  error_topics 적재가 순수 markdown 가이드라인(error-log/gate-e SKILL Step 0)에
  의존 → 모델 자율 판단으로 일상적 누락. 확정 사례: FIX-B-SPOTLESS-3(2026-05-22
  CI 빌드 블로커)가 어느 error_topics/*.md 에도 미적재.
  본 훅이 응답 종료 시점에 "오류 흔적이 있는 ✅E 완료 세션인데 작업 코드 저장소
  error_topics 에 해당 세션 ID 가 미등장"인 drift 를 탐지해 차단한다.

프로토콜 (Claude Code Stop Hook):
  - 입력: stdin JSON — { session_id, ... }
  - 차단: stderr 메시지 + exit 2 (Claude 가 종료를 멈추고 계속 작업)
  - 허용: exit 0

차단 조건 (3중 AND):
  (1) CURRENT_SESSION.md 현재 상태가 ✅E (완료 세션만 검사 — 진행 중 오탐 방지)
  (2) 오류 흔적 존재:
        세션 ID 가 "FIX-B" prefix OR
        CURRENT_SESSION/SESSION_INDEX 본문에 "self-debug N회"(N≥1) OR
        "FIX-B N건"(N≥1). 앞으로 할 일(「다음 행동」 칸 · next_action 줄)에 적힌 것은 세지 않는다
  (3) 작업 코드 저장소 error_topics/*.md 에 세션 ID 를 제목에 단 항목도, 세션 ID 가 든
      「재발」 줄을 단 기존 항목도 없거나, 있어도 필수 칸(적용 조건·근거)이 비어 있음
      (HARNESS-LESSON-1 · 재발 줄 #8)
한 번 되묻는다(LESSON-GUARD-NONE-1, 2026-12-24): 다시 봐도 적을 교훈이 없으면 CURRENT_SESSION.md 에
「오류 기록: 다시 봐도 없음(세션 ID) — 이유」 한 줄로 답하고 지나간다. 그 줄의 꼴은 막는 글에만 있다 — 되묻기 전에
「대상 없음」이라고 한 11회차 중 9회차가 되물으니 교훈을 적었다. 판정(`lesson_gap`)과 묻는 글(`ask_text`)은
세션 원장(`session_ledger.py`)도 쓴다 — 한 응답에서 회차를 이으면 이 훅이 돌 자리가 없다.

방어 원칙 (fail-open): 파일 부재·파싱 실패·예외·코드 저장소 부재는
  무조건 exit 0 (오탐 차단 금지).
무한 루프 방지: 세션별 연속 차단 횟수를 사용자 전용 폴더(`~/.claude/harness-state`, state_dir())의 파일에 기록, MAX 초과 시 exit 0.
"""

import glob
import json
import os
import re
import sys
import tempfile

# Windows(cp949) 콘솔에서 차단 메시지가 깨지지 않게 stderr 를 UTF-8 로 고정.
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import yaml
    _YAML_AVAILABLE = True
except ImportError:
    _YAML_AVAILABLE = False

# 정본 절대경로 — R-4-2-b: 3단 우선순위 (① custom env[테스트] → ② CLAUDE_PROJECT_DIR 파생 → ③ 절대경로 폴백)
_proj = os.environ.get("CLAUDE_PROJECT_DIR")
BASE_DIR = (
    os.environ.get("ERROR_TOPICS_GUARD_BASE")
    or (_proj if _proj else None)
    or os.environ.get("CLAUDE_PROJECT_DIR", ".")
)
# 코드 저장소 루트 — R-4-2-b: 3단 우선순위 (CLAUDE_PROJECT_DIR 부모 파생)
REPO_ROOT = (
    os.environ.get("ERROR_TOPICS_GUARD_REPO_ROOT")
    or (str(os.path.dirname(_proj)) if _proj else None)
    or os.environ.get("HARNESS_ROOT_DIR", ".")
)

CURRENT_SESSION = os.path.join(BASE_DIR, "CURRENT_SESSION.md")
SESSION_INDEX = os.path.join(BASE_DIR, "SESSION_INDEX.md")

# 연속 차단 한도 (무한 루프 방지)
MAX_BLOCKS = 3

# 항목이 「적재됨」으로 인정받으려면 채워져 있어야 하는 칸 (gate-e Step 3 형식).
# 세션 ID 문자열만 보던 때는 제목 한 줄짜리 항목도 통과했다 — 근거 없는 교훈은
# 다음 Gate A 조회에서 쓸 수 없으므로 칸을 본다 (HARNESS-LESSON-1, 2026-10-21).
REQUIRED_FIELDS = ("적용 조건", "근거")

# 앞으로 할 일을 적는 자리 — 여기 적힌 「FIX-B N건」은 이번 회차의 오류가 아니다. 앞 회차가 남긴 할 일을 오류 흔적으로 읽어
# 오류가 없던 두 회차가 세 번씩 막혔다(LESSON-GUARD-NONE-1).
NEXT_STEP_CELL = re.compile(r"^\|\s*다음 행동\s*\|.*$", re.MULTILINE)
NEXT_ACTION_LINE = re.compile(r"\s*next_action\s*:")

# 되물은 뒤의 답 — 「오류 기록: 다시 봐도 없음(세션 ID) — 이유」. 굵은 글씨·코드 표시는 어디에 있어도 읽는다.
_MARK = r"[*_` \t]*"
NO_LESSON_LINE = re.compile(
    r"오류 기록" + _MARK + r"[:：]" + _MARK + r"다시 봐도 없음" + _MARK + r"\(" + _MARK + r"([^()\n]+?)" + _MARK + r"\)"
    + _MARK + r"[—–:-]" + _MARK + r"(\S[^\n]*)")


def _find_answers_yml():
    """harness-answers.yml 경로 탐색 (BASE_DIR → CLAUDE_PROJECT_DIR → cwd)."""
    candidates = [
        os.path.join(BASE_DIR, ".claude", "harness-answers.yml"),
        os.path.join(os.getcwd(), ".claude", "harness-answers.yml"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def _load_answers():
    """harness-answers.yml 로드. 없거나 실패하면 {} (fail-open)."""
    path = _find_answers_yml()
    if not path:
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        if _YAML_AVAILABLE:
            data = yaml.safe_load(text)
            # 최상위가 목록·문자열이면 .get() 이 호출부에서 터진다 — fail-open 유지
            return data if isinstance(data, dict) else {}
        data = _simple_parse_code_repos(text)
        m = re.search(r"^error_topics_path\s*:\s*[\"']?([^\"'#\n]+?)[\"']?\s*(?:#.*)?$",
                      text, re.MULTILINE)
        if m:
            data["error_topics_path"] = m.group(1).strip()
        return data
    except Exception:
        return {}


def _load_code_repos():
    """harness-answers.yml → code_repos 로드. 미설정/실패 시 빈 리스트(fail-open)."""
    # 테스트 우선 env 오버라이드 지원
    env_override = os.environ.get("ERROR_TOPICS_CODE_REPOS")
    if env_override:
        return [r.strip() for r in env_override.split(",") if r.strip()]
    repos = _load_answers().get("code_repos") or []
    return [str(r) for r in repos if r]


def _load_topics_dir():
    """harness-answers.yml → error_topics_path (BASE_DIR 기준 상대 또는 절대).

    설정돼 있으면 code_repos·저장소 행 없이도 이 한 곳을 검사한다.
    미설정이면 None.
    """
    env_override = os.environ.get("ERROR_TOPICS_PATH")
    value = env_override or _load_answers().get("error_topics_path")
    if not value:
        return None
    return os.path.join(BASE_DIR, str(value))


def _simple_parse_code_repos(text):
    """PyYAML 미설치 대비 간이 파서 — code_repos 리스트만 추출."""
    result = []
    in_section = False
    for line in text.splitlines():
        if re.match(r"^code_repos\s*:", line):
            in_section = True
            continue
        if in_section:
            if re.match(r"^\S", line) and not line.strip().startswith("-"):
                break
            m = re.match(r"^\s+-\s+[\"']?(.+?)[\"']?\s*$", line)
            if m:
                result.append(m.group(1).strip())
    return {"code_repos": result}


def allow():
    """응답 종료 허용 — exit 0."""
    sys.exit(0)


def block(reason):
    """응답 종료 차단 — stderr + exit 2."""
    print(reason, file=sys.stderr)
    sys.exit(2)


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return None


def current_session_id_and_done(cur_text):
    """
    CURRENT_SESSION.md 에서 (세션 ID, ✅E 여부) 추출.
    gate-e-sync-guard.py 와 동일 패턴.
    형식: "> **세션 ID**: <ID>" + "> **현재 상태**: ✅E ..." 또는 대시보드 "현재 Gate".
    """
    m_id = re.search(r"\*\*세션 ID\*\*:\s*([A-Za-z0-9][\w\-]*)", cur_text)
    sid = m_id.group(1) if m_id else None
    # ✅E 여부: "현재 상태" 라인 또는 대시보드 "현재 Gate" 셀에 ✅E 등장
    # 값의 굵게·코드 표시는 있어도 없어도 읽는다 — 헤더를 `**✅E 완료**` 로 쓰면 「진행 중」으로 보고 검사를 조용히
    # 건너뛰었다(#5 와 같은 부류, 2026-11-17).
    done = bool(re.search(r"현재 상태\*\*:\s*(?:\*\*|`)?\s*✅\s*E", cur_text)) or bool(
        re.search(r"현재 Gate\s*\|\s*(?:\*\*|`)?\s*✅\s*E", cur_text)
    )
    return sid, done


def bare_name(session_id):
    """날짜로 시작하는 세션 ID(`2026-12-24_ROLE-1`)에서 날짜를 뗀 이름 — gate-e-sync-guard.py 와 같은 규칙."""
    return re.sub(r"^\d{4}-\d{2}-\d{2}_(?=.)", "", session_id or "")


def names_session(session_id, line):
    """이 줄(교훈 제목 · 재발 줄)이 이 회차의 이름을 담는가.

    앞뒤에 글자 · 숫자 · 밑줄 · 하이픈이 붙으면 다른 이름이다(`ROLE-10` 은 `ROLE-1` 이 아니다). 영문으로 끝나는 이름 뒤의 한글은
    조사로 보고 받는다(`ROLE-1의`). 한글로 끝나는 이름은 조사와 가를 수 없어 받지 않는다(`로그인화면` 은 `로그인` 이 아니다).
    날짜로 시작하지 않는 이름은 날짜가 앞에 붙은 꼴도 받는다. 날짜로 시작하는 이름은 날짜를 뗀 꼴도 받되, 앞선 날의 같은
    이름과 섞이지 않게 그 줄의 `[YYYY-MM-DD]` 가 회차의 날짜와 같거나 뒤일 때만 받는다.
    """
    def found(name, before=""):
        after = r"A-Za-z0-9_" if name[-1].isascii() else r"\w"
        return re.search(r"(?<![\w\-])" + before + re.escape(name) + r"(?![" + after + r"\-])", line)

    bare = bare_name(session_id)
    if bare == session_id:
        return bool(found(session_id, before=r"(?:\d{4}-\d{2}-\d{2}_)?"))
    if found(session_id):
        return True
    day = re.search(r"\[(\d{4}-\d{2}-\d{2})\]", line)
    return bool(day and day.group(1) >= session_id[:10] and found(bare))


def has_error_trace(session_id, *texts):
    """
    오류 흔적 판정:
      (a) 세션 ID 가 (날짜를 떼고) "FIX-B" 로 시작 OR
      (b) 본문에 "self-debug N회"(N≥1) OR "FIX-B N건"(N≥1)
    "self-debug 0" / "FIX-B/DEP 0" / "FIX-B 0건" 은 흔적 아님.
    """
    if bare_name(session_id).upper().startswith("FIX-B"):
        return True
    blob = "\n".join(t for t in texts if t)
    # self-debug N회/N (N≥1)
    for m in re.finditer(r"self-debug\s*(\d+)", blob):
        if int(m.group(1)) >= 1:
            return True
    # FIX-B N건 (N≥1) — "FIX-B/DEP 0" 은 매칭 안 됨 (숫자 앞에 "건" 또는 공백+숫자)
    for m in re.finditer(r"FIX-B\s*(\d+)\s*건", blob):
        if int(m.group(1)) >= 1:
            return True
    return False


def strip_history(line):
    """priority_note/next_action 메가라인에서 현재 세션 세그먼트(head)만 반환.

    '이전:'·'직전:' 마커 이후는 과거 세션 이력 → 현재 세션 오류 흔적 판정에서 제외.
    HARNESS-ERRTOPICS-SCOPE-2: SCOPE-1의 라인 단위 스코핑이 다세션을 한 줄에 담은
    메가라인(priority_note/next_action)에서 무력화 → head 절단으로 현재 세션 부분만 본다.
    """
    m = re.search(r"이전:|직전:", line)
    return line[: m.start()] if m else line


def detect_code_repos(cur_text):
    """
    CURRENT_SESSION.md '| 저장소 | ... |' 행에서 코드 저장소 토큰 추출.
    harness-answers.yml → code_repos 설정 기준으로 필터링.
    설정 없거나 문서 전용(plans 등)만 있으면 빈 리스트 → 검사 제외(fail-open).
    """
    code_repos = _load_code_repos()
    if not code_repos:
        return []
    m = re.search(r"\|\s*저장소\s*\|\s*([^\|]+)\|", cur_text)
    if not m:
        return []
    repos_field = m.group(1)
    return [r for r in code_repos if r in repos_field]


def topics_dirs(repos, custom_dir):
    """검사할 error_topics 디렉토리 목록. error_topics_path 가 있으면 그것만."""
    if custom_dir:
        return [custom_dir]
    return [os.path.join(REPO_ROOT, r, "docs", "rules", "error_topics")
            for r in repos]


def _section(lines, i):
    """i 번째 줄(제목)부터 같은 수준 이상의 다음 제목 직전까지."""
    level = len(re.match(r"^(#{1,6})", lines[i]).group(1))
    end = len(lines)
    for j in range(i + 1, len(lines)):
        m2 = re.match(r"^(#{1,6})\s", lines[j])
        if m2 and len(m2.group(1)) <= level:
            end = j
            break
    return "\n".join(lines[i:end])


def _recur_patterns():
    """(재발 줄, 교훈 제목) 규칙 — 사용 요약이 재발을 셀 때 쓰는 것을 그대로 쓴다. 못 가져오면 None."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from harness_report import LESSON_HEADING, RECUR_LINE
        return RECUR_LINE, LESSON_HEADING
    except Exception:
        return None


def entry_sections(session_id, dirs):
    """이 세션의 항목 섹션들 — (경로, 섹션 본문) 목록.

    제목 줄에 세션 ID 가 있는 섹션, 그리고 세션 ID 가 든 `- **재발**: [날짜] …` 줄의 바로 위 날짜 제목 섹션.
    gate-e 는 같은 원인이면 새 항목 대신 기존 항목에 재발 줄을 달라고 한다 — 제목만 보던 때는 그 세션을 막아
    같은 교훈을 한 번 더 적게 했다(#8, 2026-11-25). 재발 규칙을 못 가져오면 제목만 본다.
    섹션은 그 제목부터 같은 수준 이상의 다음 제목 직전까지다.
    """
    patterns = False  # 재발 줄을 처음 만날 때 가져온다
    sections = []
    for topics_dir in dirs:
        for path in sorted(glob.glob(os.path.join(topics_dir, "*.md"))):
            text = read_text(path)
            if not text or bare_name(session_id) not in text:
                continue
            lines = text.splitlines()
            starts = set()
            for i, line in enumerate(lines):
                m = re.match(r"^(#{1,6})\s+(.*)$", line)
                if m:
                    if names_session(session_id, m.group(2)):
                        starts.add(i)
                    continue
                if "**재발**" not in line or not names_session(session_id, line):
                    continue
                if patterns is False:
                    patterns = _recur_patterns()
                if patterns and patterns[0].match(line):
                    head = next((k for k in range(i - 1, -1, -1) if patterns[1].match(lines[k])), None)
                    if head is not None:
                        starts.add(head)
            sections += [(path, _section(lines, i)) for i in sorted(starts)]
    return sections


def missing_fields(section_text):
    """REQUIRED_FIELDS 중 값이 비어 있거나 없는 칸."""
    missing = []
    for field in REQUIRED_FIELDS:
        m = re.search(r"\*\*%s\*\*\s*[:：]\s*(\S.*)?$" % re.escape(field),
                      section_text, re.MULTILINE)
        if not m or not (m.group(1) or "").strip():
            missing.append(field)
    return missing


def logged_status(session_id, dirs):
    """('ok', None) | ('incomplete', 누락 칸 목록) | ('absent', None).

    이 세션의 항목(제목 또는 재발 줄 — entry_sections) 중 필수 칸이 모두 찬 것이 하나라도 있으면 ok.
    """
    sections = entry_sections(session_id, dirs)
    if not sections:
        return "absent", None
    best = None
    for _, body in sections:
        miss = missing_fields(body)
        if not miss:
            return "ok", None
        if best is None or len(miss) < len(best):
            best = miss
    return "incomplete", best


def answered_none(session_id, cur_text):
    """되물은 뒤 「다시 봐도 없음 — 이유」로 답했나. 이름이 이 회차이고 이유가 있을 때만 — 안내 글을 그대로 둔 줄은 답이 아니다."""
    for m in NO_LESSON_LINE.finditer(cur_text):
        reason = m.group(2).strip("*_`<> \t.")
        if m.group(1) in (session_id, bare_name(session_id)) and re.search(r"\w", reason) and reason != "이유":
            return True
    return False


def lesson_gap(cur_text, idx_text):
    """이 회차에 교훈이 빠졌나 — (판정, 세션 ID, 교훈 폴더들, 빈 칸들).

    판정: None(물을 것 없음) · "unknown"(오류 흔적은 있으나 검사 위치를 모름) · "absent"(기록 없음) · "incomplete"(필수 칸이 빔).
    끝난 회차인지는 부르는 쪽이 본다 — 세션 원장은 ✅E 로 바꾸기 전에 부른다.
    """
    sid, _ = current_session_id_and_done(cur_text)
    # 날짜뿐인 머리 줄은 이름이 아니다 — 그날의 아무 항목이나 이 회차의 것으로 치게 된다
    if not sid or re.fullmatch(r"\d{4}-\d{2}-\d{2}", sid):
        return None, None, [], None
    # idx_text(SESSION_INDEX.md)는 전체 세션 이력을 담으므로, 현재 세션 ID 가
    # 포함된 라인으로 한정한다. 전역 스캔 시 직전 완료 세션들의 "self-debug N회"
    # 가 현재 세션 것으로 오인되어 오탐 차단된다 (HARNESS-ERRTOPICS-SCOPE-1).
    # 단, priority_note 는 현재 세션 + "이전:" 과거 이력을 한 줄에
    # 담은 메가라인이라 라인 한정이 무력화된다. strip_history 로 현재 세션 head
    # 만 남기고, head 에 sid 가 있는 라인만 채택한다 (HARNESS-ERRTOPICS-SCOPE-2).
    idx_sid_lines = "\n".join(
        seg
        for ln in idx_text.splitlines()
        if not NEXT_ACTION_LINE.match(ln)
        for seg in (strip_history(ln),)
        if sid in seg
    )
    if not has_error_trace(sid, NEXT_STEP_CELL.sub("", cur_text), idx_sid_lines):
        return None, sid, [], None
    # 검사 위치: error_topics_path 가 우선, 없으면 code_repos 기준
    custom_dir = _load_topics_dir()
    repos = [] if custom_dir else detect_code_repos(cur_text)
    if not custom_dir and not repos:
        return "unknown", sid, [], None
    dirs = topics_dirs(repos, custom_dir)
    status, missing = logged_status(sid, dirs)
    if status == "ok" or (status == "absent" and answered_none(sid, cur_text)):
        return None, sid, dirs, None
    return status, sid, dirs, missing


def ask_text(status, sid, dirs, missing):
    """빠진 것과 할 일 — 이 훅과 세션 원장이 같은 글로 묻는다. 횟수와 자동 해제는 이 훅만 붙인다."""
    repo_hint = " · ".join(dirs)
    if status == "incomplete":
        fields = " · ".join(f"**{f}**" for f in missing)
        return (
            f"  세션 '{sid}' 항목(제목 또는 재발 줄)은 있으나 {fields} 칸이 없거나 비어 있습니다.\n"
            f"  조치: 그 항목에 gate-e Step 3 형식대로 채우세요 — 적용 조건은 다음\n"
            f"    Gate A 가 이 교훈을 꺼낼 상황(「~할 때」), 근거는 세션 ID·명령·출력 발췌.\n"
            f"    대상: {repo_hint}"
        )
    return (
        f"  세션 '{sid}' 는 오류 흔적(self-debug/FIX-B)이 있으나\n"
        f"  작업 저장소 error_topics/*.md 에 이 세션 ID 를 제목에 단 항목이 없습니다(기존 항목의 재발 줄도 없음).\n"
        f"  조치 — 앞서 「대상 없음」이라고 했더라도 지금 한 번 더 본다:\n"
        f"  1. 이번 회차에서 실패했거나 다시 고친 일의 원인이 다음 회차에도 생길 수 있으면 교훈이다. 이 응답 턴에서 적는다.\n"
        f"    같은 원인의 항목이 이미 있으면 그 항목에\n"
        f"    '- **재발**: [YYYY-MM-DD] {sid} — 무엇이 달랐나' 한 줄을, 없으면 아래 경로의\n"
        f"    적절한 주제 파일(testing.md·gate_process.md 등)에 '## [YYYY-MM-DD] {sid} — 한줄 요약'\n"
        f"    섹션을 gate-e Step 3 형식(적용 조건·근거 칸 포함)으로 append 한다.\n"
        f"    대상: {repo_hint}\n"
        f"  2. 다시 봐도 없으면 억지로 만들지 않는다. CURRENT_SESSION.md 의 Gate E 블록에 아래 줄을 이유를 채워 적는다\n"
        f"    (아카이브를 이미 만들었으면 거기에도). 오류 흔적이 앞 회차의 것이면 그것이 이유다.\n"
        f"    - 오류 기록: 다시 봐도 없음({sid}) — <이유>"
    )


def state_dir():
    """차단 횟수 파일을 둘 폴더 — 이 사용자만 여는 곳 (SEC-FIX-4-a, 2026-12-22).

    공유 임시 폴더에 세션 ID 로 지은 이름을 두면 같은 PC 의 다른 계정이 그 자리에 파일을 먼저 둘 수 있었다.
    후보는 비어 있지 않은 첫 값: `HARNESS_STATE_DIR`(시험) → (`CLAUDE_CONFIG_DIR` 또는 `~/.claude`)/harness-state.
    절대 경로 · 만들기(0700) · 쓰기 가능 중 하나라도 어긋나거나 예외가 나면 예전 자리(임시 폴더)를 쓴다 —
    횟수를 못 쓰면 연속 차단 한도가 풀리지 않아 응답마다 막힌다(FIX-B-STALE-GUARD-PARSER-1 과 같은 모양).
    """
    try:
        path = os.environ.get("HARNESS_STATE_DIR") or os.path.join(
            os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
            "harness-state")
        if os.path.isabs(path):
            os.makedirs(path, mode=0o700, exist_ok=True)
            if os.access(path, os.W_OK | os.X_OK):
                return path
    except Exception:
        pass
    return tempfile.gettempdir()


def counter_path(session_id):
    safe = re.sub(r"[^\w\-]", "_", session_id or "nosession")
    return os.path.join(state_dir(), f".error-topics-guard-{safe}.count")


def read_counter(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return int(f.read().strip() or "0")
    except Exception:
        return 0


def write_counter(path, value):
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(str(value))
    except Exception:
        pass


def clear_counter(path):
    try:
        os.remove(path)
    except OSError:
        pass


def create_once(path):
    """비어 있는 자리에만 본인 전용(0600)으로 만든다 — 알려야 하면 True.

    `O_CREAT|O_EXCL` 은 그 자리가 파일이든 링크든(가리키는 곳이 없는 링크도) 따라가지 않고 실패한다.
    그 밖의 실패는 알린다 — 조용히 넘어가면 「검사 중」이라는 착각이 남는다. 쓰다 실패해 빈 파일이 남으면
    다음부터는 조용하다(알림은 이미 한 번 나갔다).
    """
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    except OSError:
        return True
    try:
        os.write(fd, b"1")
    except OSError:
        pass
    finally:
        os.close(fd)
    return True


def main():
    # ── stdin payload (실패해도 진행 — exit 0 폴백) ──
    try:
        payload = json.load(sys.stdin.buffer)  # 글자로 읽으면 한국어 윈도는 cp949
    except Exception:
        payload = {}

    # ── 무한 루프 1차 방어: Stop 훅 재발동 중이면 즉시 통과 (공식 BP) ──
    # 이미 Stop 훅으로 인해 재발동된 호출이면 차단하지 않는다 (Issue #55754).
    # 런타임이 stop_hook_active 미제공 시 .get() falsy → 아래 카운터 2차 방어로 폴백.
    if payload.get("stop_hook_active"):
        allow()

    cpath = counter_path(payload.get("session_id", ""))

    # ── 문서 로드 (부재 시 검증 불가 → 허용) ──
    cur_text = read_text(CURRENT_SESSION)
    if cur_text is None:
        clear_counter(cpath)
        allow()
    idx_text = read_text(SESSION_INDEX) or ""

    # ── (1) ✅E 완료 세션만 검사 (세션 ID 를 못 읽으면 lesson_gap 이 None) ──
    if not current_session_id_and_done(cur_text)[1]:
        clear_counter(cpath)
        allow()

    # ── (2) 오류 흔적 · (3) 적재 검사 ──
    status, sid, dirs, missing = lesson_gap(cur_text, idx_text)
    if status is None:
        clear_counter(cpath)
        allow()

    if status == "unknown":
        # 조용한 통과는 「검사 중」이라는 착각을 만든다 — 세션당 한 번 알린다.
        # 알림 표시는 임시 폴더에 둔다(SEC-FIX-4-b-1) — 이름이 작업 세션 ID 라 홈에 두면 영원히 남아 같은 ID 를
        # 다시 쓰는 세션에서 알림이 사라진다. 남이 심어도 이 알림만 빠지고 막기·통과는 그대로다.
        # 새로 만들 때만 쓴다 — 그 자리에 무엇이 있으면(링크 포함) 따라가지 않고 알림만 뺀다(SEC-FIX-4-b-3).
        notice = os.path.join(tempfile.gettempdir(), os.path.basename(counter_path(sid)) + ".skipped")
        if create_once(notice):
            # exit 0 훅의 stderr 는 사용자·Claude 어디에도 안 보인다 — stdout 의
            # systemMessage JSON 으로 낸다.
            notice_text = (
                f"[ERROR-TOPICS] 세션 '{sid}' 는 오류 흔적이 있으나 검사 위치를 "
                f"알 수 없어 검사하지 않았습니다.\n"
                f"  harness-answers.yml 에 error_topics_path(또는 code_repos)를 "
                f"지정하면 적재 여부를 확인합니다."
            )
            print(json.dumps({"systemMessage": notice_text}, ensure_ascii=False))
        clear_counter(cpath)
        allow()

    # ── 미적재 — 무한 루프 방지 ──
    attempts = read_counter(cpath) + 1
    write_counter(cpath, attempts)

    if attempts > MAX_BLOCKS:      # 카운터를 지우면 다시 3회 막는다 — 조건이 풀릴 때 위에서 지운다
        if attempts == MAX_BLOCKS + 1:
            print(json.dumps({"systemMessage": (
                f"[ERROR-TOPICS] ⚠️ {MAX_BLOCKS}회 연속 차단에도 미해소 — 강제 종료 허용.\n"
                f"  {dirs} error_topics 에 '{sid}' 오류 케이스를 수동 적재하세요."
            )}, ensure_ascii=False))
        allow()

    head = "오류 케이스 항목의 필수 칸이 비어 있음" if status == "incomplete" else "오류 케이스 미적재 감지 — error_topics 적재 필요"
    block(
        f"[ERROR-TOPICS] {head} ({attempts}/{MAX_BLOCKS})\n"
        f"{ask_text(status, sid, dirs, missing)}\n"
        f"  ※ MAX {MAX_BLOCKS}회 후 자동 해제됩니다."
    )


if __name__ == "__main__":
    main()
