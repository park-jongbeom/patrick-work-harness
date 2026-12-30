#!/usr/bin/env python3
"""세션 원장 — Gate E 가 모든 세션의 결과를 한 줄로 남긴다 (2026-10-22).

왜: 하네스를 고칠 근거는 실제 작업의 결과다. 대화 기록(harness_report.py 가 읽는 것)에는 가드의 동작은 남지만,
세션이 무엇을 바꿨는지, 검증이 어땠는지, 사람이 무엇을 바로잡았는지는 남지 않고, 그 기록은 이 PC 에만 있다.
이 스크립트는 세션 문서와 git 에서 결과를 읽어 `<archive_path>/session-ledger.jsonl` 에 한 줄을 덧붙인다
(자율 레인 원장과 같은 폴더, 덧붙이기만 한다). 레인과 상관없이 모든 세션에 쓴다.

스크립트가 읽는 값: 세션 ID, 레인 판정(세션 문서 머리의 「연속 실행」 줄이 살아 있으면 「연속」 — 사람이 계획을 승인하지 않은 회차다), Gate 진행, R/V/D, 일괄 실행, Gate D 표지(self-debug·FIX-B·DEP),
변경 파일·줄 수(기준 커밋이 주어질 때, 세션 문서·하네스 문서 경로 제외), 엔진 버전, 자율 레인 카드 판정.
모델이 넘기는 값(「모델 기록」으로 표시): 모델 ID, 이번 세션에서 사람이 지적하거나 바로잡은 것.
회차를 닫는 자리라 빠진 것도 여기서 말한다(표준 오류, 멈추지 않는다): 계획 검증의 빈칸, 오류 흔적이 있는데 없는 교훈.

`unrecorded` 는 끝났는데 줄이 없는 회차를 찾는다 — 응답 끝의 `gate-e-sync-guard.py` 가 한 번 묻는 데 쓴다(LEDGER-ASK-1).

사용:
  python3 session_ledger.py append [--repo .] [--doc <닫은 회차의 아카이브>] [--base <Gate D 의 기준 커밋>] [--model <모델 ID>] [--finding "내용"]...
"""

import argparse
import datetime
import glob
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

LEDGER_NAME = "session-ledger.jsonl"
SELF_REPORTED = "모델 기록"


def cell(content, label):
    """대시보드 표의 한 칸(`| 라벨 | 값 |`)."""
    m = re.search(rf"^\|\s*{re.escape(label)}\s*\|\s*([^|\n]*?)\s*\|", content, re.M)
    return m.group(1) if m else ""


def engine_version(repo, manifest_dirs=None):
    """플러그인 매니페스트(이 스크립트와 함께 배포된 것) → 없으면 프로젝트의 harness-answers.yml.

    매니페스트 자리는 설치 방식마다 다르다 — 플러그인·저장소는 훅 폴더의 위, install.sh 는 훅 폴더 안이다. 위 폴더만 보면
    install.sh 로 깐 PC 에서는 프로젝트 설정에 적힌 옛 값을 냈다(2026-11-11). 찾는 순서는 전송 스크립트
    (`harness-feedback-sync.py`)와 같다. 대시보드 맨 윗줄의 버전도 이 함수로 읽는다."""
    root = os.path.dirname(HERE)
    for d in manifest_dirs if manifest_dirs is not None else [root, os.path.join(root, ".claude-plugin"), HERE]:
        try:
            with open(os.path.join(d, "plugin.json"), encoding="utf-8") as f:
                version = json.load(f).get("version")
            if version:
                old = older_skill_copies(repo, version)
                return {"value": version, "source": "plugin.json", **({"skills": old} if old else {})}
        except (OSError, ValueError):
            continue
    recorded = recorded_version(repo)
    return {"value": recorded, "source": "harness-answers.yml"} if recorded else {"value": None, "source": "모름"}


def recorded_version(repo):
    """프로젝트 설정에 적힌 판 — `install.sh --target` 과 `/harness-update` 가 적는다. 없으면 빈 문자열."""
    from lane_card import read

    m = re.search(r'^_engine_version:\s*"?([^"\n]+)"?', read(os.path.join(repo, ".claude", "harness-answers.yml")), re.M)
    return m.group(1).strip() if m else ""


