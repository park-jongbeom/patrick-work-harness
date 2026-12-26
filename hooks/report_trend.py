#!/usr/bin/env python3
"""사용 보고서의 주간 추이 — 세션 행을 마지막 활동 주로 묶어 모델·Claude Code 변화를 감시한다 (DRIFT-WATCH-1).

`harness_report.py` 에서 글자 그대로 옮겼다(REPORT-SPLIT-1, 2026-12-16) — 결합이 적은 덩어리를 떼어 보고서 본체를 줄인다.
가져오는 방향은 한쪽뿐이다: report_trend ← report_metrics ← harness_report. 이 모듈은 표준 라이브러리만 가져온다 —
본체를 가져오면 서로 가져오기가 돌고, 스크립트로 돌 때(`__main__`) 본체가 한 벌 더 읽힌다.
"""

import collections
import datetime
import statistics

#: 버전 문자열 → 비교용 튜플. 보고서 본체·예측표·주간 추이가 다 쓴다 — 쓰는 가장 아래 모듈에 둔다.
def _version_key(version):
    try:
        return tuple(int(x) for x in str(version).split("."))
    except ValueError:
        return None


# ── 주간 추이 (DRIFT-WATCH-1) ──────────────────────────────────────────
# 하네스가 모델의 실수를 가드·시험에서 걸러 내면 사람은 모델·Claude Code 가 바뀐 것을 못 느끼고 대가(회차당 응답·가드 차단)만
# 는다 — 2026-11 에 그랬다. 세션 행을 마지막 활동 주로 묶어 직전 주들과 비교한다. 문턱은 받은 기록(2026-12-08)으로 미리 돌려
# 정했다: 1.5배만으로는 가드 차단이 매주 떴다(DECISION_LOG).
TREND_WEEKS = 8                 # 보고서 표에 보일 주
TREND_BASE_WEEKS = 4            # 기준을 잡는 직전 주
TREND_MIN_CYCLES = 10           # 판정하는 주 · 기준이 되는 주의 최소 회차(Gate E 수)
TREND_MIN_BASE = 2              # 기준이 되는 주가 이만큼 있어야 판정한다
TREND_MIN_LEDGER = 5            # 사람 지적은 원장 줄이 이만큼 있는 주만 값을 낸다
TREND_RATIO = 1.5
TREND_FLOOR = {"calls": 30, "blocks": 0.3, "recur": 0.1, "findings": 0.1, "compactions": 1.0}
TREND_LABELS = {"calls": "회차당 응답", "blocks": "회차당 가드 차단", "recur": "회차당 재발",
                "findings": "사람 지적(원장 줄당)", "compactions": "응답 1000번당 압축"}


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0


def _trend_tally(rows):
    """행 → {그 주 월요일: 합계}. 여러 주에 걸친 세션은 마지막 활동 주에 들어간다(행에 날짜별 분해가 없다).
    마지막 활동이 내일보다 늦으면 시작 날짜를 쓴다 — 시각이 틀린 줄 하나로 마지막 활동이 2126년인 행이 「가장 새 주」를 차지해
    최근 알림이 비었다(2026-12-08 받은 기록)."""
    weeks, latest = {}, datetime.date.today() + datetime.timedelta(days=1)
    for r in rows:
        day = None
        for key in ("last", "first"):
            try:
                day = datetime.date.fromisoformat((r.get(key) or "")[:10])
            except ValueError:
                continue
            if day <= latest:
                break
            day = None
        if day is None:
            continue
        w = weeks.setdefault(day - datetime.timedelta(days=day.weekday()), {
            "n": collections.Counter(), "blocks": collections.Counter(), "seen": set(), "cc": set(),
            "models": collections.Counter(), "sizes": [], "rows": []})
        w["rows"].append(r)
        c, led = r.get("context") or {}, r.get("ledger") or {}
        comp = c.get("compactions")
        w["n"].update({"cycles": (r.get("gates") or "").split().count("e"), "calls": _num(c.get("calls")),
                       "recur": _num((r.get("lessons") or {}).get("recur")),
                       "ledger": _num(led.get("lines")), "findings": _num(led.get("findings")),
                       "compactions": _num(comp.get("auto")) + _num(comp.get("manual")) if isinstance(comp, dict) else 0})
        for name, g in (r.get("guards") or {}).items():
            if isinstance(g, dict):
                w["blocks"][name] += _num(g.get("block")) + _num(g.get("deny"))
                if any(_num(g.get(k)) for k in ("fired", "block", "deny", "notice", "context")):
                    w["seen"].add(name)
        w["cc"].update(v for v in r.get("cc_versions") or [] if _version_key(v))
        w["models"].update({m: _num(n) for m, n in (r.get("models") or {}).items()})
        w["sizes"] += [n for n in (comp.get("pre_tokens") or [] if isinstance(comp, dict) else []) if _num(n) > 0]
    return weeks


