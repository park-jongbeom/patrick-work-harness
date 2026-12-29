#!/usr/bin/env python3
"""
Gate E CURRENT_SESSION 갱신 강제 — Claude Code Stop Hook.

harness_runtime_charter §4: "기계가 막을 수 있는 것은 기계에 맡긴다"

배경 (GATE-E-ENFORCE-1, 2026-05-18):
  Haiku로 Gate E 실행 시 SESSION_INDEX.md는 ✅E로 갱신하면서
  CURRENT_SESSION.md 대시보드 갱신을 누락하는 사례가 간헐 발생.
  본 훅이 응답 종료 시점에 두 문서의 ✅E 일관성을 검증해 강제한다.

프로토콜 (Claude Code Stop Hook):
  - 입력: stdin JSON — { session_id, ... }
  - 차단: stderr 메시지 + exit 2 (Claude가 종료를 멈추고 계속 작업)
  - 허용: exit 0

Gate D 기록 검사 (2026-10-28, check_gate_d): 이 대화가 CURRENT_SESSION.md·SESSION_INDEX.md 에 ✅E 를 써 넣었는데
  Gate D 표지(`self-debug N회`·`FIX-B N건`)가 세션 문서에도 이 대화의 쓰기에도 그 세션의 아카이브에도 없으면 차단한다
  (연속 한도는 따로 센다. 아카이브는 GATE-E-ARCHIVE-D-1, 2026-12-22).
차단 조건 (3중 AND):
  (1) CURRENT_SESSION.md 세션 ID 추출 성공
  (2) SESSION_INDEX.md 활성 표에서 그 세션 ID 행의 상태가 ✅E
  (3) CURRENT_SESSION.md 현재 상태/현재 Gate 가 ✅E 아님

파서 복구 (HARNESS-GATE-A-GUARD-1, 2026-06-03):
  기존 (1)(2)는 SESSION_INDEX.md YAML `sessions:` 블록 최상단을 정본으로 삼았으나,
  인덱스 구조 변경(세션 목록 YAML → 마크다운 표 이동)으로 latest_index_session()
  이 항상 (None, None) 반환 → 파싱 실패 → 무조건 허용으로 빠져 no-op 무력화됐다.
  비교 정본을 CURRENT_SESSION.md 세션 ID 로 전환하고, SESSION_INDEX 는
  활성 표에서 '그 세션 ID 행'의 ✅E 여부만 조회한다 (방향 동일: INDEX 완료 ↔
  CURRENT 미완료 불일치 차단).

원장 물음 (LEDGER-ASK-1, 2026-12-25, check_ledger): 회차를 닫았는데 세션 원장에 줄이 없으면 한 번 막고 원장 명령을 돌리게 한다.
  회차마다 한 번뿐이다 — 물은 이름을 사용자 전용 폴더에 적고, 답하지 않아도 다시 막지 않는다.

방어 원칙: 파일 부재·파싱 실패·예외는 무조건 exit 0 (오탐 차단 금지).
무한 루프 방지: 세션별 연속 차단 횟수를 사용자 전용 폴더(`~/.claude/harness-state`, state_dir())의 파일에 기록, MAX 초과 시 exit 0.
"""

import datetime
import glob
import hashlib
import json
import os
import re
import sys
import tempfile

# 한글 systemMessage 를 Windows cp949 stdout 에서도 내보내도록 고정
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")

# 정본 절대경로 — R-4-2-b: 3단 우선순위 (① GATE_E_GUARD_BASE[테스트] → ② CLAUDE_PROJECT_DIR → ③ 절대경로 폴백)
_proj = os.environ.get("CLAUDE_PROJECT_DIR")
BASE_DIR = (
    os.environ.get("GATE_E_GUARD_BASE")
    or (_proj if _proj else None)
    or os.environ.get("CLAUDE_PROJECT_DIR", ".")
)
SESSION_INDEX = os.path.join(BASE_DIR, "SESSION_INDEX.md")
CURRENT_SESSION = os.path.join(BASE_DIR, "CURRENT_SESSION.md")

# 연속 차단 한도 (무한 루프 방지)
MAX_BLOCKS = 3


