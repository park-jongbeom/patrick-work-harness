#!/usr/bin/env python3
"""대화 기록에서 Gate 스킬 호출 순서를 읽는다 — 훅 공용 도우미.

훅 입력의 `transcript_path`(JSONL)에서 본 대화가 부른 Gate 스킬을 순서대로 뽑는다.
  - 모델이 Skill 도구로 부른 호출: `input.skill` (플러그인 접두어 `name:gate-x` 허용)
  - 사용자가 직접 입력해 펼쳐진 `/gate-x`: `<command-name>/gate-x</command-name>`
하위 에이전트(isSidechain) 줄은 본 대화의 진행이 아니므로 뺀다. 「gate-」가 없는 줄은
해석하지 않아 큰 기록에서도 빠르다(11MB 기록 약 50ms, S1 측정).

훅이 막았거나 실패한 Skill 호출은 실행되지 않았으므로 세지 않는다(2026-11-10). 그 호출의 결과 줄은
`"is_error": true` 로 남고 「gate-」 글자가 없을 수 있어, 결과를 기다리는 호출 id 가 든 줄도 읽는다
(기다리는 호출이 없으면 더 훑지 않는다). 재현: Gate D 루프 중 /gate-e 가 막힌 뒤 마지막 Gate 가 e 로
읽혀, test-write-guard 가 새 시험의 수정을 묻지 않았다. 호출 id 가 없거나 결과가 아직 없으면 지금처럼
부른 것으로 본다.

대화 기록은 비동기로 쓰여 현재 턴의 최신 줄이 아직 없을 수 있다(공식 hooks 문서).
호출하는 훅은 이 지연을 감안해 판정 방향을 정해야 한다.

`autonomous_approved`·`lane_approval` 은 사용자가 「자율 레인 승인」을 직접 썼고 그 승인이 아직 살아 있는지 본다(S7,
반복 목표는 LANE-LOOP-1-a). 스킬 본문(`isMeta`)과 대화 압축 요약(`isCompactSummary`)도 user 줄로 기록되므로 뺀다
— gate-a 본문에 이 문구가 있다.

`continuous_request`·`handed_over` 는 사용자가 「내일 오전 10시까지 계속 진행해라」처럼 시각을 정해 연속 작업을 맡겼는지 본다
(CONTINUOUS-RUN-1, 2026-12-24). 글자 맞추기뿐이라 이 파일에 둔다 — 다른 모듈에서 가져오면 그 모듈이 깨졌을 때 `lane_approval` 의
예외 처리가 진짜 레인 승인까지 「승인 아님」으로 돌려 범위 가드가 조용히 꺼진다.

`wrote_to` 는 본 대화의 쓰기 도구(Edit·Write·MultiEdit)와 Bash 명령이 어떤 파일에 어떤 글자를 써 넣었는지 본다(2026-10-28).

쓰는 곳: test-write-guard.py(S1), lane-scope-guard.py(S7), gate-e-sync-guard.py(Gate D 기록),
harness_report.py(사용 보고서의 Gate 순서), fresh-cycle-notice.py(앞 회차 여부·`context_tokens` 로 문맥 크기·맡긴 말),
continuous_run.py(맡긴 대화인가).
"""

import bisect
import json
import re

GATE_SKILL = re.compile(r"(?:^|:)gate-([a-e])$")
GATE_COMMAND = re.compile(r"<command-name>/(?:[\w-]+:)?gate-([a-e])</command-name>")
#: 띄어쓰기를 뺀 「자율레인 승인」도 같은 승인이다 — 사용자가 친 36회 중 2회가 그 꼴이었고 가드가 켜지지 않았다(LANE-PHRASE-SPACE-1,
#: 2026-12-14). JSON 그대로의 줄에도 대 보므로 빈칸만 허용한다(`\s` 로 넓히면 줄과 푼 글의 답이 갈린다).
AUTONOMOUS_APPROVAL = re.compile(r"자율 *레인 *승인")


