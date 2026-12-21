---
name: gate-c
description: "Code implementation after the Gate A approval. Use on '계획대로 구현', 'Gate A 승인', '구현', 'Gate C 시작', 'Gate C 진행', etc."
effort: medium
---

# Gate C Procedure (follow order strictly)

0. **Gate B check** — `${CURRENT_SESSION_FILE}` must hold a `## Gate B — 계획 검증` block with `### 검증 항목`, written before the approval. Missing (an old plan, or Gate A stopped without it) → run `/gate-b` now and STOP for the approval it asks for; do not implement first. The Gate B rows are what Gate D verifies.

1. **Based on the Gate A detailed plan**, implement the code
   - Follow the file list·change direction·execution order approved at Gate A verbatim
   - No additional changes·refactoring·comment cleanup beyond the plan
   - **Companion skills**: for each skill the Gate B block's 「보조 스킬 —」 line marks `Gate C`, call it with the Skill tool before writing the code it covers — skip one that does not fit this code and say so. Its advice outside the plan is listed, not applied (`SKILL_DETAIL.md §Companion Skills`)
   - **Escalated review (R-14)**: when the Dashboard's R/V/D row (Gate A's scoring) has R ≥ 6 **or** the plan changes more than 7 files, end this step with the `/code-review` Skill on the diff (effort `medium`, `high` when both hold). Fix its findings and write the tests for those fixes now — they run in Gate D with the rest; Gate D's test files are read-only, so a fix made there leaves its test to a next-session FIX-B. A finding that needs a file outside the plan is listed, not fixed. Write `코드 리뷰: 지적 N · 고침 M · 시험 K` in the Gate C block. Skill unavailable → Gate D still runs the Gate B rows (`gate-d` 3-B).

2. After implementation, summarize the result as text output — include the items below:
   - The actual changed-file list (state the reason if it differs from the Gate A plan)
   - Per-file key implementation summary (design decisions·core before→after difference)
   - Differences from the Gate A plan and their reasons (if none, "계획 그대로 구현")
   - `새 시험 확인: 실행 N · 시험 오류 고침 M · 값 어긋남 K` — one line (no new or changed test → `새 시험 확인: 해당 없음`)
### Layer 2 documents

If `TEST_PLAN.md` or `API_SPEC.md` exists at the target repo root → `SKILL_DETAIL.md §Layer 2 Documents`.

3. Update the plan document(s) (status: `C (확인 대기)`, write the Gate C block) — **run the file-editing tool**
   - Plan document(s) — tier-aware, see `SKILL_DETAIL.md §Plan-Doc Update Pattern`
   - `${SESSION_INDEX_FILE}` YAML
   - `${CURRENT_SESSION_FILE}` dashboard + Gate C block

4. STOP — await user document review·confirmation (unless a batch run was authorized — see §Batch runs)

> **Gate C runs only the tests it wrote or changed** — once, after Step 1, one file or case at a time (`python3 -m unittest tests.test_x`, `pytest tests/test_x.py`, `npx vitest run src/x.test.ts`, etc.). An error inside the test code itself (a `TypeError`, a bad fixture or import) is fixed here. A new test the planned code fails → fix the code, when the plan sets the value the test expects. **Changing what a test expects is not settled here**: write 「명세·시험 충돌」 with the assertion and the plan line, and STOP — the user decides which side is wrong. The full suite, the build, the run on the code before the change and mutations stay in Gate D. In the autonomous lane do not edit the test either: a failing new test that a plan-settled code fix does not clear is a 막힘.
> Without a batch authorization, Gate D starts in a separate turn after the user confirms Gate C.

## Scope of 「구현해라」-like Instructions

「구현해」「계획대로 구현」「다음 계획을 구현해라」 reach **Gate C at most** — they never authorize Gate D·E.
At the Gate A stage, 「계획대로 구현」 is the Gate A approval — Gate B already ran before it, so it starts Gate C (Step 0 checks the Gate B block).
To run C→D→E without stopping, the user must say so in a sentence that names the range — see §Batch runs.

## Batch runs (C~E·D~E 일괄)

The single definition of the batch phrases (gate-d and gate-e only point here). Defined 2026-10-22: the phrases had been used
(24 sessions in one month, 10 of them security-related) with no procedure behind them.

