---
name: gate-c
description: "Code implementation after the Gate A approval. Use on '계획대로 구현', 'Gate A 승인', '구현', 'Gate C 시작', 'Gate C 진행', etc."
---

# Gate C Procedure

0. **Gate B check** — `${CURRENT_SESSION_FILE}` must hold a `## Gate B — 계획 검증` block with `### 검증 항목`, written before the approval. Missing (an old plan, or Gate A stopped without it) → run `/gate-b` now and STOP for the approval it asks for; do not implement first. The Gate B rows are what Gate D verifies. Approved in part (「-a 만 승인」) → first cut the plan's `### 변경 파일`, its Steps and the Gate B rows to that part, and write the rest in `next_action`.

1. **Based on the Gate A detailed plan**, implement the code
   - Follow the approved file list, direction and execution order
   - No additional changes·refactoring·comment cleanup beyond the plan
   - **Companion skills**: for each skill the Gate B block's 「보조 스킬 —」 line marks `Gate C`, call it with the Skill tool before writing the code it covers — skip one that does not fit this code and say so. Its advice outside the plan is listed, not applied (`../SKILL_DETAIL.md §Companion Skills`)
   - **Escalated review (R-14)**: when the dashboard's `R/V/D 분해` row has R ≥ 6 **or** the plan changes more than 7 files, end this step with the `/code-review` Skill on the diff (effort `medium`, `high` when both hold). Fix its findings and write the tests for those fixes now (Gate D cannot). A finding that needs a file outside the plan is listed, not fixed. Write `코드 리뷰: 지적 N · 고침 M · 시험 K` in the Gate C block. Skill unavailable → Gate D still runs the Gate B rows (`gate-d` 3-B).

2. After implementation, write the result into the Gate C block:
   - The actual changed-file list (state the reason if it differs from the Gate A plan)
   - Per-file key implementation summary (design decisions·core before→after difference)
   - Differences from the Gate A plan and their reasons (if none, "계획 그대로 구현")
   - `새 시험 확인: 실행 N · 시험 오류 고침 M · 값 어긋남 K` — one line (no new or changed test → `새 시험 확인: 해당 없음`)
   - `일부러 망가뜨리기: 잡음 N/M · 시험 더함 K · 동시 실패 F/N` — one line, or `해당 없음 — 이유`
### Layer 2 documents

If `TEST_PLAN.md` or `API_SPEC.md` exists at the target repo root → `../SKILL_DETAIL.md §Layer 2 Documents`.

3. Update the plan document(s) (write the Gate C block; status `C ✅` when you go on to Gate D, `C (확인 대기)` when you stop)
   - Plan document(s) — tier-aware, see `../SKILL_DETAIL.md §Plan-Doc Update Pattern`
   - `${SESSION_INDEX_FILE}` YAML
   - `${CURRENT_SESSION_FILE}` dashboard + Gate C block

4. **Go on to Gate D in the same response** — call `/gate-d` with the Skill tool. The approval covered the plan and its verification; the user judges the verified result. Stop here instead, and say what you need, when:
   - the change needed a file the plan does not list, or another approach than the approved one
   - 「명세·시험 충돌」 (below)
   - Gate D needs something only the user can do first — a device, a login, a secret, a decision
   - the Gate B block's `### 되돌리기 판정` reads 발동 (stored data, auth, payment, deploys)
   - the user asked for the implementation only (「구현까지만」)

   In the autonomous lane only a 막힘 stops here: 발동 goes on the review card and open choices follow §Autonomous lane.

> **Gate C runs only the tests it wrote or changed** — once, after Step 1, one file or case at a time (`python3 -m unittest tests.test_x`, `pytest tests/test_x.py`, `npx vitest run src/x.test.ts`, etc.). An error inside the test code itself (a `TypeError`, a bad fixture or import) is fixed here. A new test the planned code fails → fix the code, when the plan sets the value the test expects. **Changing what a test expects is not settled here**: write 「명세·시험 충돌」 with the assertion and the plan line, and STOP — the user decides which side is wrong. **Once they pass, break the code on purpose** (`../SKILL_DETAIL.md §Breaking the Code on Purpose`): in a copy, one break per behavior the new tests promise. A break no test notices gets a new case now — Gate D cannot write tests. The full suite, the build and the run on the code before the change stay in Gate D. In the autonomous lane do not edit the test either: a failing new test that a plan-settled code fix does not clear is a 막힘.