class _Tagged:
    """여는 태그부터 그 짝까지를 지운다 — 쓰는 쪽은 정규식처럼 `_TAGGED.sub("", 글)` 로 부른다.

    붙여 넣은 글은 닫는 태그에도 여는 태그와 같은 id 가 붙는다(`</pasted_content id="7d6e">`). 그 짝을 먼저 찾는다 — 속성 없는 꼴만
    보던 식은 실제 붙여넣기 62건을 하나도 지우지 못했고, 남의 글에 든 승인 문구가 승인으로 읽힐 수 있었다(2026-12-24).
    정규식 하나(`<…>.*?</…>`)로 쓰지 않는다: 짝 없는 태그마다 글 끝까지 훑어 SVG 90KB 를 붙여 넣은 입력에서 10초가 걸렸다.
    """

    _OPEN = re.compile(r"<([\w-]+)([^<>]*)>")
    _CLOSE = re.compile(r"</([\w-]+[^<>]*)>")

    def sub(self, repl, text):
        closing = {}                                    # 닫는 태그의 글 → (시작, 끝) 목록
        for m in self._CLOSE.finditer(text):
            closing.setdefault(m.group(1), []).append(m.span())
        out, pos = [], 0
        for m in self._OPEN.finditer(text) if closing else ():
            if m.start() < pos:                         # 이미 지운 태그 안
                continue
            for key in (m.group(1) + m.group(2), m.group(1)):
                spans = closing.get(key, ())
                i = bisect.bisect_left(spans, (m.end(),))
                if i < len(spans):
                    out += [text[pos:m.start()], repl]
                    pos = spans[i][1]
                    break
        return "".join(out) + text[pos:]


_TAGGED = _Tagged()
_PHASE_TARGET = re.compile(r"phase\s*(\d+)", re.I)
#: 시각을 정해 맡긴 말의 두 조각 — 「…시까지」와 「계속」·「멈추지 말」. 이 서버의 사용자 입력 전체에서 맡긴 말 4개만 걸린다(2026-12-24)
_CLOCK_END = re.compile(r"(?:\d{1,2}\s*시(?:\s*(?:반|\d{1,2}\s*분))?|\b\d{1,2}:\d{2}|정오|자정|오전|오후|아침|점심|저녁|새벽|밤)"
                        r"\s*(?:(?:이?전|쯤|정도)\s*)?까지")
_KEEP_GOING = re.compile(r"계속|(?:멈추|쉬)지\s*(?:말|않|마)")
#: 「계속」 뒤에 지난 일을 말하는 글자가 없는 것 — 「어제 저녁까지 계속 실패하던 것」은 맡긴 말이 아니고 「하던 작업 계속 진행해라」는 맡긴 말이다
_KEEP_GOING_NOW = re.compile(rf"(?:{_KEEP_GOING.pattern})(?!.*[던했었았됐])")
_COMMAND_ARGS = re.compile(r"\s*<command-(?:name|message)>.*<command-args>(.*?)</command-args>", re.S)
#: 맡긴 일을 거두는 짧은 말 — 「멈춰」 「이제 그만」 「여기서 중단해라」. 긴 글은 모델이 읽고 규칙 8 로 줄을 지운다
_STOP = re.compile(r"(?!.*(?:왜|안)\s)(?:\S+\s+){0,2}(?:멈춰|그만|중단)(?:해|하|둬|두)?\s*(?:라|자|줘|주세요|세요|요)?[\s.!~]*")


def _awaited(line, pending):
    """결과를 기다리는 호출 id 가 이 줄에 있는가. 기다리는 호출이 없으면 줄을 훑지 않는다."""
    return bool(pending) and any(tid in line for tid in pending)


def _settle(content, pending, failed):
    """user 줄의 도구 결과로 기다리던 호출을 정리한다. 실패(`is_error`)한 호출 id 는 failed 에 넣는다."""
    if not isinstance(content, list):
        return
    for b in content:
        if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
            pending.discard(b["tool_use_id"])
            if b.get("is_error"):
                failed.add(b["tool_use_id"])


def gate_sequence(transcript_path):
    """본 대화가 부른 Gate 글자('a'~'e') 목록. 막힌 호출은 뺀다. 경로가 없거나 못 읽으면 None."""
    if not transcript_path:
        return None
    seq = []      # (Gate 글자, 호출 id — 사용자가 입력한 명령은 None)
    pending, failed = set(), set()
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if "gate-" not in line and not _awaited(line, pending):
                    continue
                try:
                    event = json.loads(line)
                except Exception:
                    continue
                if not isinstance(event, dict) or event.get("isSidechain"):
                    continue
                content = (event.get("message") or {}).get("content")
                if event.get("type") == "assistant" and isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "tool_use" \
                                and block.get("name") == "Skill":
                            m = GATE_SKILL.search(str((block.get("input") or {}).get("skill", "")))
                            if m:
                                seq.append((m.group(1), block.get("id")))
                                if block.get("id"):
                                    pending.add(block["id"])
                elif event.get("type") == "user":
                    _settle(content, pending, failed)
                    texts = [content] if isinstance(content, str) else [
                        b.get("text", "") for b in (content or [])
                        if isinstance(b, dict) and b.get("type") == "text"]
                    for text in texts:
                        seq.extend((m.group(1), None) for m in GATE_COMMAND.finditer(text or ""))
    except Exception:
        return None
    return [gate for gate, tid in seq if tid is None or tid not in failed]


