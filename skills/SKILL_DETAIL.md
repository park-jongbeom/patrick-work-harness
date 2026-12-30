---
name: SKILL_DETAIL
description: "Shared detail for gate-a~e, audit and doc-cleanup, loaded on demand via Read: tier-aware plan-doc update wording, model and effort choice (§Model and Effort), lane routing (§Lane Routing), the lane loop (§Lane Loop), companion skills and Layer 2 documents."
---

# Skill Common Detail

> **Load-on-demand** — not auto-loaded. `Read` the section a skill names. This file is the single source for the shared sections below.

---

## §Plan-Doc Update Pattern

> **Canonical home**: every gate-a~e/audit/doc-cleanup reference to "update the plan document(s)" or "§7" cites this section by name rather than restating tier-specific wording inline. Edit here only.

Consuming projects track work-in-progress via one of two plan-doc **tiers**, recorded in `harness-answers.yml → plan_tier`:

- **`plan_tier: "2"`** (or **field absent** — pre-existing repos initialized before this field existed default to `"2"`, never error or re-prompt): a separate **index** doc (`<master_plan_file>`, default `${MASTER_PLAN_FILE}`) plus a **sub-platform detail-plan** doc (`<detail_plan_file>`) that owns its own session table (conventionally §7).
- **`plan_tier: "1"`**: a single **plan doc** (`<single_plan_file>`, default `WORK_PLAN.md`) that carries both index and session-table roles via `## Phase N` sections.

**Plan-doc update (tier-aware)** — apply this whenever a Gate needs to record session status into the plan document(s):