def _trend_values(w, guards=None):
    """그 주의 지표 — 가드 차단은 `guards` 에 든 가드만(None 이면 모두)."""
    n = w["n"]
    if not n["cycles"]:
        return dict.fromkeys(TREND_LABELS)
    blocks = sum(v for name, v in w["blocks"].items() if guards is None or name in guards)
    return {"calls": n["calls"] / n["cycles"], "blocks": blocks / n["cycles"], "recur": n["recur"] / n["cycles"],
            "findings": n["findings"] / n["ledger"] if n["ledger"] >= TREND_MIN_LEDGER else None,
            "compactions": 1000 * n["compactions"] / n["calls"] if n["calls"] else None}


def _trend_flags(w, base_values, known):
    values = _trend_values(w, known)
    return values, [k for k in TREND_LABELS if w["n"]["cycles"] >= TREND_MIN_CYCLES and values[k] is not None
                    and base_values[k] is not None and values[k] >= TREND_RATIO * base_values[k]
                    and values[k] - base_values[k] >= TREND_FLOOR[k]]


def _trend_amount(r, monday, key, known):
    """그 세션이 그 주 지표의 분자에 보탠 몫(회차당 값이면 응답·차단·재발 수, 압축 수, 지적 수)."""
    one = _trend_tally([r])[monday]
    if key == "blocks":
        return sum(v for name, v in one["blocks"].items() if known is None or name in known)
    return one["n"][key]


def _trend_lone(w, monday, flags, base_values, known):
    """알림마다 분자가 가장 큰 세션 하나를 빼고 다시 판정해, 그것만 빼도 알림이 사라지면 {지표: 그 세션} — DRIFT-LONE-1:
    W50 전체 알림(회차당 응답 237)은 응답 5,527 · Gate E 1 인 세션 하나의 몫이었는데(빼면 146) 「모델 쪽 변화 의심」으로 읽혔다."""
    def amount(r, key):
        return _trend_amount(r, monday, key, known)

    lone = {}
    for key in flags:
        if len(w["rows"]) < 2:
            break
        top = max(w["rows"], key=lambda r: amount(r, key))
        whole = sum(amount(r, key) for r in w["rows"])
        if amount(top, key) <= 0:
            continue
        rest = _trend_tally([r for r in w["rows"] if r is not top]).get(monday)
        if not rest or rest["n"]["cycles"] < TREND_MIN_CYCLES:
            continue              # 빼면 판정할 회차가 모자란다 — 한 세션 몫인지 말할 수 없으니 알림을 그대로 둔다
        values, still = _trend_flags(rest, base_values, known)
        if key not in still:
            lone[key] = {"session": str(top.get("session") or "?")[:8], "project": top.get("project") or top.get("folder") or "?",
                         "share": amount(top, key) / whole, "without": values[key]}
    return lone


