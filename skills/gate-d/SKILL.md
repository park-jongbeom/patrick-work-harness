---
name: gate-d
description: "Verification after Gate C implementation (test plan + execution + FIX-B/DEP + optional refactor). Use on 'Gate D', '검증', '테스트', 'Gate D 시작', 'D~E 일괄', etc."
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../gate-a/lessons_lookup.py *)
---

# Gate D Procedure

## Permanent DEP Ledger

At the start, consult `CLAUDE_DETAIL.md §Permanent DEP Ledger` (a project file — skip this section if your project has none):
- If the current failure matches a ledger entry → no new investigation needed, classify as DEP immediately
- If a dependent session has reached ✅E completion → re-verify it, then update the entry

## 3-A. Test Plan·Execution·Failure Classification

1. **After reading all files changed in Gate C**, write the test plan into the Gate D block:
   - Test file list (new/modified distinction, paths)
   - Per-file test cases: state input·condition·expected result at the `describe` / `it` unit
   - Mocking strategy (mock target·return value·reason)
   - Coverage goal — classify each case as happy / edge / error. **Failure·error-path tests come from the Gate B rows C2·C3** (and the area rows that name a failure); a unit with no failure path gets a 1-line N/A reason
   - Execution command (the `CLAUDE.md §Build·Test` command verbatim — see §Execution Commands)
   - **Past lessons** — after writing the plan, before running it: `python3 ${CLAUDE_SKILL_DIR}/../gate-a/lessons_lookup.py "${CLAUDE_PROJECT_DIR}" --query "<2~4 words: what this run starts·stops·drives — server, browser, DB, test runner>"`. One line per entry in the Gate D block: `- 교훈 조회 (질의: …): [날짜] 세션ID — 적용: … / 해당 없음: …`, or `일치 없음` / `조회 실패`. Same rules as `gate-a` 0-C

2. **Run the tests·build with that command**
   - Markdown-only repositories (planning or docs-only repositories) need no Docker — verify with Bash commands such as `grep`/`ls`. A document a reader outside this session will get → `SKILL_DETAIL.md §Deliverable Document Checks`
   - Long output → send it to a file and read the summary and the failures (`… > /tmp/test.log 2>&1; tail -40 /tmp/test.log`)

**2-B. Verification loop** — a test·build failure goes through this loop before it is classified. Only an external signal closes it, because self-correction without one lowers accuracy (Huang et al., ICLR 2024):

- **Closing signal**: test PASS/FAIL·build·type checker·linter — not "it's probably fixed".
- **Upper bound ~3 times**: read the error message·failure line, find the cause before changing anything (not obvious → read the code path, reproduce it smaller), fix it inside the plan's files and re-run. If there is progress, repeat within the upper bound.
- **Stop immediately on no progress**: If the same error·same diff reproduces **2 times in a row**, stop the loop and enter Step 3 FIX-B/DEP classification (stop even if below the upper bound). If the Gate B block's 「보조 스킬 —」 line marks a skill `Gate D 2-B`, call it once first and make one more fix from the cause it finds; review lane only.
- **Autonomous lane**: the upper bound is **one retry**; still failing → stop with `막힘` (`gate-c/SKILL.md §Autonomous lane`).
- **Not for this loop**: network·environment, a fix that needs a file outside the plan, or a design defect in the plan → Step 3 without the loop.
- **Tests are read-only (R-2-G)**: during the loop do not change test files, test commands or CI config — no `@Disabled`, `assert true` or edited expected values to get a pass. After the loop, check the `tests/` diff: **a test change means the gate failed** (a legitimate test addition belongs to Gate C — separate it as FIX-B).
- **Spec–test conflict path**: if the only way to pass is to change a test because the spec and the test actually disagree, do **not** edit it — stop the loop and report 「명세·시험 충돌」 with the failing test, the spec line it contradicts, and the change you would make; the user decides. Repeated feedback rounds raise test-cheating rates (ImpossibleBench, arXiv:2510.20270), so this is also the exit when the upper bound is reached. The `test-write-guard` hook enforces the read-only rule when installed: during Gate D any Edit/Write to a test path asks the user first.
- **Loop result** — 1 line in the Gate D block: repeat count, stop reason (convergence/no-progress/classification entry), `tests/` diff presence. Write the repeat count as `self-debug N회` (`self-debug 0회` when no loop ran) there — `error-topics-guard.py` reads this exact marker at Gate E to decide whether an error case must be recorded.
- **Rollback guide (on no-progress stop)**: Before entering FIX-B/DEP classification, restore the working state — ① `git diff` to confirm what changed ② `git stash push -u -m "gate-d rollback" -- <this plan's changed files>` to set this plan's work aside ③ verify the repo compiles/runs clean ④ report to the user: the stash name, which files were set aside, why the fix could not proceed → request a new Gate A re-plan. The user decides whether to pop or drop it. Never discard: Gate C's work is uncommitted here, and naming the plan's files keeps the session documents and the user's unrelated edits in place.