def last_gate(transcript_path):
    """마지막으로 부른 Gate 글자. 없거나 못 읽으면 None."""
    seq = gate_sequence(transcript_path)
    return seq[-1] if seq else None


def _user_texts(event):
    content = (event.get("message") or {}).get("content")
    if isinstance(content, str):
        return [content]
    return [b.get("text", "") for b in (content or []) if isinstance(b, dict) and b.get("type") == "text"]


def autonomous_approved(transcript_path):
    """자율 레인 승인이 지금 살아 있으면 True. 못 읽거나 없으면 False — `lane_approval` 참고."""
    return lane_approval(transcript_path)["approved"]


def _is_user_prompt(texts):
    """사용자가 직접 한 입력인가 — 보이는 글(중단 표시 포함), 직접 친 슬래시 명령, 붙여 넣은 글.

    태그뿐인 줄(작업 알림 `<task-notification>`, 로컬 명령 출력 등)은 하네스·도구가 넣는 줄이다
    (이 서버 엔진 대화 기록 40개 실측, LANE-LOOP-1-a).
    """
    return any(_TAGGED.sub("", t or "").strip() or "<command-name>" in (t or "") or "<pasted_content" in (t or "")
               for t in texts)


def _queued_human_texts(event):
    """모델이 일하는 도중 사용자가 친 글 — 없으면 None (LANE-LOOP-1-b, 2026-11-24).

    이 글은 `user` 줄이 아니라 `attachment` 줄(`queued_command`)로만 남고, 뒤에 같은 글의 `user` 줄이 없다.
    같은 꼴로 작업 알림(`origin.kind: task-notification`)과 하위 에이전트 보고(`peer`)도 오므로 사람(`human`)만 센다
    (이 서버 엔진 대화 기록 11개 실측: 70줄 중 알림 52 · 보고 15 · 사람 3, Claude Code 2.1.289~2.1.314).
    """
    queued = event.get("attachment")
    if event.get("type") != "attachment" or not isinstance(queued, dict) or queued.get("type") != "queued_command":
        return None
    origin = queued.get("origin")
    if not ((isinstance(origin, dict) and origin.get("kind") == "human") or queued.get("humanTurn") is True):
        return None
    prompt = queued.get("prompt")
    if isinstance(prompt, str):
        return [prompt]
    return [b.get("text", "") for b in prompt or [] if isinstance(b, dict) and b.get("type") == "text"]


def continuous_request(text):
    """시각을 정해 연속 작업을 맡긴 말인가. 태그 안의 글(붙여 넣은 글·작업 알림·하위 에이전트 보고)은 보지 않고, 직접 친 슬래시
    명령의 인자(`/gate-a 내일 10시까지 계속 …`)는 본다.

    「자율 레인 승인」이 함께 있으면 좁게 본다 — 여기서 참이면 레인 범위 가드가 꺼진다. `Phase N` 이 있으면 레인 반복의 말이고,
    없으면 시각과 「계속」이 지난 일이 아닌 한 문장에 있어야 맡긴 말이다. 규칙을 건네는 쪽은 넓어도 된다(규칙 첫 줄이 가려 준다).
    """
    text = text or ""
    if not (_CLOCK_END.search(text) and _KEEP_GOING.search(text)):
        return False
    args = _COMMAND_ARGS.match(text)
    visible = _TAGGED.sub("", args.group(1) if args else text)
    if AUTONOMOUS_APPROVAL.search(visible):
        return not _PHASE_TARGET.search(visible) and any(
            _CLOCK_END.search(s) and _KEEP_GOING_NOW.search(s) for s in re.split(r"[.!?\n]", visible))
    return bool(_CLOCK_END.search(visible) and _KEEP_GOING.search(visible))