- **Meaning**: 「C~E 일괄」 = run Gate C → Gate D → Gate E without the human STOP between them. 「D~E 일괄」 = Gate D → Gate E.
  **Gate D is never skipped** — a batch removes the waiting, not the verification.
- **Authorization**: only a sentence that names the range counts — 「C~E 일괄」「Gate C부터 E까지 한 번에」「D~E 일괄」. 「진행」「구현」
  「계획대로 구현」 alone never authorize a batch (they reach Gate C at most, as above).
- A batch phrase never skips Gate B — it starts at Gate C, after the Gate A·B response. 「가드 우회 진행」 lifts only the Gate A size limit.
- **Not for hard-trigger sessions**: if the session touches security·auth, DB schema·migrations, a public API contract, destructive or
  irreversible operations, more than one repository, or a change that tests cannot verify — keep every STOP and tell the user why the batch
  was declined. When unsure, decline.
- **Stop inside a batch**: if Gate D ends with any FIX-B/DEP item, a non-converging verification loop, or a build failure, STOP after Gate D
  and report — do not run Gate E on a failing verification.
- **Record**: add `> 일괄 실행: C~E (승인 문구: 「…」)` (or `D~E`) at the top of each Gate block written during the batch.
- The guards still apply during a batch: the test-write guard in Gate D, the test-tampering guard, and the
  Gate E guard, which sends the session back when ✅E is written (in `CURRENT_SESSION.md` or `SESSION_INDEX.md`) without the Gate D markers
  (`self-debug N회`·`FIX-B N건`).

## Autonomous lane (자율 레인)

Entered only by 「자율 레인 승인」 on a plan whose `### 레인 판정` reads 자율 (`gate-a/SKILL.md §0-Lane`). `lane-scope-guard.py`
holds the scope; this section holds the procedure. It runs like a C~E batch (above) with these differences:

- **Gate B already ran** before the approval. A new plan inside the loop gets its own Gate B; a 올림 or a changed file list after its review is a 막힘.
  Gate C → Gate D → Gate E with no human STOP until the review card in Gate E (`gate-e/SKILL.md` step 0) —
  with a target Phase, until the loop ends (`SKILL_DETAIL.md §Lane Loop`). Gate D is never skipped.
- **One prohibition**: do not edit a test file, an acceptance command, CI config or anything under `.claude/` to make a check pass —
  a check you cannot pass is a 막힘, not something to fix.
- **One retry.** In Gate D's loop (2-B) the upper bound is one retry, not ~3. Still failing after one fix → stop.
- **Open choices**: a precedent, else the recommended option — one `- **결정**:` line each (`SKILL_DETAIL.md §Lane Loop`).
- **막힘 exit**: stop and write `막힘: {reason}` when a 멈춤 path or a file outside the plan would have to change, the spec and a test
  disagree, the lane guard asked or denied, or the user rejected a permission prompt. Do not work around it (for example via Bash).
  The user then chooses: revert, or a new `/gate-a` in the review lane.

---

## Advisor Escalation (optional)

During Gate C execution, if the situation below applies, you may make a **single call** to an Opus subagent for advice and then return.

**Gate C trigger conditions** (call only in these situations):
- A design branch not in the Gate A plan is discovered
- Conflict with an existing architecture pattern — cannot judge which direction is correct
- Cannot choose among 2+ implementation options

**Call prohibited** (resolve directly): syntax·API reference lookup (Grep/WebFetch suffices)

**Session-cumulative max_uses**: 3 times. On exceeding → **escalate**: ① `git stash push -u -m "gate-c rollback" -- <this plan's changed files>` to set this plan's work aside — never discard it ② report to the user — the stash name, which files were set aside, what was attempted, and why it failed → request a new Gate A re-plan.

Detailed call template·recording method·guardrails → **CLAUDE_DETAIL.md §Advisor Escalation** (a project file — skip if your project has none)

---

## This Gate response's mandatory final output

After completing the entire Gate C procedure (code implementation + plan document(s) update), output the block below at the **very end** of the response.
Omitting it or replacing it with other content is a **PROC violation**.

```
---
**다음 단계**: Gate C 확인 후 「Gate D 시작」또는 「검증」으로 응답하면 `/gate-d` (Gate D 검증)가 시작됩니다.
**권장 모델 전환**: ${CURRENT_SESSION_FILE} "Gate별 권장 모델" 표를 참조하여 필요 시 `/model {모델}` 실행 후 진행하세요.
```