def notify(message):
    """사용자에게 보이는 비차단 알림 — stdout systemMessage JSON(exit 0 훅의 stderr 는
    사용자·Claude 어디에도 전달되지 않는다. 공식 hooks 문서 「exit code 0」)."""
    try:
        print(json.dumps({"systemMessage": message}, ensure_ascii=False))
    except (TypeError, ValueError):
        print(message, file=sys.stderr)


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


def has_e_done(text):
    """문자열에 ✅E (공백 변형 포함) 가 있는지."""
    return bool(re.search(r"✅\s*E", text))


def index_row_is_e(index_text, session_id):
    """
    SESSION_INDEX.md '활성·예정 세션' 마크다운 표에서 session_id 가 등장하는
    행을 찾아 그 행(상태 열)에 ✅E 표기가 있는지 반환.

    표준 라이브러리만 사용 — 정규식 파싱 (YAML 의존 없음).
    세션 ID 미발견 시 None (판정 불가 → 호출부에서 허용 처리).
    표 행은 취소선(`~~**ID**~~`)·볼드(`**ID**`) 등 장식이 섞이므로 ID 부분
    문자열 포함으로 행을 특정한다.
    """
    if not session_id:
        return None
    for line in index_text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        # 표의 첫 칸(세션 ID 열)에 해당 ID 가 포함된 행만 대상
        first_cell = line.split("|")[1] if line.count("|") >= 2 else ""
        if session_id in first_cell:
            return has_e_done(line)
    return None


def current_session_state(cur_text):
    """
    CURRENT_SESSION.md 에서 (세션 ID, ✅E 여부) 추출.
    ✅E 여부는 헤더 '현재 상태' + 대시보드 '현재 Gate' 두 곳을 모두 확인.
    구조 미탐지 시 (sid, None) — 판정 불가로 처리.
    """
    m_id = re.search(r"\*\*세션 ID\*\*:\s*([A-Za-z0-9][\w\-]*)", cur_text)
    sid = m_id.group(1) if m_id else None

    fields = []
    m_status = re.search(r"\*\*현재 상태\*\*:\s*(.+)", cur_text)
    if m_status:
        fields.append(m_status.group(1))
    m_gate = re.search(r"현재 Gate\s*\|\s*([^|\n]+)", cur_text)
    if m_gate:
        fields.append(m_gate.group(1))

    if not fields:
        return sid, None
    return sid, any(has_e_done(f) for f in fields)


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
    return os.path.join(state_dir(), f".gate-e-sync-guard-{safe}.count")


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


def bare_name(session_id):
    """날짜로 시작하는 세션 ID(`2026-12-24_TURN-2`)에서 날짜를 뗀 이름 — 아카이브 파일 이름에는 날짜가 한 번만 든다."""
    return re.sub(r"^\d{4}-\d{2}-\d{2}_(?=.)", "", session_id or "")


def archive_recorded(session_id):
    """그 세션의 아카이브(`<archive_path>/ARCHIVE_YYYY-MM-DD_{세션ID}.md`)에 Gate D 표지가 둘 다 있는가 (GATE-E-ARCHIVE-D-1, 2026-12-22).

    정리 대화가 ✅E 세션 문서를 다시 쓰며 Gate D 블록을 지우면 기록은 Gate E 가 만든 아카이브에만 남는다 — 그때 막았다.
    `archive_path` 는 `.claude/harness-answers.yml` 에서 `lane_card.ledger_path` 와 같은 규칙으로 푼다. 그 모듈을 부르지
    않는 것은 그 파일이 없는 사본에서 import 가 실패하면 바깥 `try` 가 Gate D 검사 전체를 통과시키기 때문이다.
    파일마다 따로 읽어 못 읽는 파일 하나가 다른 아카이브를 가리지 않는다. 키·폴더·파일이 없거나 예외면 False(지금처럼 막는다).
    날짜로 시작하는 세션 ID 는 날짜를 뗀 이름으로도 찾는다(SESSION-ID-DATE-1). 그 이름은 다른 날의 회차와 겹칠 수 있어, 아카이브에
    적힌 세션 ID 가 같을 때만 기록으로 본다.
    """
    try:
        if not session_id:
            return False
        text = read_text(os.path.join(BASE_DIR, ".claude", "harness-answers.yml")) or ""
        m = re.search(r"^archive_path:\s*(.+)$", text, re.M)
        value = m.group(1).split(" #", 1)[0].strip().strip("'\"") if m else ""
        if not value or value.startswith("<"):
            return False
        folder = value if os.path.isabs(value) else os.path.join(BASE_DIR, value)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from session_dashboard_parsers import gate_d_recorded
        # 날짜 자리를 `*` 로 두면 밑줄이 든 다른 세션 ID(`A_SESS-1`)의 아카이브도 `SESS-1` 로 집힌다 — gate-e 가 짓는 이름 꼴로 좁힌다
        day = "[0-9]" * 4 + "-" + "[0-9]" * 2 + "-" + "[0-9]" * 2
        for name in dict.fromkeys((session_id, bare_name(session_id))):
            for path in glob.glob(os.path.join(glob.escape(folder), f"ARCHIVE_{day}_{glob.escape(name)}.md")):
                body = read_text(path)
                if body and gate_d_recorded(body) and (name == session_id or current_session_state(body)[0] == session_id):
                    return True
    except Exception:
        pass
    return False


