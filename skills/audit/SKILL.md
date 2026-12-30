---
name: audit
description: "Periodic work-direction review. Verifies priority consistency, Phase regression, Gate-process adherence, prohibited patterns, document sync, and missing handoffs. Use on '/audit', '방향 점검', '감사', '정합성 체크', etc."
---

# /audit Procedure

> **Purpose**: Lightweight check that current work is consistent with project priority, process, and guardrails.
> A separate axis from Gate A~E — Gate is "individual session progress", audit is "overall direction verification".

> **Invocation timing** (mirrors CLAUDE.md §/audit Periodic Review):
> - At Gate E completion when accumulated ✅E sessions since the previous audit ≥ 3 (the Gate E SKILL auto-recommends)
> - At a chain transition or priority change (e.g. MEETING-ALIGN chain ends → next chain begins)
> - Manual invocation when the user suspects drift (`/audit`)

---

## Step 1. Status collection (tool calls)

Read the applicable plan document(s) (tier-aware, see `../SKILL_DETAIL.md §Plan-Doc Update Pattern`) plus:

1. Plan document — `plan_tier: "2"` (or field absent) → `<master_plan_file>`: §2 priority, §3 active tracks, §4 next action, §5 handoff notes; `plan_tier: "1"` → `<single_plan_file>`: equivalent priority/active-track/next-action/handoff sections
2. `${SESSION_INDEX_FILE}` — YAML header + session table
3. `${CURRENT_SESSION_FILE}` — dashboard + active Gate block

Additionally if needed:
- `plan_tier: "2"` only → `<detail_plan_file>` §7 (session table)
- Each repository's `CLAUDE.md` guardrail section

**The change range** — everything since the previous audit, whichever conversation wrote it; not only what this conversation did. Find the commit that recorded that audit (`git log --format='%h %ad %s' -S'last_audit_date: "<date>"' -- ${SESSION_INDEX_FILE}`, or the oldest commit that holds its §5 entry when two audits share a date), then read the code diff from it once: `git diff <commit> -- <code paths>`, plus new files git does not track yet, from `git status --short`. Items 3, 4 and 10 are judged from this diff. Too long to read whole → read it file by file, added lines first, and say which files you did not reach. No previous audit or no git → take the ✅E sessions the counter covers, from their archives.

---

## Step 2. 10-item check

Check each item in the table below in order and record the verdict (✅ PASS / ⚠️ WARN / ❌ FAIL / ➖ 확인 못 함).

**✅ means this round looked.** Its one-line reason names what was opened or run and covers the whole range. Remembering that a session went well is not looking. An item you did not look at is `➖ 확인 못 함 — <why>`, never ✅ with 「열지 않음」 or 「세지 않음」 beside it. A condition that cannot apply (no ledger file; item 8 in a project with under six months of records) stays ✅ 「해당 없음」.

> **Why** (2026-12-30): with an address the project forbids planted in an earlier session's commit, one run in six wrote ✅ for item 4 after looking only at its own one-line change, reset the counter and committed. One real audit counted table rows, wrote no result and reset the counter.