- **`plan_tier: "2"`** → update `<detail_plan_file>` §7 (this session's row/entry) **and** `<master_plan_file>` (index — priority/next-action touch only; the index is not a per-session refresh target, per the existing rule)
- **`plan_tier: "1"`** → update the matching `## Phase N` section of `<single_plan_file>` (create/update the session's row under that Phase). No separate index update — the single doc *is* the index.

Do not assert a fixed document count ("3 documents", "4 documents") in prose — say "the applicable plan document(s)" and let the tier-aware bullets above do the counting. The actual total also depends on `session_docs` (whether `${SESSION_INDEX_FILE}`/`${CURRENT_SESSION_FILE}` exist as separate files), which is orthogonal to `plan_tier`.

---

## §Another Window's Session

> **Why** (2026-12-26, one project): two windows started Gate A two minutes apart and both read a closed session. One wrote its plan; two minutes later the other, trusting what it had read nine minutes before, wrote its own over it from the shell — the editing tool refuses a file that changed since it was read, a shell command does not. The session documents are one set per repository, so only one session can be open in them.

Use this when Gate A finds an open session in `${CURRENT_SESSION_FILE}` that this conversation did not write.

1. Leave `${CURRENT_SESSION_FILE}`, `${SESSION_INDEX_FILE}` and the plan document(s) as they are.
2. Write the plan to `<archive_path>/HOLD_{YYYY-MM-DD}_{세션ID}.md` — the same header, dashboard and Gate A block. Run Gate B on that path: write its block there and pass that path to its scripts.
3. End with Gate B's approval request, and before it name the other session (ID, state, topic) and what the user can choose:
   - **wait** (default) — 「Gate A 승인, {다른 세션} 닫힌 뒤 구현」. Do not start Gate C while the other session is open, even when the files do not overlap: Gate C~E write the same documents, and Gate D's facts count both windows' changes.
   - **the other plan was dropped** — copy the current file to its own `HOLD_…` first, then take the documents over.
   - **both at once** — a separate `git worktree` for one of them, with its own set of documents.
4. When the other session is ✅E and committed: read again the files your plan names, correct the plan where they changed, move the `HOLD_` text into `${CURRENT_SESSION_FILE}`, bring the index and the plan document(s) up to date, then start Gate C.

In the autonomous lane or a loop this is a 막힘 — write the `HOLD_` file and stop.

---

## §Model and Effort

The Gates do not pick a model, and none of them stops because of the model in use. The user picks one model and effort level when the session starts:

- **One model for the whole session.** A switch re-reads the whole conversation uncached ([prompt caching](https://code.claude.com/docs/en/prompt-caching)), and no other model can read Opus 5.6's reasoning so far ([migration guide](https://platform.claude.com/docs/en/models/opus-5-6/migration-guide)).
- **Tune effort before changing the model** ([choosing a model](https://platform.claude.com/docs/en/about-claude/models/choosing-a-model)). Levels do not carry over between models: after an upgrade start at the new model's default and compare on your own tasks ([effort](https://platform.claude.com/docs/en/build-with-claude/effort)).
- **The Gates run at the session's level.** Raise it before `/gate-a` when the result depends on cases that are easy to overlook — a bug in code you did not write, a schema change with many readers. A skill's `effort:` line overrides whatever level the user picked, so only record-keeping skills carry one (`low`: gate-e, doc-cleanup, commit-up, vault-ref, harness-feedback).
- Current models, prices and defaults → [models overview](https://platform.claude.com/docs/en/about-claude/models/overview). They are not copied here, because the table this section replaced kept falling behind.

> Why the model routing was removed (2026-12-22): each Gate scored R/V/D, printed a recommended model and could stop below it. On one machine over three months the check was printed 581 times and stopped 0 times, and 94% of Gate C runs used Opus although the rule said Sonnet.

## §Claim↔Evidence Cross-Check Background (HARNESS-CLAIM-EVIDENCE-1)

> Moved out of `gate-a/SKILL.md` on 2026-09-24 (HARNESS-CONTEXT-DIET-1). The **procedure** stays in
> gate-a; this is the *why*, which does not need to be re-read on every Gate A run.

**Why this check exists.** The three checks before it examine **the plan's content** (internal
consistency · external complement · minimality). This one examines **the epistemic status of the
plan's sentences**: a sentence you verified by opening a file and one you filled in by inference are
**indistinguishable in style**, so an inference error survives into Gate C as if it were fact.
It reuses the `gate-d/SKILL.md` "claim↔evidence cross-check" (technique-8) canonical, pulled forward
from the verification point to the planning point.

**Why immediately before Step 1 output.** Run it *after the plan's sentences already exist*.
Step 0 (Pre-Plan) decides *what to investigate* and is finished by then; it does not re-examine
sentences already written. That gap is what this check covers.

**Where it earns its cost.** Especially load-bearing in an unfamiliar repository: the less prior
context you have about a codebase, the more blanks get filled by inference — so this check pays off
most on new · rarely-touched repositories, not on the one you have been editing all week.

**Known limit (do not overstate).** This is a **self-check**, so it reduces the frequency of
inference errors — it does not replace a reviewer's explicit cross-verification request. The check
was introduced because its **own founding Gate A plan** self-reported 「ⓒ 0건」 while actually
containing 1 ⓒ (an insertion point written from structural inference without opening the line that
specified it). The `파일:줄` test is what caught it — which is both the evidence that the criterion
works and the reason the criterion must stay falsifiable.

## §Lane Routing (review · autonomous)

> Canonical detail for `gate-a/SKILL.md §0-Lane` (added 2026-10-22). gate-a keeps only the entry
> condition; the trigger table, block format, settings, defaults and evidence live here.
>
> **Status**: the lane-scope guard and the autonomous-lane procedure ship in v1.11.0; the loop (`§Lane Loop`) and the
> 멈춤·표시 split come from LANE-LOOP-1 (2026-11). 0-Lane's entry condition (2) holds when `grep -l lane-scope-guard`
> finds the guard in `${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` (plugin), `~/.claude/settings.json` (`install.sh`) or
> `.claude/settings.json`. Until a project wires it, every plan takes the review lane.

A plan goes to the **autonomous lane** only when **no 멈춤 row below applies**. A 표시 row does not stop the plan — write it under `표시 트리거` and the review card shows it (user decision 2026-11-23: stop only on what cannot be undone, and on 막힘). **When unsure, review** — the opposite of the R score, where unsure is 0; a row you cannot place counts as 멈춤. The user may always move a plan up to review; a plan with a 멈춤 trigger is never moved down to autonomous.

| Trigger | Look for | 멈춤·표시 |
|---|---|---|
| Secrets · credentials | `.env*`, keys and tokens in files | 멈춤 |
| Security · auth · permissions · crypto code | auth/session/token code, any R5 item | 표시 |
| Schema · migration · stored data · serialization format | migrations, DDL, files other programs read back | 멈춤 |
| Destructive · irreversible · operational | deploys, data deletion, external side effects, push/publish | 멈춤 |
| More than one repository | | 멈춤 |
| More than one top-level module | | 표시 |
| Dependency manifest or lock file | `package.json`, `requirements*.txt`, `pyproject.toml`, `go.mod`, lock files | 표시 |
| Harness policy · git hooks | `.claude/` (settings, skills, hook wiring), `.husky/`, `.git/hooks/` | 멈춤 |
| Verification apparatus | existing tests and fixtures, CI | 표시 |
| Public contract | API endpoints, CLI flags, hook input/output | 표시 |
| Any R item (R1–R5) | architecture, concurrency, algorithm, math, security policy | 표시 |
| Ambiguity | any open question or undecided point in this plan — settled by `§Lane Loop`'s choice rule | 표시 |
| No acceptance command | no command whose exit code decides pass/fail | 멈춤 |
| Size | over `max_files` changed files (new test files excluded) or `max_lines` estimated lines | 표시 |
| Protected path | any `protected_paths` match from the settings | 멈춤 |
| Not a git repository | | 멈춤 |

Write the result as the section right after `### 이해 브리핑`, in exactly this form (the lane guard reads it with `parse_lane_decision`; a blank or malformed field reads as review):

```markdown
### 레인 판정
- **레인**: 자율
- **멈춤 트리거**: 없음
- **표시 트리거**: 기존 시험 수정 — tests/test_slug.py
- **기준 커밋**: `3bb3b42`
- **수락 명령**: `python3 -m pytest tests/test_slug.py -q` → 기대: 모두 통과
```

`기준 커밋` is `git rev-parse --short HEAD` at planning time. Files come from `### 변경 파일`, so every entry there needs a `` `path` ``. `표시 트리거` lists each 표시 row that applies and where (`없음` if none). For the review lane write `- **레인**: 검토` and `- **멈춤 트리거**: {row} — {where}`; the other fields may be left out. The older single label `걸린 트리거` (any trigger → review) still parses for plans from older skill copies — never mix it with the new labels.

**How `수락 명령` runs.** `lane_card.py card --run` runs every backticked span in this field as its own command, from the repository root, and passes it on exit code 0 alone — it never judges the output.

- **Backticks hold commands only.** An expected value or a file name in backticks is run too, and fails the card. Write it outside, as above. Use inline backticks: a fenced block is not read, so the plan falls to review.
- **The exit code must carry the verdict.** A command that prints a wrong value still passes, and so does a failing test piped into `| tail`. A test runner's own exit code is enough — do not run it twice to check its count. For anything else compare inside the command: `test "$(…)" = 3`, `grep -q …`, `! grep -q …`.
- **The shell is not bash.** It is `/bin/sh`; on Debian and Ubuntu `[[ ]]` fails there, and `pipefail` works only on newer releases. On Windows it is `cmd.exe`, which has no `test` or `grep` of its own and groups words with double quotes only — do not rely on `$(…)` either. For a plan that runs on Windows use the test runner or `python -c "…"` with an `assert`.

**Settings** — `.claude/harness-answers.yml`, read at the base commit (`git show HEAD:…`), never from
the working tree, so a running session cannot loosen its own policy (the same principle as a
protected default branch):

```yaml
autonomous_lane:
  enabled: false        # opt-in; absent = false
  max_files: 5          # files in the real diff, untracked files and both sides of a rename included; new test files excluded
  max_lines: 200        # Gate A's estimate must stay under this (added + deleted, new tests included)
  hard_max_lines: 400   # the real diff is never accepted above this
  protected_paths: []   # added to the defaults below; never replaces them
  max_cycles: 10        # §Lane Loop: cycles in one loop before it stops for the cards
```

**Default protected paths**: dependency manifests and lock files; `**/migrations/**` and schema files;
auth/security code; CI (`.github/`, `.gitlab-ci.yml`, `Jenkinsfile`); hooks (`.husky/`, `.git/hooks/`);
`.claude/`; `.env*`; every test file that already exists at the base commit. With the 멈춤·표시 block the guard
blocks only the 멈춤 paths (schema and migrations, `.env*`, `.claude/`, git hooks), `protected_paths` and files outside
the plan (session docs, root `FEATURE_SPEC.md`·`DOC_INDEX.md` and the harness doc paths never count; an unplanned edit to an
existing root `API_SPEC.md`·`TEST_PLAN.md`·`ERROR_HANDLING.md`·`DECISION_LOG.md` is a 표시, not a stop); the other defaults, the file count and `hard_max_lines` become 표시 on the card.

**Why these numbers.** 5 files and 200 lines are starting values chosen from this harness's own
session archive (599 sessions: 74% already touched ≤ 5 files), not a cited standard. External
references point the same way: Google's review guide calls ~100 lines reasonable and 1,000 too
large ([small CLs](https://google.github.io/eng-practices/review/developer/small-cls.html)); across
~33k agent-authored PRs, merged and unmerged PRs differed more by lines changed than by file count
([Ehsani et al.](https://arxiv.org/abs/2601.15195)). Declared plan sizes undercount — in 100
archived sessions with both numbers, 14 grew past the plan — so the guard counts the real diff.

**Why these triggers** (where a change lands matters more than how big it is):

| Trigger | Evidence |
|---|---|
| Security · auth · secrets | ~40% of Copilot-generated programs in security-relevant scenarios were vulnerable ([Pearce et al.](https://arxiv.org/abs/2108.09293)); AI-assisted users wrote less secure code and believed it more secure ([Perry et al.](https://arxiv.org/abs/2211.03622)) |
| Schema · migration · stored data | 63% of upgrade failures surfaced only in production ([Zhang et al., SOSP '21](https://www.cs.purdue.edu/homes/yonglezh/pub/upgrade-sosp21.pdf)) |
| Destructive · irreversible | `git revert` cannot undo applied migrations, deleted data, external side effects or pushed secrets |
| Dependency manifests | package-name hallucination: 5.2% (commercial) and 21.7% (open) of suggested packages did not exist ([Spracklen et al.](https://arxiv.org/abs/2406.10279)) |
| Verification apparatus | an agent that may edit its own tests can pass by weakening them — the reason `test-write-guard.py` exists |
| R items · ambiguity | no external evidence validates model-scored reasoning risk, so the rule uses categories, not scores, and sends ambiguity to review |

**Tie rule.** The R score leans low (unsure → 0). Lane routing leans the other way, or ambiguous
work drifts into the autonomous lane.

**Fail-closed reading.** `session_dashboard_parsers.parse_lane_decision` returns 검토 for a missing
section, a blank field, a lane value other than 자율, any trigger, a non-hash base commit, no
backticked acceptance command, or a file entry without a `` `path` ``. Every other parser in the
dashboard fails open; this one decides whether the autonomous lane opens, so it must not.

## §Lane Loop (자율 레인 반복)

> Canonical procedure for 「자율 레인 승인: Phase N 까지」 (LANE-LOOP-1, user decision 2026-11-23); gate-a, gate-c and gate-e
> point here. The scripts decide and this section says when to call them — `lane_card.py` `card --target N`, `next --target N`,
> `pending`, `verdict`, all under `${CLAUDE_PLUGIN_ROOT}/hooks/`. The lane guard keeps the scope throughout.

**Start.** N is a Phase of the `plan_tier: "1"` plan document (`single_plan_file`). Every Phase up to N needs checkbox
completion criteria, or `next` stops after the first cycle. Before cycle 1 run `lane_card.py pending`: if it lists cards, show
them and record their verdicts first — unjudged cards with the same target would count as this loop's cycles.

**Each cycle** runs Gate A → B → C → D → E with no human stop — Gate B verifies each new plan, and a 올림 or a changed file list after its review is 막힘. Call `/gate-c`, `/gate-d` and `/gate-e` with the
Skill tool — the lane's rules live in those skills (gate-c §Autonomous lane: never edit a test, an acceptance command, CI or
`.claude/` to make a check pass; one retry; 막힘), and the lane guard checks at `/gate-e`. In the second live run C and D were
done without the skills, so those rules were never loaded (2026-11-24).
- **Gate A** — cycle 1 is the approved plan. A later cycle plans the first remaining criterion `next` listed and rewrites the
  session document for the new session (the previous cycle is already archived). A 자율 plan goes on to Gate C without step
  4's STOP. A plan that would need a split takes only its first part. If the plan reads 검토, the loop ends there: STOP as a
  normal Gate A.
- **Gate C** — `/gate-c`: implement the plan under its §Autonomous lane rules. A check you can pass only by changing a test
  or an acceptance command is a 막힘.
- **Choices the plan leaves open** (Gate A or C): follow a precedent — DECISION_LOG, the plan document, an earlier answer from
  the user — and cite it. With none, take the recommended option. Write one line for each in the Gate block:
  `- **결정**: {무엇} — 근거: {출처}` or `- **결정**: {무엇} — 근거 없음`; the card lists the 근거 없음 ones. A choice that would
  touch a 멈춤 row is a 막힘, not a choice.
- **Gate D** — call `/gate-d` with the Skill tool, one retry, including step 6: write its block with `self-debug N회` and
  `FIX-B N건 · DEP N건` before Gate E. Only the STOP is skipped.
- **Gate E** — call `/gate-e` with the Skill tool. The lane guard checks the scope and the Gate D block there and sends you
  back if the block is missing; doing Gate E without the skill skips that check (seen in the first live run, 2026-11-24).
  gate-e step 0 points back here — this order replaces it, and the order matters:
  1. Check the boxes of the criteria this cycle met in the plan document. Check only — deleting or rewording a criterion
     stops the loop (the card compares the criteria with the base commit).
  2. `lane_card.py card --run --target N` — paste its output verbatim and do not stop. A non-zero exit (no `archive_path`)
     ends the loop: tell the user.
  3. gate-e steps 1–5 as usual.
  4. Commit this cycle locally — the plan's files and the harness documents this cycle wrote (plan document, archive, the
     card ledger `lane-ledger.jsonl` in `archive_path`, a WORKLOG inside the repository), staged by explicit path (never
     `git add -A`), in the project's commit format. **Never push.** `next` stops on any uncommitted file outside the session
     documents — untracked files older than the cycle's base commit excepted and named on its first line — so a forgotten
     ledger ends the loop after cycle 1. It also compares everything since the loop's first base commit with the cards' plans:
     a file no plan lists, a 멈춤 path or changed settings stops the loop, so after the card write only harness documents.
  5. `lane_card.py next --target N` — paste its first line. 「계속」 → call `/gate-a` with the Skill tool for the next cycle.
     목표 도달 · 상한 도달 · 멈춤 → run `lane_card.py pending`, paste it and **STOP**. The user answers 「모두 승인」 or
     「{세션 ID} 지적: 심각|경미 — 내용」; record each card with `lane_card.py verdict --session {세션 ID} --verdict …`.

**Ending early.** A 막힘 (`gate-c/SKILL.md §Autonomous lane`) ends the loop — including a permission prompt the user
rejected, which the approval reader cannot see because it lives only in the tool result. Write `막힘: {reason}`, run
`pending`, paste it and STOP. Any message the user types during the loop also ends it: answer that message instead.
Resuming takes a new 「자율 레인 승인: Phase N 까지」.

## §Code-Review Escalation Rationale (Gate C end · R-14)

`/code-review`'s multi-angle finder + independent verifier pattern catches more (cross-file breakage, reuse/simplification gaps, altitude issues) than the single-pass 7-item self-check Gate D used before GATE-B-VERIFY-1, but costs materially more tokens/time and depends on a client capability outside this harness's control. Reserve it for sessions where the blast radius justifies the cost; the guaranteed fallback is the Gate B rows Gate D 3-B runs, which do not depend on the Skill.

Why it runs at the end of Gate C, not in Gate D (2026-12-15): Gate D treats test files as read-only (R-2-G; the test-write guard asks first, the autonomous lane forbids it), so a fix made after a Gate D review rarely brought its test. Across 19 sessions on one machine that delegated the review, 14 changed code because of it: 6 pushed the tests for those fixes to a later session, 4 checked them only with a throwaway script, and 4 wrote them in the same session — one of them had moved the review to the end of Gate C. In the autonomous lane, 2 of 2 Gate D reviews that changed code pushed their tests on. Two projects recorded the same cause in three lessons. The review reads the diff; the tests for its fixes join Gate C's run of new and changed tests, and the full suite runs in Gate D.

## §Breaking the Code on Purpose (Gate C — after the new tests pass)

A passing test shows the code works; it does not show the test would notice if the code stopped working. Check that while tests can still be written.

1. **Copy the working tree** (uncommitted changes included, without `.git` and dependency folders where the tests allow it) to a folder
   outside the repository. Python: delete the copy's `__pycache__` and start every command that runs tests there with
   `export PYTHONDONTWRITEBYTECODE=1` (it does not carry over to the next Bash call, and `-B` on your own script does not reach the tests it
   starts) — two breaks of the same size within one second otherwise run the earlier one's compiled code, and caught and missed come out wrong.
   Run the new tests there unbroken first — a copy that fails by itself proves nothing (some tests refuse `/tmp`; use another folder). Never break the working tree: a forgotten break ships.
   **Then run them 16 at once, twice** (`T` = a new temp folder for the logs):
   `for r in 1 2; do for i in $(seq 16); do (<test command> > "$T/$r.$i.log" 2>&1 || echo "실패 $r.$i") & done; wait; done`
   A test that passes alone and fails here leans on timing: it checks something the server does after it answers, or sends the next request
   before a lock is free. Fix the side that is wrong — the code's order, or a bounded wait for the event in the test (not a longer `sleep`).
   Failing at every run is a fixed port or a shared file, not timing. Skip it when one run takes over ~5 seconds or starts a browser, a
   container or a database.
2. **One break at a time, one per behavior the new tests promise** — usually 3 to 10. Run only the new and changed tests, restore the file, go on.
   After the last one run them once more: they must pass, or the counts above cannot be trusted.
   Start with the breaks that tests miss most:
   - a caller stops passing the new optional argument (the default hides it)
   - an argument is ignored, and the test passes because its value equals the default (a fixed date that happens to be today)
   - a safety flag or guard is dropped, or always on (`--force`, dry-run, a permission check)
   - the place where something must be absent does not exist at all, so 「없음」 passes for the wrong reason
   - the same rule in a second place (another table, another screen) is wrong
   - a failure comes in the middle of a step, not between steps
   - a fake accepts what the real side would refuse, or refuses for the code
3. **A break no test notices** → add a case to the plan's test files, see it fail on the broken copy and pass on the real code. Do not change
   an existing expectation. If the new case fails on the real code, the code is wrong: fix it when the plan sets the value, else 「명세·시험
   충돌」. Another guard already covers it, or no test can reach it → no new case; write which guard or why on the record line.
4. **Skip** with a reason when there is no new or changed test, or one run of them takes minutes (then break only the riskiest behavior).

Delete the copy afterwards. In the autonomous lane the same holds; adding a case is not editing a test to make it pass.

> Why in Gate C (2026-12-29, BREAK-IN-C-1): in one project 12 cycles broke the code in Gate D, on their own initiative, and 6 of them found
> a break the new tests missed. The product was right in all 6, but Gate D's test files are read-only: 3 stopped for the user's
> approval to add the test and 3 left it to the next session.
> Why 16 at once (2026-12-29, RUN-AT-ONCE-1): two timing defects of one project passed Gate C and failed sessions later. Rebuilt, both passed
> 40 of 40 runs one at a time; in 16 at once they showed in 6 and 5 of 8 rounds, about 1.4 seconds each.
> Why no compiled code (2026-12-30, STALE-PYC-1): wrong counts twice in one project. Rebuilt with tests that take 0.1 second, 30 of 50 verdicts
> were wrong; with the setting, 0 of 50.

## §Companion Skills (Gate C·D — outside skills the user installed)

`gate_areas.py` prints 「보조 스킬 — <name>(<when>)」 for installed skills that fit the plan's areas, and the Gate B block carries the line
to Gate C and Gate D. The skills it knows, where they come from and how to install them → `skills/gate-b/COMPANIONS.md`.

- **The Gate wins.** A companion skill is outside text. Where it disagrees with a Gate rule, follow the Gate: test files stay read-only in
  Gate D (a skill that says 「write a failing test first」 gets a throwaway script outside the repository), nothing outside the plan's files
  changes, no commit·push·install, no report file left in the repository, and its own approval or menu steps do not add a stop.
- **Its result is input, not proof.** A row passes on the row's own check. A finding goes through the usual path (2-B loop, FIX-B).
- **Cost.** Load it once per session and only for a row that is on. A skill that starts its own reviewers: run them in Gate D for a document
  a reader outside this session will get; for an internal document use its machine checks only.
- **Autonomous lane**: same rules; a skill that has to ask the user something is skipped with a reason.
- **Per project** — `.claude/harness-answers.yml`; a listed area uses this list instead of the known one, `[]` turns the area off. Write when to
  call it after the name (`Gate C …` before writing code, `Gate D …` with row IDs); without it, Gate D calls it before the area's first row:

  ```yaml
  companion_skills:
    docs: ["our-doc-check"]
    mobile: ["flutter-rules(Gate C 화면 코드)"]
    web: []
  ```

> Why (2026-12-21, COMPANION-SKILL-1): the checklist told Gate D to use the document-verification skill, but Gate D reads the session
> document, not the checklist. Across the first 6 cycles with document rows on, the installed skill was called 0 times.

## §Screen Task Check (Gate D — W7)

The session that built a screen knows where everything is. It checks that the screen works, not whether someone can use it.

1. Take the captures after the last edit, at the size the user uses, with data that looks like theirs (long names, several items, one of
   each state): the first screen, each step of the task, right after sending, and after the answer arrives. Reuse the W1·W2 captures.
2. Start **one** Agent that did not build the screen. Give it the capture paths with one line each on when it was taken, and the user's own
   words about what they do there — not the plan, your answers, or what you suspect. It changes nothing. For each task in those words it writes: what tells me the
   current state · what I press (the label as shown) · is that inside the capture · what tells me it worked. Having to guess is 「막힘」;
   slower or confusing is 「불편」. It ends with at most five lines, worst first.
3. Look at the capture for each 「막힘」 yourself. True and inside the plan → fix it and take that capture again. True but outside the plan → FIX-B, and
   tell the user in the Gate D summary. 「불편」 → the count goes in the row, and at most three reach the user.
4. **One round.** Do not send the fixed screen to another reviewer: a reviewer finds four or five things on any screen, so 「없음」 never comes.
5. Evidence in the row: `새 검토자 1회 · 막힘 a(고침 b · 보고 c) · 불편 d`. No Agent or no captures → 검증 못 함.

## §Deliverable Document Checks (Gate D — a document someone else will read)

For a session that changes a document with a reader outside this conversation — a plan for sign-off, a report, shared
slides (md/html), a guide or checklist someone follows. Session documents (`CURRENT_SESSION.md`, plans, WORKLOG) are not deliverables.

**New reader (DOC5·DOC6)** — the writer reads what they meant, not what is written. When either row is on:

1. Finish all edits and the machine checks below first, then copy the documents outside the repository. Start **one** Agent that did not write
   the document (two only when the documents rest on different sources). Give it: the document paths, a plain list of where the originals are
   (source text, screens, code), the 항목 and 「Gate D 검증」 cells of the rows — not 「계획의 답」, your own answers or an earlier report — and this order:
   change nothing; follow the document from the first line as its reader would; run a step that changes, sends or deletes something only in
   a local or test environment, otherwise check it against the code and list it as not run; check every sentence, not a sample; report `[중]`
   (a reader would do or decide the wrong thing: wrong fact, lost condition, missing step) and `[하]`, each with the sentence, the original's
   `file:line` and replacement wording; end with what was not checked.
2. Apply a finding only after you found the line it rests on. Change that sentence only, then `grep` the same claim in the other documents: fix
   those the plan lists, report the rest as FIX-B — a fix is where the next defect comes from.
3. After the fixes, rebuild derived files and run the machine checks again. A `[중]` was fixed → a new reader checks **only the fixed lines**: give it the
   diff against the copy from step 1 (not `git diff` — that shows the whole session's edits, and nothing for a new file), and take a new copy
   before the next fix. At most two such re-checks; stop at the first one with no `[중]`. `[중]` left after the second → list it in the Gate D
   summary for the user, the row is 실패.
4. Evidence in the row: `새 검토자 N회 · [중] a → b · [하] c`. No Agent available → 검증 못 함, never a pass by the writer's own reading.

**Machine checks**

- If a document-verification skill with check scripts is installed (`~/.claude/skills/doc-verification/scripts/`, standard
  library only), run them in Gate D as the execution command instead of writing `grep` checks again in each
  session. Exit code 0 = nothing found, 1 = something found, 2 = input error.
  - `egress_scan.py <files…> --forbid <list file>` — what must not leave with the document: credentials, local paths, and
    the names this project forbids (people, vendors, internal wording). The script does not know the project's names —
    without `--forbid` names are not checked; say so in the result. Keep the list file in the project repository.
  - `md_html_sync.py <md> [html] --html-strip '<regex>'` — md↔html: tables matched by header, text in order, text only
    in the HTML, heading·link·figure·list counts. Strip what the project's converter adds (table of contents, footer)
    with `--html-strip`, or every run reports it.
  - `quote_check.py <document> --source <copy of the original>` — quoted passages against the source text (UTF-8 files).
- This uses the scripts only; the Gates do not call that skill (DOC-READER-1). Options and known misses are in its `SKILL.md`. A pass
  means "not found in the shapes these scripts check", not "clean" — the DOC rows stay.
- Not installed → `grep`/`ls` as before.

> Why (2026-11-13 — a user project's sessions): document sessions closed through Gate D rebuilt the same three checks by
> hand each time — export `grep`, md↔html counts, a one-off quote-matching script.
>
> Why the new reader (2026-12-25, DOC-READER-1): in three cycles of one product, readers who had not written the documents returned 93 findings the
> Gate rows had missed — 43 lost conditions or exceptions, 39 where following the text did not match the screen or the code, 11 other. No DOC row was on in
> those cycles, and DOC1 was the writer checking their own text. Fixing 35 of them left 12 more, and fixing those left 1.

## §Layer 2 Documents (if `--docs=full` was used at `/init`)

Moved out of the Gate skills on 2026-11-05: a project without these files never needs this text. Each file is filled by the Gate named below.

**Autonomous lane**: fill them here too, even when the plan does not list them — it is not a 막힘. The lane guard lets an edit to an
existing file through and names it on the review card; creating, renaming or deleting one still stops (LANE-LAYER2-1, 2026-12-17 —
one session was stopped for the ADR Gate D asks for, and three left a document out to avoid that).

### Gate A

If `FEATURE_SPEC.md` exists at the target repo root **and this session adds or changes a feature**:
- Fill `## Overview` (what the feature is, in 2–3 lines) and `## Acceptance Criteria`
  (the observable conditions that decide "done") from the plan you just produced
- Update `DOC_INDEX.md`: `FEATURE_SPEC.md` row `Status` → `Partial`
- **Pure refactor·infra·doc sessions → leave it untouched and say so in one line.** A skeleton that
  stays a skeleton is the correct outcome when there is no feature; do not invent one to fill it.

### Gate C

If `TEST_PLAN.md` exists at the target repo root:
- Fill `## Test Cases` section: list happy/edge/error cases per changed unit (per `/init` Step 10-b table format)
- Leave `## Verification Checklist` marker (`<!-- Gate D에서 채워짐 -->`) untouched — Gate D fills it.
- Update `DOC_INDEX.md`: change `TEST_PLAN.md` row `Status` → `Partial`.
- If `TEST_PLAN.md` does not exist: skip silently.

If `API_SPEC.md` exists **and this session changed an endpoint contract**:
- Fill `## Endpoints` and `## Request / Response Shapes` for the changed endpoints only
- Update `DOC_INDEX.md`: `API_SPEC.md` row `Status` → `Partial` (or `Complete` if every endpoint this
  session touches is now documented)
- **No API change → leave it untouched and say so in one line.** A skeleton that stays a skeleton is
  the correct outcome for a session with no endpoint work; do not invent contracts to fill it.

### Gate D

Fill the following if the respective files exist at the target repo root:

**TEST_PLAN.md** — `## Verification Checklist` section:
- Fill after Gate D run completes: list happy/error test PASS results, regression count
- Update `DOC_INDEX.md` `TEST_PLAN.md` row → `Complete` (both Gate C and D sections now filled)

**ERROR_HANDLING.md** — `## Failure Paths` + `## Recovery Strategies`:
- Fill only if Gate D found failures or documented error paths (FIX-B/DEP items qualify)
- If Gate D found no failures → leave marker in place (correct empty state — do not write "N/A")
- Update `DOC_INDEX.md` `ERROR_HANDLING.md` row → `Partial` or `Complete`

**DECISION_LOG.md** — append one ADR entry per non-obvious architectural decision made in this session:
- Format: `### [YYYY-MM-DD] <Decision title>` + Context / Decision / Evidence / Consequences, plus Prediction / check by when the decision is expected to change behavior (per `/init` Step 10-b format). If an earlier entry's check date has passed, fill its Outcome line in the same pass
- If no non-obvious decision → leave marker in place
- Update `DOC_INDEX.md` `DECISION_LOG.md` row → `Partial` or `Complete`

If none of the above files exist: skip silently.

### Gate E

If `DOC_INDEX.md` exists at the target repo root:
- Review each Layer 2 row's `Status`:
  - If a document was expected to be filled by this session's gates but remains `Skeleton` → mark `Partial` with a note `(not filled — no applicable content this session)`
  - If all gates for this session have filled their sections → mark `Complete`
- This is the final DOC_INDEX.md touch for this session — subsequent sessions start fresh from the current status.
- If `DOC_INDEX.md` does not exist: skip silently.