## Scope of 「구현해라」-like instructions

「구현해」「계획대로 구현」「다음 계획을 구현해라」 reach **Gate D at most** — implementation and its verification. They never authorize Gate E, a commit or a push.
At the Gate A stage, 「계획대로 구현」 is the Gate A approval.
To go through Gate E without stopping, the user names the range — see §Batch runs.

## Batch runs (C~E·D~E 일괄)

The single definition of the batch phrases (gate-d and gate-e only point here).

- **Meaning**: 「C~E 일괄」「D~E 일괄」 = go on to Gate E after Gate D, without the stop between them. **Gate D is never skipped.**
- **Authorization**: only a sentence that names the range counts — 「C~E 일괄」「Gate C부터 E까지 한 번에」「D~E 일괄」. 「진행」「구현」
  「계획대로 구현」 alone do not. It takes effect after the Gate A approval, so Gate B has always run.
- **Not for high-risk sessions**: security·auth, DB schema·migrations, a public API contract, destructive or irreversible operations,
  more than one repository, or a change that tests cannot verify — keep the Gate D stop and tell the user why. When unsure, keep it.
- **Stop inside a batch**: any Step 4 stop above; and if Gate D ends with a FIX-B/DEP item, a non-converging loop or a build failure,
  STOP there and report — do not run Gate E on a failing verification.
- **Ends before the commit**: the user has not seen Gate D's result, so Gate E does not go on to `/commit-up` (`gate-e/SKILL.md` Step 6).
- **Record**: add `> 일괄 실행: C~E (승인 문구: 「…」)` (or `D~E`) at the top of each Gate block written during the batch.

## Autonomous lane (자율 레인)

Entered only by 「자율 레인 승인」 on a plan whose `### 레인 판정` reads 자율 (`gate-a/SKILL.md §0-Lane`). `lane-scope-guard.py`
holds the scope; this section holds the procedure. It runs like a C~E batch (above) with these differences:

- **Gate B already ran** before the approval. A new plan inside the loop gets its own Gate B; a 올림 or a changed file list after its review is a 막힘.
  Gate C → Gate D → Gate E with no human STOP until the review card in Gate E (`gate-e/SKILL.md` step 0) —
  with a target Phase, until the loop ends (`../SKILL_DETAIL.md §Lane Loop`). Gate D is never skipped.
- **Commits**: 「카드 승인」 lets Gate E go on to the commit; a loop commits in its own order.
- **One prohibition**: do not edit a test file, an acceptance command, CI config or anything under `.claude/` to make a check pass —
  a check you cannot pass is a 막힘, not something to fix.
- **One retry.** In Gate D's loop (2-B) the upper bound is one retry, not ~3. Still failing after one fix → stop.
- **Open choices**: a precedent, else the recommended option — one `- **결정**:` line each (`../SKILL_DETAIL.md §Lane Loop`).
- **막힘 exit**: stop and write `막힘: {reason}` when a 멈춤 path or a file outside the plan would have to change, the spec and a test
  disagree, the lane guard asked or denied, or the user rejected a permission prompt. Do not work around it (for example via Bash).
  The user then chooses: revert, or a new `/gate-a` in the review lane.

---

## Open design choices

The plan left a choice open, or the code contradicts it: decide it yourself when the user would not notice the difference, and write the choice in the Gate C block. When it changes what the user gets, stop and ask (the autonomous lane decides by its own rule above). To give up on an approach, set this plan's work aside with `git stash push -u -m "gate-c rollback" -- <plan files git status lists>` — never discard it — and report the stash name.

---

## Final output

Only when you stop at Gate C, end the response with the reason and this block (otherwise Gate D's block ends it):

```
---
**구현한 것**: <the changed files and what each does now · differences from the plan, or 「계획 그대로 구현」>
**멈춘 이유**: <one line — what the user has to decide or do>
**다음 단계**: 확인 후 「Gate D 시작」또는 「검증」으로 응답하면 `/gate-d` (Gate D 검증)가 시작됩니다.
```
