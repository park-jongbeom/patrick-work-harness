"""세션 대시보드 마크다운 파서 모듈

`CURRENT_SESSION.md`·`SESSION_INDEX.md`에서 대시보드 렌더링에 필요한
정보를 추출한다. HSA-2(2026-05-28)에서 `session-dashboard-sync.py`로부터
분리: 진입점은 파일명 불변 강제, 파싱 책임만 본 모듈로 이동.
"""

import re
from datetime import date


def _strip_history(text):
    """priority_note 메가라인에서 현재 세션 head만 반환.

    이력 체인의 구조적 prepend 구분자(개행 선행 ``> (이전 ``) 이후는 과거
    세션 이력 → 배너에 덤프되지 않도록 절단. 현재 head의 ``직전: X ✅E``
    종결 라인은 구분자 이전이므로 보존된다.

    DASHBOARD-BANNER-FIX-1은 콜론 앵커(``이전:|직전:``)로 차단했으나, 세션
    중간(A/B/C) head는 ``직전:`` 종결자가 없어(종결자는 Gate E 완료 시
    prepend) 콜론 정규식이 head를 지나쳐 첫 과거 항목의 콜론까지 과포착 →
    "head+직전1건 잔존"(실측 1602자)이 남았다. FIX-2: 이력 구분자를 앵커로
    전환해 어떤 Gate 상태에서도 현재 head만 남긴다. 개행 선행 조건은 현재
    head prose 내 ``> (이전 `` 백틱 인용을 구분자로 오인하지 않게 한다
    (priority_note는 단일행 YAML이라 개행이 리터럴 ``\\n``으로 저장됨).

    정본 선례 error-topics-guard.py:110 strip_history는 콜론 앵커 유지
    (보수적 과탐·별 블래스트)이므로 본 파서만 구조적 앵커로 분기한다.

    FIX-3: 수량자를 ``\\n``(백슬래시 1개)→``\\+n``(1개+)으로 변경. 실 파일
    구분자는 백슬래시 2개형(``\\\\n``)이 다수라 1개형 앵커로는 절단점이 둘째
    백슬래시 앞에 떨어져 trailing 백슬래시 1개가 잔존했다(코스메틱).
    """
    m = re.search(r"\\+n> \(이전 ", text)
    return text[: m.start()] if m else text


def split_table_cells(line):
    """마크다운 표 한 줄 → 칸 목록(앞뒤 공백 제거).

    `\\|` 와 백틱 안의 `|` 는 칸 구분이 아니다 — 그냥 `split("|")` 하면 SKILL.md
    표를 다루는 계획처럼 칸 안에 파이프가 든 행에서 열이 밀린다(코드 리뷰 실측).
    백틱이 짝이 안 맞으면 백틱을 무시하고 다시 나눈다.
    """
    s = line.strip()

    def _split(code_aware):
        cells, cur, in_code, k = [], [], False, 0
        while k < len(s):
            ch = s[k]
            if ch == "\\" and k + 1 < len(s) and s[k + 1] == "|":
                cur.append("|")
                k += 2
                continue
            if code_aware and ch == "`":
                in_code = not in_code
            if ch == "|" and not in_code:
                cells.append("".join(cur))
                cur = []
            else:
                cur.append(ch)
            k += 1
        cells.append("".join(cur))
        return cells, in_code

    cells, unbalanced = _split(True)
    if unbalanced:
        cells, _ = _split(False)
    if s.startswith("|"):
        cells = cells[1:]
    if s.endswith("|") and not s.endswith("\\|") and cells:
        cells = cells[:-1]
    return [c.strip() for c in cells]


def parse_current_session(content):
    """CURRENT_SESSION.md에서 핵심 정보 추출"""
    data = {
        "session_id": "",
        "work_topic": "",
        "intent_title": "",
        "intent_note": "",
        "status": "",
        "gate_progress": "",
        "repos": [],
        "files_changed": "",
        "start_date": "",
        "end_date": "",
        "test_result": "",
        "model_rec": "",
    }

    # 세션 ID + 괄호 안 작업 주제 (예: "PLAN-SYNC-18 (audit 10회차 산출물 흡수 — ...)"). 밑줄도 이름이다 — 빼면 날짜로 시작하는
    # `2026-12-24_TURN-2` 에서 날짜만 남는다(SESSION-ID-DATE-1). 가드들과 같은 식이다(엔진 린트 57)
    match = re.search(r"\*\*세션 ID\*\*:\s*([A-Za-z0-9][\w\-]*)(?:\s*\(([^)]+)\))?", content)
    if match:
        data["session_id"] = match.group(1)
        if match.group(2):
            data["work_topic"] = match.group(2).strip()

    # 세션 주제 (배너 제목용 평이 한 줄) — work_topic 캡처 패턴 1:1
    match = re.search(r"\*\*세션 주제\*\*:\s*(.*?)(?:\n|$)", content)
    if match:
        data["intent_title"] = match.group(1).strip()

    # 작업 의도 (배너 본문용 평이 1~2문장)
    match = re.search(r"\*\*작업 의도\*\*:\s*(.*?)(?:\n|$)", content)
    if match:
        data["intent_note"] = match.group(1).strip()

    # 현재 상태 — 값의 굵게·코드 표시는 걷어 낸다. `**D (확인 대기)**` 를 그대로 두면 「D 로 시작」을 보는
    # test-write-guard 가 Gate D 를 못 알아보고 조용히 통과했다(#5, 2026-11-17).
    match = re.search(r"\*\*현재 상태\*\*:\s*(.*?)(?:\n|$)", content)
    if match:
        data["status"] = _strip_md(match.group(1))

    # 표 칸은 다음 `|` 까지만 읽는다 — 닫는 `|` 를 값에 붙이면 대시보드에 「E☐ |」로 보인다(2026-10-22).
    # 뒤 파이프가 없는 `라벨 | 값` 한 줄은 예전처럼 줄 끝까지 읽는다.

    # Gate 진행
    match = re.search(r"Gate 진행\s*\|\s*([^|\n]*?)\s*(?:\||\n|$)", content)
    if match:
        data["gate_progress"] = match.group(1).strip()

    # 저장소
    match = re.search(r"저장소\s*\|\s*([^|\n]*?)\s*(?:\||\n|$)", content)
    if match:
        repos_str = match.group(1).strip()
        data["repos"] = [r.strip() for r in repos_str.split(",")]

    # 변경 파일
    match = re.search(r"변경 파일\s*\|\s*([^|\n]*?)\s*(?:\||\n|$)", content)
    if match:
        data["files_changed"] = match.group(1).strip()

    # 착수일
    match = re.search(r"착수일\s*\|\s*([^|\n]*?)\s*(?:\||\n|$)", content)
    if match:
        data["start_date"] = match.group(1).strip()

    # 완료일
    match = re.search(r"완료일\s*\|\s*([^|\n]*?)\s*(?:\||\n|$)", content)
    if match:
        data["end_date"] = match.group(1).strip()

    # 테스트 결과
    match = re.search(r"R/V/D 분해\s*\|\s*([^|\n]*?)\s*(?:\||\n|$)", content)
    if match:
        data["test_result"] = match.group(1).strip()

    # 권장 모델 (두 필드명 모두 허용 — 과거 세션 호환)
    match = re.search(
        r"(?:Gate별 권장 모델|권장 모델)\s*\|\s*([^|\n]*?)\s*(?:\||\n|$)", content
    )
    if match:
        data["model_rec"] = match.group(1).strip()

    return data


#: 세션 표의 머리 행. 영어는 v1.4.0 전의 `/init` 이 만든 네 칸일 때만 — 칸 순서가 다른 영어 표를 자리로 읽으면 상태가 제목이 된다
_SESSION_HEAD_KO = r"\|\s*세션 ID"
_SESSION_HEAD_EN = r"\|\s*Session ID\s*\|\s*Title\s*\|\s*Repo\s*\|\s*Status\s*\|"


def _session_rows(content, heading, head_row=_SESSION_HEAD_KO):
    """`heading`(정규식) 절의 세션 표 → 데이터 행마다 칸 목록. 표가 없으면 빈 목록.

    제목과 표 사이의 설명 줄은 건너뛴다 — 표가 제목 바로 아래에만 있다고 보면, 설명 한 줄에 칸이
    조용히 비었다(2026-12-22). 절은 다음 제목에서 끝난다 — 글로만 적은 절이 다음 절의 표를 집지 않는다.
    """
    section = re.search(heading + r"[ \t]*\n(.*?)(?=\n##|\Z)", content, re.DOTALL)
    lines = section.group(1).split("\n") if section else []
    for k, line in enumerate(lines):
        if re.match(head_row, line):
            # 머리 행과 구분 행(`|---|...|`) 다음부터 데이터 행
            return [[p.strip() for p in row.split("|")] for row in lines[k + 2:] if "|" in row]
    return []