def closed_here(payload, path):
    """그 문서에 지금 ✅E 가 있고, 이 대화가 시작된 뒤에 바뀌었는가 (GATE-E-FOREIGN-E-1, 2026-12-29).

    `wrote_to` 는 명령 글자만 본다 — 시험용 임시 저장소의 세션 문서를 만든 스크립트도 이 프로젝트의 문서에 ✅E 를 쓴 것으로 읽어,
    열린 세션이 없는 저장소의 대화를 막았다. 글자를 더 풀어 읽지 않고 문서로 확인한다. 시작 시각을 모르면 바뀐 것으로 본다(막는 쪽).
    1분은 시각을 다르게 적는 파일 시스템의 여유다."""
    if not re.search(r"✅\s*E", read_text(path) or ""):
        return False
    since = conversation_start(payload)
    return since is None or os.path.getmtime(path) >= since - 60


def check_gate_d(payload, cur_text, cur_id):
    """✅E 인데 Gate D 기록이 없으면 Gate D 로 되돌려 보낸다 (2026-10-28).

    대조 실험의 「C~E 일괄」 8회 중 2회가 Gate D 블록 없이 ✅E 로 끝났다(검증 명령은 돌았고 검토·기록이 빠졌다).
    Gate D 기록 확인은 자율 레인 가드에만 있었다. 이 대화가 CURRENT_SESSION.md 나 SESSION_INDEX.md 에 ✅E 를 써 넣었을
    때만 본다 — 이전 세션이 ✅E 로 남은 프로젝트의 다른 대화를 막지 않기 위해서다(재생 실험에서 CURRENT_SESSION.md 는
    비워 둔 채 SESSION_INDEX.md 에만 ✅E 를 쓴 경우가 있었다).
    기록으로 보는 것: 세션 문서의 D 표지, 또는 이 대화가 어느 .md 에든 쓴 D 표지(doc-cleanup·아카이브로 옮긴 경우), 또는 그 세션의
    아카이브에 든 D 표지(`archive_recorded` — 앞의 것이 모두 「막는다」일 때만 읽는다. Stop 훅은 응답마다 돈다).
    이 대화가 doc-cleanup 을 불렀으면 본문이 옮겨졌을 수 있어 보지 않는다. 판정할 수 없으면(기록 없음·예외) 통과.
    지금 세션이 ✅E 가 아니면 보지 않는다 — 새 세션을 열며 쓴 「직전 세션: … ✅E」도 ✅E 쓰기로 잡혔다(2026-10-29).
    """
    _, cur_is_e = current_session_state(cur_text)
    if cur_id and cur_is_e is False:
        return
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from gate_transcript import invoked, wrote_to
        from session_dashboard_parsers import gate_d_recorded

        transcript = payload.get("transcript_path")
        dpath = counter_path(f"{payload.get('session_id', '')}-gate-d")
        wrote_e = any(wrote_to(transcript, os.path.basename(path), r"✅\s*E") and closed_here(payload, path)
                      for path in (CURRENT_SESSION, SESSION_INDEX))
        recorded = gate_d_recorded(cur_text) or (wrote_to(transcript, ".md", r"self-debug\s*\d+")
                                                 and wrote_to(transcript, ".md", r"FIX-B\s*\d+\s*건"))
        if not wrote_e or recorded or invoked(transcript, "doc-cleanup") is not False or archive_recorded(cur_id):
            clear_counter(dpath)
            return
    except Exception:
        return
    attempts = read_counter(dpath) + 1
    write_counter(dpath, attempts)
    if attempts > MAX_BLOCKS:      # 카운터를 지우면 다시 3회 막는다 — 조건이 풀릴 때 위에서 지운다
        if attempts == MAX_BLOCKS + 1:
            notify(f"[GATE-E-SYNC] ⚠️ Gate D 기록 없이 ✅E — {MAX_BLOCKS}회 연속 차단에도 미해소, 종료를 허용한다.")
        return
    block(
        f"[GATE-E-SYNC] Gate D 기록 없이 ✅E ({attempts}/{MAX_BLOCKS}) — 세션 '{cur_id or '?'}'\n"
        f"  CURRENT_SESSION.md 의 `## Gate D` 블록에도, 그 세션의 아카이브(`ARCHIVE_날짜_{bare_name(cur_id) or '?'}.md`)에도\n"
        f"  `self-debug N회`·`FIX-B N건` 표지가 없다.\n"
        f"  Gate D 는 생략하지 않는다(「C~E 일괄」도 같다 — gate-c §Batch runs).\n"
        f"  조치: /gate-d 로 시험·검토를 마치고 Gate D 블록을 기록한 뒤 Gate E 를 끝내라."
    )


