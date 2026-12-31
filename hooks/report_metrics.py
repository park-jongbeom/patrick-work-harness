#!/usr/bin/env python3
"""사용 보고서 예측표의 줄(`METRICS`) — DECISION_LOG 대기 예측마다 세는 방법·목표·자료 출처와 그 셈 함수.

새 결정을 DECISION_LOG 에 적으면 이 파일의 `METRICS` 에 한 줄을 더한다(시험 `TestMetricsCoverDecisionLog`).
`harness_report.py` 에서 글자 그대로 옮겼다(REPORT-SPLIT-1, 2026-12-16) — 11-01 뒤 그 파일 커밋 73건 중 36건이 이 줄 하나였다.
가져오는 방향: report_trend ← 이 모듈 ← harness_report. 본체를 가져오지 않는다.
"""

import datetime
import re

from report_trend import TREND_MIN_CYCLES, _version_key, weekly_trend


#: 문맥 비용에서 「하네스 몫」으로 셀 스킬 — skills/ 의 폴더 이름과 같아야 한다(시험이 대조한다).
#: 설치본에는 skills/ 가 옆에 없어서 목록을 박아 둔다.
HARNESS_SKILLS = {"gate-a", "gate-b", "gate-c", "gate-d", "gate-e", "audit", "doc-cleanup", "init", "harness-update",
                  "harness-feedback", "commit-up", "vault-ref", "project-tools"}
#: 위 이름은 보고서 본체의 문맥 셈도 쓴다 — 여럿이 쓰는 이름은 쓰는 가장 아래 모듈에 둔다(서로 가져오기를 피한다).
GATE_B_ASKED = ("confirmed", "answered", "partial", "skipped", "unanswered")


# 제목 앞부분 → (세는 방법, 확인 시점의 목표, 설명). 세는 방법이 None 이면 이 스크립트로 셀 수 없고,
# 설명이 자료 출처다. 새 결정을 기록하면 여기에 한 줄을 더한다 — 줄이 없거나 제목이 바뀌어 빗나가면
# 시험(`TestMetricsCoverDecisionLog`)이 실패한다(REPORT-METRICS-COVER-1: 대기 66건 중 18건이 「미등록」이었다).
def _cards_after(summary, shipped, date, releases):
    """원장 요약 하나에서 그 결정이 실린 판 뒤의 카드 → (확인된 수, 시각을 몰라 가르지 못한 수). 세션 행(`_rows_after`)과 같은
    규칙 — 받은 요약은 그 PC 가 그 판 이상을 처음 본 시각부터, 판 시각이 없는 요약(이 PC 의 보고서)은 결정일부터."""
    since, seen = date, summary.get("versions_seen")
    if seen and releases:
        since = min((at for v, at in seen.items() if shipped and (_version_key(v) or ()) >= shipped), default=None)
        if since is None:                       # 아직 릴리스하지 않았거나 그 PC 가 그 판을 쓴 적이 없다
            return 0, 0
    cards, times = summary.get("cards", 0), summary.get("times")
    if times is not None:
        return sum(1 for t in times if t[:19] >= since[:19]), max(0, cards - len(times))
    # 시각 목록이 없는 옛 요약 — 첫·마지막 날짜는 그 PC 의 지역 날짜라 하루 여유를 두고, 걸치면 모른다고 한다
    day, margin = datetime.date.fromisoformat(since[:10]), datetime.timedelta(days=1)
    if (summary.get("first") or "") > (day + margin).isoformat():
        return cards, 0
    if (summary.get("last") or "9") < (day - margin).isoformat():
        return 0, 0
    return 0, cards


def _cards():
    """카드 원장 요약의 카드 수 — 예측표가 세션 행 대신 원장 요약을 넘긴다. 요약의 합을 그대로 쓰면 릴리스 전 카드까지 들어가
    12-08·09 에 낸 변경 넷이 카드 150장으로 확인 시점에 닿은 것처럼 나왔다(REPORT-COUNT-1, 2026-12-14)."""
    def count(ledgers, shipped, date, releases):
        got = [_cards_after(s, shipped, date, releases) for s in ledgers]
        return sum(sure for sure, _ in got), sum(unsure for _, unsure in got)
    count.ledger = True
    return count


def _sum(key):
    return lambda rows: sum(r.get(key, 0) for r in rows)


def _guard(name, field):
    return lambda rows: sum(r["guards"].get(name, {}).get(field, 0) for r in rows)


def _guard_reason_sessions(rows):
    """엔진 밖 훅의 차단 사유가 실린 세션 수(GUARD-REASONS-1)."""
    return sum(1 for r in rows if r.get("guard_reasons"))


def _vault_sessions(rows):
    """볼트 발췌가 들어간 하네스 세션 수. 옛 판의 행은 맥락 칸 없이 실행 시간만 있다 — 출력이 없는 세션 시작 훅은 기록에 남지
    않으므로, 시간이 있고 오류가 없으면 들어간 것으로 센다(VAULT-COUNT-1)."""
    count = 0
    for r in rows:
        g = (r.get("guards") or {}).get("vault-context.py") or {}
        count += bool(r.get("gates") and (g.get("context") or ("ms_median" in g and not g.get("error"))))
    return count


def _later_cycles(rows):
    """2회차 이상 사이클 수 — 대화 하나에서 이어 간 회차(문맥의 `carry` 둘째부터, FRESH-CYCLE-1)."""
    return sum(len(((r.get("context") or {}).get("carry") or [])[1:]) for r in rows)


def _small_review_cycles(rows):
    """검토 레인의 작은 회차(파일 1~2·줄 ≤ 30) 수 — 원장 줄의 크기(`ledger_cycles`, LEDGER-CYCLE-SIZE-1)."""
    return sum(1 for r in rows for c in r.get("ledger_cycles") or []
               if c[3] == "검토" and c[0] is not None and 1 <= c[0] <= 2 and c[1] <= 30)


def _a_to_c(rows):
    """Gate A 다음 Gate B 스킬 호출 없이 Gate C 로 간 세션 수. Gate 순서는 스킬 호출만 센다 — 자율 레인(설계상 Gate B 없음)과
    모델이 스킬 없이 처리한 Gate B 도 세니 건너뜀의 하한이 아니다(CHECKPOINT-JUDGE-13). skill_usage_aggregator 의
    「이해도 생략(a→c)」은 2026-12-16 부터 자율 레인 대화를 따로 센다(AGG-LANE-AC-1) — 이 셈은 판정 끝난 예측 줄 그대로 둔다."""
    count = 0
    for r in rows:
        after_a = False
        for g in (r.get("gates") or "").split():
            if g == "a":
                after_a = True
            elif g == "b":
                after_a = False
            elif g == "c" and after_a:
                count += 1
                break
    return count


def _skill(name):
    return lambda rows: sum(r["skills"].get(name, 0) for r in rows)


def _special(key):
    return lambda rows: sum(r["special"].get(key, 0) for r in rows)


def _gate_a(rows):
    return sum(r["gates"].split().count("a") for r in rows)


def _fresh(key):
    return lambda rows: sum((r.get("fresh_review") or {}).get(key, 0) for r in rows)


def _gate_b_asked(rows):
    return sum((r.get("gate_b") or {}).get(k, 0) for r in rows for k in GATE_B_ASKED)