def parse_session_index(content):
    """SESSION_INDEX.md에서 세션 목록 추출"""
    sessions = {
        "active": [],
        "completed": [],
    }

    # YAML 헤더에서 project 추출
    project = ""
    proj_match = re.search(r'project:\s*"([^"]+)"', content)
    if proj_match:
        project = proj_match.group(1)

    # YAML 헤더에서 last_updated 추출
    last_updated = ""
    match = re.search(r'last_updated:\s*"([^"]+)"', content)
    if match:
        last_updated = match.group(1)

    # YAML 헤더에서 현재(첫) 세션의 사람이 읽는 목적(title) 추출
    # sessions: 블록 첫 항목의 `- id: "..." \n title: "..."` 쌍
    current_title = ""
    title_match = re.search(
        r'-\s*id:\s*"[^"]+"\s*\n\s*title:\s*"([^"]+)"', content
    )
    if title_match:
        current_title = title_match.group(1)

    # 목적 보조 설명용 priority_note 추출
    priority_note = ""
    note_match = re.search(r'priority_note:\s*"([^"]+)"', content)
    if note_match:
        priority_note = _strip_history(note_match.group(1))

    # YAML 헤더에서 gate 상태 추출
    gate_status = ""
    gate_match = re.search(r'gate:\s*"([^"]+)"', content)
    if gate_match:
        gate_status = gate_match.group(1)

    # YAML 헤더에서 next_action 추출
    next_action = ""
    action_match = re.search(r'next_action:\s*"([^"]+)"', content)
    if action_match:
        next_action = action_match.group(1)

    # 현재 세션 (활성)
    for parts in (_session_rows(content, "## 현재 세션")
                  + _session_rows(content, "## Active / Planned Sessions", _SESSION_HEAD_EN)):
        if len(parts) >= 4:
            sessions["active"].append(
                {
                    "id": parts[1],
                    "title": parts[2],
                    "repo": parts[3],
                    "status": parts[4] if len(parts) > 4 else "",
                }
            )

    # 최근 완료 세션
    for parts in (_session_rows(content, "## 최근 완료 세션")
                  + _session_rows(content, r"## Recent Completed[^\n]*", _SESSION_HEAD_EN)):
        if len(parts) >= 5:
            sessions["completed"].append(
                {
                    "id": parts[1],
                    "title": parts[2],
                    "repo": parts[3],
                    "status": parts[4],
                }
            )

    # 끝난 세션을 「현재 세션」 표에 두는 문서가 있다 — 상태의 맨 앞이 ✅ 면 완료로 옮긴다(`D ✅ (확인 대기)` 는 진행 중).
    # 두 표에 다 있으면 앞의 것만 남긴다.
    done = [s for s in sessions["active"] if s["status"].lstrip("* ").startswith("✅")]
    done_ids = {s["id"] for s in done}
    sessions["active"] = [s for s in sessions["active"] if s not in done]
    sessions["completed"] = done + [s for s in sessions["completed"] if s["id"] not in done_ids]

    # 완료 목록 첫 행의 제목 (활성 세션 없을 때 배너 폴백용)
    last_completed_title = ""
    if sessions["completed"]:
        last_completed_title = sessions["completed"][0]["title"]

    return (
        sessions,
        last_updated,
        current_title,
        priority_note,
        last_completed_title,
        project,
        gate_status,
        next_action,
    )


# ─────────────────────────────────────────────────────────────────────
# Gate A 계획 파싱 (DASHBOARD-PLAN-VIZ-1, 2026-09-25)
#
# 왜 별도 함수인가: `parse_current_session`·`parse_session_index` 는 반환
# 계약(8-tuple·키 집합)이 시험으로 고정돼 있다. 계획 파싱을 그 안에 넣으면
# 언패킹 길이가 바뀌어 sync 가 죽는다 — 그래서 **덧붙이기**만 한다.
#
# 방어 원칙: 계획 블록은 사람이 자유롭게 쓰는 산문이다. 못 찾으면 빈 dict 를
# 돌려주고, 호출부는 섹션을 통째로 생략한다(대시보드는 계속 뜬다).
# ─────────────────────────────────────────────────────────────────────

# 실측 근거: 원본 작업공간의 Gate A 계획 289개 파일에서 헤딩 빈도를 세어
# 정했다(2026-09-25). 표기 흔들림이 커서 **고정 문자열이 아니라 부분일치**다.
#   변경 파일: "변경 파일 목록" 39 · "변경 파일" 37 · "실제 변경 파일" 20 · "변경 파일 (N개)" 다수
#   리스크:   "리스크 및 대응" 56 · "리스크" 26 · "리스크와 대응" 8 · "리스크·대응" 2
#   실행순서: "실행 순서" 45 · "실행 순서 (의존 기반)" 8
_SECTION_ALIASES = {
    "files": ("변경 파일", "변경파일", "변경/도입 파일", "변경·도입 파일",
              "도입 파일", "파일 목록", "파일별", "변경 예상 파일",
              "변경 계획"),
    "steps": ("실행 순서", "구현 Step", "실행 Step", "Step 계획", "구현 순서",
              "작업 순서"),
    "risks": ("리스크", "위험"),
    "refs": ("기존 구현 참조", "기존 참조"),
    "verify": ("Gate D 예상", "Gate D 판단", "테스트 계획", "검증 계획",
               "검증 방법", "테스트 방법", "완료 게이트", "완료 조건"),
}


def _plan_block(content):
    """`## Gate A ...` 블록 본문만 잘라 반환. 없으면 빈 문자열.

    실측 표기 변형(289개 기준): "## Gate A 계획" 119 · "## Gate A 블록" 23 ·
    "## Gate A 계획 요약" 17 · "## Gate A 계획 (승인 완료)" 16 · "## Gate A — 계획" 11.
    → `^## Gate A` 접두 매치로 전부 흡수한다.

    종료는 **같은 레벨(`## `)의 다음 헤딩**이다. `### ` 하위 절은 계획의
    일부이므로 넘기면 안 된다.
    """
    return _gate_block(content, "A")[1]


def _gate_block(content, letter):
    """`## Gate <letter> ...` 블록 → (헤딩 원문, 본문). 없으면 ("", "").

    `_plan_block` 의 절단 규칙을 Gate 글자만 바꿔 쓸 수 있게 뺀 것이다
    (DASHBOARD-FULL-PLAN, 2026-10-11). 계획 전문 패널이 A~D 블록을 같은
    규칙으로 자른다.
    """
    m = re.search(rf"^##\s+(Gate {letter}[^\n]*)\n", content, re.MULTILINE)
    if not m:
        return "", ""
    rest = content[m.end():]
    nxt = re.search(r"^##\s+", rest, re.MULTILINE)
    return m.group(1).strip(), (rest[: nxt.start()] if nxt else rest)


def _fence_spans(text):
    """``` 코드 블록이 차지하는 (시작, 끝) 문자 범위들. 닫히지 않으면 끝까지."""
    spans, start, pos = [], None, 0
    for line in text.splitlines(keepends=True):
        if line.strip().startswith("```"):
            if start is None:
                start = pos
            else:
                spans.append((start, pos + len(line)))
                start = None
        pos += len(line)
    if start is not None:
        spans.append((start, len(text)))
    return spans


def _outside_fences(matches, text):
    """코드 블록 안에서 걸린 제목 매치를 뺀다 — 계획이 인용한 템플릿의 `### 질문 N`
    이 절을 쪼개 블록을 반으로 자르던 것(코드 리뷰 실측)."""
    spans = _fence_spans(text)
    return [m for m in matches if not any(a <= m.start() < b for a, b in spans)]


def parse_gate_documents(content):
    """Gate A~D 블록을 **마크다운 원문 그대로** 절 단위로 넘긴다.

    왜 `parse_gate_a_plan` 과 따로 두는가: 그쪽은 다섯 가지를 골라 한 줄씩으로
    납작하게 만든다. 요약에는 맞지만, 계획의 배경·근거·중첩 항목은 거기서
    사라진다 — 실측(2026-10-11)으로 계획 한 건의 줄·표 칸 135개 중 26개만
    화면에 남았다. 사람이 화면 하나로 계획을 이해하려면 **고르지 않은 원문**이
    필요하다. 그래서 여기서는 아무것도 고르지 않고, 다듬지도 않는다.

    반환: `[{"gate": "A", "heading": "...", "sections": [(제목, 본문), ...]}, ...]`
    `###` 앞에 놓인 글은 제목이 `""` 인 절로 넘긴다 — 버리면 화면에서 사라진다.
    `####` 이하는 절 본문의 일부다. 블록이 없으면 빈 목록.
    """
    docs = []
    if not content:
        return docs
    for letter in "ABCD":
        heading, block = _gate_block(content, letter)
        if not block.strip():
            continue
        marks = _outside_fences(
            list(re.finditer(r"^###[ \t]+([^\n]+)$", block, re.MULTILINE)), block
        )
        sections = []
        lead = block[: marks[0].start()] if marks else block
        if lead.strip():
            sections.append(("", lead.strip("\n")))
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(block)
            sections.append((m.group(1).strip(), block[m.end(): end].strip("\n")))
        docs.append({"gate": letter, "heading": heading, "sections": sections})
    return docs