def handed_over(transcript_path):
    """이 대화가 시각을 정해 맡은 연속 작업 안인가 — 맡긴 뒤 「멈춰」로 거두면 아니다. 못 읽거나 없으면 False."""
    if not transcript_path:
        return False
    handed = False
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if not ("까지" in line or (handed and ("멈춰" in line or "그만" in line or "중단" in line))) \
                        or '"tool_use_id"' in line or not ('"user"' in line or '"queued_command"' in line):
                    continue
                try:
                    event = json.loads(line)
                except Exception:
                    continue
                if not isinstance(event, dict) or any(event.get(k) for k in ("isSidechain", "isMeta", "isCompactSummary")):
                    continue
                texts = _user_texts(event) if event.get("type") == "user" else _queued_human_texts(event)
                text = " ".join(t or "" for t in texts or [])
                if continuous_request(text):
                    handed = True
                elif handed and _STOP.fullmatch(_TAGGED.sub("", text).strip()):
                    handed = False
    except Exception:
        return False
    return handed


def lane_approval(transcript_path):
    """자율 레인 승인 상태 → `{"approved": bool, "target_phase": int | None}` (LANE-LOOP-1-a, 2026-11-23).

    - 켜짐: 사용자 입력의 보이는 글에 「자율 레인 승인」(띄어쓰기 무관)이 있을 때. 같은 글의 `Phase N` 이 반복 목표다.
      시각을 정해 맡긴 말(`continuous_request`)에 든 문구는 레인 승인이 아니다 — 계획에 「자율」 판정이 없으면 범위 가드가 Gate E 에서
      대화를 멈추는데, 사용자는 멈추지 말라고 한 것이다.
    - 꺼짐: 그 뒤 문구 없는 사용자 입력(사용자가 넘겨받음) · 직접 친 `/gate-a` · 목표 없는 승인에서 모델이 부른 gate-a.
      목표가 있으면 모델이 다음 사이클로 부른 gate-a 로는 꺼지지 않는다 — 꺼지면 둘째 사이클부터 범위 가드가 빠진다.
    스킬 본문(`isMeta`)·압축 요약(`isCompactSummary`)·하위 에이전트 줄·도구 결과는 사용자 입력이 아니다.
    모델이 일하는 도중 친 글(`attachment` 줄 — `_queued_human_texts`)은 사용자 입력이다.
    사용자 줄의 JSON 은 승인이 켜진 동안에만 푼다 — 검토 레인 대화의 비용은 그대로다. 그때도 도구 결과 줄
    (`"tool_use_id"`)은 풀지 않는다: 글 블록이 함께 든 줄이 실측 4,108줄 중 0이었고, 풀면 큰 기록에서 3배 느렸다.
    """
    approved, target = False, None
    if not transcript_path:
        return {"approved": False, "target_phase": None}
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if "gate-" not in line and not AUTONOMOUS_APPROVAL.search(line) and not (approved and (
                        ('"user"' in line and '"tool_use_id"' not in line) or '"queued_command"' in line)):
                    continue
                try:
                    event = json.loads(line)
                except Exception:
                    continue
                if not isinstance(event, dict) or event.get("isSidechain"):
                    continue
                if event.get("type") == "assistant":
                    for block in (event.get("message") or {}).get("content") or []:
                        if isinstance(block, dict) and block.get("type") == "tool_use" \
                                and block.get("name") == "Skill":
                            m = GATE_SKILL.search(str((block.get("input") or {}).get("skill", "")))
                            if m and m.group(1) == "a" and target is None:
                                approved = False
                elif event.get("type") in ("user", "attachment"):
                    texts = _user_texts(event) if event.get("type") == "user" else _queued_human_texts(event)
                    if texts is None:
                        continue
                    if any(m.group(1) == "a" for t in texts for m in GATE_COMMAND.finditer(t or "")):
                        approved, target = False, None
                    elif not (event.get("isMeta") or event.get("isCompactSummary")) and _is_user_prompt(texts):
                        visible = " ".join(_TAGGED.sub("", t or "") for t in texts)
                        if AUTONOMOUS_APPROVAL.search(visible) and not continuous_request(visible):
                            m = _PHASE_TARGET.search(visible)
                            approved, target = True, (int(m.group(1)) if m else None)
                        else:
                            approved, target = False, None
    except Exception:
        return {"approved": False, "target_phase": None}
    return {"approved": approved, "target_phase": target if approved else None}


WRITE_TOOLS = {"Edit", "Write", "MultiEdit"}
#: Bash 명령이 파일을 쓰는 표지. 읽기만 한 `grep "✅E" CURRENT_SESSION.md` 를 쓴 것으로 보면 ✅E 없이 끝낸 대화처럼
#: 잡힌다(2026-11-05 재현). `2>/dev/null`·`2>&1` 은 쓰기가 아니다.
SHELL_WRITE = re.compile(r"""(?<![0-9&])>>?\s*(?![&\s]|/dev/null)|\btee\b|\bsed\s+-i|<<|\.write\(|write_text\(|open\([^)\n]*['"][wa]""")