def _trend_lone_project(rows, weeks, monday, flags, known):
    """한 세션 몫이 아닌 알림마다 그 주에 그 지표를 가장 크게 보탠 프로젝트 하나를 기준 주들에서도 빼고 다시 판정해, 그것만
    빼도 알림이 사라지면 {지표: 그 프로젝트} — DRIFT-PROJECT-1: 2026-W50 전체 알림(회차당 응답 208 · 재발 0.44)은 Gate E 를
    121회 중 5회 한 프로젝트가 응답 53% · 재발 58% 를 낸 몫이었는데(빼면 102 · 0.19), 세션 17개에 흩어져 한 세션 확인에
    걸리지 않았다. 이번 주에서만 빼면 매주 높은 그 프로젝트가 올려 둔 기준과 나머지를 견주게 되므로 기준도 다시 잡는다."""
    who = lambda r: r.get("project") or r.get("folder") or "?"     # weekly_trend 의 프로젝트 묶음과 같은 이름
    if len({who(r) for r in weeks[monday]["rows"]}) < 2:
        return {}
    lone = {}
    for key in flags:
        share, cycles = collections.Counter(), collections.Counter()
        for r in weeks[monday]["rows"]:
            share[who(r)] += _trend_amount(r, monday, key, known)
            cycles[who(r)] += (r.get("gates") or "").split().count("e")
        top, amount = share.most_common(1)[0]
        if amount <= 0:
            continue
        rest = _trend_tally([r for r in rows if who(r) != top])
        if monday not in rest or rest[monday]["n"]["cycles"] < TREND_MIN_CYCLES:
            continue              # 빼면 판정할 회차가 모자란다 — 한 프로젝트 몫인지 말할 수 없으니 알림을 그대로 둔다
        values, still, base, _ = _trend_judge(rest, monday)
        if base[key] is None or values[key] is None or key in still:
            continue              # 기준 주가 모자라거나 값이 없어 판정할 수 없거나, 빼도 알림이 남는다
        lone[key] = {"session": None, "project": top, "share": amount / sum(share.values()),
                     "cycles": cycles[top], "without": values[key], "base": base[key]}
    return lone


def _trend_base(weeks, monday):
    """기준이 되는 주 — 직전 주 가운데 회차가 넉넉한 주."""
    before = (monday - datetime.timedelta(weeks=k) for k in range(1, TREND_BASE_WEEKS + 1))
    return [weeks[m] for m in before if m in weeks and weeks[m]["n"]["cycles"] >= TREND_MIN_CYCLES]


def _trend_model(weeks):
    """그 주들에서 응답이 가장 많은 모델(「claude-」 뗌). 모델 기록이 없으면 빈 글자."""
    name, count = (sum((w["models"] for w in weeks), collections.Counter()).most_common(1) or [("", 0)])[0]
    return name.replace("claude-", "", 1) if count else ""


def _trend_size(weeks):
    """그 주들의 압축 직전 문맥 크기 중앙값(토큰). 기록이 없으면 None."""
    sizes = [n for w in weeks for n in w["sizes"]]
    return statistics.median(sizes) if sizes else None


def _trend_judge(weeks, monday):
    """그 주의 (값, 알림, 기준, 비교할 가드) — 직전 주 가운데 회차가 넉넉한 주들의 중앙값과 견준다."""
    base = _trend_base(weeks, monday)
    known = set().union(*(b["seen"] for b in base)) if base else None   # 기준 주에 없던 가드는 비교에서 뺀다
    base_values = {}
    for key in TREND_LABELS:
        got = [v for v in (_trend_values(b, known)[key] for b in base) if v is not None]
        base_values[key] = statistics.median(got) if len(got) >= TREND_MIN_BASE else None
    values, flags = _trend_flags(weeks[monday], base_values, known)
    return values, flags, base_values, known


def _trend_series(rows):
    weeks = _trend_tally(rows)
    series = []
    for monday in sorted(weeks):
        w = weeks[monday]
        values, flags, base_values, known = _trend_judge(weeks, monday)
        lone = _trend_lone(w, monday, flags, base_values, known)
        lone.update(_trend_lone_project(rows, weeks, monday, [k for k in flags if k not in lone], known))
        year, week, _ = monday.isocalendar()
        base = _trend_base(weeks, monday)
        series.append({"week": f"{year}-W{week:02d}", "monday": monday.isoformat(), "cycles": w["n"]["cycles"],
                       "values": values, "base": base_values, "flags": flags, "lone": lone,
                       "cc": max(w["cc"], key=_version_key, default=""), "model": _trend_model([w]),
                       "base_model": _trend_model(base), "size": _trend_size([w]), "base_size": _trend_size(base)})
    return series