def older_skill_copies(repo, installed):
    """프로젝트가 스킬 사본을 쓰고 그 판이 설치된 훅보다 옛것이면 그 판, 아니면 "" (SKILL-COPY-STALE-1).

    훅은 PC 에 한 벌이라 한 번 깔면 모든 프로젝트가 새 판이 되지만 스킬은 프로젝트마다 사본이다. 훅의 판만 적으면 옛 스킬로 도는
    회차가 새 판의 것으로 보인다. 판을 읽지 못하면 말하지 않는다 — 플러그인으로 깔아 사본이 없는 프로젝트도 여기서 빠진다."""
    if not os.path.isfile(os.path.join(repo, ".claude", "skills", "gate-a", "SKILL.md")):
        return ""
    recorded = recorded_version(repo).lstrip("vV")
    pair = [re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(v).strip().lstrip("vV")) for v in (recorded, installed)]
    if not all(pair):
        return ""
    mine, theirs = (tuple(map(int, m.groups())) for m in pair)
    return recorded if mine < theirs else ""


def lane_card_link(path, session_id):
    from lane_card import read_ledger

    entries = read_ledger(path)
    cards = [e for e in entries if e.get("kind") == "card" and e.get("session_id") == session_id]
    if not cards:
        return None
    card_id = cards[-1].get("card_id")
    verdicts = [e.get("verdict") for e in entries if e.get("kind") == "verdict" and e.get("card_id") == card_id]
    return {"card_id": card_id, "verdict": verdicts[-1] if verdicts else "대기"}


def build_record(repo, base, model, findings, content, closed=None):
    """원장의 한 줄. closed: 아카이브로 뒤늦게 적을 때 그 아카이브를 고친 시각 — 「연속」 은 그때를 기준으로 읽고, 지금 HEAD 는 다른
    회차의 커밋일 수 있어 비운다."""
    from continuous_run import LANE as CONTINUOUS, active
    from lane_card import load_guard, markers, read
    from report_facts import category, changed_files, changed_lines
    from session_dashboard_parsers import parse_current_session, parse_lane_decision

    guard = load_guard(repo)
    flags = []
    mk = markers(content)
    if mk["self_debug"] is None or mk["fix_b"] is None:
        flags.append("Gate D 표지 없음 (self-debug N회 · FIX-B N건)")
    batch = re.search(r"일괄 실행:\s*(C~E|D~E)", content)
    changed = None
    if base:
        exempt = list(guard.SESSION_DOCS) + guard.doc_paths(read(os.path.join(repo, ".claude", "harness-answers.yml")))
        try:
            files = [(s, p) for s, p in changed_files(repo, base)
                     if not any(p == d or p.startswith(d + "/") for d in exempt)]
            lines = changed_lines(repo, base)
            by_cat = {}
            for _, path in files:
                by_cat[category(path)] = by_cat.get(category(path), 0) + 1
            changed = {"files": len(files), "lines": sum(lines.get(p, 0) for _, p in files),
                       "by_category": dict(sorted(by_cat.items()))}
        except Exception as e:  # git 실패는 숫자 대신 사유로
            flags.append(f"변경 수치를 못 읽음 — {e}")
    else:
        flags.append("기준 커밋 없음 — 변경 수치를 세지 않음")
    if closed:
        flags.append("아카이브로 적음 — 커밋을 모름")
    session_id = parse_current_session(content).get("session_id") or "(세션 ID 없음)"
    return {
        "kind": "session", "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "session_id": session_id, "lane": CONTINUOUS if active(content, closed) else parse_lane_decision(content)["lane"],
        "gate_progress": cell(content, "Gate 진행"), "rvd": cell(content, "R/V/D 분해"),
        "batch": batch.group(1) if batch else None,
        "self_debug": mk["self_debug"], "fix_b": mk["fix_b"], "dep": mk["dep"],
        "base": base or None, "head": None if closed else guard.git("rev-parse", "--short", "HEAD")[1].strip() or None,
        "changed": changed, "engine_version": engine_version(repo),
        "model": {"value": model or None, "source": SELF_REPORTED},
        "human_findings": {"count": len(findings), "items": findings, "source": SELF_REPORTED},
        "lane_card": None, "flags": flags,
    }