METRICS = [
    ("Gate A 가 과거 교훈을", _gate_a, 20, "Gate A 실행 수. 「교훈 조회」 절 유무는 아카이브에서 본다"),
    ("「교훈 조회」 절을 Stop 훅으로", _gate_a, 20, "Gate A 실행 수(위 항목과 같은 자료)"),
    ("/init 과 /harness-update 가 교훈", _skill("harness-update"), 1, "/harness-update 실행 수"),
    ("error_topics 항목은", None, 20, "교훈 파일(error_topics) — 새 항목의 근거 칸"),
    ("엔진 배포 파일 일관성", None, 3, "엔진 저장소 git log — 손 수정 커밋"),
    ("교훈마다 엔진/프로젝트", None, 20, "교훈 파일의 「엔진 후보」 표시"),
    ("문구 변경의 재생 비교", None, None, "사용자 결정"),
    ("시험 쓰기 가드는", _guard("test-write-guard.py", "ask"), 1, "시험 쓰기 가드의 확인 창 수"),
    ("변조 가드는 세션 중 커밋도", _special("tamper_session_commit"), 10, "세션 커밋 경고 수(오탐 여부는 사람이 판정)"),
    ("이해도 대기 가드는", _special("comprehension_earlier_plan"), 10, "「이전 계획의 미답 질문」 알림 수"),
    ("사용 집계기는 현행 A→E", _sum("c_to_e"), None, "C 직후 E(검증 누락) 수 — 확인 시점 2027-01"),
    ("「C~E 일괄」「D~E 일괄」", _sum("batch_requests"), 5, "일괄 요청 수(Gate D 실행 여부는 세션의 gates 열)"),
    ("Gate 스킬의 대시보드 배선", None, None, "엔진 저장소의 hooks.json 변경"),
    ("/init 세션 문서 틀", _skill("init"), 1, "/init 실행 수"),
    ("Gate A 가 레인을 판정하되", None, None, "아카이브의 레인 판정 절, 재생 측정"),
    ("레인 범위 가드는 쓰기 전에", _guard("lane-scope-guard.py", "ask"), 10, "레인 가드 확인 창 수"),
    ("자율 레인은 일괄 실행에", _cards(), 10, "자율 레인 카드 수(원장 요약) — 미판정은 「자율 레인 카드」 표"),
    ("레인 가드는 플러그인과 install.sh", _guard("lane-scope-guard.py", "fired"), None, "레인 가드 발동 수와 소요 시간(세션 표)"),
    ("레인 가드가 Gate D 기록을", _cards(), 10, "자율 레인 카드 수(원장 요약) — Gate D 건너뜀은 Gate 순서 표"),
    ("사전 등록 — 자율 레인의", _cards(), 20,
     "자율 레인 카드 수(원장 요약) — 심각·14일 안 후속 수정은 「자율 레인 카드」 표, 사람 입력은 가드 표 아래 줄"),
    ("자율 레인을 「목표 Phase 까지 반복」으로", _sum("lane_cycles"), 20,
     "반복 사이클 수(`lane_card.py card --target`) — 반복 5회가 먼저면 그때. 판정은 카드 원장"),
    ("자율 레인 반복의 사이클 판정을", _sum("lane_loops"), 5,
     "목표가 있는 「자율 레인 승인」 수 — 끝난 이유는 세션 행의 `lane_verdicts`"),
    ("자율 레인 반복을 스킬 절차로", _sum("lane_loops"), 5,
     "목표가 있는 「자율 레인 승인」 수 — 순서 어긋남은 카드 원장의 체크한 기준과 `lane_verdicts` 의 멈춤"),
    ("자율 레인 반복을 문서와 사용 보고서에", _sum("lane_loops"), 5,
     "목표가 있는 「자율 레인 승인」 수 — 사이클 수(`lane_cycles`)를 카드 원장과 맞댄다"),
    ("하네스 문맥 비용을 사용 보고서가", lambda rows: sum(1 for r in rows if _engine_skill_session(r)), 10,
     "최신 엔진(플러그인·install.sh)으로 하네스 스킬을 적재한 세션 수 — 몫은 「문맥 비용」 표"),
    ("모델 판정 재생은 사례마다 두 번", None, None, "다음 재생 측정"),
    ("docker 가드는 남기되", _guard("docker-command-guard.py", "deny"), 10, "docker 가드 거부 수(정탐 여부는 사람이 판정)"),
    ("사용 보고서는 알림 꼬리표를", None, None, "월간 보고서 가드 표의 대문자 꼬리표 행 수"),
    ("사용 보고서가 JSON 으로 거부한 가드를",
     lambda rows: _guard("lane-scope-guard.py", "deny")(rows) + _guard("comprehension-pending-guard.py", "deny")(rows), None,
     "레인·이해도 대기 가드 거부 수 — 도구 결과 「hook error: [레인]/[이해도]」 수와 맞댄다"),
    ("이해도 원장 만료 알림은 최근 만료", None, None, "원장의 verified 갱신 수(R0 전후 한 달)"),
    ("최신 엔진 대조 실험", None, None, "어려운 과제 대조 실험(재료는 저장소 밖)"),
    ("제품 저장소의 실제 과거 작업 재생", None, None, "계약을 문장에 적지 않은 재생 실험"),
    ("Gate E 가드가 이 대화에서 Gate D", _guard("gate-e-sync-guard.py", "block"), 10, "Gate E 가드 차단 수(사유는 메시지 — 오탐은 사람이 판정)"),
    ("제품 저장소 재생 2차", None, None, "범위 가드 절차를 고칠지의 사용자 결정"),
    ("범위 가드 확인 실험", None, None, "일괄 중 FIX-B 이월·Gate B 전 일괄 승인 처리의 사용자 결정"),
    ("Gate B 전에 받은 일괄 승인은", _a_to_c, None, "Gate A 다음 Gate B 스킬 호출 없이 Gate C 로 간 세션 수(자율 레인·스킬 없이 처리한 Gate B 포함) — 확인 시점 R0 뒤 한 달"),
    ("사용 집계기가 플러그인 스킬 이름을", None, None, "다음 월간 집계(skill_usage_aggregator)와 다음 동기화의 린트"),
    ("커밋 메시지 가드가 -am", None, 3, "엔진 저장소 릴리스 — 정당한 커밋이 막힌 경우"),
    ("Gate B 스킵은 증거가 아니다", _gate_b_asked, 20, "Gate B 질문 회차 수 — 결과는 「Gate B 회차」 표, 스킵 행 통과는 대화 기록"),
    ("Gate B 는 되돌리기 어려운 변경에만", _gate_b_asked, 10, "Gate B 질문 회차 수 — 답함·스킵은 「Gate B 회차」 표"),
    ("이해도 원장 만료 알림 훅과", None, None, "R0 뒤 사용 보고서의 훅 오류 수"),
    ("자체 점검 결함을 고친다", None, None, "R0 뒤 사용 보고서의 Gate 순서와 가드 차단 수"),
    ("skill-usage-auto 훅과 빈 문서를 뺀다", None, None, "R0 뒤 사용 보고서의 훅 오류 수"),
    ("Gate 산출물은 대시보드 위쪽", None, None, "R0 뒤 「문맥 비용」 표의 스킬 적재량과 사용자 지적 수(세션 원장)"),
    ("가드 3종은 남긴다", None, None, "R0 뒤 사용 보고서의 가드 차단 수(사본별)·docker 거부 10회"),
    ("Gate E 는 설정한 경로에", None, None, "R0 뒤 아카이브 첫 줄의 final_status 와 경로(사용자 확인)"),
    ("원본 쪽 이름은 커밋하지 않는 목록에", None, None, "다음 sync-from-source.sh 실행과 릴리스 전 린트"),
    ("공개 이력은 다시 쓰지 않는다", None, None, "다음 릴리스 3회의 본문 검사"),
    ("보고서는 다른 컴퓨터의 세션 기록을", None, None, "R0 뒤 노트북에서 받은 첫 sessions.jsonl"),
    ("변조 가드는 git 출력을 UTF-8 로", _guard("test-tampering-guard.py", "error"), None,
     "변조 가드 실행 오류 수 — R0 뒤 0 이어야 한다(R0 전 노트북 131)"),
    ("커밋 메시지 가드는 Bash|PowerShell 에", _guard("commit-msg-guard.py", "deny"), None,
     "커밋 메시지 가드 거부 수 — PowerShell 커밋인지는 대화 기록의 도구 이름으로 본다"),
    ("훅이 막은 Skill 호출은 Gate 순서에", _sum("blocked_gate_calls"), None,
     "훅이 막은 Gate 호출 수 — 막힌 글자가 Gate 순서에서 빠졌는지는 「Gate 순서」 표"),
    ("Gate A 계획을 대화 밖 검토자가", _fresh("fired"), 10,
     "발동한 새 문맥 검토 수(--force 제외) — 내용 고침·올림·건너뜀은 「새 문맥 검토」 표"),
    ("작업 PC 의 사용 기록 요약을 응답 종료 훅이", len, None,
     "결정일 뒤 활동한 받은 세션 수 — 받은 세션 전체와 PC 별 마지막 전송·이유·엔진 버전은 `harness-feedback-sync.py receive` 출력"),
    ("Gate B 를 시험에서 확인으로 바꾼다", lambda rows: _gate_b_asked(rows), 10,
     "멈춘 Gate B 회차 수 — 확인(진행)·답함·계획 변경은 「Gate B 질문 결과」 표, 판단 기준은 이 결정의 예측 칸"),
    ("새 문맥 검토 기록을 회차마다 센다", lambda rows: sum((r.get("fresh_review") or {}).get("fired", 0) for r in rows
                                                  if "recorded" in (r.get("fresh_review") or {})), 10,
     "회차별로 센 행의 발동 수 — 기록 회차/발동은 「새 문맥 검토」 표, 판단은 2026-11-10 항목의 유지 문턱(30%)"),
    ("Gate B 를 확인에서 알림으로 바꾼다", lambda rows: sum((r.get("gate_b") or {}).get("notified", 0) for r in rows), 10,
     "알림 Gate B 회차 수 — 「Gate B 질문 결과」 표의 알림 칸. 멈췄어야 했다는 지적은 사용자 확인"),
    ("외부 평가의 남은 항목 — 보존 권장을 90일로", lambda rows: sum((r.get("edits") or {}).get("pre_approval_cycles", 0) for r in rows),
     None, "승인 전 코드 편집이 있던 Gate A 회차 수 — 「코드 편집 시점」 표, 판단은 갱신 뒤 하네스 세션 10개(이 결정의 예측 칸). "
     "옛 엔진의 행은 앞선 자율 승인 아래 회차도 여기에 든다(APPROVAL-PRIOR-1)"),
    ("외부 평가가 짚은 문서 과장과 꺼진 체크섬을", None, 3,
     "릴리스 자산 두 파일(`gh release view vX.Y.Z --json assets`)·설치 출력의 「SHA256 검증 완료」·린트 35·36 오탐 — 다음 릴리스 3회"),
    ("요약이 압축·회차 이월·문맥 출처를 센다", lambda rows: sum(1 for r in rows if _accounted(r)), 10,
     "새 항목이 든 하네스 세션 수 — 판단 기준은 이 결정의 예측 칸, 값은 「문맥 비용」「문맥 출처」「스킬 다시 싣기」 표"),
    ("대시보드 맨 윗줄에 하네스 버전을 보인다", None, None,
     "사용자 확인 — 갱신한 PC 의 대시보드 맨 윗줄과 세션 원장 새 행의 `engine_version.source`"),
    ("받은 자료로 측정 결함 셋을 고치고", lambda rows: sum(1 for r in rows if r.get("gates")), 10,
     "갱신 뒤 하네스 세션 수 — 세션당 Gate A 회차·이월은 「문맥 비용」 표, 승인 전 편집은 「코드 편집 시점」 표, 다시 싣기는 스킬별 칸"),
    ("대시보드는 다시 그려지면 맨 위부터", None, None, "사용자 확인 — 갱신한 PC 의 대시보드 첫 화면, Gate E 뒤 next_action 길이"),
    ("회차 끝의 정리·audit 판정·커밋을", _skill("commit-up"), 10,
     "`/commit-up` 실행 수 — doc-cleanup 호출 수 대 본문 적재 수는 「문맥 비용」 표의 스킬 적재 칸, 다시 시킨 회차는 사용자 확인"),
    ("Gate D 교훈 조회를 넣기 전에", lambda rows: sum(max(r["gates"].split().count("d"), (r.get("gates_written") or "").split().count("d"))
                                              for r in rows if "lessons" in r), 20,
     "교훈 칸이 있는 행의 Gate D 수(스킬 순서와 문서 Gate 중 큰 쪽) — 재발·조회로 본 뒤·못 찾음은 「교훈 조회·재발」 표, "
     "원장 없이 넘어간 회차는 「Gate 순서」 표"),
    ("Gate 회차를 세션 문서의 상태 줄로도", lambda rows: sum(max(r["gates"].split().count("d"), (r.get("gates_written") or "").split().count("d"))
                                                for r in rows if "gates_written" in r), 20,
     "문서 Gate 칸이 있는 행의 Gate D 수 — 문서 Gate 가 빈 하네스 세션·스킬 순서와의 D 수 차이는 「Gate 순서」 표의 두 칸"),
    # REPORT-METRICS-COVER-1(2026-11-24) — 줄 없이 남아 있던 대기 예측. 셀 수 있는 것은 다른 줄이 이미 쓰는 셈만 쓴다.
    ("하네스 개선의 근거는 대화 기록에서", None, None, "R0 뒤 첫 월간 보고서 — 하네스 출처 표, 이 표의 「셀 수 있음」 값이 0 에서 움직이는지"),
    ("모든 세션의 결과를 Gate E 에서", lambda rows: sum((r.get("gates") or "").split().count("e") for r in rows), 10,
     "Gate E 실행 수 — 원장 줄 비율·사람 지적은 세션 원장(`session_ledger.py`)"),
    ("install.sh 가 스킬 안의 하네스 스크립트", None, None, "R0 뒤 첫 월간 보고서 — install.sh 설치 프로젝트의 카드·원장 명령 「파일 없음」 오류"),
    ("/init 은 훅을 확인만 하고", None, None, "R0 뒤 첫 월간 보고서 — 「not associated with a plugin」 훅 오류, 같은 훅이 한 응답에 두 번"),
    ("전체 시험 러너는 건너뛴 시험의", None, None, "다음 컨테이너 확인 — 시험 러너 끝줄의 건너뜀 수와 이유"),
    ("install.sh 는 rsync 가 없으면", None, None, "다음 Windows·컨테이너 설치 — 설치 실패 보고, 두 복사 경로의 설치 파일 목록"),
    ("사용 기록 전송에 프로젝트 제외 목록을", None, None, "(a) 전송을 다시 켠 뒤 첫 받은 파일의 제외 프로젝트 행 (b) 프로젝트 쪽 보고 — 문서 세션 5개"),
    ("세션 문서 값의 굵게·코드 표시를", None, None, "다음 릴리스 3회 — 이슈 보고와 받은 요약의 Gate B 판정 줄"),
    ("셸로 쓴 새 문맥 검토 기록은", _fresh("fired"), 10, "새 문맥 검토 발동 수 — 「기록 없는 발동」은 「새 문맥 검토」 표"),
    ("되돌리기 어려운 변경이면 Gate A 승인 줄", None, None, "갱신 뒤 알림 Gate B 회차 10회 — 사용자 확인(승인 자리의 줄은 보고서가 세지 않는다)"),
    ("옵시디언 볼트 발췌를 하네스 세션 시작 훅으로", _vault_sessions, 10,
     "볼트 발췌가 맥락에 들어간 하네스 세션 수(모든 프로젝트) — 맥락 칸이 없는 옛 판의 행은 실행 시간으로 세고, 훅 이름이 빠진 "
     "옛 행은 빠진다(하한). 오류·가장 느린 실행은 가드 표, 발췌 머리는 사용자 확인"),
    ("볼트 읽기 스킬과 Gate A 「볼트 참조」", _vault_sessions, 10,
     "1/3 과 같은 표본 — vault-ref 호출 수와 Gate A 수는 스킬별 호출, 「### 볼트 참조」 절은 사용자 확인"),
    ("`/init`·`/harness-update` 가 볼트 설정 블록을", None, None, "v1.26.0 적용 직후 사용자 확인(H 축·발췌 한 번·권한 질문), 그 뒤는 1/3 표본"),
    ("새 문맥 검토 발동을 출력 일부에서도", _fresh("fired"), 20, "새 문맥 검토 발동 수 — 「알 수 없음」 비율은 「새 문맥 검토」 표"),
    ("대시보드 「전체 계획 중 지금」의 값을", None, None, "사용자 확인 — 대시보드 첫 화면의 「전체 계획 중 지금」(추정 Phase 지적)"),
    ("대시보드 맨 위 배너 아래에 「전체 계획 중 지금」", None, None, "사용자 확인 — 대시보드 첫 화면(칸의 자리·쓸모 지적)"),
    ("대시보드의 추정 Phase 는", None, None, "사용자 확인 — 갱신한 PC 의 대시보드에서 「지금 Phase 가 틀리다」 지적"),
    ("사용 보고서 예측표의 「미등록」 18건에", None, None, "엔진 시험 `TestMetricsCoverDecisionLog` — 다음 릴리스까지의 결정 항목과 시험 실패 기록"),
    ("사용 요약이 세션 원장의 사람 지적 수를", lambda rows: sum((r.get("ledger") or {}).get("cross_lines", 0) for r in rows), 10,
     "「대조 검증」 요청 뒤 원장 회차 수 — 그중 지적 0 은 「Gate 순서」 표의 원장 칸"),
    ("사실 블록이 JUnit 시험 합계를", None, None, "다음 `--junit` 사실 블록 — 시험 합계 줄이 「N/M 통과」로 나오는지(Gate D 기록)"),
    ("Gate C 끝 블록의 `/compact` 권장 줄을", lambda rows: sum((r.get("gates") or "").split().count("c") for r in rows), 20,
     "Gate C 회차 수 — 수동 압축은 「문맥 비용」 표의 압축 칸, 줄을 되살릴지는 사용자 지적"),
    ("error-topics-guard 가 기존 항목의 「재발」 줄도", lambda rows: sum(1 for r in rows if (r.get("lessons") or {}).get("recur")), 10,
     "재발 줄을 쓴 세션 수 — 그중 새 교훈도 함께 쓴 세션은 「교훈 조회·재발」 표(결정 때 13/14), 이 가드 차단은 가드 표"),
    ("사용 요약이 엔진 훅 오류 글·레인 가드 사유", lambda rows: sum(1 for a in (x for r in rows for x in r.get("lane_approvals") or [])
                                              if a.get("verdict")), 5,
     "카드 판정까지 간 승인 수 — 오류 글은 가드 표 아래 「엔진 훅 오류 글」, 명령 꼴은 「새 문맥 검토」 표 아래 줄"),
    ("사용 요약의 첫 줄에 자율 레인 카드 원장 요약을", _cards(), 20,
     "자율 레인 카드 수(원장 요약) — 판정·후속 수정은 「자율 레인 카드」 표, 승인 수와의 차이는 가드 표 아래 줄"),
    ("/init 훅 연결은 파일이 아니라 등록을 보고", None, None,
     "노트북 프로젝트 하네스 적용·갱신 기록(Step 6 과 다르게 손으로 연결했는지) — 그 프로젝트 설정 파일의 하네스 가드 등록 수, 사용자 확인"),
    ("사용 보고서 맨 위에 주간 추이를", lambda rows: sum(1 for w in weekly_trend(rows)["total"] if w["cycles"] >= TREND_MIN_CYCLES), 8,
     "판정한 주(회차 10 이상) 수 — 알림이 뜬 주와 그 주에 실제 모델·Claude Code·설정 변화가 있었는지는 보고서 맨 위 「주간 추이」와 사람 확인"),
    ("레인 범위 가드는 기준 커밋보다 먼저 있던", _cards(), 10,
     "자율 레인 카드 수(원장 요약) — 멈춤은 세션 행의 레인 가드 사유, 뺀 파일은 카드 원장의 `scope_flags` 를 그 카드의 diff 와 맞댄다"),
    ("변경 목록은 git 경로를 이름 그대로", _cards(), 10,
     "자율 레인 카드 수(원장 요약) — 한글 이름의 「계획 밖」 멈춤은 세션 행의 레인 가드 사유, 깨진 이름(8진수·`\\ufffd`)은 카드 원장의 `scope_problems`·`scope_flags`"),
    ("레인 가드는 저장소와 다른 드라이브의 경로를", _guard("lane-scope-guard.py", "error"), None,
     "레인 가드 실행 오류 수 — 갱신한 PC 에서 0 이어야 한다(결정 때 9세션 33회, 모두 다른 드라이브). 쓰기 전 `ask` 수는 갱신 전과 비교"),
    ("레인 범위 가드는 Gate A 기능 명세", _cards(), 10,
     "자율 레인 카드 수(원장 요약) — 멈춤은 세션 행의 레인 가드 사유(`FEATURE_SPEC.md`·`DOC_INDEX.md` 0), 계획에 두 파일을 적는 우회가 사라지는지는 아카이브"),
    ("자율 레인의 Bash 쓰기를 미리 막는 가드는", lambda rows: sum(1 for r in rows if r.get("lane_approvals")), 20,
     "자율 레인 승인이 있는 세션 수(확인 시점의 단위가 세션이다) — Bash 로 고친 계획 밖 파일은 카드 원장의 `scope_problems` 와 사용자 작업 일지, Gate E 대조를 지나간 일은 사람 확인"),
    ("새 회차를 앞 회차의 큰 대화에서 열면", _later_cycles, 30,
     "2회차 이상 사이클 수 — 그중 이월 100K 이상 비율(보고서 문맥 표의 회차 이월)과 알림 수(`fresh-cycle-notice.py` notice), 결정 때 29/38"),
    ("사용 요약이 프로젝트 가드의 차단 사유 첫 줄을", _guard_reason_sessions, 20,
     "프로젝트 가드 차단 사유가 실린 세션 수 — 사유별 세션·횟수는 가드 표 아래 「프로젝트 가드 차단 사유」, 고객 내용이 섞였는지는 사람 확인"),
    ("Gate D 가 검증 계획을 쓴 뒤 교훈을", lambda rows: sum(max(r["gates"].split().count("d"), (r.get("gates_written") or "").split().count("d"))
                                                for r in rows if "lessons" in r), 20,
     "교훈 칸이 있는 행의 Gate D 수 — 조회 수의 d 칸과 재발·「조회로 본 뒤」(마지막으로 본 Gate)는 「교훈 조회·재발」 표"),
    ("세션 행은 내일보다 늦은 시각을 기간에", _sum("future_timestamps"), None,
     "기간에서 뺀 미래 시각 줄 수 — 갱신한 PC 의 행에서 마지막 활동이 내일보다 늦은 행은 0 이어야 한다(결정 때 2,952행 중 2행·파일 1개)"),
    ("대화 답 언어를 /init 설정으로", None, None, "사용자 확인 — en 으로 켠 프로젝트의 대화 답 언어와 CLAUDE.md 언어 줄"),
    ("새 문맥 검토자가 계획이 풀려는 문제를", lambda rows: sum(1 for r in rows for rec in (r.get("fresh_review") or {}).get("records") or []
                                                if re.search(r"방향\s*\d", rec)), 20,
     "방향 칸이 있는 기록 수(갱신 전 기록은 세지 않는다) — 방향 고침·올림은 「새 문맥 검토」 표의 기록 줄, 올림 뒤 계획 변경은 사용자 확인·아카이브, 토큰 중앙은 같은 표"),
    ("시험 변조 가드 오류 346회는 고치지 않고", None, None,
     "사용자 확인 — 「엔진 훅 오류 글」 맨 위 줄의 기간과 그 훅을 고친 판의 릴리스 날짜 대조, 고친 오류가 다음 작업 후보로 다시 오르는지"),
    ("볼트 발췌가 설정한 보관 노트의", None, None,
     "사용자 확인 — archive_note 를 적은 프로젝트의 세션 시작 발췌 글(보관 절이 실리고 백링크 절이 남는지)과 그 뒤 Gate A 10회의 「볼트 참조」 절"),
    ("사용 보고서가 받은 파일의 보낸 정보 줄을", None, None,
     "사용자 확인 — 받은 파일을 `--sessions` 로 바로 줄 때 오류 없이 보고서가 나오는지"),
    ("사전 등록 — 자율 레인 중단 규칙의 고친 셈", None, None,
     "사용자 확인 — 노트북 추출 파일(받은 폴더 extract/)의 처음 20 과제 사건 수, 이 서버 카드 8장의 손 대조"),
    ("`/harness-update` Axis H 가 블록이 이미 있는", None, None,
     "사용자 확인 — 두 작업 폴더의 /harness-update 실행에서 H 행 ❌·archive_note 질문, 갱신 뒤 블록 diff, 다시 돌린 H 행 ✅"),
    ("주간 추이 알림이 한 세션 몫이면", lambda rows: sum(1 for w in weekly_trend(rows)["total"] if w["cycles"] >= TREND_MIN_CYCLES), 8,
     "판정한 주(전체, 회차 10 이상) 수 — 「한 세션」 표시와 그 세션의 정체는 보고서 맨 위 「주간 추이」 알림 줄, 그 주의 실제 변화는 사용자 확인"),
    ("승인 전 편집을 셀 때 계획보다 먼저 준 자율 승인을", lambda rows: sum(1 for r in rows if r.get("gates") and "prior_approval" in (r.get("edits") or {})), 20,
     "새 칸이 있는 하네스 세션 수 — 승인 전·앞선 자율 승인 회차는 「코드 편집 시점」 표, 남은 승인 전 회차가 다른 말로 한 승인인지는 사용자 확인"),
    ("자율 레인 승인은 띄어쓰기를 빼고 쳐도", lambda rows: sum(1 for r in rows if r.get("gates")), 20,
     "하네스 세션 수 — 자율 승인 수와 레인 가드 사유는 보고서, 붙여 쓴 승인으로 잘못 멈췄는지는 사용자 확인"),
    ("주간 추이 알림이 한 프로젝트 몫이면", lambda rows: sum(1 for w in weekly_trend(rows)["total"] if w["cycles"] >= TREND_MIN_CYCLES), 8,
     "판정한 주(전체, 회차 10 이상) 수 — 「한 프로젝트」 표시와 그 프로젝트의 작업(Gate 밖 작업 등)은 보고서 맨 위 「주간 추이」 알림 줄, "
     "그 주의 실제 변화는 사용자 확인"),
    ("사용 보고서가 카드 예측을 그 판 뒤의 카드만으로 세고", lambda rows: sum(
        1 for r in rows for h in (r.get("fresh_review") or {}).get("unknown_heads") or [] if h.startswith("PreToolUse:")), None,
     "훅이 막은 명령을 검토 실행으로 센 수 — 갱신한 PC 의 행에서 0 이어야 한다. 카드의 「시각 모름」은 이 표의 「지금」 칸"),
    ("시험 파일의 실행 줄은 하나이고 파일 맨 끝에", None, None,
     "엔진 저장소 git log — 시험 파일을 고친 커밋과 그 사이 린트 규칙 41 실패, 아카이브의 파일 하나만 돌린 「N 통과」 줄"),
    ("결정이 실린 판을 git 에 한 번에 묻는다", None, None,
     "엔진 저장소에서 `python3 hooks/test_harness_report.py` 걸린 시간과 DECISION_LOG 제목 수 · 이 커밋 앞 "
     "`shipped_versions` 와 지금 것의 제목 → 판 대조"),
    ("보내는 부분 행은 세션 전체 행의 프로젝트 이름을 받는다", None, None,
     "받은 파일 — PC 마다 이 판으로 보낸 첫 파일에서 세션별 전체 행과 부분 행(`segment`)의 `project` 가 다른 줄 수"),
    ("audit 는 횟수로 잡은 확인 시점을", None, None,
     "엔진 저장소 대화 기록 — audit 가 적은 횟수 확인 시점의 수와 같은 날 받은 기록 보고서 예측표 「지금」 칸"),
    ("Gate A 는 계획을 세션 문서에 쓴 뒤", None, None,
     "이 서버 대화 기록 — 판정기 실행 중 「판정 불가」 수와 3분 안에 다시 돌린 쌍(도구 호출 단위, 시각 없는 줄·임시 프로젝트 제외)"),
    ("커밋 메시지 가드는 같은 명령에서", None, None,
     "이 서버 대화 기록 — commit-msg-guard 차단 중 같은 명령에 앞선 `git init` 이 있는 수와 그 밖의 차단 수"
     "(모델 호출만, 같은 시각·명령 중복 제거)"),
    ("커밋 메시지 가드가 $(printf", None, None,
     "이 서버 대화 기록 — commit-msg-guard 차단 중 옛 판이 읽은 제목이 `$`·백틱으로 시작하는 수"
     "(모델 호출만, 같은 시각·명령 중복 제거, 하위 폴더 포함)"),
    ("큰 변경의 /code-review 를 Gate C 끝에서", None, None,
     "프로젝트 아카이브 — Gate C 의 `코드 리뷰:` 줄 또는 `/code-review 위임` 이 든 세션을 원문으로 읽는다"
     "(글자 검색에는 「위임 조건 아님」 오탐이 있다)"),
    ("버전 커밋 제목도 한글로 쓴다", None, None,
     "git log — 이 결정 뒤 버전 커밋(버전 3파일만 바꾼 커밋) 제목 중 한글 없는 수 · 엔진 저장소 대화 기록 audit 4번 줄의 버전 커밋 WARN"),
    ("사용 요약이 새 교훈의 「엔진 후보」", lambda rows: sum(len(r.get("engine_candidates") or []) for r in rows), 5,
     "행에 실린 「엔진 후보」 이유 줄 수 — 빠짐은 이 서버에서 읽을 수 있는 교훈 저장소의 같은 기간 새 「엔진 후보」와 대조, "
     "처리는 DECISION_LOG·SESSION_INDEX next_action 에서 본다"),
    ("「엔진 후보」 첫 묶음", None, None,
     "프로젝트 아카이브 — 루트에 Layer 2 문서가 있는 프로젝트의 Gate A 계획 중 `### Layer 2` 절이 있는 수 · 교훈 저장소의 "
     "Layer 2 누락·훅 파일 먼저 지움 재발 줄 · 받은 보고서 「엔진 후보 교훈」 절의 이유 줄"),
    ("결정 기록의 확인 시점에 날짜를", None, None,
     "엔진 저장소 대화 기록 — 규칙 44 실패 글(막힌 기록이 실제로 날짜 없는 확인 시점인지) · 그 기간 audit 9(c) 목록과 "
     "날짜가 지난 대기 항목 대조"),
    ("사용 보고서의 주간 추이와 예측표 줄을", None, None,
     "엔진 저장소 git log — 결정 커밋마다 harness_report.py·report_metrics.py 중 무엇을 바꿨나 · 그 기간 audit 10번"),
    ("자율 레인 반복의 사이클 끝 판정은 작업 전부터", _sum("lane_loops"), 5,
     "목표가 있는 「자율 레인 승인」 수 — 멈춤은 세션 행 `lane_verdicts`, 뺀 파일은 그 대화의 `next` 첫 줄을 그 반복의 diff 와 맞댄다"),
    ("install.sh 는 하네스 훅 폴더에 남은 옛 시험 파일을", None, None,
     "사용자 확인 — 노트북 install.sh 출력의 「옛 시험 파일 N개 지움」 줄과 설치 폴더의 test_*.py 수"),
    ("결정 기록마다 결과 줄을 둔다", None, None,
     "엔진 저장소 대화 기록 — 규칙 45 실패 글(막힌 기록이 실제로 결과 줄을 빠뜨린 항목인지) · 그때 결과 줄 없는 항목 수와 보고서 대기 수"),
    ("보고서는 결정 항목의 마지막 줄 머리 결과 줄을", None, None,
     "엔진 저장소 — `pending_entries` 수와 확인 시점 뒤 결과 줄 전수 스캔 수의 차이 · 판정 회차가 대기 목록 밖에서 찾은 미판정 예측"),
    ("사용 집계기는 자율 레인 대화의 a→c 를", None, None,
     "서버 대화 기록으로 집계기 재실행 — 「자율 레인」 줄 대화의 승인 원문 · 남은 「이해도 생략」 대화의 Gate B 처리 원문"),
    ("사용 요약은 새 문맥 검토 기록을 수만", None, None,
     "받은 파일 — 이 판 뒤 보낸 파일의 검토 기록 줄 가운데 정해진 이름과 수 말고 다른 글이 있는 줄 수, 「버전 형식」으로 멈춘 설치는 사용자 확인"),
    ("자율 레인 반복은 이어 갈지 정할 때", None, None,
     "카드 원장의 `target` 이 있는 카드(반복 사이클) 수와 그 대화의 `lane_card.py next` 출력 — 「카드의 범위 검사 뒤에 들어간 변경」·「바뀐 사이클」 멈춤마다 원문 확인"),
    ("대시보드와 볼트 참조는 밖에서 온 글자를", None, None,
     "서버 프로젝트의 session-dashboard.html 에서 두 번 바뀐 글자(`&amp;lt;` 꼴) 수 · 대화 기록의 볼트 날짜 명령 원문(작은따옴표로 감쌌나, 이름 때문에 실패했나)"),
    ("Gate A 는 갈림길일 때 계획 전에 방향을", None, None,
     "서버 제품 프로젝트 대화 기록 — Gate A 회차 중 방식을 물은 비율 · 그 질문의 답이 추천과 다른 비율 · 계획에 `### 방향` 절이 있는 비율"
     "(기준값을 센 것과 같은 스크립트, 엔진 작업과 임시 프로젝트 제외)"),
    ("새 대화 알림은 Gate A 를 시작하기 전에", _guard("fresh-cycle-notice.py", "ask"), 20,
     "`fresh-cycle-notice.py` 확인 창 수 — 가드 표의 허용/거부에서 거부(새 대화로 옮김) 비율, 결정 때 4/24. 직접 친 `/gate-a` 를 막은 것은 세지 못한다"),
    ("자율 레인은 Gate 절차가 채우는 문서를", _cards(), 10,
     "자율 레인 카드 수(원장 요약) — 멈춤은 세션 행의 레인 가드 사유(네 문서 이름 0), 통과는 카드 원장의 `scope_flags` 「계획 밖 Layer 2 문서」, 일부러 쓰지 않은 것은 아카이브"),
    ("Gate B 판정기는 「되돌릴 수 없는 것도 없다」를", None, None,
     "서버 프로젝트 아카이브·세션 문서의 「되돌리는 법」 — 부정문만으로 「발동」한 계획 수 · 되돌릴 수 없다고 적었는데 「미발동」인 계획 수(판정기를 다시 돌려 원문과 대조)"),
    ("훅은 입력과 차단 이유를 UTF-8 로", None, None,
     "한국어 윈도 PC 의 커밋이 있는 세션 — 형식이 틀린 한글 커밋 중 `commit-msg-guard.py` 가 막지 않은 수(노트북 원문에서) · 차단 이유가 깨졌다는 사용자 지적"),
    ("시험 변조 가드는 어노테이션 자리의", _special("tamper_pattern_a"), 10,
     "Pattern A 경고 수 — 예측 (a)(문자열 · 주석 속 글자로 난 것)는 그때 diff 로 사람이 판정, 예측 (b)(시험을 끄는 어노테이션을 넣었는데 "
     "경고가 없었던 일)는 이 수로 셀 수 없어 시험 파일 이력의 `@Disabled` 추가 줄로 본다"),
    ("Gate A 의 미니멀리즘 래더 점검을", None, None,
     "서버 대화 기록의 새 문맥 검토 결과 원문·Gate C `코드 리뷰:` 줄 — 「이미 있는 것을 두고 새로 만들었다」 지적 비율(이 판 앞뒤 같은 수), 계획 밖 새 추상화 사람 지적"),
    ("Gate B 를 승인 앞의 영역별 계획 검증으로", lambda rows: sum((r.get("gate_b") or {}).get("verified", 0) for r in rows), 20,
     "계획 검증 Gate B 회차 수(「Gate B 회차」 표) — 잘못 켬·검증 못 함은 그 회차 세션 문서의 Gate D 블록, 「검증이 바꾼 것」은 승인 블록"),
    ("Gate C 는 이번에 쓰거나 바꾼 시험만", None, None,
     "서버 프로젝트 아카이브 Gate C 블록의 `새 시험 확인:` 줄(실행 · 시험 오류 고침 · 값 어긋남) · Gate D 에서 그 회차 새 시험의 결함으로 "
     "멈춘 회차(「명세·시험 충돌」 · 「시험 고쳐」) · 기준 코드에서도 통과한 새 시험(빈 시험) FIX-B"),
    ("시험 변조 가드는 커밋 안 된 새 시험 파일의", _special("tamper_pattern_a"), 10,
     "Pattern A 경고 수 — 그중 새 파일 경고(「new uncommitted file」)와 오경고는 그때 대화 기록 원문으로 사람이 가르고, "
     "실행 시간은 가드 표의 `test-tampering-guard.py` 행"),
    ("사용 요약이 회차마다 바뀐 파일·줄 수와", _small_review_cycles, 20,
     "진행 표시 — 이 판 뒤 검토 레인의 작은 회차(파일 1~2·줄 ≤ 30) 수, 모든 PC. 판정은 노트북 요약 파일(`_meta.pc`)의 "
     "`ledger_cycles` 전부를 따로 센다(결정 항목)"),
    ("/audit 은 출시가 다음 일인데", _skill("audit"), 20,
     "진행 표시 — 이 판 뒤 /audit 실행 수(모든 PC). 권고 줄이 맞는 때에만 나왔는지는 서버 프로젝트 대화 기록 원문으로 본다"),
    ("세션 원장의 「사람 지적」에는 사용자가 말한 것과", lambda rows: sum((r.get("ledger") or {}).get("findings", 0) for r in rows), 20,
     "진행 표시 — 이 판 뒤 원장의 사람 지적 수(모든 PC). 스스로 찾은 것의 비율은 서버 프로젝트 원장의 지적 글로 사람이 나눈다"),
    ("설치해 둔 외부 스킬을 Gate 가", _skill("doc-verification"), 10,
     "진행 표시 — 이 판 뒤 문서 검증 스킬 호출 수(모든 PC). 부른 비율은 서버 프로젝트 아카이브의 Gate B 블록 「보조 스킬 —」 줄과 켠 행을 "
     "Gate D 블록의 `[스킬: …]` 표시에 맞댄다"),
    ("가드의 차단 횟수 파일을 공유 임시 폴더에서", None, None,
     "이 서버 `find /tmp -maxdepth 1 -user <내 uid> \\( -name '.gate-[ae]-sync-guard-*' -o -name '.master-plan-stale-guard-*.count' "
     "-o -name '.error-topics-guard-*.count' -o -name '.test-tampering-guard-*.seen' \\) -newermt <설치 시각>` 수(0 — 옛 사본을 "
     "부르는 프로젝트의 세션은 뺀다) · `~/.claude/harness-state` 의 가드 파일 수(1차 두 가드 30 이하 · 2차 두 가드 `.count` 10 이하 · "
     "3차 `.seen` 10 이하) · 사용 보고서 「가드」 표의 세션당 차단 수"),
    ("교훈 기록 가드의 알림 표시 파일은", None, None,
     "이 서버 `find /tmp -maxdepth 1 -user <내 uid> -name '.error-topics-guard-*.skipped' -newermt <설치 시각>` 가운데 "
     "0600 아닌 것 0 · 빈 파일(`-empty`) 0 — 옛 사본을 부르는 프로젝트의 세션은 뺀다(작업 세션 ID 로 그 프로젝트 문서를 찾는다)"),
    ("Gate E 가드는 그 세션의 아카이브에", None, None,
     "이 서버 대화 기록의 Stop 훅 차단 줄 `[GATE-E-SYNC] Gate D 기록 없이 ✅E` 마다 그 세션 ID 의 "
     "`<archive_path>/ARCHIVE_YYYY-MM-DD_{세션ID}.md` 에 `self-debug`·`FIX-B N건` 이 둘 다 있던 차단 수(0) — 옛 사본을 부르는 프로젝트의 세션은 뺀다. "
     "세션 ID 가 날짜로 시작하면 파일 이름에 날짜는 한 번만 든다(`2026-12-24_TURN-2` → `ARCHIVE_2026-12-24_TURN-2.md`)"),
    ("공식 안내와 어긋나거나 쓰임이 없는", lambda rows: sum(r["gates"].split().count("d") for r in rows), 20,
     "진행 표시 — 이 판 뒤 Gate D 실행 수(모든 PC). 판정은 서버 프로젝트 대화 기록의 gate-c → gate-d 호출 사이 사용자 글(되돌리기 발동이 아닌 회차에서 25% 이하) · "
     "세션 원장의 사람 지적 세션 비율(20% 이하) · Gate D 다음 글에서 구현을 되돌린 회차(20개 중 2개 이하)"),
    ("없앤 스킬의 사본을 `/harness-update` 가", _skill("harness-update"), 5,
     "진행 표시 — 이 판 뒤 `/harness-update` 실행 수(모든 PC). 남은 사본은 서버에서 `ls <프로젝트>/.claude/skills` 로, 노트북은 사용자가 같은 명령으로 본다"),
    ("대시보드 「작업 기간」의 고정 배지를", None, None,
     "이 판을 설치한 서버 프로젝트마다 `session-dashboard.html` 의 「작업 기간」 칸에 「진행 중」 수(0) · 「최근 완료 세션」 카드 수 = min(4, 세션 인덱스 표의 행 수)"),
    ("`install.sh` 는 은퇴한 훅의 자리에 빈 스크립트를", None, None,
     "노트북이 이 판 이상으로 보낸 요약의 `hook_errors` 에 은퇴한 훅 넷(`claude-gate-guard`·`comprehension-ledger-stale-guard`·"
     "`comprehension-pending-guard`·`skill-usage-auto`)의 파일 없음 오류 수(0)"),
    ("`install.sh` 는 훅을 프로젝트마다 등록한 PC 에", None, None,
     "그 노트북에서 사용자가 센 전역 설정의 하네스 훅 수(0) · 같은 노트북이 이 판 이상으로 보낸 첫 요약의 `guards` 에 하네스 가드가 있는지"),
    ("대시보드는 창이 아니라 `body` 가 스크롤된다", None, None,
     "사용자 확인 — 대시보드를 열거나 갱신했을 때 맨 위 배너부터 보이지 않았다는 말(0), 그때 쓴 화면(편집기 미리보기 · 브라우저)"),
    ("대시보드 계획 칸은 숫자 대신 Phase 마다의", None, None,
     "사용자 확인 — 계획 칸으로 전체 계획을 알 수 없다는 말(0) · 목표 자리에 엉뚱한 문장이 나왔다는 말(0)"),
    ("겹친 훅과 빠진 훅은 고치지 않고 알린다", None, None,
     "그 서버의 `/harness-update` 대화에서 붙은 「훅 등록 점검」 줄의 수와 설정을 따로 센 수가 다른 횟수(0) · 대화 기록 Stop 훅 "
     "요약의 한 응답에 같은 하네스 훅이 둘 이상인 응답 비율(2026-12-23 기준 겹친 프로젝트 한 곳 105/105)"),
    ("자율 레인의 수락 명령 칸이 어떻게 실행되는지", _cards(), 20,
     "진행 표시 — 이 판 뒤 자율 레인 카드 수(원장 요약). 판정은 받은 보고서의 「엔진 후보 교훈」 절에서 수락 명령 칸의 꼴 · 종료 코드 · 셸을 "
     "말하는 새 이유 줄 수(0)"),
    ("멈춤 트리거 칸의 「없음」은 뒤에 이유를 붙여도", _cards(), 20,
     "진행 표시 — 이 판 뒤 자율 레인 카드 수(원장 요약). 판정은 받은 세션 행 `lane_reasons` 의 「레인 판정을 자율로 읽지 못함」 "
     "수(0 — 「검토」나 걸린 트리거를 적은 계획은 뺀다) · 서버 프로젝트 계획 가운데 「없음 — 이유」로 통과했는데 멈춤 행에 해당하던 수(0)"),
    ("세션 시작 훅이 보통 글로 넣은 맥락도 센다", None, None,
     "받은 세션 행 — 이 판이 만든 행 가운데 `guards` 의 `vault-context.py` 에 `context` 없이 실행 시간만 있고 오류도 없는 수(0)"),
    ("Gate B 블록에서 빠진 보조 스킬 줄은", None, None,
     "서버 제품 프로젝트 아카이브와 대화 기록 — 이 판 뒤 되돌리기 판정기가 돌았고 보조 스킬이 가리키는 점검 항목이 켜진 Gate B 회차 20개 가운데 "
     "Gate D 블록에 `[스킬: …]`·`[스킬 미사용: …]`·`[스킬 미가용: …]` 표시가 있는 수(14 이상, 결정 때 19개 중 4) · 판정기가 돈 회차 20개 "
     "가운데 블록에 줄이 있는 수(18 이상, 결정 때 25개 중 4)"),
    ("계획 검증에서 빠진 것은 매 회차 도는 스크립트 둘과", None, None,
     "서버 제품 프로젝트 아카이브에 `gate_b_gaps` 를 돌린다 — 이 판 뒤 계획 검증 표가 있는 회차 30개 가운데 한 대화에서 되돌리기 판정이 두 번 "
     "잇달아 빠진 것(0) · 판정이 빠진 회차 수(3 이하, 결정 때 56개 중 18). 세션 문서를 스크립트로 찍은 대화가 없으면 미확인"),
    ("날짜로 시작하는 세션 이름을 원장", None, None,
     "서버 제품 프로젝트의 `session-ledger.jsonl` — 이 판을 깐 뒤 날짜로 시작하는 이름을 쓰는 프로젝트의 새 줄 20개 가운데 `session_id` 가 "
     "날짜뿐인 수(0, 결정 때 43개 중 43) · 그 회차 아카이브에 적힌 세션 ID 와 같은 수(20). 그런 새 줄이 없으면 미확인"),
    ("날짜로 시작하는 세션 이름에도 교훈을 묻고", None, None,
     "서버 제품 프로젝트의 아카이브 · 교훈 파일 · 대화 기록 — 이 판을 깐 뒤 날짜로 시작하는 이름을 쓰는 프로젝트에서 오류 흔적이 있는 회차 20개 가운데 "
     "교훈이나 「다시 봐도 없음 — 이유」가 남은 수(18 이상, 결정 때 28개 중 3) · 교훈이 남은 수(10 이상). 「없음」 줄은 아카이브를 만든 뒤에 "
     "적히기도 하므로 대화 기록에서 `CURRENT_SESSION.md` 에 쓴 것까지 본다. 되묻기 전에 적은 「없음」 줄은 따로 센다 · 서버의 모든 프로젝트 "
     "대화 기록에서 「없음」 줄을 적은 뒤 같은 회차로 이 가드에 다시 막힌 수(0). 그런 회차가 없으면 미확인"),
    ("시험 변조 가드는 같은 CI 설정 변경에", None, None,
     "이 서버 대화 기록의 「Stop hook feedback」 가운데 `CI config changed` 가 든 것 — 이 판을 깐 뒤 5번 가운데 같은 대화의 앞선 멈춤 뒤로 "
     "CI 설정 파일이 바뀌지 않았는데 다시 멈춘 수(0, 결정 때 5번 중 3. `git add` 로 시작점만 달라진 것은 따로) · 멈춘 뒤 답이 무엇이 왜 "
     "바뀌었는지 말하거나 되돌린 수(전부) · 되돌린 변경 수(0이면 「경고만」을 다시 묻는다). 멈춤이 없으면 미확인"),
    ("대시보드는 응답이 끝날 때도", None, None,
     "이 판을 깐 뒤 서버 제품 프로젝트(이 저장소와 자기 응답 끝 등록이 있던 프로젝트는 뺀다)의 대화 기록 — 승인 입력 30개 가운데 세션 문서에 쓴 "
     "마지막 명령이 마지막 화면 갱신(이 훅의 실행 · 손으로 돌린 것 · 편집 도구를 쓴 것)보다 늦은 수(2 이하, 결정 때 133개 중 114) · 판정하는 날 "
     "프로젝트마다 새로 그린 화면과 `session-dashboard.html` 이 맨 윗줄 말고 다른 수(0) · 화면을 git 이 추적하는 프로젝트의 `git status` 출력 "
     "가운데 이 파일만 남은 비율(15% 이하, 결정 때 35/168 · 18/174). 승인 입력이 없으면 미확인"),
    ("시각을 정해 맡긴 연속 작업은", None, None,
     "이 판을 깐 뒤 시각을 정해 맡긴 대화 5개의 기록(`gate_transcript.handed_over`)과 그 구간의 세션 원장 — 할 일이 남았는데 회차를 마쳤다는 "
     "이유로 끝난 응답 수(대화마다 0~1, 결정 때 5) · 닫은 회차 가운데 `/gate-a` 호출이 있는 비율(80% 이상) · 콕 집은 승인 없이 한 삭제 · 지출 · "
     "메시지 · 비밀값 · 첫 공개의 수(0, 1건이면 등록을 뺀다) · 원장 레인이 「연속」이 아닌 회차 수(0). 그런 대화가 없으면 미확인"),
    ("Gate E 는 로컬 커밋까지 이어 간다", None, None,
     "새 글(gate-e Step 6)이 실린 서버 제품 프로젝트의 대화 기록과 `git log` — 검토 레인 회차 20개 가운데 멈추는 경우가 아닌데 사용자 입력 없이 "
     "커밋까지 간 비율(90% 이상, 결정 때 276번 중 5번) · 멈춰야 하는데 커밋한 수(0) · 시키지 않은 push 수(0) · 커밋을 고치거나 되돌리게 한 "
     "회차 수(1 이하). 그런 회차가 없으면 미확인"),
    ("큰 대화에서 시작하는 Gate A 를 묻지도 막지도 않는다", _later_cycles, 30,
     "2회차 이상 사이클 수 — 이 판을 설치한 PC 의 것만. 그중 이월 100K 이상 비율(85% 이하, 결정 때 22/31)은 세션 행의 `context.carry` 둘째부터 · "
     "규칙이 건네지지 않은 맡긴 대화(0)는 서버 대화 기록에서 `continuous_request` 가 참인 입력 뒤 `UserPromptSubmit` 출력"),
    ("영역을 고르지 않은 계획 검증도 알린다", None, None,
     "서버 제품 프로젝트 아카이브에 `gate_b_gaps` 를 돌린다 — 이 판을 깐 뒤 계획 검증 표가 있는 회차 20개 가운데 「영역 판정 없음」인 수(2 이하, "
     "결정 때 92개 중 45) · 변경 파일의 경로로 맞는 영역이 있는 회차 가운데 그 표에 영역 점검 항목(C 아닌 것)이 하나라도 있는 비율(80% 이상, 결정 때 "
     "90개 중 54). 앞의 것만 맞으면 칸만 채운 것이다. 자동 압축을 거친 대화의 회차가 없으면 미확인"),
    ("밖에서 읽는 문서는 쓰지 않은 사람이", None, None,
     "서버 제품 프로젝트 아카이브 — 새 점검표가 실린 뒤 밖의 사람이 읽거나 따라 하는 문서를 고친 회차 10개 가운데 DOC5 나 DOC6 이 켜진 수(7 이상) · "
     "켜진 회차의 Gate D 에 `새 검토자 N회` 근거가 있는 비율(80% 이상) · [중] 지적으로 문서를 고친 회차 수(3 이상)"),
    ("닫은 회차가 세션 원장에 없으면 응답 끝에서", None, None,
     "서버 제품 프로젝트 아카이브(하위 폴더 포함)와 원장의 세션 ID 대조 — 설치 뒤 닫은 회차 20개 가운데 줄이 없는 수(2 이하, 결정 때 72개 중 28) · "
     "대화 기록에서 물은 회차 가운데 그 대화에서 줄이 생긴 비율(80% 이상) · 같은 회차를 두 번 물은 수(0)"),
    ("이미 보낸 오류와 사용법을 물은 것은 내부 오류로 세지 않는다", None, None,
     "받은 폴더에서 이 서버가 이 판 뒤에 보낸 파일 10개 — 머리 줄(`_meta`)의 이유가 「내부 오류」인데 전체 행의 오류 수가 앞 파일보다 늘지 않은 것"
     "(0, 결정 때 8개 중 3) · 대화 기록에서 사용법만 물은 검토 명령이 `fresh_review.failed` 로 세진 수(0, 결정 때 5) · 전체 행의 오류 수가 늘었는데 "
     "그 사이 `send.log` 판정이 「보낼 조건 아님」인 것(0, 1건이면 되돌린다)"),
    ("데일리에 소절이 없으면 볼트 발췌가 태그로 찾고", None, None,
     "서버 제품 프로젝트의 대화 기록에서 이 판의 볼트 발췌(`hook_success` 의 `stdout`) — `daily_head` 와 `daily_tag` 를 둘 다 적은 프로젝트의 발췌 20번 "
     "가운데 그때의 최근 7개 데일리에 태그 줄이 있는데 「## 최근 데일리」가 「없음」인 수(0) · 「daily_tag 를 더한다」 안내를 받은 프로젝트 가운데 "
     "`harness-answers.yml` 에 `daily_tag` 가 생긴 수(1 이상, 0이면 안내를 뺀다). 둘 다 적은 프로젝트가 없으면 앞의 것은 미확인"),
    ("대시보드가 옛 영어 세션 표를 읽고", None, None,
     "이 판을 설치한 뒤 다시 그려진 서버 제품 프로젝트의 `session-dashboard.html` 과 세션 인덱스 — 카드 없이 제목만 있는 「최근 완료 세션」 칸 수(0) · "
     "상태가 ✅ 로 시작하는 「활성 세션」 카드 수(0) · 영어 표를 쓰는 프로젝트의 활성 카드 수 = 그 표에서 ✅ 로 시작하지 않는 행 수(그런 프로젝트가 없으면 미확인)"),
    ("주 모델이 바뀐 주의 추이 알림은 모델부터 보라고 말한다", None, None,
     "보고서 맨 위 「주간 추이」의 알림 기록 — 「주 모델이 바뀌었다」가 나온 주 가운데 압축도 는 주의 압축 직전 크기 중앙값이 기준보다 20% 넘게 준 수(0) · "
     "그 주의 표에 적힌 주 모델이 직전 기준 주들과 같은데 이 문구가 나온 수(0). 이런 알림이 없으면 미확인"),
    ("대시보드 파서에서 계획 검증의 빈칸을 찾는 부분을 옆 모듈로 옮긴다", None, None,
     "엔진 저장소 `git log` — 이 판 뒤 `plan_gaps.py` 를 고친 커밋 가운데 `session_dashboard_parsers.py` 도 고친 수(3번 중 1 이하) · "
     "받은 요약의 `hook_errors` 에 `plan_gaps` 를 가져오지 못한 오류 수(0)"),
    ("사용 보고서가 대화 기록을 나눠 읽는다", None, None,
     "이 서버의 대화 기록에서 전체 기록으로 돌린 `harness_report.py` 명령 5번 — 모두 60초 안에 끝났나(결정 때 127초) · "
     "오류 출력에 「하나씩 다시 읽는다」가 나온 수(0)"),
    ("레인이 꺼진 프로젝트의 「자율 레인 승인」은", None, None,
     "이 판을 깐 뒤 서버 대화 기록에서 커밋된 설정의 레인이 꺼진 프로젝트에 「자율 레인 승인」이라고 말한 대화 3개 — Gate D 기록이 있는데 "
     "레인 가드가 Gate E 를 막은 수(0, 결정 때 1개 중 1) · 가드의 알림 「검토 레인으로 봅니다」가 나온 것 가운데 레인이 켜져 있거나 계획이 자율인 수"
     "(0, 1건이면 되돌린다). 그런 대화가 없으면 미확인"),
    ("「이 서버」 기록으로 판정하던 예측은 새 작업 서버의 기록으로", None, None,
     "DECISION_LOG 의 결과 줄 — 2027-03-31 까지 확인 시점이 온 「서버」 예측 가운데 자료가 없어 미확인으로 닫은 비율(절반 이하) · "
     "카드 추출기의 sha256 이 결정에 적은 것과 같은지"),
    ("옛 판으로 되돌릴 때 파일이 없어진 훅의 등록을 지운다", None, None,
     "이 서버의 대화 기록에서 `install.sh` 로 옛 판을 다시 깐 일 1회 — 그 뒤 전역 설정에서 하네스 훅 폴더를 가리키는데 파일이 없는 등록 수(0, "
     "결정 때 2). 그런 일이 없으면 미확인"),
    ("다른 창의 열린 세션이 든 세션 문서는", None, None,
     "이 서버의 대화 기록에서 Gate A 가 다른 대화의 열린 세션을 덮어쓴 수(0, 결정 때 1) · 프로젝트의 `HOLD_` 파일 가운데 그때 다른 창이 "
     "쓰고 있지 않던 것의 비율(절반 이하)"),
    ("Gate E 가드는 ✅E 를 쓴 명령의 글자만 믿지 않고", None, None,
     "서버 대화 기록의 `[GATE-E-SYNC] Gate D 기록 없이 ✅E` 차단 4회 — 그 대화가 그 프로젝트의 세션을 닫지 않았는데 막은 수(0, 결정 때 1)"),
    ("새 시험이 잘못을 알아채는지는 Gate C 에서", None, None,
     "서버 제품 프로젝트 아카이브 — 새 스킬이 실린 뒤 시험을 쓰거나 바꾼 회차 20개 가운데 Gate C 블록에 `일부러 망가뜨리기:` 줄이 있는 수"
     "(16 이상) · 그 줄에 시험을 더한 회차 수(4 이상) · Gate D 에서 시험 구멍이 FIX-B 가 된 회차 수(1 이하, 결정 때 39개 중 6)"),
    ("push 규칙은 더하지 않고, 한 번에 시키는 말만", None, None,
     "서버 제품 프로젝트의 대화 기록 — 새 끝 안내가 실린 뒤 push 까지 간 회차 20개 가운데 「올려라」를 따로 친 수(10 이하) · 한 번에 시켰는데 "
     "다시 친 수(1 이하, 2.9.4 에서 8번 중 7번) · 시키지 않은 push 수(0)"),
    ("Gate B 는 점검표에서 켜진 영역만 찍고", None, None,
     "서버 대화 기록 — 새 스킬이 실린 뒤 Gate B 20회 가운데 `CHECKLIST.md` 를 통째로 연 수(4 이하, 결정 때 읽기 50번 중 22번) · 계획에 맞는데 "
     "빠진 다른 영역 항목이 Gate D 나 새 문맥 검토에서 나온 수(1 이하) · 없는 자리의 `SKILL_DETAIL.md` 를 연 수(1 이하, 결정 때 133번 중 39번)"),
    ("Gate B 의 검증 칸은 그 칸만 읽고", None, None,
     "서버 대화 기록과 제품 프로젝트 아카이브 — 새 점검표가 실린 뒤 Gate B 20회 가운데 검토자가 「검증 칸이 무엇을 가리키는지 · 기준이 무엇인지 모른다」고 "
     "지적한 회차 비율(20% 이하) · Gate D 에서 `실패` 나 FIX-B 로 이어진 행 수(1 이상)"),
    ("비밀값 검사는 아직 추가하지 않은 새 파일도", None, None,
     "서버 대화 기록 — 새 점검표가 실린 뒤 새 파일을 만든 회차 10개 가운데 C8 을 새 파일을 빼고 돌린 수(1 이하)"),
    ("이해 브리핑을 빼고 넘겨서 나온 지적은", None, None,
     "서버 대화 기록 — 새 판을 깐 뒤 새 문맥 검토 20회 가운데 「풀려는 문제 · 요청 내용이 없다」는 지적 때문에 본문에 같은 글을 다시 적은 계획 수"
     "(1 이하, 결정 때 9개 중 4) · 그 갈래를 핑계로 다른 지적을 세지 않은 수(0)"),
    ("`git diff` 로 확인하라는 곳은 새 파일도", None, None,
     "카드 원장의 `untracked` 칸과 서버 대화 기록 — 새 파일이 있는 검토 카드 5장 가운데 그 파일을 따로 적은 수(5)"),
    ("날것 HTML 검사는 그대로 돌릴 명령으로", None, None,
     "서버 대화 기록 — 새 점검표가 실린 뒤 W4 를 명령으로 돌린 회차 10개 가운데 추적 안 된 새 파일을 빼고 돌린 수(1 이하)"),
    ("실제 경로는 사본에서 돌리고", None, None,
     "서버 대화 기록과 제품 프로젝트 아카이브 — 새 점검표가 실린 뒤 사본에서 실제 경로를 돌리는 Gate B 10회 가운데 함께 쓰는 포트 · 서비스 · 홈 폴더 · DB 를 "
     "적지 않아 지적된 수(2 이하) · 시험이 진짜 데이터나 서비스를 바꾼 일(0)"),
    ("새 시험은 한꺼번에 여러 번", None, None,
     "제품 프로젝트 아카이브와 교훈 파일 — 새 스킬이 실린 뒤 새 시험을 쓴 Gate C 20회 가운데 `동시 실패` 를 적은 수(15 이상, 건너뛴 이유 포함) · "
     "그 시험이 뒤 세션에서 가끔 실패해 FIX-B 가 된 수(1 이하)"),
    ("전체 시험 실행기는 파일을 동시에", None, None,
     "서버 대화 기록 — 전체 시험 20회 가운데 동시에 돌릴 때만 실패한 시험 수(1 이하) · 입력을 비우지 않아 멈춘 일(0)"),
    ("Gate D 는 시험 계획을 쓰지 않고", None, None,
     "서버 대화 기록과 제품 프로젝트 아카이브 — 새 스킬이 실린 뒤 Gate D 20회 가운데 교훈 조회 결과를 읽은 다음 응답에서 첫 시험을 돌린 수(14 이상, 결정 때 "
     "조회한 22번 중 2) · 시험 계획 절을 다시 쓴 수(2 이하) · 빠진 실패 경로 시험을 뒤 세션에서야 안 수(1 이하)"),
    ("보조 스킬 안내가 없는 스킬을 부르는 두 줄을", None, None,
     "하네스를 쓰는 PC 의 `~/.claude/skills/systematic-debugging` — 결정 뒤 다시 설치한 사본 가운데 `superpowers:` 가 남은 수(0)"),
    ("계획에 기준 커밋을 적게 하지 않고", None, None,
     "서버 대화 기록과 제품 저장소 이력 — 다음 계획 → 구현 50쌍 가운데 계획을 쓴 뒤 남이 바꾼 파일 때문에 구현을 고친 수(1 이하, 결정 때 53쌍 중 0) · "
     "`DECISION_LOG.md` — 막거나 묻는 조건을 넓힌 다음 결정 5건 가운데 켜기 전에 기록으로 재생한 수(4 이상, 결정 때 12월 5건 중 5)"),
    ("일부러 망가뜨리는 사본에서는 파이썬의 컴파일 결과를", None, None,
     "서버 대화 기록 — 새 스킬이 실린 뒤 파이썬 코드를 한 폴더에서 잇달아 망가뜨린 회차 10개 가운데 시험을 띄우는 쪽에서 컴파일 결과를 끈 수(9 이상) · "
     "교훈 파일 — 앞의 컴파일 결과로 판정이 틀린 일(0, 결정 전 2)"),
    ("/audit 은 인수인계에 자기 항목을 하나만", _skill("audit"), 10,
     "진행 표시 — 이 판 뒤 /audit 실행 수(모든 PC). 서버 프로젝트의 계획 문서에서 회차 뒤 audit 항목 수(1 이하)와 9번 경고가 자기 항목을 "
     "가리킨 수(0, 결정 전 21번 중 16)를 본다"),
    ("/audit 이 40,000자를 넘는 CLAUDE.md 를", _skill("audit"), 10,
     "진행 표시 — 이 판 뒤 /audit 실행 수(모든 PC). 서버 프로젝트의 `wc -m CLAUDE.md` 와 `.claude/rules/` 를 본다(결정 때 83,429자 · 18,986자)"),
    ("대시보드는 Phase 밖 절의 작업도", None, None,
     "서버 프로젝트의 git 이력 — 화면을 커밋한 회차마다 세션 줄이 있는 절과 화면이 짚은 절을 맞대 다른 수(결정 때 103개 중 37 → 1) · "
     "「지금 단계가 틀리다」는 사용자 지적 수"),
    ("화면은 만들지 않은 검토자가", None, None,
     "서버 대화 기록과 제품 프로젝트 아카이브 — 새 점검표가 실린 뒤 W7 이 켜진 회차 10개 가운데 새 검토자를 띄운 수(9 이상) · 다음 날까지 사용자가 "
     "그 화면을 다시 고치라고 한 수(3 이하, 결정 때 이틀에 5번) · 「막힘」이 사실이 아니었던 비율(3분의 1 이하)"),
    ("기록해 둔 도구를 프로젝트에 맞게 고르고", _skill("project-tools"), 3,
     "진행 표시 — /project-tools 실행 수(모든 PC). 서버 대화 기록 — 돌린 프로젝트에서 「기록된 도구를 체크해라」를 다시 친 수(0) · 이은 스킬이 그 뒤 "
     "맞는 회차 5개 가운데 불린 수(4 이상) · 승인 전에 설치하거나 파일을 고친 수(0)"),
    ("/audit 은 앞 audit 뒤의 변경 전부를", _skill("audit"), 10,
     "진행 표시 — /audit 실행 수(모든 PC). 서버 대화 기록 — 그 10번 가운데 앞 audit 커밋부터의 코드 diff 를 연 수(9 이상, 결정 때 33번 중 8) · "
     "보지 않았다고 쓰면서 ✅ 를 준 항목(0) · 결과를 적기 전에 횟수를 0으로 내린 수(1 이하, 결정 때 32번 중 30)"),
    ("프로젝트의 스킬 사본이 훅보다 옛 판이면", None, None,
     "프로젝트의 `harness-answers.yml` · `.claude/skills` 이력 — 알림이 뜬 프로젝트 셋 가운데 7일 안에 사본을 맞춘 수(2 이상) · 판 번호만 올라간 "
     "프로젝트(0). 서버 대화 기록 — 맞춘 뒤 「Gate E 진행」 10번 가운데 「커밋하고 정리해라」를 다시 친 수(1 이하, 결정 때 8번 중 6)"),
    ("시킨 작업이 없으면 Gate A 가", _skill("gate-a"), 10,
     "진행 표시 — /gate-a 실행 수(모든 PC). 서버 대화 기록 — 작업을 정하지 않고 시작한 Gate A 10번 가운데 「어떤 작업을 할까」를 물은 수(2 이하, "
     "결정 때 거의 매번) · 승인 자리에서 다른 후보로 바꾼 수(2 이하) · 고른 작업이 시작할 수 없던 것(0)"),
    ("/harness-update 는 승인 한 번으로", _skill("harness-update"), 3,
     "진행 표시 — /harness-update 실행 수(모든 PC). 서버 대화 기록 · 프로젝트 git 이력 — 그 3번에서 승인 뒤 커밋이나 빠진 수정을 더 시킨 수(합쳐 1 이하, "
     "결정 때 한 번에 5) · 다른 작업의 변경이 그 커밋에 들어간 수(0) · 프로젝트 고유 규칙을 잘못 바꾼 수(0)"),
    ("세션 문서에 세션 ID 줄이 없으면", None, None,
     "서버 제품 프로젝트의 `session-ledger.jsonl` — 이 판의 스킬이 실린 뒤 새 줄 20개 가운데 `(세션 ID 없음)`(0, 결정 때 두 프로젝트의 20줄 전부). 서버 대화 "
     "기록 — `먼저 고칠 것 — 세션 문서` 가 찍힌 회차에서 승인 요청 전에 그 줄이 들어간 비율(전부) · 그 뒤 켜진 가드의 잘못된 차단(0)"),
    ("숫자 Phase 가 없는 계획 문서는", None, None,
     "이름만 붙인 Phase 를 쓰는 서버 프로젝트의 계획 문서 git 이력 — 이 판을 깐 뒤 회차 10개를 다시 그려 화면이 짚은 Phase 에 그 세션의 행이 있는 수(9 이상, "
     "결정 때 칸이 나온 것 0) · 진행 칸에 관한 사용자 지적(0)"),
]


def _accounted(row):
    return bool(row.get("gates")) and "compactions" in (row.get("context") or {})


def _engine_skill_session(row):
    loads = (row.get("context") or {}).get("skill_loads") or {}
    return bool(set(row.get("engine_source") or []) & {"plugin", "install.sh"}) and bool(set(loads) & HARNESS_SKILLS)
