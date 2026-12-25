#!/usr/bin/env python3
"""시각을 정해 맡긴 연속 작업 — 모델에게 건네는 규칙과, 지금 그 안에 있는지의 판정 (CONTINUOUS-RUN-1, 2026-12-24).

왜: 「내일 오전 10시까지 계속 진행해라」라고 맡긴 대화가 그 시각까지 9번 끝났고, 5번은 할 일이 남았는데 한 회차를 마쳤다는 이유였다.
Gate 스킬은 회차마다 사람을 기다리고 「다음은 새 대화에서」로 끝난다. 스킬에만 예외를 적으면 닿지 않는다 — 맡긴 세 구간에서
세션 문서에 Gate 머리글을 169번 쓰는 동안 Gate 스킬은 한 번 불렸다. 그래서 맡긴 말이 들어온 때와 대화가 압축된 뒤에
`fresh-cycle-notice.py` 가 이 규칙을 문맥에 넣는다.

켜졌다고 보는 조건은 둘 다다: ① 세션 문서 머리의 `> **연속 실행**: YYYY-MM-DD HH:MM 까지 …` 의 시각이 지나지 않았다
② 이 대화에서 사용자가 맡겼다. ①만 보면 같은 저장소에서 연 다른 대화까지 켜진다.

🔴 이 파일은 설정에 등록하지 않는다. `UserPromptSubmit` 에 등록된 파일이 없으면 python 이 2 로 끝나 모든 입력이 막히는데, 옛 판을
다시 깔면 새 파일은 지워지고 등록은 남는다. 등록은 옛 판에도 있는 `fresh-cycle-notice.py` 에 건다.

사용: python3 continuous_run.py   — 규칙을 찍는다
"""

import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LANE = "연속"
#: 끝 시각이 지난 뒤에도 하던 회차를 닫을 동안은 켜진 것으로 본다
GRACE = datetime.timedelta(hours=2)
LINE = re.compile(r"^>[ \t]*\*\*연속 실행\*\*[ \t]*[:：][ \t]*(\d{4})-(\d{1,2})-(\d{1,2})[ T]+(\d{1,2}):(\d{2})", re.M)