def conversation_start(payload):
    """이 대화의 첫 시각(초). 대화 기록 앞쪽 200줄에 없으면 None."""
    with open(payload.get("transcript_path") or "", encoding="utf-8", errors="replace") as f:
        for _, line in zip(range(200), f):
            m = re.search(r'"timestamp"\s*:\s*"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)[^"]*Z"', line)
            if m:
                return datetime.datetime.fromisoformat(m.group(1) + "+00:00").timestamp()
    return None


def named_in(payload, sids):
    """이 대화 기록에 이름이 나온 회차만. 같은 프로젝트에 함께 열린, 그 작업과 상관없는 대화가 물음을 가져가지 않게 한다.

    이름 앞의 날짜는 빼고 찾는다 — 회차를 닫는 스크립트가 날짜를 붙이기도 한다."""
    left = {sid: re.sub(r"^\d{4}-\d\d-\d\d_", "", sid) for sid in sids}
    found = set()
    with open(payload.get("transcript_path") or "", encoding="utf-8", errors="replace") as f:
        for line in f:
            hit = [sid for sid, name in left.items() if name in line]
            found.update(hit)
            for sid in hit:
                del left[sid]
            if not left:
                break
    return found


def check_ledger(payload, cur_text, cur_id):
    """닫았는데 세션 원장에 줄이 없는 회차를 한 번 묻는다 (LEDGER-ASK-1, 2026-12-25).

    「커밋하고 push 진행해라」로 끝난 회차에서 모델이 `/gate-e` 없이 닫아, 한 제품 프로젝트의 72회차 중 28회차가 원장에 없었다.
    사용자의 지적은 모델만 적을 수 있어 스크립트가 대신 채우지 않는다. 물은 이름은 프로젝트마다 한 파일에 적는다 — 대화마다 따로 두면
    답하지 않은 회차를 새 대화가 또 묻는다. 그 파일에 적지 못하면 묻지 않는다 — 적지 못한 채 막으면 응답마다 막힌다."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from session_ledger import same_cycle, unrecorded

        since = conversation_start(payload)
        if since is None:
            return
        done = bool(current_session_state(cur_text)[1])
        base = os.path.abspath(BASE_DIR)
        path = os.path.join(state_dir(), f".gate-e-sync-guard-ledger-{hashlib.sha256(base.encode('utf-8')).hexdigest()[:16]}.txt")
        asked = (read_text(path) or "").split()
        missing = [(sid, doc) for sid, doc in unrecorded(base, cur_id, done, since)
                   if not any(same_cycle(sid, a) for a in asked)]
        if missing:
            mine = named_in(payload, [sid for sid, _ in missing])
            missing = [(sid, doc) for sid, doc in missing if sid in mine]
        if not missing:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join((asked + [sid for sid, _ in missing])[-200:]) + "\n")
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "session_ledger.py").replace("\\", "/")
        root = base.replace("\\", "/")
        lines = []
        for sid, doc in missing:
            source = f'--doc "{doc}"'.replace("\\", "/") if doc else ""
            if sid == cur_id:       # 지난 회차에 기준 커밋을 주면 그 뒤 회차의 변경까지 센다
                source = (source + " --base <이 작업을 시작하기 전 커밋>").strip()
            lines.append(f'  {sid}: python3 "{script}" append --repo "{root}" {source} --model <모델 ID>')
    except Exception:
        return
    block("[GATE-E-SYNC] 닫은 회차가 세션 원장에 없다 — 한 번만 묻는다\n" + "\n".join(lines) + "\n"
          '  이 작업에서 **사용자가** 틀렸다거나 빠졌다고 말한 것이 있으면 하나마다 `--finding "내용"` 을 붙인다. 스스로 찾은 것과 새 요청은 적지 않는다.\n'
          "  `<…>` 칸은 채우고, 명령이 여럿이면 하나씩 따로 돌린다. 그 명령이 교훈이나 계획 검증의 빈칸을 더 물으면 그것도 답한다.\n"
          "  그 밖의 Gate E 단계를 다시 하거나 커밋 · push 하지 않는다. 바뀐 원장 파일은 다음 커밋에 함께 넣는다.\n"
          "  회차를 닫는 스크립트를 따로 쓰고 있으면 위 명령을 그 안에도 넣는다.")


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
    index_text = read_text(SESSION_INDEX)
    cur_text = read_text(CURRENT_SESSION)
    if index_text is None or cur_text is None:
        clear_counter(cpath)
        allow()

    # ── 파싱 (실패 시 검증 불가 → 허용) ──
    cur_id, cur_is_e = current_session_state(cur_text)
    index_is_e = index_row_is_e(index_text, cur_id)
    if not cur_id or cur_is_e is None or index_is_e is None:
        clear_counter(cpath)
        check_gate_d(payload, cur_text, cur_id)
        check_ledger(payload, cur_text, cur_id)
        allow()

    # ── 차단 조건 (3중 AND) ──
    # (1) CURRENT 세션 ID 확보 (2) 그 ID 의 INDEX 표 행 = ✅E (3) CURRENT 미완료
    mismatch = index_is_e and (not cur_is_e)

    if not mismatch:
        clear_counter(cpath)
        check_gate_d(payload, cur_text, cur_id)
        check_ledger(payload, cur_text, cur_id)
        allow()

    # ── 불일치 — 무한 루프 방지 (연속 차단 한도) ──
    attempts = read_counter(cpath) + 1
    write_counter(cpath, attempts)

    if attempts > MAX_BLOCKS:      # 카운터를 지우면 다시 3회 막는다 — 조건이 풀릴 때 위에서 지운다
        if attempts == MAX_BLOCKS + 1:
            notify(
                f"[GATE-E-SYNC] ⚠️ {MAX_BLOCKS}회 연속 차단에도 미해소 — 강제 종료 허용.\n"
                f"  CURRENT_SESSION.md 대시보드를 수동으로 ✅E 갱신하세요."
            )
        allow()

    block(
        f"[GATE-E-SYNC] Gate E 미완료 — CURRENT_SESSION.md 갱신 누락 "
        f"({attempts}/{MAX_BLOCKS})\n"
        f"  SESSION_INDEX.md : 세션 '{cur_id}' 표 행 = ✅E\n"
        f"  CURRENT_SESSION.md: 동일 세션이나 대시보드가 아직 ✅E 아님\n"
        f"  조치: CURRENT_SESSION.md 를 ✅E 로 갱신 —\n"
        f"    ① 헤더 '현재 상태' → ✅E 완료\n"
        f"    ② 대시보드 '현재 Gate' → ✅E 완료\n"
        f"    ③ 대시보드 'Gate 진행' 행 → 마지막 E 를 E✅ 로\n"
        f"  Gate E 스킬 Step 5(3문서 ✅E 상태 전환) 미수행분입니다."
    )


if __name__ == "__main__":
    main()