def weekly_trend(sessions):
    """Gate 가 있는 세션 행(버전별 부분 행 제외)을 마지막 활동 주로 묶은 추이 — 전체, 그리고 프로젝트가 둘 이상이면 프로젝트별."""
    rows = [r for r in sessions if not r.get("segment") and (r.get("gates") or "").strip()]
    by_project = collections.defaultdict(list)
    for r in rows:
        by_project[r.get("project") or r.get("folder") or "?"].append(r)
    return {"total": _trend_series(rows),
            "projects": {p: _trend_series(rs) for p, rs in sorted(by_project.items())} if len(by_project) > 1 else {}}


def _trend_fmt(key, v):
    return ("{:.0f}" if key == "calls" else "{:.2f}").format(v)


def _trend_lone_note(k, lone):
    without = "—" if lone["without"] is None else _trend_fmt(k, lone["without"])
    if lone.get("session") is None:     # 한 프로젝트 몫(DRIFT-PROJECT-1) — 기준도 그 프로젝트를 빼고 다시 잡았으니 함께 적는다
        return (f" ← 한 프로젝트 몫: {lone['project']} {lone['share']:.0%} · 회차 {lone['cycles']} "
                f"(빼면 {without} · 기준 {_trend_fmt(k, lone['base'])}, 알림 아님)")
    return f" ← 한 세션 몫: {lone['project']} `{lone['session']}` {lone['share']:.0%} (빼면 {without}, 알림 아님)"


def _trend_alert(w, who):
    lone = w.get("lone") or {}
    flags = [k for k in w["flags"] if k not in lone]       # 까닭은 한 세션·한 프로젝트만의 몫이 아닌 알림으로 고른다
    kinds = {"프로젝트" if v.get("session") is None else "세션" for v in lone.values()}
    if not flags and kinds == {"세션"}:
        why = "한 세션이 끌어올렸다 — 모델·Claude Code 보다 그 세션(긴 대화·몰아 한 작업)부터 본다"
    elif not flags and kinds == {"프로젝트"}:
        why = "한 프로젝트가 끌어올렸다 — 모델·Claude Code 보다 그 프로젝트(Gate 밖 작업·작업 종류)부터 본다"
    elif not flags:
        why = "한 세션·한 프로젝트가 끌어올렸다 — 모델·Claude Code 보다 표시한 쪽부터 본다"
    elif w["model"] and w["base_model"] and w["model"] != w["base_model"]:
        # 2026-W52: 압축이 3배로 늘어 「Claude Code 판·설정부터」로 읽혔지만 문턱은 그대로였고 주 모델이 바뀐 것이 까닭이었다(COMPACT-MODEL-1)
        why = f"주 모델이 바뀌었다({w['base_model']} → {w['model']}) — 모델 쪽부터 본다"
        if "compactions" in flags and w["size"] and w["base_size"]:
            why += (f". 압축 직전 크기 중앙값 {w['size'] / 10000:.1f}만 토큰(기준 {w['base_size'] / 10000:.1f}만) — "
                    "크게 줄었으면 Claude Code 의 압축 문턱도 본다")
    elif "compactions" not in flags:
        why = "압축은 그대로다 — 모델 쪽 변화 의심"
    elif flags == ["compactions"]:
        why = "압축만 늘었다 — Claude Code 판·설정(자동 압축 문턱 등) 변화부터 본다"
    else:
        why = "압축도 늘었다 — Claude Code 판·설정 변화부터 본다"
    what = " · ".join(f"{TREND_LABELS[k]} {_trend_fmt(k, w['values'][k])} (기준 {_trend_fmt(k, w['base'][k])})"
                      + (_trend_lone_note(k, lone[k]) if k in lone else "") for k in w["flags"])
    return (f"- ⚠ {w['week']}({w['monday'][5:]}~) {who}: {what} — {why} "
            f"(그 주 Claude Code {w['cc'] or '?'} · 주 모델 {w['model'] or '?'})")