def lesson_question(repo, content):
    """교훈이 빠졌으면 (깃발, 물음), 아니면 ("", "") — 판정과 글은 `error-topics-guard.py` 의 것이다 (LESSON-GUARD-NONE-1).

    한 응답에서 여러 회차를 이으면 응답 끝에 도는 그 가드가 앞 회차들을 보지 못한다. 가드는 폴더를 환경 변수로 찾는데 이 스크립트를
    부르는 셸에는 그 변수가 없을 수 있어 `--repo` 로 맞춘다. 판정이 죽으면 깃발로 남긴다 — 조용하면 빠진 것이 없다고 읽힌다."""
    from lane_card import read

    try:
        spec = importlib.util.spec_from_file_location("error_topics_guard", os.path.join(HERE, "error-topics-guard.py"))
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        guard.BASE_DIR, guard.REPO_ROOT = repo, os.path.dirname(repo)
        status, sid, dirs, missing = guard.lesson_gap(content, read(os.path.join(repo, "SESSION_INDEX.md")))
        if status not in ("absent", "incomplete"):
            return "", ""
        return "교훈 되물음", ("⚠️  이 회차에 교훈 기록이 빠졌다 — 회차를 닫기 전에 답한다\n" + guard.ask_text(status, sid, dirs, missing)
                          + "\n  원장은 다시 돌리지 않는다 — 깃발 「교훈 되물음」은 닫을 때 물었다는 기록이다.")
    except Exception as e:
        return f"교훈 기록을 확인하지 못함({type(e).__name__})", ""


def same_cycle(a, b):
    """같은 회차의 이름인가 — 한쪽에만 날짜가 붙은 것(`T-1` 과 `2026-12-24_T-1`)은 같고, 날짜가 둘 다 있으면 날짜까지 같아야 한다."""
    dated = r"^\d{4}-\d\d-\d\d_(?=.)"
    a, b = a or "", b or ""
    return a == b or (bool(re.match(dated, a)) != bool(re.match(dated, b)) and re.sub(dated, "", a) == re.sub(dated, "", b))


def unrecorded(repo, current_id, current_done, since):
    """끝났는데 원장에 줄이 없는 회차 → [(세션 ID, 읽을 아카이브 — 지금 세션 문서로 충분하면 "")]. 원장을 둘 곳이 없으면 빈 목록.

    왜: `/gate-e` 를 부르지 않고 닫으면 원장 줄이 빠진다. 한 제품 프로젝트의 72회차 중 28회차가 그랬다.
    지금 세션 문서가 ✅E 인 것과, 한 응답에서 다음 회차로 넘어가 아카이브로만 남은 것을 본다. `since`(이 대화가 시작한 시각, 초) 뒤에
    고친 파일만 본다 — 전에 닫은 회차는 이 대화가 사용자의 지적을 모른다. 세션 문서는 닫은 뒤에도 고치므로, 지금 회차의 아카이브가
    있으면 그 시각으로 가른다. 세션 문서에서 Gate D 블록이 이미 정리됐으면 그 아카이브를 읽게 한다.
    다른 회차의 아카이브는 하루 안에 고친 것만 본다 — 며칠째 열린 대화에서 옛것을 한꺼번에 묻지 않는다. 원장의 마지막 줄로 자르지
    않는다: 앞 회차를 빠뜨리고 다음 회차를 적으면 앞의 것을 영영 못 찾는다. 못 읽는 아카이브 하나가 나머지를 가리지 않는다."""
    from lane_card import ledger_path, read, read_ledger
    from session_dashboard_parsers import gate_d_recorded, parse_current_session

    path = ledger_path(repo, LEDGER_NAME)
    if not path:
        return []
    known = [e.get("session_id") for e in read_ledger(path) if isinstance(e, dict) and e.get("kind") == "session"]
    document = os.path.join(repo, "CURRENT_SESSION.md")
    found = {}
    if (current_done and current_id and not any(same_cycle(current_id, k) for k in known)
            and os.path.getmtime(document) >= since):
        found[current_id] = ""
    recent = max(since, datetime.datetime.now().timestamp() - 86400)
    name = re.sub(r"^\d{4}-\d\d-\d\d_", "", current_id or "")
    for archive in sorted(glob.glob(os.path.join(glob.escape(os.path.dirname(path)), "ARCHIVE_*.md"))):
        try:
            closed = os.path.getmtime(archive)
            if closed < recent and not (current_id in found and archive.endswith(f"_{name}.md")):
                continue
            text = read(archive)
        except (OSError, UnicodeDecodeError):
            continue
        sid = parse_current_session(text).get("session_id")
        if not sid or not re.match(r"\ufeff?final_status:\s*✅\s*E", text) or not gate_d_recorded(text):
            continue
        if same_cycle(sid, current_id):
            if current_id in found and closed < since:
                del found[current_id]
            elif current_id in found and not gate_d_recorded(read(document)):
                found[current_id] = archive
        elif closed >= recent and not any(same_cycle(sid, k) for k in (*known, *found)):
            found[sid] = archive
    return list(found.items())