#: 절 시작으로 인정하는 두 표기 — `### 헤딩` 과 줄머리 굵은 라벨 `**라벨**:`.
#  실측(909개 계획 문서)에서 짧은 세션은 `###` 를 안 쓰고
#  `**변경 파일 (5, ≤7)**:` 처럼 굵은 라벨 한 줄로 절을 연다. `###` 만 보면
#  그런 문서에서 아무것도 못 뽑는다.
#  주의: 헤딩 캡처는 **탐욕적**이어야 한다. `.+?` 로 두면 뒤의 `tail` 이
#  나머지를 다 흡수해 제목이 한 글자(`0`·`G`)로 잘린다(실측 회귀).
#  굵은 라벨의 콜론은 **선택**이다 — `**변경/도입 파일 목록**` 처럼 콜론 없이
#  제목만 굵게 쓴 표기가 실측에 흔하다.
#  공백 수량자는 반드시 `[ \t]*` 다. `\s*` 로 두면 줄바꿈을 넘어가 **바로
#  다음 줄의 `### 헤딩`까지 삼킨다** — 그러면 그 절이 통째로 사라진다(실측).
_SECTION_HEAD_RE = re.compile(
    r"^(?:###[ \t]+(?P<h>[^\n]+)"
    r"|\*\*(?P<b>[^*\n]{1,40}?)\*\*[ \t]*(?:[:：][ \t]*)?(?P<tail>[^\n]*))$",
    re.MULTILINE,
)


def _sections(block):
    """계획 블록을 `헤딩 → 본문` 목록으로 분해(헤딩 원문 유지).

    2단 전략이다. `###` 헤딩이 있으면 **그것만** 절 구분자로 쓴다 — 굵은
    라벨을 같이 인정하면 절 본문 안의 `**강조**:` 가 절을 쪼개 원래 잘 되던
    문서가 오히려 망가진다(실측: 파일 추출 54%→7%). `###` 가 하나도 없는
    문서에서만 굵은 라벨형으로 폴백한다.

    굵은 라벨형은 라벨 뒤에 이어지는 같은 줄 내용(`tail`)도 본문에 넣는다 —
    `**점검**: 적합성 ✅ …` 처럼 한 줄로 끝나는 절이 있기 때문.
    """
    found = _outside_fences(list(_SECTION_HEAD_RE.finditer(block)), block)
    heads = [m for m in found if m.group("h")]
    marks = heads or [m for m in found if m.group("b")]
    out = []
    for i, m in enumerate(marks):
        title = (m.group("h") or m.group("b") or "").strip()
        if not title:
            continue
        end = marks[i + 1].start() if i + 1 < len(marks) else len(block)
        tail = m.group("tail") if m.group("b") else ""
        body = (tail or "") + "\n" + block[m.end(): end]
        out.append((title, body.strip()))
    return out


def _find_section(sections, kind):
    """별칭 부분일치로 섹션 본문을 찾는다. 첫 매치 우선."""
    for title, body in sections:
        for alias in _SECTION_ALIASES[kind]:
            if alias in title:
                return title, body
    return "", ""


def _table_rows(body):
    """마크다운 표 → 행 리스트(구분선·헤더 제외). 표가 없으면 빈 리스트."""
    rows = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = split_table_cells(line)
        if not cells or all(re.fullmatch(r":?-{2,}:?", c or "-") for c in cells):
            continue  # 구분선
        rows.append(cells)
    return rows[1:] if len(rows) > 1 else []  # 첫 행 = 헤더


def _table_header(body):
    """마크다운 표의 헤더 행(칸 목록). 표가 없으면 빈 리스트.

    `_table_rows` 는 헤더를 버린다. 열 이름을 모르면 렌더러가 제 이름을
    붙이게 되고, 그 이름이 계획의 열과 어긋난다(실측: `심각도` 열이
    「원인」 밑에 찍혔다).
    """
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("|"):
            return [_strip_md(c) for c in split_table_cells(line)]
    return []


def parse_gate_a_plan(content):
    """CURRENT_SESSION.md 의 Gate A 계획을 사람이 볼 구조로 추출.

    계획이 없거나 형식이 달라 못 읽으면 **빈 dict** 를 돌려준다 —
    렌더러는 그때 계획 섹션을 통째로 생략한다(무회귀).
    """
    empty = {
        "present": False, "files": [], "steps": [], "risks": [],
        "scope_checks": [], "refs": "", "verify": "", "evidence": {},
        "risk_header": [],
    }
    if not content:
        return empty

    block = _plan_block(content)
    if not block.strip():
        return empty

    secs = _sections(block)
    plan = dict(empty, present=True)

    # ── 변경 파일 ──
    # 실측 표기 3종을 모두 받는다(원본 909개 계획 문서 기준):
    #   `**1. \`path\` (수정)**` 굵은 항목 · `1. \`path\` (생성)` 평범한 번호목록 ·
    #   표 양식 · `- \`path\`` 불릿. 번호목록형이 가장 많아 굵기를 선택으로 둔다.
    _, files_body = _find_section(secs, "files")
    if files_body:
        for m in re.finditer(
            r"^(?:\*\*)?\d+\.\s*(.+?)(?:\*\*)?\s*$", files_body, re.MULTILINE
        ):
            plan["files"].append(_clean_file_entry(m.group(1)))
        if not plan["files"]:
            for row in _table_rows(files_body):
                # 모든 칸을 잇는다. 앞 2칸만 이으면 `| # | 저장소 | 경로 |`
                # 표에서 정작 경로가 떨어져 나간다(실측).
                plan["files"].append(
                    _clean_file_entry(" — ".join(c for c in row if c))
                )
        if not plan["files"]:
            for m in re.finditer(r"^[-*]\s+(.+?)\s*$", files_body, re.MULTILINE):
                plan["files"].append(_clean_file_entry(m.group(1)))

    # ── 구현 Step: `1. **제목**` 번호 목록 ──
    _, steps_body = _find_section(secs, "steps")
    if steps_body:
        for m in re.finditer(r"^(\d+)\.\s+(.+?)\s*$", steps_body, re.MULTILINE):
            plan["steps"].append((m.group(1), _strip_md(m.group(2))))
        if not plan["steps"]:
            for m in re.finditer(r"^[-*]\s+(.+?)\s*$", steps_body, re.MULTILINE):
                plan["steps"].append(("", _strip_md(m.group(1))))

    # ── 리스크: 표(`| 리스크 | 원인 | 대응 |`) 우선, 없으면 불릿 ──
    _, risk_body = _find_section(secs, "risks")
    if risk_body:
        for row in _table_rows(risk_body):
            plan["risks"].append([_strip_md(c) for c in row])
        if plan["risks"]:
            plan["risk_header"] = _table_header(risk_body)
        if not plan["risks"]:
            for m in re.finditer(r"^[-*]\s+(.+?)\s*$", risk_body, re.MULTILINE):
                plan["risks"].append([_strip_md(m.group(1))])

    # ── 범위 점검 체크박스: 계획 어디에 있든 전부 수집 ──
    for m in re.finditer(r"^\s*[-*]\s*\[([ xX])\]\s*(.+?)\s*$", block, re.MULTILINE):
        line = m.group(2)
        # 한 줄에 `· [x] …` 로 여러 항목을 몰아 쓴 표기(실측 다수)를 분해
        parts = re.split(r"\s*·\s*\[[ xX]\]\s*", line)
        plan["scope_checks"].append((m.group(1).lower() == "x", _strip_md(parts[0])))
        for extra in parts[1:]:
            plan["scope_checks"].append((True, _strip_md(extra)))

    # 체크박스 없이 산문으로 쓴 범위 점검(실측 다수):
    #   `### Gate A 범위 점검 (R-12): 파일 7개·Step 4개·… → 통과.`
    # 헤딩 줄 자체에 결과가 실리는 형태라 위 체크박스 수집에 안 걸린다.
    if not plan["scope_checks"]:
        for title, body in secs:
            if "범위 점검" not in title:
                continue
            text = (title.split(":", 1)[1] if ":" in title else "") or body
            text = _strip_md(text)
            if text:
                passed = ("통과" in text or "✅" in text) and "미통과" not in text
                plan["scope_checks"].append((passed, text[:200]))
            break

    # ── 폴백: 전용 절 없이 `- 위험: …` 한 줄로 쓴 표기 ──
    # 실측상 전용 `### 리스크` 절이 압도적(56+26+8건)이지만, 짧은 세션은
    # `### 4~10. (요약)` 한 절에 몰아 쓴다. 전용 절을 못 찾았을 때만 인라인
    # 라벨을 줍는다 — 리스크가 조용히 사라지면 사람이 「위험 없음」으로
    # 오독하기 때문이다(빈 화면보다 나쁜 것은 틀린 안심이다).
    if not plan["risks"]:
        for m in re.finditer(
            r"^[-*]\s*(?:\*\*)?(?:위험|리스크)(?:\*\*)?\s*[:：]\s*(.+?)$",
            block, re.MULTILINE,
        ):
            # 한 줄에 `·` 로 여러 건을 이어 쓴 표기를 건별로 끊는다. 이어 붙은
            # 채로 두면 화면에 긴 한 덩어리로 나와 「리스크 1건」으로 오독된다.
            # 괄호 안의 `·` 는 자르지 않는다(설명 중간이라 문장이 깨진다).
            # 구분자는 **공백으로 둘러싼** ` · ` 만 인정한다. 한국어는
            # `nested JSON·배열` 처럼 명사를 붙이는 데도 가운뎃점을 쓰기
            # 때문에, 붙어 있는 `·` 까지 자르면 한 건이 둘로 쪼개진다.
            line = _strip_md(m.group(1))
            depth, cur, parts = 0, "", []
            i = 0
            while i < len(line):
                ch = line[i]
                if ch in "([{（":
                    depth += 1
                elif ch in ")]}）":
                    depth = max(0, depth - 1)
                if (
                    ch == "·"
                    and depth == 0
                    and i > 0
                    and line[i - 1] == " "
                    and i + 1 < len(line)
                    and line[i + 1] == " "
                ):
                    parts.append(cur)
                    cur = ""
                else:
                    cur += ch
                i += 1
            parts.append(cur)
            for part in parts:
                part = part.strip(" ·")
                if part:
                    plan["risks"].append([part])

    _, plan["refs"] = _find_section(secs, "refs")
    _, plan["verify"] = _find_section(secs, "verify")
    if not plan["verify"]:
        m = re.search(
            r"^[-*]\s*(?:\*\*)?(?:검증|Gate D)(?:\*\*)?[^:：]*[:：]\s*(.+?)$",
            block, re.MULTILINE,
        )
        if m:
            plan["verify"] = m.group(1)
    plan["refs"] = _strip_md(plan["refs"])[:400]
    plan["verify"] = _strip_md(plan["verify"])[:400]

    # ── 주장-근거 태그(ⓐ 실측 / ⓑ 파일인용 / ⓒ 추론) 개수 ──
    # ⓒ 가 남아 있으면 「아직 확인 안 한 주장」이 있다는 뜻이다 — 사람이
    # 가장 먼저 봐야 할 신호라 개수를 따로 센다.
    # 태그 범례 표의 행(`| ⓒ 추론 | … |`)은 주장이 아니다 — 빼고 센다.
    # 범례를 적은 계획에 「미검증 주장 1건」이 뜨던 것(엔진 이슈 #3 잔여).
    counted = "\n".join(
        ln for ln in block.splitlines()
        if not _EVIDENCE_LEGEND_RE.match(ln)
    )
    for tag in ("ⓐ", "ⓑ", "ⓒ"):
        # `ⓒ 0건` 처럼 **개수를 적은 표기**는 태그로 세지 않는다. 그것까지
        # 세면 「미검증 주장 0건」이라고 쓴 계획에 경고 타일이 뜬다(실측).
        n = len(re.findall(rf"{tag}(?!\s*\d+\s*건)", counted))
        # 대신 적힌 수는 따로 읽어 **둘 중 큰 값**을 쓴다. 적힌 수를 버리면
        # 「ⓒ 2건」이라고 쓴 계획이 0건으로 나온다(HARNESS-DASH-LEARN-1-a 후속).
        # 과대 표시는 검토자가 확인하게 만들 뿐이지만, 과소 표시는 놓치게 한다.
        # 한 줄 안의 「ⓒ 1건 → … 최종 ⓒ 0건」 은 한 주장의 전후다 — 그 줄의
        # **마지막** 수를 쓴다. 줄끼리는 그대로 큰 값(과소 표시 방지).
        written = []
        for ln in counted.splitlines():
            nums = re.findall(rf"{tag}\s*(\d+)\s*건", ln)
            if nums:
                written.append(int(nums[-1]))
        n = max([n] + written)
        if n:
            plan["evidence"][tag] = n

    return plan