3. **Analyze the execution result** and classify the failed items by the criteria below

   | Class | Criteria | Document handling |
   |-------|----------|-------------------|
   | **FIX-B** | Fixable right now with this repository's code (resolved by source·test·config change) | Reserve as next-session Gate A candidate — record in the ${CURRENT_SESSION_FILE} FIX-B item |
   | **DEP** | Verifiable only after other not-yet-implemented code·infra·external API completes first | Record in the DEP item with the dependent session ID, reserve verification after that session completes |

   → Record each failure in that table's format; if all pass, 「실패 0건」.

## 3-B. Gate B Rows (plan verification checks)

**Escalated review (R-14)**: when R ≥ 6 or the plan changes more than 7 files, `/code-review` runs at the end of Gate C (`gate-c/SKILL.md` Step 1) so its fixes come with tests. Cite that Gate C block's `코드 리뷰:` line here — do not run it again. No such line (an older Gate C) → run it here (effort `medium`, `high` when both hold). The review reads the diff; it never stands in for the rows below, which run and leave evidence.

> Why at Gate C, and why escalate → `SKILL_DETAIL.md §Code-Review Escalation Rationale`.

**Gate B rows** — for each row of the Gate B block's `### 검증 항목` table, run its `Gate D 검증` cell and write the result with evidence (command, test name, file·line). Results: 통과 · 실패 · 검증 못 함 · 잘못 켬.
- **Companion skills** — for each skill the block's 「보조 스킬 —」 line marks `Gate D` with a row that is on (an area instead of rows → the first row of that area), call it with the Skill tool on this plan's changed files before running that row. One marked `Gate D 2-B` waits for a stuck loop (2-B). Start the row's evidence with `[스킬: <name>]` and what it found; the row still needs its own command or file·line. A finding outside the plan is listed, not fixed. Not callable → `[스킬 미가용: <name>]` and run the row without it. This Gate's rules win over the skill's (`SKILL_DETAIL.md §Companion Skills`).
- **검증 못 함** — `검증 못 함 — 이유 · 대신 한 것 · 사용자가 할 확인`. It never counts as passed. A ● row that is 검증 못 함 goes to the top of the summary.
- **잘못 켬** — `잘못 켬 — 이유`: the row was on but its condition did not hold in the real change (the GATE-B-VERIFY-1 prediction counts these).
- A failing row is a failure like a failing test — 2-B loop, then FIX-B/DEP. After a 2-B loop changed code, re-check the ● rows.
- No Gate B block (a plan from before GATE-B-VERIFY-1) → run the common axes C1–C8 of `skills/gate-b/CHECKLIST.md` instead.

4. **Report the result** — in the Gate D block, and as the summary the user reads:
   - Gate C ran in this response → first, what was implemented and every difference from the plan (the user has not seen it yet)
   - Total test pass/fail count
   - Per-failure error content + FIX-B/DEP classification and basis
   - FIX-B: one-line fix direction + reserved session
   - DEP: dependency-target session/code + when verifiable
   - Classification count line, verbatim format `FIX-B N건 · DEP N건` (write 0 for none), also copied into the Gate D block of ${CURRENT_SESSION_FILE} — the same guard reads `FIX-B N건`
   - Build success or not
   - **검증 항목: 통과 N · 실패 N · 검증 못 함 N · 잘못 켬 N** (3-B), ● 검증 못 함 rows first. If `/code-review` ran, add its line prefixed `[/code-review 위임]` (finding count/severity) — the prefix goes on that line only

   > **Counts come from a generated facts block, not from memory** (2026-10-15 — final reports said "5 files" for 4 hooks + 4 tests and "all new tests fail on old code" for 17 of 19). Run `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/report_facts.py" --base <Gate C base commit>` (add `--junit <xml>` when the test runner writes JUnit, and `--fail-on-base "<test command>" --base-junit <xml>` to get the per-test "fails on old code" table) and paste the block into the result. Every number in this summary — changed files, pass/fail counts, "N of M new tests fail on the base" — is copied from that block. Write N/M instead of 「모두·전부·all」. If a number cannot be produced by a command, say so instead of estimating.
   >
   > **Each PASS claim carries evidence** — a file·line, a test name or a command's exit ("회귀 PASS 284 — `ScoringServiceTest` 외 ⋯", "정합 PASS — `diff -q` exit 0").