def trend_alerts(trend, start=0, weeks=2):
    """가장 새 주에서 `start` 주 앞부터 `weeks` 주 동안의 알림 줄 — 새 주 먼저, 같은 주는 전체 다음 프로젝트."""
    if not trend["total"]:
        return []
    last = datetime.date.fromisoformat(trend["total"][-1]["monday"])
    span = {(last - datetime.timedelta(weeks=k)).isoformat() for k in range(start, start + weeks)}
    found = []
    for i, (who, series) in enumerate([("전체", trend["total"])] + sorted(trend["projects"].items())):
        found += [(w["monday"], -i, _trend_alert(w, who)) for w in series if w["flags"] and w["monday"] in span]
    return [line for _, _, line in sorted(found, reverse=True)]


def _trend_lines(sessions):
    trend = weekly_trend(sessions)
    if not trend["total"]:
        return []
    out = ["", "## 주간 추이 — 모델·Claude Code 변화 감시", "",
           f"- Gate 가 있는 세션을 마지막 활동 주로 묶었다(여러 주에 걸친 세션은 마지막 주에 든다). 회차 = Gate E 수. ⚠ = 직전 "
           f"{TREND_BASE_WEEKS}주 가운데 회차 {TREND_MIN_CYCLES} 이상인 주들의 중앙값(괄호)보다 {TREND_RATIO}배 이상이면서 "
           f"최소 폭도 넘었다 — 그 주 회차가 {TREND_MIN_CYCLES} 미만이거나 기준이 되는 주가 {TREND_MIN_BASE}개 미만이면 판정하지 않는다.",
           "- 하네스가 모델의 실수를 걸러 내면 사람은 변화를 못 느끼고 회차당 응답·가드 차단만 는다. 압축도 함께 늘었으면 Claude Code "
           "판·설정부터, 그대로면 모델 쪽을 의심한다. 주 모델이 기준 주들과 다르면 압축이 늘었어도 모델부터 본다. 가드 차단은 기준 주에 흔적이 있는 가드만 센다(새로 넣은 가드는 비교에서 뺀다).",
           "- 「한 세션」 = 그 지표에 가장 크게 보탠 세션 하나만 빼도 알림이 사라진다 — 모델·Claude Code 보다 그 세션부터 보고, "
           "까닭(압축 등)은 남은 알림으로만 고른다.",
           "- 「한 프로젝트」 = 한 세션으로 설명되지 않을 때, 그 지표에 가장 크게 보탠 프로젝트 하나를 기준 주까지 빼고 다시 판정하면 "
           "알림이 사라진다 — 회차는 적은데 응답·재발이 많으면 Gate 밖 작업이 많은 것이다. 모델·Claude Code 보다 그 프로젝트부터 본다.",
           "", "| 주 | 회차 | " + " | ".join(TREND_LABELS.values()) + " | Claude Code | 주 모델 |",
           "|---|---|---|---|---|---|---|---|---|"]
    for w in trend["total"][-TREND_WEEKS:]:
        cells = []
        for k in TREND_LABELS:
            v = w["values"][k]
            cells.append("—" if v is None else _trend_fmt(k, v)
                         + (f" ⚠ ({_trend_fmt(k, w['base'][k])})" if k in w["flags"] else "")
                         + ((" 한 프로젝트" if w["lone"][k].get("session") is None else " 한 세션")
                            if k in w["lone"] else ""))
        out.append(f"| {w['week']} ({w['monday'][5:]}~) | {w['cycles']} | " + " | ".join(cells)
                   + f" | {w['cc'] or '—'} | {w['model'] or '—'} |")
    out += ["", "**최근 두 주 알림**", ""] + (trend_alerts(trend) or ["- 없음"])
    before = trend_alerts(trend, start=2, weeks=TREND_WEEKS - 2)
    if before:
        out += ["", "지난 8주 알림 기록 (최근 두 주 제외, 최대 10줄)", ""] + before[:10]
    return out