def cmd_append(args):
    from lane_card import append, ledger_path, read
    try:
        from plan_gaps import gate_b_gap_notice, gate_b_gaps
    except ImportError as e:        # 일부 파일만 복사한 설치 — 줄은 남기고, 확인하지 못했다고 적는다
        missing = f"계획 검증을 확인하지 못함({type(e).__name__})"

        def gate_b_gaps(content):
            return [missing] if re.search(r"^###[ \t]+검증 항목", content or "", re.MULTILINE) else []

        def gate_b_gap_notice(gaps, closing=False):
            return f"⚠️  {' · '.join(gaps)}"

    path = ledger_path(args.repo, LEDGER_NAME)
    if not path:
        print("세션 원장을 남길 곳이 없습니다 — .claude/harness-answers.yml 에 archive_path 가 필요합니다. "
              "Gate E 는 계속하되 이 사실을 보고하세요.", file=sys.stderr)
        return 1
    content = read(args.doc or os.path.join(args.repo, "CURRENT_SESSION.md"))
    if args.doc and not content:
        print(f"읽지 못함: {args.doc} — 원장에 적지 않았다.", file=sys.stderr)
        return 1
    closed = datetime.datetime.fromtimestamp(os.path.getmtime(args.doc)) if args.doc else None
    record = build_record(args.repo, args.base, args.model, args.finding, content, closed)
    record["lane_card"] = lane_card_link(ledger_path(args.repo), record["session_id"])
    gaps = gate_b_gaps(content)
    if gaps:
        record["flags"].append("계획 검증 빠짐 — " + " · ".join(gaps))
    lesson_flag, question = lesson_question(args.repo, content)
    if lesson_flag:
        record["flags"].append(lesson_flag)
    append(path, record)
    changed = record["changed"]
    print(f"세션 원장 기록: {record['session_id']} · 레인 {record['lane']} · "
          + (f"파일 {changed['files']}·{changed['lines']}줄" if changed else "변경 수치 없음")
          + f" · 사람 지적 {record['human_findings']['count']}건"
          + (f" · 깃발: {' / '.join(record['flags'])}" if record["flags"] else ""))
    if gaps:            # 이 회차는 이미 구현됐다 — 다음 회차가 같은 자리를 또 비우지 않게 한다
        print(gate_b_gap_notice(gaps, closing=True), file=sys.stderr)
    if question:
        print(question, file=sys.stderr)
        if args.doc:
            print(f"  「다시 봐도 없음」 줄은 CURRENT_SESSION.md 가 아니라 {args.doc} 에 적는다 — 세션 문서는 다음 회차의 것일 수 있다.",
                  file=sys.stderr)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="세션 원장")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("append")
    p.add_argument("--repo", default=os.environ.get("CLAUDE_PROJECT_DIR") or ".")
    p.add_argument("--doc", default="", help="세션 문서 대신 읽을 아카이브 — 이미 다음 회차로 넘어간 뒤 적을 때")
    p.add_argument("--base", default="", help="Gate D 사실 블록에 쓴 기준 커밋")
    p.add_argument("--model", default="", help="이 세션을 진행한 모델 ID")
    p.add_argument("--finding", action="append", default=[], help="사람이 지적·정정한 것 한 건(여러 번 쓸 수 있다)")
    args = parser.parse_args(argv)
    args.repo = os.path.abspath(args.repo)
    return cmd_append(args)


if __name__ == "__main__":
    sys.exit(main())