5. **Conditional Refactor** — perform only when at least one of the following applies:
   - The user explicitly requests refactoring
   - §3-B found **3+ failing rows or review findings** (1~2 issues are handled by a Gate C follow-up inline fix or §5 handoff registration)
   - R ≥ 6 and at least one §3-B failure
   - Performance optimization is explicitly required

   If none apply, skip refactor and proceed to Step 6.

   **Refactor procedure** (when triggered):
   - Read the Gate D verification result + Gate C code and identify refactoring targets
   - Write a list of code duplication·complexity·naming·structure improvement points
   - Perform the refactoring — no additional feature changes beyond the Gate A plan scope
   - Re-verify — re-run the existing tests with the same command

### Layer 2 documents

If `TEST_PLAN.md`, `ERROR_HANDLING.md` or `DECISION_LOG.md` exists at the target repo root → `SKILL_DETAIL.md §Layer 2 Documents`.

6. Update the plan document(s) (status: `D (확인 대기)`, write the Gate D block)
   - Plan document(s) — tier-aware, see `SKILL_DETAIL.md §Plan-Doc Update Pattern`
   - `${SESSION_INDEX_FILE}` YAML
   - `${CURRENT_SESSION_FILE}` — record the full test plan + execution result + FIX-B·DEP items

7. STOP — await user document review·confirmation. **Batch exception** (`gate-c/SKILL.md` §Batch runs): if the user authorized 「C~E 일괄」 or 「D~E 일괄」, the session is not high-risk, and this Gate ended with every test and build passing and no FIX-B/DEP item, continue to `/gate-e` instead of stopping. Any failure → STOP and report; never run Gate E on a failing verification

## Execution Commands (recorded in the Gate D block)

> For the test·build commands, **write the `CLAUDE.md §Build·Test` canonical table verbatim** (one canonical row per code repository). Do not duplicate the values into this SKILL — single canonical source (SSOT·recurrence prevention).
> If the project runs its tests in containers, run them there, not on the host. Never use `-it` (Claude Code has no TTY). On a docker permission error, work around with `sg docker -c "..."`. Wrong commands (a repository name used as the container name, `-it`, etc.) are blocked by `docker-command-guard.py` (PreToolUse), which guides you to the canonical command.

## FIX-B Handling Example

```
[FIX-B] ProfileStep2.test.tsx — "이전 버튼" 단언 실패
  에러: Expected "Back" but found "이전"
  수정 방향: 버튼 텍스트를 한국어 "이전"으로 단언 수정
  예약 세션: 다음 세션 Gate C에서 수정
```

## DEP Handling Example

```
[DEP] ProfileSteps.e2e.test.tsx — runMatching API mock 실패
  에러: runMatching is not a function (API 저장소 엔드포인트 미구현)
  의존 대상: API 저장소 세션 2-D-3 완료 후 검증 가능
  검증 예약: 2-D-3 ✅E 이후
```

---

## Final output

End the response with this block. In an authorized C~E·D~E batch run that passed Gate D, continue to `/gate-e` instead. A failure or FIX-B still open → add 「남은 실패도 그대로 커밋됩니다」 to it.

```
---
**다음 단계**: Gate D 확인 후 「Gate E 진행」또는 「세션 정리」로 응답하면 `/gate-e` 가 기록(WORKLOG·아카이브)·문서 정리·로컬 커밋까지 한 번에 마칩니다(push 는 하지 않음). 커밋을 따로 하려면 「Gate E 만」.
```
