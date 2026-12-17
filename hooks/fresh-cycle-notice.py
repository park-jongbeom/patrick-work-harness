#!/usr/bin/env python3
"""새 회차는 새 대화에서 — Gate A 를 부를 때 이 대화가 앞 회차를 이미 마쳤고 문맥이 크면, 시작하기 전에 한 번 멈춰 묻는다
(FRESH-CYCLE-1, 2026-12-08 · 한 줄 알림을 멈춤으로 바꿈 FRESH-CYCLE-2, 2026-12-17).

왜: gate-e 와 /commit-up 끝에 「다음 작업은 새 대화(`/clear`)」가 있는데도, 받은 사용 기록에서 2회차 이상 사이클의
대부분이 앞 회차의 문맥을 100K 토큰 넘게 안고 시작했다(2026-12-02~08: 36회 중 27회). Claude Code 2.1.334 부터 자동 압축
창이 400K 로 줄어 압축이 두 배로 늘었고, 압축 뒤에는 하네스 스킬이 다시 실린다. 끝 안내는 긴 결과 보고 속에 묻히고,
새 회차를 여는 순간(Gate A)에는 아무것도 보이지 않았다.

켜지는 조건(모두): ① Gate A 호출 — 사용자가 입력한 `/gate-a`(UserPromptExpansion) 또는 모델의 Skill 호출(PreToolUse),
② 이 대화가 Gate E 를 이미 불렀다(앞 회차를 마쳤다), ③ 마지막 응답의 문맥이 `MIN_TOKENS` 이상,
④ 자율 레인 승인이 살아 있지 않다 — 사용자가 연속 실행을 골라 이 알림대로 할 사람이 없다.

왜 멈추나: 처음에는 `systemMessage` 한 줄만 보였다. 원문이 있는 알림 24회 중 23회가 모델이 Gate A 를 이미 시작하는 순간에
떠서 고를 틈이 없었고, 20회가 그대로 구현까지 이어졌다(2026-12-17). 유지·철회 기준은 DECISION_LOG 의 FRESH-CYCLE-2.

멈추는 방법: 모델의 Skill 호출은 확인 창(`ask`) — 허용하면 이어 가고 거부하면 멈춘다. 직접 친 `/gate-a` 에는 확인 창이 없어
막고(`block`), `/gate-a 이어서` 로 다시 치면 통과시킨다. 답할 사람이 없는 실행(`claude -p`)에서 `ask` 는 거부가 된다.
못 읽거나 예외가 나면 아무것도 내지 않고 진행한다.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: 사용 보고서의 「이월 ≥100K」 지표와 같은 기준
MIN_TOKENS = 100_000
#: 직접 친 `/gate-a` 의 인자에 이 말이 있으면 이어 가기로 정한 것이다
CONTINUE_WORD = "이어서"


def is_gate_a(payload):
    event = payload.get("hook_event_name", "")
    if event == "UserPromptExpansion":
        return str(payload.get("command_name", "")).split(":")[-1].lstrip("/") == "gate-a"
    if event == "PreToolUse" and payload.get("tool_name") == "Skill":
        return str((payload.get("tool_input") or {}).get("skill", "")).split(":")[-1] == "gate-a"
    return False


def carried_tokens(transcript_path):
    """앞 회차에서 안고 온 문맥의 토큰 수. 멈출 일이 아니면 None."""
    from gate_transcript import autonomous_approved, context_tokens, gate_sequence

    seq = gate_sequence(transcript_path)
    if not seq or "e" not in seq:
        return None
    tokens = context_tokens(transcript_path)
    if tokens is None or tokens < MIN_TOKENS:
        return None
    if autonomous_approved(transcript_path):
        return None
    return tokens


def stop_output(event, tokens):
    """한 번 멈추는 훅 출력 — 글에는 옮기는 법과 이어 가는 법을 모두 적는다."""
    head = (f"[새대화] 이 대화는 앞 작업을 Gate E 까지 마쳤고 지금 문맥이 약 {tokens // 1000}K 토큰입니다. "
            "새 대화에서 시작하면 응답마다 그 대부분을 덜 싣고 자동 압축도 늦어집니다. "
            "이어 갈 일은 세션 문서의 next_action 에 있습니다.\n")
    if event == "UserPromptExpansion":
        return {"decision": "block", "reason": head
                + f"- 새 대화로: `/clear` 뒤 `/gate-a`\n- 이 대화에서 계속: `/gate-a {CONTINUE_WORD}`"}
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": head
        + "- 허용: 이 대화에서 계속\n- 거부: 멈춤 — 그 뒤 `/clear` 를 치고 `/gate-a`\n"
          "(모델에게: 거부되면 Gate A 를 다시 부르지 말고 사용자에게 이 방법을 알린다.)",
    }}


def main():
    try:
        payload = json.load(sys.stdin.buffer)    # 한국어 윈도는 글자로 읽으면 cp949 라 「이어서」가 깨진다
        if not isinstance(payload, dict) or not is_gate_a(payload):
            return 0
        event = payload["hook_event_name"]
        if event == "UserPromptExpansion" and CONTINUE_WORD in str(payload.get("command_args") or ""):
            return 0
        tokens = carried_tokens(payload.get("transcript_path"))
    except Exception:
        return 0
    if tokens is not None:
        print(json.dumps(stop_output(event, tokens), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