_EVIDENCE_LEGEND_RE = re.compile(
    r"^\s*\|\s*(?:\*\*)?[ⓐⓑⓒ]\s*(?:실측|파일\s*인용|추론)(?:\*\*)?\s*\|"
)


# ─────────────────────────────────────────────────────────────────────
# 이해 브리핑 · Gate B 질문 (HARNESS-DASH-LEARN-1-b-2, 2026-10-14)
#
# gate-a 는 계획 맨 앞에 `### 이해 브리핑` 4항목을, gate-b 는 낸 질문을
# `### 질문 N` + 읽을 곳 + 평가로 적게 한다. 대시보드는 이 둘을 **맨 위**에
# 보여 준다 — 요약(흐름)과 전문(절차 기록 포함)만으로는 「왜·어떻게」를
# 찾기 어려웠다. 못 찾으면 빈 값이고, 렌더러가 안내 문구로 바꾼다.
# ─────────────────────────────────────────────────────────────────────

#: 브리핑 정식 라벨(순서 = 화면 순서).
BRIEFING_LABELS = ("왜 바꾸나", "어떻게 동작하나", "가장 깨지기 쉬운 곳", "되돌리는 법")

#: 규칙화 전 시범 계획(2026-10-11, 2건)이 쓴 라벨 → 정식 라벨.
_BRIEFING_ALIASES = {"왜 하는가": "왜 바꾸나", "핵심 동작": "어떻게 동작하나"}

#: 평가 자리표시 — gate-b 템플릿의 한·영 문구. 이것만 「평가 전」이다.
_EVAL_PLACEHOLDER_RE = re.compile(
    r"\(\s*(?:답변\s*후\s*기록|평가\s*전|filled after the answer)\s*\)", re.IGNORECASE
)

_BRIEF_ITEM_RE = re.compile(r"^[-*]\s+\*\*([^*\n]+?)\*\*\s*[:：]?\s*(.*)$")


def _labeled_items(body):
    """`- **라벨**: 본문` 목록 → [(라벨, 본문)]. **들여쓴** 이어진 줄만 본문에 붙인다.

    `**왜 바꾸나:**` 처럼 콜론을 굵은 글씨 안에 넣은 표기도 같은 라벨이다.
    들여쓰지 않은 다른 줄(뒤에 덧붙인 문단·일반 글머리)은 앞 항목에 붙이지
    않는다 — 붙이면 메모 문단이 「되돌리는 법」 카드에 섞였다(코드 리뷰 실측).
    """
    items, attach = [], False
    for line in body.splitlines():
        m = _BRIEF_ITEM_RE.match(line.strip()) if not line[:1].isspace() else None
        if m:
            label = m.group(1).strip().rstrip(":：").strip()
            items.append([label, m.group(2).strip()])
            attach = True
        elif not line.strip():
            continue
        elif items and attach and line[:1].isspace():
            items[-1][1] = (items[-1][1] + " " + line.strip()).strip()
        else:
            attach = False
    return [(k, v) for k, v in items]


def parse_comprehension(content):
    """이해 브리핑 4항목과 Gate B 질문을 읽는다.

    반환: `{"briefing": [(정식 라벨, 본문)…],  # 정식 라벨 순서, 찾은 것만
            "missing": [빠진 정식 라벨…],     # 브리핑 절이 없으면 빈 목록
            "questions": [{"title", "text", "where", "evaluated"}…]}`

    브리핑 **절 자체가 없으면** `briefing`·`missing` 모두 빈 목록이다 — 「절이
    없음」과 「일부 항목 빠짐」을 렌더러가 다르게 말해야 하기 때문이다.
    """
    out = {"briefing": [], "missing": [], "questions": []}
    if not content:
        return out
    try:
        return _parse_comprehension(content, out)
    except Exception:  # 자유 산문 — 못 읽으면 빈 값(대시보드는 계속 뜬다)
        return {"briefing": [], "missing": [], "questions": []}


def _parse_comprehension(content, out):
    """`parse_comprehension` 본체. 예외는 호출부가 가둔다."""

    _, a_block = _gate_block(content, "A")
    for title, body in _sections(a_block):
        if "이해 브리핑" not in title:
            continue
        found = {}
        for label, text in _labeled_items(body):
            label = _BRIEFING_ALIASES.get(label, label)
            if label in BRIEFING_LABELS and label not in found:
                found[label] = text
        out["briefing"] = [(lb, found[lb]) for lb in BRIEFING_LABELS if lb in found]
        out["missing"] = [lb for lb in BRIEFING_LABELS if lb not in found]
        break

    _, b_block = _gate_block(content, "B")
    for title, body in _sections(b_block):
        if not title.startswith("질문"):
            continue
        fields = dict(_labeled_items(body))
        # 질문 본문 = 라벨 줄이 나오기 전까지의 글
        text_lines = []
        for line in body.splitlines():
            if _BRIEF_ITEM_RE.match(line.strip()):
                break
            if line.strip():
                text_lines.append(line.strip())
        evaluation = ""
        for key, val in fields.items():
            if "평가" in key or "재질문" in key:
                evaluation += val
        # 자리표시(「(답변 후 기록)」)만 있으면 아직 평가 전이다. 괄호로 감싼
        # 실제 평가(「(통과 — 정확히 답함)」)까지 자리표시로 보면, 끝난 질문이
        # 「지금 답할 질문」으로 다시 뜬다(코드 리뷰 실측).
        evaluated = bool(evaluation.strip()) and not _EVAL_PLACEHOLDER_RE.fullmatch(
            evaluation.strip()
        )
        out["questions"].append({
            "title": title,
            "text": " ".join(text_lines),
            "where": fields.get("읽을 곳", ""),
            "evaluated": evaluated or "통과" in title,
        })
    # 새 읽기는 따로 가둔다 — `gate_b_trigger` 도 이 함수의 브리핑으로 되돌리기 판정을 한다.
    try:
        verify = _parse_plan_verification(content)
    except Exception:
        verify = {}
    if verify:
        out["verify"] = verify
    return out