| # | Check item | Check content | Verdict criterion |
|---|------------|---------------|-------------------|
| 1 | **Priority consistency** | Does the current active session match the P0 work in the plan document's priority section (`<master_plan_file> §2` under `plan_tier: "2"`, or `<single_plan_file>`'s equivalent priority section under `plan_tier: "1"`) | Work outside P0 scope in progress = FAIL |
| 2 | **Declared-order forcing violation** | Was the declared order (MVP Phase 1~4 / a chain like P0-NEW-1~5 / sub-sessions `-a→-b→-c`) not regressed | Order violation = FAIL |
| 3 | **Gate process adherence** | Any code change without Gate A approval, Gate skipping, or retroactive after-the-fact recording | PROC violation found = FAIL |
| 4 | **Prohibited-pattern violation** | Does the diff of the change range (Step 1) hold no code that violates a per-repo CLAUDE.md prohibition — go through the prohibitions one by one | Violation found = WARN (fixable immediately) / FAIL (already committed) |
| 5 | **Document sync** | `plan_tier: "2"` (or field absent) → do `<detail_plan_file>` §7 session status + ${SESSION_INDEX_FILE} + ${CURRENT_SESSION_FILE} (3 locations) agree; `plan_tier: "1"` → does `<single_plan_file>`'s Phase-section status + ${SESSION_INDEX_FILE} + ${CURRENT_SESSION_FILE} (2 locations — no separate index-vs-detail leg) agree | Mismatch = WARN |
| 6 | **Missing handoffs** | Is there an unprocessed FIX-B/DEP in §5 that is being ignored by the current session | Omission = WARN |
| 7 | **Permanent DEP Ledger mandatory re-verification** | (N/A if your project has no `CLAUDE_DETAIL.md`) Among `CLAUDE_DETAIL.md §Permanent DEP Ledger` items, was one re-verified at the first Gate D after its dependent session reached ✅E | Mandatory re-verification not done = FAIL |
| 8 | **Graduation-candidate identification** | List rules·items with 0 firings over the past 6 months and propose them as graduation candidates (do not delete directly — user decides) | ≥1 graduation candidate → WARN (deletion recommended), none → ✅ |
| 9 | **Consolidation-candidate identification** | (a) Stale/duplicate completed items in the plan document's index sections (`<master_plan_file>` under `plan_tier: "2"`, or `<single_plan_file>` under `plan_tier: "1"`) that are retire·merge candidates — not the audit's own §5 entry, which Step 4-b keeps (b) duplicate·merge candidates in the per-repo error_topics 5-topic ledger (c) `DECISION_LOG.md` entries whose 「예측」 check date has passed but that still have no 「결과」 line (a check point set as a count, e.g. 「차단 10회」: if the usage report has a `## DECISION_LOG 대기 예측의 진행` table, read its 「지금」 column — counted only after the release that shipped the decision — never a total from the report's guard table, which sums every session of any version) (d) a `CLAUDE.md` over 40,000 characters (`wc -m CLAUDE.md`; line count hides it) — it loads whole into every conversation. The action: move what matters to one area only into `.claude/rules/<area>.md` with a `paths:` list, keeping what every session needs; name the largest sections — identify·list the 4 kinds (do not clean up directly — user / separate doc-cleanup·PLAN-SYNC session decides) | ≥1 candidate → WARN (cleanup recommended), none → ✅ |
| 10 | **Maintainability delta** | Did the files **changed** by ✅E sessions since the previous audit (a) duplicate·copy-paste logic (b) code churn (rewrite of code written within ~2 weeks) (c) *increase* coupling·cognitive complexity — qualitatively judge the **delta direction**, not a single-score gate. Do not pass/fail by absolute values (MI·cyclomatic complexity) (van Deursen/Shepperd). If a tool is **installed**, use Docker auxiliary measurement (see "tool-conditional commands" below); if not installed, qualitative judgment only. | Duplicate/churn/complexity *increase* found → WARN (refactor·consolidation recommended), no increase/decrease → ✅. Do not refactor directly — a follow-up Gate D·separate session decides |

> **Scope of check item #2**: Includes the MVP demo guardrail Phase 1~4 (CLAUDE.md §MVP) + active-chain order (items marked "order forced" in the plan document's priority section — `<master_plan_file> §2` under `plan_tier: "2"`, or `<single_plan_file>`'s equivalent section under `plan_tier: "1"` — e.g. P0-NEW-1 → ... → P0-NEW-5 no-parallel) + sub-session (`-a`,`-b`,…) order.

> **Check item #10 rationale·scope (MAINT-AUDIT-1, 2026-06-21)**: AI code generation tends to create new code rather than reuse existing → duplicate·copy-paste increase is the #1 signal (GitClear 211M lines: 2024 duplicate code blocks ↑8×·refactor (move) 24.1%→9.5%·copy-paste overtook refactor for the first time ever). This extends what audit *already prohibits* ("no logic duplication"·"no `String.contains()` substring matching") to **quantitative enforcement·delta tracking** (not a new axis). Focus priority ① duplicate·copy-paste → ② churn (rewrite within 2 weeks — MS Research: relative churn predicts defect density at 89%) → ③ coupling·cognitive-complexity delta. Canonical research → (internal research note, if your project maintains one).

### Tool-conditional commands (check item #10 auxiliary measurement)

> **Conditional**: Run via Docker only when the tool below is **installed in the repository** to back up the qualitative judgment. If not installed, skip the command and do qualitative judgment on the changed files only. **Avoid dual toolchains**: adopt only tools that coexist with each repo's existing single linter — introducing a second linter to measure maintainability would itself add maintenance burden. The commands below are **examples to localize per project**: substitute the repo directory variables and the container name for your own. A repo with no permanent dev container (e.g. a front-end whose production image is nginx only) must use a **one-shot `docker run`** mount rather than `docker exec`.

```bash
# e.g. a Kotlin repo — detekt already installed (build.gradle.kts·config/detekt/). Cognitive complexity + CPD duplication
sg docker -c "docker compose -f ${API_REPO_DIR}/docker-compose-test.yml run --rm test ./gradlew detekt --no-daemon" 2>/dev/null || echo "detekt 미설치/실행불가 → 정성 판정만"

# e.g. a TypeScript repo — jscpd (copy-paste detection·independent of Biome). No permanent dev container (production=nginx only) → run via one-shot node container
sg docker -c "docker run --rm -v ${WEB_REPO_DIR}:/app -w /app node:20-alpine sh -c 'npm install --legacy-peer-deps >/dev/null 2>&1 && npx jscpd src'" 2>/dev/null || echo "jscpd 미설치/실행불가 → 정성 판정만"

# e.g. a Python repo — radon (cognitive complexity cc·maintainability mi, runs independent of Ruff). Only if installed
docker exec ${PYTHON_REPO_CONTAINER} radon cc src -a 2>/dev/null || echo "radon 미설치 → 정성 판정만"
```

> **Excluded tools**: `eslint-plugin-sonarjs` (needs ESLint runtime — react is Biome single-linter)·`pylint R0801` (needs pylint — crawler is Ruff single-linter). Both would introduce a new dual toolchain, so a maintainability check would itself increase maintenance burden — a self-contradiction → not adopted (MAINT-AUDIT-1 Gate A user decision). The delta is judged qualitatively on changed files **without storing a metric snapshot** (the audit "record metadata only" principle·Step 4 maintained).

---

## Step 3. Verdict-result output

Output in the following format (`➖ 확인 못 함` is allowed on every line; with one of those the result is not ALL PASS):

```
── /audit 점검 결과 ──────────────────────────
  날짜       : YYYY-MM-DD
  활성 세션   : {세션 ID}
  현재 Gate   : {Gate 상태}
  직전 audit  : {날짜 또는 "최초"}
──────────────────────────────────────────────
  1. 우선순위 정합성        : ✅ / ⚠️ / ❌  — {1줄 근거}
  2. 선언된 순서 강제 위반   : ✅ / ⚠️ / ❌  — {1줄 근거}
  3. Gate 프로세스 준수     : ✅ / ⚠️ / ❌  — {1줄 근거}
  4. 금지 패턴 위반         : ✅ / ⚠️ / ❌  — {1줄 근거}
  5. 문서 동기화            : ✅ / ⚠️ / ❌  — {1줄 근거}
  6. 인수인계 누락          : ✅ / ⚠️ / ❌  — {1줄 근거}
  7. DEP 원장 의무 재검증    : ✅ / ⚠️ / ❌  — {1줄 근거}
  8. 졸업 후보 식별           : ✅ / ⚠️ / ❌  — {1줄 근거}
  9. consolidation 후보 식별 : ✅ / ⚠️ / ❌  — {1줄 근거}
 10. 유지보수성 delta        : ✅ / ⚠️ / ❌  — {1줄 근거 (중복/churn/복잡도 증감 + 도구 실행 여부)}
──────────────────────────────────────────────
  종합: {ALL PASS / N건 WARN / N건 FAIL}{ · 확인 못 함 N건}
  권장 조치: {없음 / 구체적 조치 1~3줄}
──────────────────────────────────────────────
```

**Release ahead, no whole-repo security check** (a recommendation, not a check item): when the next work in the plan document is a first release or a production deploy, and neither the plan document, `DECISION_LOG.md` nor the archives hold a dated result of a whole-repo security check (open those files by path — a recursive grep can skip git-ignored ones), add this line to 권장 조치: 「출시 전 저장소 전체 보안 점검 1회 권장 — Gate B·D 는 바뀐 부분만 본다. 도구와 비용은 사용자가 정한다」. Do not change 종합 for it, and do not run the check here. When either condition fails, do not mention this check at all — no 「권고 없음」 note.

---

## Step 4. audit history record (SESSION_INDEX YAML single source)

Only after the Step 3 block is written in your response — a counter at 0 says the check was done, and no later session looks again. No block → leave both fields as they are.

Update the 2 fields in the `${SESSION_INDEX_FILE}` YAML header:

```yaml
last_audit_date: "YYYY-MM-DD"   # ← update to today's date
sessions_since_audit: 0          # ← reset to 0 (Gate E does += 1 each session)
```

Add if absent, overwrite if present. WARN/FAIL details are not accumulated into the SESSION_INDEX `priority_note` 1 line — keep them in the separate output only (this response's Step 3 output suffices).

> **Single-source principle**: The `${CURRENT_SESSION_FILE}` 「마지막 /audit」 1 line used in earlier operation is no longer used (risk of being dropped during `doc-cleanup` slimming). Unified into the YAML single canonical.

> **Stale-counter recommendation correction (AUDIT-COUNTER-STALE-FIX-1)**: On reset (`sessions_since_audit: 0`), if a **stale recommendation phrase** like `sessions_since_audit=N → /audit 권장` remains in the current head prose (`priority_note`/`next_action`/`${CURRENT_SESSION_FILE}` 「다음 행동」), **remove it too** (the canonical just became 0 → the recommendation is unnecessary). Preserve the past `(이전)` chain (fact at that time). This is a legitimate sync of this Step, **not** a violation of the "do not change the body" rule below. Fundamentally, if Gate E does not copy the counter number into prose (gate-e §Step 4 "do not write the counter value in prose"), the target of this correction never arises.

### Step 4-b. Keep one audit entry in §5

The plan document's §5 handoff section (`<master_plan_file> §5 즉시 처리 대상` under `plan_tier: "2"`, or `<single_plan_file>`'s equivalent handoff section under `plan_tier: "1"`) holds at most one audit entry, and it says only what someone still has to do.

1. Read every audit entry there now (`[YYYY-MM-DD / audit N회차] …`), in full. Drop an action only when you can point to where it was done or where the user decided it. Carry every other one — also 「next time X is touched, consider Y」 and anything waiting for the user — in a few words, with the round that first raised it. Unsure → carry it.
2. Add the actions this audit's WARN·FAIL call for. Skip one that another §5 item already holds.
3. Write the result as one entry in place of all the old ones, one action per sub-line, so that a session that takes one action on can delete just that sub-line. Nothing left to do → remove the old entries and write none.
   ```
   - [YYYY-MM-DD / audit N회차] PROC:
     - <조치> (M회차부터)
     - <조치>
   ```
4. Dropped something → list it under the Step 3 block with where it was settled: 「뺀 audit 조치: …」.

The verdicts, WARN counts, the sessions reviewed and what passed stay in the Step 3 output — not in this entry. Leave the other §5 items and the plan body as they are.

> **Why** (2026-12-30 — 26 audits in two projects): rounds kept adding lines and none merged them. One project reached 13 audit lines, 38% of its handoff section, and 16 of the 21 WARNs on item #9 pointed at the audit's own lines.

---

## Notes on verdicts

- **If even one FAIL exists**: stop current work and propose a corrective direction to the user.
- **If only WARN**: work may continue, but advise the recommended action.
- **ALL PASS**: work direction confirmed normal. No additional action needed.
- What audit records is **check metadata only** — allowed scope:
  - Update SESSION_INDEX YAML 2 fields (`last_audit_date`·`sessions_since_audit`)
  - Keep the one audit entry in §5 (Step 4-b)
- Beyond these 2 kinds, **do not change the canonical·plan body·code**.