def _written_texts(name, inp):
    if name in WRITE_TOOLS:
        texts = [inp.get("new_string"), inp.get("content")] + [e.get("new_string") for e in inp.get("edits") or []
                                                               if isinstance(e, dict)]
        return inp.get("file_path") or "", [t for t in texts if isinstance(t, str)]
    if name == "Bash":
        cmd = inp.get("command") if isinstance(inp.get("command"), str) else ""
        return (cmd, [cmd]) if SHELL_WRITE.search(cmd) else ("", [])
    return "", []


def wrote_to(transcript_path, filename, pattern):
    """본 대화가 `filename` 에 `pattern`(정규식)에 맞는 글자를 써 넣었는가. 경로가 없거나 못 읽으면 None.

    쓰기 도구는 대상 경로가 `filename` 으로 끝나야 하고, Bash 는 명령에 `filename` 과 글자가 함께 있어야 한다(heredoc).
    하위 에이전트 줄은 뺀다. 현재 턴의 최신 줄은 아직 없을 수 있다 — 호출부는 None·False 를 통과로 다룬다.
    """
    if not transcript_path:
        return None
    rx = re.compile(pattern)
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if filename not in line:
                    continue
                try:
                    event = json.loads(line)
                except Exception:
                    continue
                if event.get("type") != "assistant" or event.get("isSidechain"):
                    continue
                for block in (event.get("message") or {}).get("content") or []:
                    if not (isinstance(block, dict) and block.get("type") == "tool_use"):
                        continue
                    target, texts = _written_texts(block.get("name"), block.get("input") or {})
                    if block.get("name") in WRITE_TOOLS and not target.endswith(filename):
                        continue
                    if filename in target and any(rx.search(t) for t in texts):
                        return True
    except OSError:
        return None
    return False


def invoked(transcript_path, skill):
    """본 대화가 스킬 `skill` 을 불렀는가(Skill 도구 또는 사용자가 입력한 `/skill`). 막힌 호출은 부른 것이 아니다.
    못 읽으면 None."""
    if not transcript_path:
        return None
    rx = re.compile(r"<command-name>/(?:[\w-]+:)?" + re.escape(skill) + r"</command-name>")
    calls = []    # 결과와 짝지을 Skill 호출 id
    pending, failed = set(), set()
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if skill not in line and not _awaited(line, pending):
                    continue
                try:
                    event = json.loads(line)
                except Exception:
                    continue
                if not isinstance(event, dict) or event.get("isSidechain"):
                    continue
                content = (event.get("message") or {}).get("content")
                if event.get("type") == "assistant":
                    for block in content or []:
                        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill" \
                                and str((block.get("input") or {}).get("skill", "")).split(":")[-1] == skill:
                            if not block.get("id"):
                                return True
                            calls.append(block["id"])
                            pending.add(block["id"])
                elif event.get("type") == "user":
                    _settle(content, pending, failed)
                    if not event.get("isMeta") and skill in line and rx.search(json.dumps(content, ensure_ascii=False)):
                        return True
    except OSError:
        return None
    return any(tid not in failed for tid in calls)


def context_tokens(transcript_path, tail_bytes=4 * 1024 * 1024):
    """본 대화의 마지막 응답이 실은 문맥(토큰) — 입력·캐시 생성·캐시 읽기의 합. 사용 보고서의 「문맥」과 같은 셈이다.

    기록 끝 `tail_bytes` 만 읽는다(큰 기록에서도 빠르게 — 응답 줄은 끝 가까이에 있다). 하위 에이전트 줄과 합성 응답은 뺀다.
    못 읽거나 끝부분에 응답이 없으면 None.
    """
    if not transcript_path:
        return None
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - tail_bytes))
            data = f.read()
    except OSError:
        return None
    lines = data.decode("utf-8", errors="replace").splitlines()
    if size > tail_bytes and lines:
        lines = lines[1:]            # 잘린 첫 줄
    for line in reversed(lines):
        if '"assistant"' not in line or '"usage"' not in line:
            continue
        try:
            event = json.loads(line)
        except Exception:
            continue
        if not isinstance(event, dict) or event.get("type") != "assistant" or event.get("isSidechain"):
            continue
        message = event.get("message") or {}
        usage = message.get("usage")
        if message.get("model") == "<synthetic>" or not isinstance(usage, dict):
            continue
        return sum(usage.get(k) or 0 for k in
                   ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return None
