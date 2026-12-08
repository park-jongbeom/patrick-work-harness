#!/usr/bin/env python3
"""새 회차는 새 대화에서 — Gate A 를 부를 때 이 대화가 앞 회차를 이미 마쳤고 문맥이 크면 한 줄로 알린다 (FRESH-CYCLE-1, 2026-12-08).

왜: gate-e 와 /commit-up 끝에 「다음 작업은 새 대화(`/clear`)」가 있는데도, 받은 사용 기록에서 2회차 이상 사이클의
대부분이 앞 회차의 문맥을 100K 토큰 넘게 안고 시작했다(2026-12-02~08: 36회 중 27회). Claude Code 2.1.334 부터 자동 압축
창이 400K 로 줄어 압축이 두 배로 늘었고, 압축 뒤에는 하네스 스킬이 다시 실린다. 끝 안내는 긴 결과 보고 속에 묻히고,
새 회차를 여는 순간(Gate A)에는 아무것도 보이지 않았다.

켜지는 조건(모두): ① Gate A 호출 — 사용자가 입력한 `/gate-a`(UserPromptExpansion) 또는 모델의 Skill 호출(PreToolUse),
② 이 대화가 Gate E 를 이미 불렀다(앞 회차를 마쳤다), ③ 마지막 응답의 문맥이 `MIN_TOKENS` 이상,
④ 자율 레인 승인이 살아 있지 않다 — 사용자가 연속 실행을 골라 이 알림대로 할 사람이 없다.

막지 않는다 — `systemMessage` 로 사용자에게만 보이고 Gate A 는 그대로 진행한다(Gate B 를 멈춤에서 알림으로 바꾼 것과
같은 선택, 2026-11-17). 못 읽거나 예외가 나면 아무것도 내지 않는다.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: 사용 보고서의 「이월 ≥100K」 지표와 같은 기준
MIN_TOKENS = 100_000


def is_gate_a(payload):
    event = payload.get("hook_event_name", "")
    if event == "UserPromptExpansion":
        return str(payload.get("command_name", "")).split(":")[-1].lstrip("/") == "gate-a"
    if event == "PreToolUse" and payload.get("tool_name") == "Skill":
        return str((payload.get("tool_input") or {}).get("skill", "")).split(":")[-1] == "gate-a"
    return False


def notice(transcript_path):
    """알릴 글. 알리지 않으면 None."""
    from gate_transcript import autonomous_approved, context_tokens, gate_sequence

    seq = gate_sequence(transcript_path)
    if not seq or "e" not in seq:
        return None
    tokens = context_tokens(transcript_path)
    if tokens is None or tokens < MIN_TOKENS:
        return None
    if autonomous_approved(transcript_path):
        return None
    return (f"[새대화] 이 대화는 앞 회차를 Gate E 까지 마쳤고 지금 문맥이 약 {tokens // 1000}K 토큰입니다. "
            "새 회차는 `/clear` 뒤 `/gate-a` 로 시작하면 응답마다 이만큼 덜 싣고 자동 압축도 늦어집니다 — "
            "이어 갈 일은 세션 문서의 next_action 에 있습니다. 이번 Gate A 는 그대로 진행합니다.")


def main():
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or not is_gate_a(payload):
            return 0
        text = notice(payload.get("transcript_path"))
    except Exception:
        return 0
    if text:
        print(json.dumps({"systemMessage": text}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
