#!/usr/bin/env python3
"""맡긴 연속 작업의 규칙을 건넨다 — 사용자가 「내일 오전 10시까지 계속 진행해라」처럼 시각을 정해 맡겼을 때
(CONTINUOUS-RUN-1, 2026-12-24). 규칙과 판정은 `continuous_run.py` 에 있다.

건네는 때(하네스 세션 문서가 있는 프로젝트만): 맡긴 말이 들어온 순간(UserPromptSubmit — 표준 출력이 문맥에 들어간다),
그리고 맡은 대화가 압축된 뒤(SessionStart 의 `compact`) — 압축되면 앞서 건넨 글이 남는다는 보장이 없다. UserPromptSubmit 은
하위 에이전트의 보고가 돌아올 때도 도는데, 그 글은 태그 안에 있어 맡긴 말로 읽지 않는다.

🔴 파일 이름을 바꾸거나 지우지 않는다. 설치된 PC 의 설정이 이 이름을 부르는데, 없는 파일을 부른 python 은 2 로 끝나고
UserPromptSubmit 에서 2 는 모든 입력을 막는다.

이름은 첫 일에서 왔다: 앞 회차를 마친 큰 대화에서 Gate A 를 부르면 새 대화로 옮길지 물었다(FRESH-CYCLE-1·2). 21번 묻는 동안
거부가 0 이라 뺐다(FRESH-CYCLE-3, 2026-12-25). 그때의 등록(PreToolUse · UserPromptExpansion)이 남은 PC 에서 불려도 아무것도 내지
않는다. 못 읽거나 예외가 나도 마찬가지로 0 으로 끝난다.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def rules_due(payload):
    """지금 연속 작업 규칙을 건넬 때인가."""
    from continuous_run import running
    from gate_transcript import continuous_request

    base = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or "."
    if payload.get("hook_event_name") == "UserPromptSubmit":
        return continuous_request(str(payload.get("prompt") or "")) and any(
            os.path.isfile(os.path.join(base, name)) for name in ("CURRENT_SESSION.md", "SESSION_INDEX.md"))
    return payload.get("source") == "compact" and running(base, payload.get("transcript_path"))


def main():
    try:
        payload = json.load(sys.stdin.buffer)    # 한국어 윈도는 글자로 읽으면 cp949 라 맡긴 말이 깨진다
        if payload.get("hook_event_name") in ("UserPromptSubmit", "SessionStart") and rules_due(payload):
            from continuous_run import RULES

            sys.stdout.write(RULES)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