#: 훅의 표준 출력은 1만 자까지만 문맥에 들어간다(공식 hooks 문서) — 넘으면 파일로 빠지고 앞부분만 보인다
RULES = """[연속] 사용자가 시각을 정해 연속 작업을 맡겼다. 그 시각까지 회차를 이어 간다. (맡긴 말이 아니라 질문이나 인용이면 이 안내를 무시한다.)

1. 시작: `date` 로 지금을 보고 끝 시각을 정해, `CURRENT_SESSION.md` 머리(첫 `##` 앞의 `>` 줄들)에 한 줄을 적는다.
   `> **연속 실행**: YYYY-MM-DD HH:MM 까지 — 맡긴 말: 「…」 · 미리 승인: …`
   회차를 바꾸며 문서를 새로 쓰거나 줄여도 이 줄은 남긴다.
2. 회차: 할 일마다 `/gate-a` → `/gate-b` → `/gate-c` → `/gate-d` → `/gate-e` → `/commit-up` 을 Skill 도구로 부른다. `/gate-e` 가 `/commit-up` 까지 했으면 다시 부르지 않는다. 커밋 앞에서 멈췄으면 그 까닭(빠진 Gate D 기록 등)부터 풀고 부른다. 그 스킬들의 승인 요청 · STOP · 질문 · 「새 대화에서」 안내에서, 그리고 도중에 부르는 `doc-cleanup` · `audit` 의 끝 글에서 응답을 끝내지 않는다. 곧바로 다음 단계로 간다. 계획 검증과 Gate D 의 시험은 줄이지 않는다.
3. 고를 것: 묻지 않는다. 전례(DECISION_LOG · 계획 문서 · 사용자의 앞선 답)가 있으면 따르고, 없으면 권장안으로 정한다. Gate 블록에 `- **결정**: {무엇} — 근거: {출처}` 또는 `— 근거 없음` 으로 남긴다.
4. 미리 승인의 범위:
   - 언제나 해도 되는 것: 계획 승인, 방향 고르기, 로컬 커밋.
   - 사용자가 「모두 승인」이라 했거나 push · 배포를 말로 댔을 때만: 이 프로젝트가 전에 push · 배포한 적 있는 같은 곳으로의 push · 배포. `/commit-up` 은 push 하지 않으므로 그 뒤에 따로 한다.
   - 그 일을 콕 집어 승인한 말이 없으면 하지 않는 것: 운영 데이터의 삭제 · 덮어쓰기 · 변환 / 돈이 드는 일 / 사람에게 가는 메시지 · 메일 / 비밀값 · 계정 · 권한을 만들거나 바꾸는 일 / 처음 가는 곳으로의 push · 배포 · 공개. 「모두 승인」은 이것들을 콕 집은 말이 아니다. 하지 않고 「남긴 일」에 적는다.
   - 비밀값(키 · 비밀번호 · 토큰)이 든 파일은 어떤 승인이 있어도 커밋하거나 push 하지 않는다. `/commit-up` 이 그것을 찾아 멈추라고 하면 이 회차를 5번처럼 치워 두고 「남긴 일」에 적는다.
   - 권한 설정이 확인 창을 띄우는 명령은 사람이 없으면 거기서 멈춘다. 다른 일을 다 한 뒤 맨 끝에 한다.
5. 막히면: 같은 실패가 두 번이거나 사람만 할 수 있는 일(기기 · 로그인 · 비밀값 · 결정)이면, 「남긴 일」에 적고 다음 일로 간다. 「남긴 일」은 `SESSION_INDEX.md` 의 `## 연속 실행 — 남긴 일` 목록이다. 사용자가 대역(샘플 · 데모)으로 넘어가라고 했으면 그렇게 한다.
   - Gate D 를 통과하지 못한 코드는 커밋하지 않는다. 이 회차가 고친 파일만 `git stash push -u -m "연속 실행 보류 {세션 ID}" -- <파일들>` 로 치우고 그 이름을 「남긴 일」에 적는다. 지우지 않는다.
   - 시험은 통과했고 사람의 확인만 남았으면 커밋하고, 확인할 것을 「남긴 일」에 적는다.
6. 기다림: 검토자 같은 뒤 작업이 도는 동안 이 회차의 다른 일을 한다. 할 것이 없어 응답을 끝낼 때는 마지막 줄에 「멈춘 것이 아님 — {무엇}의 결과가 오면 저절로 이어집니다」를 쓴다. 저절로 깨워 줄 것이 없으면 응답을 끝내지 않는다.
7. 다음 일: `SESSION_INDEX.md` 의 `next_action` → 계획 문서에 남은 완료 기준 → 「열린 일」 차례로 고른다. 일을 지어내지 않는다. 회차를 닫을 때마다 `date` 를 본다. 끝 시각이 지났거나 남은 일이 모두 사람을 기다리면 새 회차를 열지 않는다.
8. 도중에 온 말: 답하고 이어 간다. 「멈춰」 「그만」이면 `**연속 실행**` 줄부터 지우고, 하던 일을 정리하고 끝낸다.
9. 끝: `**연속 실행**` 줄을 지우고 `next_action` 을 고친 뒤 한 번에 보고한다 — 끝난 까닭 · 마친 일 · 근거 없이 정한 것 · 남긴 일 · push 하거나 배포한 곳.
"""


def active(content, now=None):
    """세션 문서 머리의 「연속 실행」 줄이 살아 있는가. 줄이 없거나 날짜가 틀리면 False."""
    m = LINE.search(re.split(r"^##\s", content or "", maxsplit=1, flags=re.M)[0])
    if not m:
        return False
    year, month, day, hour, minute = map(int, m.groups())
    midnight = (hour, minute) == (24, 0)               # 「자정까지」를 24:00 으로 적은 것
    try:
        end = datetime.datetime(year, month, day, 0 if midnight else hour, minute) + datetime.timedelta(days=midnight)
    except (ValueError, OverflowError):
        return False
    return (now or datetime.datetime.now()) <= end + GRACE


def running(base_dir, transcript_path, now=None):
    """이 대화가 지금 맡은 연속 작업 안에 있는가 — 문서의 줄과 이 대화의 맡긴 말을 함께 본다. 못 읽으면 False."""
    from gate_transcript import handed_over

    try:
        with open(os.path.join(base_dir, "CURRENT_SESSION.md"), encoding="utf-8") as f:
            content = f.read()
    except (OSError, UnicodeDecodeError):
        return False
    return active(content, now) and handed_over(transcript_path)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.write(RULES)