# ─────────────────────────────────────────────────────────────────────
# 계획 검증 Gate B · Gate D 결과 (DASH-GATEB-VERIFY-1, 2026-12-18)
#
# v2.0.0 의 Gate B 는 질문 대신 `### 검증 항목` 표와 「계획 변경」 줄을 쓰고,
# Gate D 는 항목마다 통과·실패·검증 못 함·잘못 켬을 적는다. 사용자는 대시보드
# 맨 위만 보고 승인하므로 이 결과를 맨 위 이해 패널이 읽는다.
# ─────────────────────────────────────────────────────────────────────

#: Gate D 요약 줄(gate-d 3-B). 굵게·글머리를 걷은 뒤 맞춘다 — 스킬은 굵은 줄을 시킨다.
_D_SUMMARY_RE = re.compile(r"^검증 항목\s*[:：]\s*통과\s*\d+")
_UNVERIFIED = "검증 못 함"
#: 「검증 못 함」 칸의 머리(말과 바로 뒤 구분 기호). 상자 앞머리가 이미 「⚠️ 검증 못 함 —」이라 떼지 않으면 같은 말이 두 번 보인다.
_UNVERIFIED_HEAD = re.compile(r"^검증 못 함[\s—–\-:：·]*")


def _last_gate_block(content, letter):
    """`## Gate <letter>` 블록이 여럿이면 **마지막** 본문. 다시 돈 Gate D 의 결과가 새것이다."""
    heads = list(re.finditer(rf"^##\s+Gate {letter}[^\n]*\n", content, re.MULTILINE))
    if not heads:
        return ""
    rest = content[heads[-1].end():]
    nxt = re.search(r"^##\s+", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def _parse_plan_verification(content):
    """새 Gate B 표와 Gate D 결과 → 맨 위 「계획 검증」 상자 값. Gate B 표가 없으면(옛 문서) 빈 dict.

    반환: `{"ids", "reviewer", "undo", "changed", "gate_d", "d_summary", "unverified"}` —
    `changed` 는 None(「계획 변경」 줄 없음) · ""(없음) · 글(있음의 내용).
    Gate B 표에서는 「검증 못 함」을 찾지 않는다 — 점검표 원문의 조건문(「못 하면 검증 못 함」)이
    그대로 옮겨진다. Gate D 는 결과 표 꼴이 정해져 있지 않아(실제 두 건이 다르다) 절 머리·칸 이름에
    기대지 않고, 블록 안 모든 표 행에서 「검증 못 함」으로 **시작**하는 칸을 찾는다.
    """
    import os
    import sys

    # 실행 cwd 가 이 폴더가 아닐 수 있다 — 렌더러·동기화 진입점과 같은 규약으로 경로를 넣는다.
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    from fresh_review import checks, reviewer_rows, verify_block

    rows = checks(content)
    if not rows:
        return {}
    block = verify_block(content)
    undo = ""
    for title, body in _sections(block):
        if "되돌리기 판정" not in title:
            continue
        for line in body.splitlines():
            text = _strip_md(re.sub(r"^[-*+]\s+", "", line.strip()))
            if text and not text.startswith(("새 문맥 검토", "계획 변경")):
                undo = text
                break
        break
    changed = None
    m = re.search(r"\*\*계획 변경\*\*\s*[:：]\s*(.*)", block)
    if m:
        value = m.group(1).strip()
        if value.startswith("없음"):
            changed = ""
        elif value.startswith("있음"):
            changed = value[2:].strip(" —-:：") or "있음"
        else:
            changed = value

    d_block = _last_gate_block(content, "D")
    d_summary, unverified = "", []
    for line in d_block.splitlines():
        s = line.strip()
        if s.startswith("|"):
            cells = split_table_cells(s)
            if len(cells) < 2 or not any(_strip_md(c).startswith(_UNVERIFIED) for c in cells[1:]):
                continue
            head = _strip_md(cells[0]).split()
            # 칸 경계가 있는 여기서 「검증 못 함」 칸의 머리만 뗀다 — 결과 칸이 몇째 칸이든 같다.
            parts = [_strip_md(c) for c in cells[1:]]
            parts = [_UNVERIFIED_HEAD.sub("", t, count=1) if t.startswith(_UNVERIFIED) else t for t in parts]
            unverified.append((head[0] if head else "?", " · ".join(t for t in parts if t)))
            continue
        text = _strip_md(re.sub(r"^[-*+]\s+", "", s))
        if _D_SUMMARY_RE.match(text):
            d_summary = text
    return {
        "ids": [_strip_md(r.get("ID", "")) or "?" for r in rows],
        "reviewer": reviewer_rows(content),
        "undo": undo,
        "changed": changed,
        "gate_d": bool(d_block.strip()),
        "d_summary": d_summary,
        "unverified": unverified,
    }


# ── 계획 검증에서 빠진 것 (GATE-B-GAP-NOTICE-1, 2026-12-24) ──
# 자율로 이어진 긴 대화에서 모델이 만든 문서 생성 스크립트가 `### 되돌리기 판정` 을 제목만 찍고 구현으로 넘어갔다.
# 18회차가 그대로 끝났는데 매 회차 돈 대시보드 · 원장 스크립트가 빈칸을 읽고도 말하지 않았다. 둘이 아래 함수로 말한다.

#: 조건 없이 켜는 점검 항목(gate-b Step 1). C2 는 문서만 고치는 작업에서 DOC 행이 대신한다(CHECKLIST.md).
_ALWAYS_ON = ("C1", "C2", "C3", "C4", "C8")
_DOCUMENT_FILES = (".md", ".html", ".txt", ".pdf", ".docx", ".pptx", ".xlsx", ".hwpx")
#: 검토 기록 줄 — 값이 있어야 기록이다(라벨만 찍은 줄은 빈칸이다). Gate A~D 어디에 적었든 친다 — Gate D 에 적은 검토를
#: 없다고 하면 이미 한 검토를 다시 시키게 된다. 하지 않은 이유를 적은 줄도 기록이다 — 읽는 사람이 알 수 있다.
_REVIEW_RECORD = re.compile(r"^[ \t]*[-*][ \t]+\*\*[^*\n]*새 문맥 검토[^*\n]*\*\*[ \t]*[:：]?[ \t]*[^\s:：]", re.MULTILINE)
#: 판정기(`gate_b_trigger.py`)의 출력 꼴. 같은 절의 검토 기록이나 덧붙인 글을 판정으로 읽지 않는다.
_UNDO_VERDICT = re.compile(r"^\W*(미발동|발동|판정 불가)[ \t*`]*(?:[—–:(-]|$)")
#: 영역 판정이 아닌 줄 — 스크립트가 넣는 「보조 스킬 —」 줄만 있는 절이 채워진 것처럼 보였다(AREA-GAP-NOTICE-1).
#: 「판정 불가 —」는 계획을 쓰기 전에 돌린 판정기의 출력이다.
_NOT_AREA = re.compile(r"^\W*(?:(?:뺀 |더한 )?보조 스킬|companion_skills|판정 불가)")
_NO_UNDO, _NO_REVIEW, _NO_ROWS = "되돌리기 판정 없음", "새 문맥 검토 기록 없음", "늘 켜는 항목 빠짐"
_NO_AREA = "영역 판정 없음"
_UNDECIDED, _NO_TABLE = "새 문맥 검토를 켤지 정하지 않음", "검증 항목 표를 읽지 못함"


def _written_verdict(block):
    """`### 되돌리기 판정` 절에 적힌 판정(발동 · 미발동 · 판정 불가). 없으면 빈 글."""
    for title, body in _sections(block):
        if "되돌리기 판정" in title:
            for line in [title.split("되돌리기 판정", 1)[1], *body.splitlines()]:
                m = _UNDO_VERDICT.match(line)
                if m:
                    return m.group(1)
    return ""


def _area_judged(block):
    """`### 검증 영역` 절에 영역을 말하는 줄이 하나라도 있나. 손으로 적은 꼴도 친다 — 판정기의 출력 꼴만 받지 않는다."""
    return any(re.search(r"\w", line) and not _NOT_AREA.match(line)
               for title, body in _sections(block) if title.startswith("검증 영역")
               for line in body.splitlines())


def gate_b_gaps(content):
    """계획 검증 Gate B 블록에서 빠진 것의 목록. 그 블록에 `### 검증 항목` 절이 없는 문서(옛 형식)는 빈 목록이다.

    `parse_comprehension` 안에서 부르지 않는다 — `decide` 가 되돌리기 판정기를 거쳐 그 함수를 다시 불러 끝없이 돈다.
    계산이 오류로 끝나면 빈 목록이 아니라 「확인하지 못함」을 넣는다 — 조용하면 다 된 것으로 읽힌다."""
    if not re.search(r"^###[ \t]+검증 항목", content or "", re.MULTILINE):
        return []
    gaps = []
    try:
        from fresh_review import CHECKS_SECTION, checks, decide, undecided_rows, verify_block
        from gate_b_trigger import listed_paths

        block, plan = verify_block(content), _plan_block(content)
        if not CHECKS_SECTION.search(block):
            return []
        if not _area_judged(block):
            gaps.append(_NO_AREA)
        written = _written_verdict(block)
        if not written:
            gaps.append(_NO_UNDO)
        ids = set(re.findall(r"[A-Z]+\d+", " ".join(r.get("ID", "") for r in checks(content))))
        files = listed_paths(_find_section(_sections(plan), "files")[1])
        documents = any(i.startswith("DOC") for i in ids) and files and all(
            f.lower().endswith(_DOCUMENT_FILES) for f in files)
        absent = [i for i in _ALWAYS_ON if i not in ids and not (i == "C2" and documents)]
        if not ids:
            gaps.append(f"{_NO_TABLE}(비었거나 꼴이 다름)")
        elif absent:
            gaps.append(f"{_NO_ROWS}({' · '.join(absent)})")
        recorded = [plan, block, _last_gate_block(content, "C"), _last_gate_block(content, "D")]
        if not _REVIEW_RECORD.search("\n".join(recorded)):
            due, why = decide(content)
            undecided = undecided_rows(content)
            if due:
                gaps.append(f"{_NO_REVIEW}({why})")
            elif written == "발동":       # 판정기가 못 보는 것을 사람이나 모델이 발동으로 적었다 — `decide` 는 적힌 판정을 읽지 않는다
                gaps.append(f"{_NO_REVIEW}(판정을 발동으로 적음 — C4 의 검토자 칸을 ● 로 고치고 돌린다)")
            elif undecided:
                gaps.append(f"{_UNDECIDED}({' · '.join(undecided)})")
    except Exception as e:
        gaps.append(f"계획 검증을 확인하지 못함({type(e).__name__})")
    return gaps


def gate_stage(content):
    """대시보드 표의 「현재 Gate」 칸이 말하는 단계 — 첫 Gate 글자(A~E). 못 읽으면 빈 글."""
    m = re.search(r"^\|\s*현재 Gate\s*\|([^|\n]*)", content or "", re.MULTILINE)
    m = re.search(r"(?<![A-Za-z])[A-E](?![A-Za-z])", m.group(1)) if m else None
    return m.group(0) if m else ""


def gate_b_gap_notice(gaps, closing=False):
    """빠진 것 → 모델이 읽을 알림. `closing` 은 회차를 닫는 자리 — 구현이 끝났으니 「가기 전에」라고 말할 수 없다."""
    import os

    if not gaps:
        return ""
    here = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
    lines = [f"⚠️  계획 검증(Gate B)이 덜 됐다 — {' · '.join(gaps)}"]
    if closing:
        lines.append("- 이 회차의 Gate B 블록을 지금 채운다. 검토에서 나온 지적은 다음 할 일로 남긴다. "
                     "다음 회차는 구현하기 전에 아래를 한다.")
    else:
        lines.append("- 다음 단계로 가기 전에 채운다. 검토가 계획을 바꾸면 계획부터 고치고, 사용자가 정할 일이 나오면 "
                     "묻는다(자율 진행이면 막힘으로 적는다).")
    def has(*heads):
        return any(g.startswith(heads) for g in gaps)

    failed = has("계획 검증을 확인하지 못함")
    if has(_NO_AREA):
        lines.append(f'- python3 "{here}/gate_areas.py" CURRENT_SESSION.md — 나온 줄을 `### 검증 영역` 아래에 적는다(「보조 스킬 —」 줄이 '
                     "이미 있으면 새 줄로 바꾼다). 그 영역의 점검 항목 가운데 조건이 맞는 것을 표에 더하고, 뺄 영역은 이유를 적는다")
    if has(_NO_TABLE):
        lines.append("- `### 검증 항목` 표를 gate-b 스킬의 점검표(`CHECKLIST.md`)로 채운다")
    if has(_NO_ROWS):
        lines.append("- 빠진 항목은 `### 검증 항목` 표에 행으로 더한다. 해당이 없으면 그 이유를 답 칸에 적는다")
    if has(_UNDECIDED):
        lines.append("- 그 항목의 검토자 칸을 ● 나 — 하나로 정한다")
    if has(_NO_UNDO) or failed:
        lines.append(f'- python3 "{here}/gate_b_trigger.py" CURRENT_SESSION.md — 나온 줄을 `### 되돌리기 판정` 아래에 적는다')
    if has(_NO_UNDO, _NO_REVIEW, _UNDECIDED) or failed:
        lines.append(f'- python3 "{here}/fresh_review.py" CURRENT_SESSION.md — 나온 안내대로 한다')
    if failed:
        lines.append("- 위 명령도 오류를 내면 하네스 훅 폴더에 파일이 빠졌는지 본다")
    lines.append("- 세션 문서를 스크립트로 찍고 있으면, 빈 절을 찍지 않고 위 일을 하도록 그 스크립트도 고친다")
    return "\n".join(lines)


#: 레인 판정 블록의 라벨 (S6, 2026-10-22). SKILL_DETAIL.md §Lane Routing 의 예시와 같아야 한다
#: — 엔진 린트가 그 예시를 이 함수로 읽어 확인한다. 새 형식(LANE-LOOP-1-c, 2026-11-24): 스킬은 `멈춤 트리거`·
#: `표시 트리거` 를 가르친다. 옛 형식(`걸린 트리거`)도 `parse_lane_decision` 이 그대로 읽는다 — 옛 스킬 사본용.
LANE_LABELS = ("레인", "멈춤 트리거", "표시 트리거", "기준 커밋", "수락 명령")
#: 걸린·멈춤 트리거 칸의 「없음」 — 뒤에 줄표나 괄호로 이유를 붙여도 된다(LANE-NONE-REASON-1). 짧은 하이픈은 받지 않는다:
#: `_labeled_items` 가 들여쓴 줄을 이어 붙여, 「없음」 아래의 목록 `- 스키마 변경` 이 이유로 읽힌다.
_NONE_CELL = re.compile(r"없음\.?(?:\s*[—–(（].*)?")


def gate_d_recorded(content):
    """세션 문서의 Gate D 블록에 `self-debug N회`·`FIX-B N건` 표지가 둘 다 있는가.

    gate-d 가 두 표지를 Gate D 블록에 쓰게 하고(루프를 안 돌았으면 `self-debug 0회`), error-topics 가드도 같은 표지를
    읽는다. 쓰는 곳: lane-scope-guard(자율 레인 Gate E 진입), gate-e-sync-guard(✅E 를 쓴 대화, 2026-10-28).
    """
    found = gate_d_markers(content)
    return found["self_debug"] is not None and found["fix_b"] is not None


#: Gate D 표지 — (키, 정규식). gate-d 가 쓰고 가드·카드·원장·error-topics 가드가 읽는다.
_GATE_D_MARKERS = (("self_debug", r"self-debug\s*(\d+)"), ("fix_b", r"FIX-B\s*(\d+)\s*건"),
                   ("dep", r"DEP\s*(\d+)\s*건"))


def gate_d_markers(content):
    """Gate D 표지 → `{"self_debug", "fix_b", "dep"}` (못 찾으면 None).

    Gate D 를 다시 돌면 `## Gate D` 블록이 여럿이다. 아래(새) 블록부터 `self-debug`·`FIX-B` 를 **둘 다** 가진 첫 블록
    하나에서 세 값을 읽는다 — 한 결과에 다른 회차의 값이 섞이지 않는다. 그런 블록이 없으면 첫 블록(옛 동작). 첫 블록만
    읽으면 재검증에서 바뀐 수가 카드·원장에 낡게 남고, 첫 블록에 표지가 없을 때 Gate E 가드가 막았다(GATE-D-LAST-1).
    마지막 블록만 읽지 않는 것은 재검증 블록에 표지를 빠뜨렸을 때 새 정지를 만들지 않으려는 것이다.
    """
    content = content or ""
    heads = list(re.finditer(r"^##\s+Gate D[^\n]*\n", content, re.MULTILINE))
    blocks = []
    for h in heads:
        rest = content[h.end():]
        nxt = re.search(r"^##\s+", rest, re.MULTILINE)
        blocks.append(rest[: nxt.start()] if nxt else rest)
    both = [b for b in blocks if re.search(_GATE_D_MARKERS[0][1], b) and re.search(_GATE_D_MARKERS[1][1], b)]
    block = both[-1] if both else (blocks[0] if blocks else "")
    found = {}
    for key, rx in _GATE_D_MARKERS:
        m = re.search(rx, block)
        found[key] = int(m.group(1)) if m else None
    return found


def parse_lane_decision(content):
    """Gate A 계획의 `### 레인 판정` 블록을 읽는다 (S6, 2026-10-22).

    반환: `{"lane": "자율"|"검토", "reasons": [검토로 떨어진 이유…],
            "triggers": str, "base_commit": str, "acceptance": [명령…], "files": [경로…],
            "split": bool, "stop_triggers": str, "flag_triggers": str}`

    새 형식(LANE-LOOP-1-a, 2026-11-23): `멈춤 트리거` 라벨이 있으면 그 칸이 「없음」(뒤의 이유는 `_NONE_CELL`)이어야 자율이고,
    `표시 트리거` 는 막지 않고 돌려주기만 한다(`split: True`). 라벨이 없으면 옛 형식 — `걸린 트리거` 가
    「없음」이어야 한다. 두 라벨이 섞이면 검토다.

    대시보드 파서들과 극성이 **반대**다 — 칸 하나라도 비었거나 형식이 다르거나
    예외가 나면 「검토」다(fail-closed). 레인 범위 훅(S7)이 이 결과로 자율 레인을
    열지 정하므로, 못 읽은 계획이 자율로 새면 안 된다.
    """
    out = {"lane": "검토", "reasons": [], "triggers": "", "base_commit": "",
           "acceptance": [], "files": [], "split": False, "stop_triggers": "", "flag_triggers": ""}
    try:
        return _parse_lane_decision(content or "", out)
    except Exception:
        return dict(out, lane="검토", reasons=["레인 판정 블록을 읽지 못함"])


def _parse_lane_decision(content, out):
    """`parse_lane_decision` 본체. 예외는 호출부가 가둔다."""
    secs = _sections(_plan_block(content))
    _, body = next(((t, b) for t, b in secs if "레인 판정" in t), ("", ""))
    if not body:
        out["reasons"].append("레인 판정 블록 없음")
        return out
    items = dict(_labeled_items(body))
    lane = _strip_md(items.get("레인", ""))
    out["triggers"] = _strip_md(items.get("걸린 트리거", ""))
    out["split"] = "멈춤 트리거" in items
    out["stop_triggers"] = _strip_md(items.get("멈춤 트리거", ""))
    out["flag_triggers"] = _strip_md(items.get("표시 트리거", ""))
    base = _strip_md(items.get("기준 커밋", ""))
    out["acceptance"] = re.findall(r"`([^`\n]+)`", items.get("수락 명령", ""))

    _, files_body = _find_section(secs, "files")
    entries = re.findall(r"^(?:\*\*)?\d+\.\s*(.+?)(?:\*\*)?\s*$", files_body, re.MULTILINE)
    paths = [re.search(r"`([^`\n]+)`", e) for e in entries]
    out["files"] = [p.group(1) for p in paths if p]

    reasons = out["reasons"]
    if not re.fullmatch(r"자율(?:\s*[(（].*)?", lane):
        reasons.append(f"레인 값이 자율이 아님: {lane or '(비어 있음)'}")
    if out["split"]:
        if "걸린 트리거" in items:
            reasons.append("옛 라벨(걸린 트리거)과 새 라벨(멈춤 트리거)이 섞임")
        if not _NONE_CELL.fullmatch(out["stop_triggers"]):
            reasons.append(f"멈춤 트리거: {out['stop_triggers'] or '(비어 있음)'}")
    elif not _NONE_CELL.fullmatch(out["triggers"]):
        reasons.append(f"걸린 트리거: {out['triggers'] or '(비어 있음)'}")
    if re.fullmatch(r"[0-9a-f]{7,40}", base):
        out["base_commit"] = base
    else:
        reasons.append("기준 커밋이 커밋 해시가 아님")
    if not out["acceptance"]:
        reasons.append("수락 명령이 `백틱` 명령으로 적혀 있지 않음")
    if not entries or len(out["files"]) != len(entries):
        reasons.append("변경 파일 목록에 `경로` 가 없는 항목이 있음")
    if not reasons:
        out["lane"] = "자율"
    return out


def _clean_file_entry(text):
    """파일 항목에서 경로와 변경유형을 최대한 평이하게 남긴다."""
    return _strip_md(text)


def _strip_md(text):
    """마크다운 강조·백틱 제거 + 공백 정리(HTML 이스케이프는 렌더러 책임)."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# ─────────────────────────────────────────────────────────────────────
# 시각화 보조 (DASHBOARD-PLAN-VIZ-2, 2026-09-25)
#
# 1차(VIZ-1)는 총계 타일 말고는 전부 텍스트 목록이라 **「잘 꾸민 목록」**이었다.
# 사용자 판정: 「화면은 잘 보이는데 시각적인 자료가 없다」. 아래 두 함수는
# 이미 파싱해 둔 값에서 **그릴 수 있는 형태**를 뽑는다 — 새 파싱은 없다.
# ─────────────────────────────────────────────────────────────────────

#: 경중 판정 키워드. 실측 빈도(909개 계획 문서): 사소 70 · 경미 18 ·
#: 위험 낮음/낮은 위험 8 · 심각 6 · 위험 높음 1.
#: 압도적으로 **낮은 쪽 표현만** 쓰인다 — 그래서 기본값을 「보통」으로 두고,
#: 낮다고 **명시한 것만** 낮춘다. 안 적힌 위험을 낮음으로 칠하면 화면이
#: 「전부 안전하다」고 거짓말한다.
_RISK_LOW = ("사소", "경미", "위험 낮음", "낮은 위험", "무시 가능", "영향 없음")
_RISK_HIGH = ("심각", "치명", "위험 높음", "높은 위험", "데이터 손실", "유실")


def risk_severity(cells):
    """리스크 행 → "high" | "med" | "low".

    표 형식이면 셀 전체를, 불릿이면 그 문장을 본다. 판정 근거는 **본문 표현**
    뿐이다 — 점수를 지어내지 않는다(일반 confidence 점수는 승인 화면
    안티패턴으로 지목된 것이라 쓰지 않는다).
    """
    text = " ".join(str(c) for c in cells)
    if any(k in text for k in _RISK_HIGH):
        return "high"
    if any(k in text for k in _RISK_LOW):
        return "low"
    return "med"


def group_files(files):
    """변경 파일 목록 → [(디렉터리, [파일명, ...]), ...].

    **어디에 몰렸는지**를 보여주기 위한 묶음이다(blast radius 패턴에서
    「주요 그룹핑」에 해당). 경로가 아닌 항목(설명문 등)은 `""` 그룹으로
    모아 그대로 보여준다 — 버리면 계획에 있던 줄이 화면에서 사라진다.
    """
    groups = {}
    order = []
    for entry in files:
        # `path/to/x.py (수정)` 에서 경로 부분만 떼어 본다
        head = entry.split(" ")[0].strip("`")
        if "/" in head:
            directory, _, name = head.rpartition("/")
            directory += "/"
            rest = entry[len(head):].strip()
            label = f"{name} {rest}".strip()
        else:
            directory, label = "", entry
        if directory not in groups:
            groups[directory] = []
            order.append(directory)
        groups[directory].append(label)
    return [(d, groups[d]) for d in order]


def scope_gauges(checks):
    """범위 점검 체크박스 → [(라벨, 현재값, 한도), ...].

    `변경 파일 ≤ 7개 (2개)` 처럼 **한도와 실제치가 같은 줄에** 적히는 표기
    (실측 다수)에서 두 수를 뽑아 막대로 그릴 수 있게 한다. 둘 다 못 찾으면
    그 항목은 게이지에서 빠지고 체크 목록으로만 남는다.
    """
    out = []
    for _ok, text in checks:
        limit = re.search(r"≤\s*(\d+)", text)
        actual = re.search(r"\((?:실측\s*)?(\d+)\s*(?:개|건)?", text)
        if not (limit and actual):
            continue
        label = re.split(r"\s*≤", text)[0].strip()
        out.append((label, int(actual.group(1)), int(limit.group(1))))
    return out


# ─────────────────────────────────────────────────────────────────────
# 전체 계획 중 지금 (DASH-PLAN-PROGRESS-1-a, 2026-11-22)
#
# 계획 문서(plan_tier 1 의 `## Phase N` 절)에서 지금 Phase 의 위치와 완료 기준 진행을 읽는다. 진행률의 분모는
# 완료 기준 체크박스다 — 세션 표는 세션이 끝날 때 한 줄씩 붙어 「끝난 행 ÷ 표의 행」이 거의 늘 100% 다(사용자 선택).
# ─────────────────────────────────────────────────────────────────────

_PHASE_HEAD = re.compile(r"^##[ \t]+Phase[ \t]+(\d+)\b[ \t]*[—–:\-]?[ \t]*(.*)$", re.M)
_ANY_H2 = re.compile(r"^##[ \t]+\S", re.M)
#: 완료 기준 한 줄 — 상태와 글. 레인 카드의 `lane_card.CRITERION` 과 같은 식이다(갈라지면 시험이 실패한다)
_CHECKBOX = re.compile(r"^[ \t]*[-*][ \t]+\[([ xX])\][ \t]*(.*?)[ \t]*$", re.M)
#: 표의 첫 칸이 세션 이름인가 — 앞에 날짜가 붙은 이름(`2026-12-24_TURN-2`)도 받는다. 날짜만 있는 칸·「합계」는 세지 않는다
_SESSION_ID_CELL = re.compile(r"(?:\d{4}-\d{2}-\d{2}_)?[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+")
_DONE_MARK = re.compile(r"✅\s?E")
_CHAIN = re.compile(r"(\d+)\s*/\s*(\d+)")
_ROW_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
#: 문단이 아닌 줄의 머리 — 하위 제목·표·목록·번호 목록·코드 블록·가로줄
_NOT_PROSE = re.compile(r"#{1,6}[ \t]|\||[-*+][ \t]|\d+[.)][ \t]|```|~~~|(?:-{3,}|\*{3,}|_{3,})$")
#: 문장의 끝 — 뒤에 공백이나 글의 끝이 온다. 앞이 숫자면(「1. 」) 끝이 아니다
_SENTENCE = re.compile(r".+?(?<!\d)[.!?](?=\s|$)")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_ROW_MARK = re.compile("[⏹⏸⏳🟡]")
GOAL_CHARS, CRITERION_CHARS, ROW_TITLE_CHARS, RECENT_ROWS = 120, 160, 80, 3


def parse_plan_progress(plan_text, session_id="", work_topic=""):
    """계획 문서 글 → Phase 위치·완료 기준·세션 행 수·목표와 최근 세션, 나눈 회차.

    지금 Phase 는 ① 지금 세션 ID 가 든 절 ② 없으면 세션 행의 가장 최근 날짜가 가장 늦은 Phase(같으면 뒤 자리, 날짜가
    하나도 없으면 마지막 자리 — 세션 행은 끝날 때 붙는다, 추정)
    ③ 그것도 없으면 완료 기준이 남은 첫 Phase 순으로 찾고, 찾은 방법을 `current_by` 로 돌려준다. Phase 머리가 없거나
    읽다가 실패하면 `{"present": False}` — 대시보드의 다른 패널처럼 틀린 값보다 빈칸이 낫다.
    """
    try:
        return _parse_plan_progress(plan_text or "", (session_id or "").strip(), work_topic or "")
    except Exception:
        return {"present": False}


def _clip(text, limit):
    text = _strip_md(text)
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _phase_goal(lines):
    """Phase 제목 바로 아래 첫 문단의 첫 문장. 표·목록이 먼저면 목표를 적지 않은 문서라 비운다.

    인용(`>`) 문단과 주석은 건너뛴다 — 실제 문서에서 인용은 하네스가 적은 표 쓰는 법이었다. `:` 로 끝나거나
    문장부호 없는 굵은 글씨 하나뿐이면(`**흐름**`) 목록의 이름표다.
    """
    prose = []
    for line in (ln.strip() for ln in _COMMENT.sub("", "\n".join(lines)).split("\n")):
        if line and not line.startswith(">"):
            if _NOT_PROSE.match(line):
                break
            prose.append(line)
        elif prose:
            break
    if re.fullmatch(r"\*\*[^*.!?]+\*\*", " ".join(prose)):
        return ""
    whole = _strip_md(" ".join(prose))
    found = _SENTENCE.match(whole)
    first = found.group(0) if found else whole
    return "" if first.endswith((":", "：")) else _clip(first, GOAL_CHARS)


def _recent_rows(rows):
    """가장 늦은 날짜가 적힌 세션 행부터 — 같은 날이면 뒤에 적힌 행, 날짜 없는 행은 맨 끝.

    제목 칸의 날짜와 앞날은 기한이라 읽지 않는다. ✅ 는 끝난 행(`✅E`)에만 — `A ✅ · B ✅ · C 진행` 은 아직 진행 중이다.
    """
    today = date.today().isoformat()
    dated = [(max((d for d in _ROW_DATE.findall(" ".join(r[2:])) if d <= today), default=""), i, r) for i, r in enumerate(rows)]
    out = []
    for day, _, cells in sorted(dated, key=lambda d: d[:2], reverse=True)[:RECENT_ROWS]:
        status = " ".join(cells[2:])
        mark = _DONE_MARK.search(status) or _ROW_MARK.search(status)
        out.append({
            "id": _strip_md(cells[0]),
            "title": _clip(cells[1], ROW_TITLE_CHARS) if len(cells) > 1 else "",
            "mark": mark.group(0)[0] if mark else "",
            "date": day,
        })
    return out


def _phase_details(lines, boxes, rows):
    """화면에만 쓰는 값 — 목표·기준 글·최근 세션. 여기서 난 오류는 빈 값으로 막는다: 같은 파서를 쓰는 자율 레인의
    목표 판정(`lane_card.loop_verdict`)이 화면용 값 때문에 「Phase 없음」으로 멈추면 안 된다."""
    try:
        return {
            "goal": _phase_goal(lines),
            "criteria": [(state in "xX", _clip(label, CRITERION_CHARS)) for state, label in boxes],
            "recent": _recent_rows(rows),
        }
    except Exception:
        return {"goal": "", "criteria": [], "recent": []}


def _parse_plan_progress(text, session_id, work_topic):
    heads = _outside_fences(list(_PHASE_HEAD.finditer(text)), text)
    if not heads:
        return {"present": False}
    h2 = [m.start() for m in _outside_fences(list(_ANY_H2.finditer(text)), text)]
    spans = _fence_spans(text)
    phases, newest = [], []                             # newest: Phase 마다 세션 행의 가장 늦은 날짜("" = 날짜 없음)
    for m in heads:
        end = next((p for p in h2 if p > m.start()), len(text))
        body = text[m.end():end]
        # 코드 블록 안의 체크박스·표는 이 Phase 의 것이 아니다
        base = m.end()
        live = [ln for ln, at in _lines_with_offset(body, base) if not any(a <= at < b for a, b in spans)]
        boxes = [c for ln in live for c in _CHECKBOX.findall(ln)]
        rows = []
        for ln in live:
            if not ln.strip().startswith("|"):
                continue
            cells = split_table_cells(ln)
            if cells and _SESSION_ID_CELL.fullmatch(_strip_md(cells[0])):
                rows.append(cells)
        ids = {_strip_md(r[0]) for r in rows}
        newest.append(max((d for r in rows for d in _ROW_DATE.findall(" ".join(r))), default=""))
        phases.append({
            "num": int(m.group(1)),
            "title": _strip_md(m.group(2)),
            "criteria_done": sum(1 for state, _ in boxes if state in "xX"),
            "criteria_total": len(boxes),
            "rows_done": sum(1 for r in rows if any(_DONE_MARK.search(c) for c in r[1:])),
            "rows_total": len(rows),
            "has_current": bool(session_id) and (session_id in ids
                                                 or re.search(rf"(?<![\w-]){re.escape(session_id)}(?![\w-])", body) is not None),
            **_phase_details(live, boxes, rows),
        })
    current, how = None, None
    for i, p in enumerate(phases):
        if p["has_current"]:
            current, how = i, "session"
            break
    if current is None:
        # 자리 순서가 아니라 가장 최근에 기록된 Phase — 새 세션을 앞 Phase 에 계속 쌓는 실제 문서에서 옛 행만 있는
        # 뒤 Phase(미착수)를 「지금」으로 보였다(DASH-PHASE-GUESS-1). 날짜가 없으면 ""라 자리 순서와 같다.
        with_rows = [i for i, p in enumerate(phases) if p["rows_total"]]
        if with_rows:
            current, how = max(with_rows, key=lambda i: (newest[i], i)), "latest_row"
    if current is None:
        open_ = [i for i, p in enumerate(phases) if p["criteria_done"] < p["criteria_total"]]
        if open_:
            current, how = open_[0], "criteria"
    chain = None
    found = _CHAIN.findall(work_topic)
    if found:
        n, total = int(found[-1][0]), int(found[-1][1])
        if total >= 2 and 1 <= n <= total:
            chain = {"index": n, "total": total}
    return {
        "present": True,
        "phases": phases,
        "current": current,
        "current_by": how,
        "criteria_done": sum(p["criteria_done"] for p in phases),
        "criteria_total": sum(p["criteria_total"] for p in phases),
        "chain": chain,
    }


def _lines_with_offset(body, base):
    """본문 줄과 그 줄이 원문에서 시작하는 위치."""
    pos = base
    for line in body.splitlines(keepends=True):
        yield line.rstrip("\n"), pos
        pos += len(line)
