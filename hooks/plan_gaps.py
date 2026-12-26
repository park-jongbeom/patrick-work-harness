"""계획 검증(Gate B) 블록에서 빠진 것을 찾고, 모델이 읽을 알림을 만든다 — 대시보드와 세션 원장이 부른다.

`session_dashboard_parsers.py` 에서 글자 그대로 옮겼다(PARSER-SPLIT-1, 2026-12-26). 가져오는 방향은 한쪽뿐이다:
session_dashboard_parsers ← plan_gaps. 파서가 이 모듈을 가져오면 서로 가져오기가 돈다.
"""
import re

from session_dashboard_parsers import _find_section, _last_gate_block, _plan_block, _sections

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
