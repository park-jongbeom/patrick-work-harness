#!/usr/bin/env python3
"""계획이 되돌리기 어려운 변경인지 판정한다 (2026-11-05, Gate B 계획 검증 Step 3 — GATE-B-VERIFY-1).

왜: 처음에는 이해도 질문을 되돌리기 어려운 변경으로 좁히려고 만들었다(질문 10회 중 끝까지 답한 회차는 1회). 이해도
게이트가 은퇴한 뒤에는 점검표 C4 를 ● 로 올리고 새 문맥 검토를 부르는 조건이다. 판정을 모델에게 맡기지 않는 것은, 위험 표에 migration 이 있었는데도 모델이 운영 마이그레이션을
「일반」으로 판정했기 때문이다(2026-10-20). 그 변경은 뒤에 운영 기동에 실패했다.

읽는 것: Gate A 블록의 변경 파일 절과 이해 브리핑 「되돌리는 법」뿐이다. 계획 전체를 읽으면 사소 판정 회차까지
걸렸다(과거 12회 재현 측정, 2026-11-05).

걸리지 않는 것: git 으로 되돌릴 수 있는 변경은 넓어도 걸리지 않는다. 그쪽은 Gate D 의 실제 실행이 맡는다.
문서와 시험만 고치는 경로도 뺀다.

출력은 한 줄이고 항상 exit 0 이다 — 판정기가 고장 나서 Gate 를 멈추면 안 된다. 읽지 못하면 「판정 불가」를 내고,
gate-b Step 3 이 같은 기준을 모델이 적용하게 한다. 변경 파일 절 자체가 없으면 계획을 문서에 쓰기 전에 돌린 것이라
다시 돌리라고 적는다(실행 353회 중 28회, 2026-12-15).

쓰는 것: Gate B 블록에 「보조 스킬 —」 줄이 없으면 문서에 넣고 표준 오류로 알린다(`gate_areas.fill_companions`, COMPANION-LINE-1). 블록을
쓴 바로 뒤에 도는 스크립트라 여기서 한다. 문서를 먼저 고치고 판정을 찍는다 — 판정을 먼저 찍으면, 출력을 같은 문서에 이어 붙이는
명령(`tee -a`)이 붙인 판정 줄을 옛 내용으로 덮을 수 있다. 표준 출력은 판정 한 줄뿐이다.

사용:
  python3 gate_b_trigger.py [CURRENT_SESSION.md 경로]
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

PATH_RULES = (
    ("데이터", re.compile(r"(^|/)(migrations?|alembic|flyway|prisma|db/schema|schema)(/|\.)|\.sql$", re.I)),
    ("보안", re.compile(r"(^|/)\.env|(^|/)(auth|security|permissions?|rbac)(/|\.|_|-)", re.I)),
    ("결제", re.compile(r"(^|/)(payments?|billing)(/|\.|_|-)", re.I)),
    ("운영", re.compile(r"(^|/)(deploy|k8s|terraform|helm)(/|$)|\.github/workflows/|(^|/)docker-compose|(^|/)Dockerfile", re.I)),
)
#: 문서·시험은 경로 이름이 같아도 되돌리기 어려운 변경이 아니다(`SECURITY.md`, `tests/auth/`).
IGNORED_PATH = re.compile(r"\.(md|txt|rst)$|(^|/)(docs?|tests?|__tests__|spec|fixtures)/", re.I)
ROLLBACK_WORDS = re.compile(r"마이그레이션|migration|\bDDL\b|ALTER TABLE|DROP TABLE|운영 DB|운영 데이터|백필|backfill|되돌릴 수 없"
                            r"|복구 불가|복구할 수 없|irreversible|되돌리기 어렵|데이터가 남|배포된|이미 나간", re.I)
#: 「되돌릴 수 없는 것은(도) 없다」 — gate-a 가 되돌릴 수 없는 것을 적게 해서 부정하는 문장이 흔하다. 없다고 한 대상이 아래 낱말일
#: 때만 부정이다(앞에 꾸미는 낱말 하나까지). 「되돌릴 수 없는 삭제라 백업도 없다」는 진짜 경고이고, 모르는 낱말이면 경고를 남긴다.
DENIED = r"(?<![가-힣])(?:아무것|것|부분|일|점|변경|상태|항목|작업|동작|전송|배포)(?:\([^)\n]*\))?"
ROLLBACK_DENIAL = re.compile(r"(?:(?:되돌릴|복구할) 수 없는|복구 불가(?:능한)?) +(?:(?!\S*[고며데만] )[^\s.。,—]+ +)?"
                             r"[^\s.。,—]*" + DENIED + r"[은는이가도] *(?:없(?!지 않)|남지 않)"
                             r"|(?:마이그레이션|migration|DDL)[은는이가도]?\s*없", re.I)


def _normalized(path):
    path = path.replace("\\", "/")
    path = path[2:] if path.startswith("./") else path
    return re.sub(r":\d.*$", "", path)      # `a.sql:12` 처럼 줄 번호가 붙은 표기


def classify(paths, rollback):
    """변경 파일과 「되돌리는 법」 글 → {"reasons": [종류마다 첫 근거…]}."""
    reasons = []
    paths = [p for p in map(_normalized, paths) if not IGNORED_PATH.search(p)]
    for kind, rule in PATH_RULES:
        hit = next((p for p in paths if rule.search(p)), None)
        if hit:
            reasons.append(f"{kind}: {hit}")
    word = ROLLBACK_WORDS.search(ROLLBACK_DENIAL.sub("", rollback or ""))
    if word:
        reasons.append(f"되돌리는 법: {word.group(0)}")
    return {"reasons": reasons}


CODE = re.compile(r"`([^`\n]+)`")
LIST_ITEM = re.compile(r"^(?:[-*+]|\d+[.)])\s+(.*)$")
#: 항목 머리에 이어 적은 경로들 — `` `a.py`, `b.sql` (생성) — 설명 `` 에서 설명 앞까지.
LEADING_PATHS = re.compile(r"^(?:`[^`\n]+`(?:\s*(?:[,·、/+]|및|와|과)\s*|\s+)?)+")


def listed_paths(body):
    """변경 파일 절 → 경로 목록. 목록 항목은 머리의 코드 글자들(없으면 첫 코드 글자), 표 행은 코드 글자가 든 첫 칸만 센다.

    절 본문의 코드 글자를 모두 세면 설명 속 `unittest`·`status:` 도 파일이 되어 개수가 부풀고, 설명에 쓴 `.env`·`deploy/`
    로 발동할 수 있었다(#6, 2026-11-17). 첫 코드 글자 하나만 세면 한 항목에 적은 둘째 경로(마이그레이션)를 놓치므로 머리의
    글자들은 모두 센다. 목록·표 모양이 아니어서 아무것도 못 읽으면 예전처럼 모든 코드 글자를 센다 — 못 읽은 것을
    「걸릴 파일 없음」으로 내지 않기 위해서다."""
    from session_dashboard_parsers import split_table_cells

    paths = []
    for line in (body or "").splitlines():
        s = line.strip().replace("**", "")
        if s.startswith("|"):
            cell = next((c for c in split_table_cells(s) if CODE.search(c)), "")
            paths += CODE.findall(cell)
            continue
        m = LIST_ITEM.match(s)
        if not m:
            continue
        head = LEADING_PATHS.match(m.group(1))
        found = CODE.findall(head.group(0)) if head else CODE.findall(m.group(1))[:1]
        paths += found
    return paths or CODE.findall(body or "")


def verdict(content):
    """세션 문서 → {"state": 발동|미발동|판정 불가, "reasons": […], "files": 읽은 파일 수}."""
    unreadable = {"state": "판정 불가", "reasons": [], "files": 0}
    try:
        from session_dashboard_parsers import _find_section, _plan_block, _sections, parse_comprehension
        title, body = _find_section(_sections(_plan_block(content or "")), "files")
        files = listed_paths(body)
        rollback = dict(parse_comprehension(content or "")["briefing"]).get("되돌리는 법", "")
    except Exception:
        return unreadable
    reasons = classify(files, rollback)["reasons"]
    if not reasons and not files:       # 목록을 못 읽은 것을 「걸릴 파일 없음」으로 내면 조용히 통과한다
        return dict(unreadable, missing=not title)
    return {"state": "발동" if reasons else "미발동", "reasons": reasons, "files": len(files)}


def _fill_companions(path):
    """블록에서 빠진 보조 스킬 줄을 넣고 표준 오류에 찍을 줄 목록을 돌려준다. 고장 나도 판정은 나와야 한다."""
    try:
        from gate_areas import fill_companions
        project = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.abspath(path))
        return [f"블록에 넣음 — {ln}" for ln in fill_companions(path, project)]
    except Exception as e:
        return [f"보조 스킬 줄을 넣지 못함 — {type(e).__name__}: {e}"]


def main(argv=None):
    if {"-h", "--help"} & set(sys.argv[1:] if argv is None else argv):      # 사용법을 물은 것은 고장이 아니다
        print(__doc__[__doc__.index("사용:"):].strip())
        return 0
    argv = sys.argv[1:] if argv is None else argv
    path = (argv[0] if argv else "") or os.path.join(os.environ.get("CLAUDE_PROJECT_DIR") or ".", "CURRENT_SESSION.md")
    try:
        with open(path, encoding="utf-8") as f:
            result = verdict(f.read())
    except (OSError, UnicodeDecodeError):
        print(f"판정 불가 — 읽지 못함: {path}")
        return 0
    notices = _fill_companions(path)
    if result["state"] == "발동":
        print("발동 — " + " · ".join(result["reasons"]))
    elif result["state"] == "미발동":
        print(f"미발동 — 변경 파일 {result['files']}개, 해당 없음")
    elif result.get("missing"):
        print("판정 불가 — 세션 문서의 Gate A 블록에 변경 파일 절이 없음(계획을 문서에 쓴 뒤 다시 돌린다)")
    else:
        print("판정 불가 — 변경 파일 목록을 읽지 못함")
    for line in notices:
        print(line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
