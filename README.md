# patrick-work-harness

[English](#english) | [한국어](#한국어)

---

## English

A process automation harness for Claude Code.  
Targets the most common failure mode — **AI writing code before a plan is approved** — by making the plan its own step
and checking the session records when a response ends. It is a procedure Claude is told to follow, not a hard block
(see the design note below).  
Provides the **Gate A~E 5-step process** and **Stop hook quality guards** as slash commands.

### What is this?

Solves the most common problems that arise when using AI coding tools (Claude Code).

| Problem | Harness solution |
|---------|-----------------|
| Code changes without a plan | Gate A — pre-approve files · steps · scope before any edit |
| Verification closed by AI self-judgment | Gate D — closes only on external execution signals (test PASS/FAIL) |
| Tests disabled to fake a pass | `test-tampering-guard` Stop hook detects reward-hacking in real time |
| Completion records scattered and untraceable | Gate E — auto-generates WORKLOG + archive |
| Documents go stale every session | 5 guard hooks including `master-plan-stale-guard` |
| A plan approved without checking what this kind of work breaks | Gate B (plan verification) — before the approval, a script reads the plan's work areas (backend, web, mobile, DB, deploy, batch, CLI, AI, docs — declared per project), only the matching checks are turned on (security, failure and retry, idempotency, concurrency, real-user behaviour …), and a fresh-context reviewer reads the plan when a security·idempotency·concurrency check is on or the change is hard to undo. Gate D then runs each check and says which it could not verify |

#### Process flow

```
/gate-a  →  /gate-b  →  user approval  →  /gate-c  →  /gate-d  →  /gate-e
  plan     plan verif.        ↑            implement    verify      record
                         no code change
```

After the approval, Gate C goes straight on to Gate D and you judge the verified result. It stops after implementing when the
plan no longer holds (a file outside the plan, a spec–test conflict), you have to do something first, the change is hard to undo,
or you said 「구현까지만」. Gate D is never skipped. Saying 「C~E 일괄」 also skips the stop after Gate D, except for high-risk sessions (security,
migrations, public API, irreversible or cross-repo work) and whenever verification fails — see `skills/gate-c/SKILL.md` §Batch runs.

**Model and effort are yours.** No Gate picks or checks a model: choose one when the session starts and keep it, because a switch
mid-session re-reads the whole conversation. Planning, implementation and verification run at the session's effort level; only the
record-keeping skills set `low` for themselves (`skills/SKILL_DETAIL.md` §Model and Effort).

**Two lanes (off by default).** Gate A also routes each plan. A plan that would push or deploy, delete data, touch secrets,
a schema or stored data, `.claude/` or git hooks, or more than one repository — or that has no acceptance command — takes the
review lane above. Any other plan may take the **autonomous lane**; triggers such as tests, dependencies, auth code or a public
contract no longer stop it but are flagged on its review card. After 「자율 레인 승인」 it runs C → D → E without stops,
`lane-scope-guard.py` checks the real diff against the plan, and you judge the review card. 「자율 레인 승인: Phase N 까지」
keeps cycling — one plan, one local commit and one card per cycle — until Phase N's completion criteria in the plan document
are checked, and you judge all the cards at the end. Opt in per project — see Usage below, `skills/gate-a/SKILL.md` §0-Lane
and `skills/SKILL_DETAIL.md` §Lane Loop.

| Gate | Role | Description |
|------|------|-------------|
| A | **Plan** | Per-file change plan — scope, steps, risks. No code until approved. |
| B | **Plan verification** | Runs in Gate A's response, before the approval — area checks from `skills/gate-b/CHECKLIST.md`, each answered in the plan with what Gate D will run; conditional fresh-context review. Stops only for the approval. |
| C | **Implement** | Code implementation — follow the Gate A plan, run only the new or changed tests, then go on to Gate D. |
| D | **Verify** | Test execution · failure classification, and each Gate B check run with evidence (or marked 「검증 못 함」). Fills the `## Verification Checklist` marker Gate C leaves. |
| E | **Record** | WORKLOG + long-form archive. Flip all 3 docs to ✅E. |

---

### Skills (slash commands)

| Command | Role |
|---------|------|
| `/gate-a` | Build a change plan — inspect files · steps · scope, then wait for approval |
| `/gate-b` | Plan verification before the approval — area checks, hard-to-undo verdict, conditional fresh-context review |
| `/gate-c` | Implement code — follow the Gate A plan exactly, then go on to `/gate-d` |
| `/gate-d` | Verify — test execution · failure classification (FIX-B / DEP) · Gate B checks |
| `/gate-e` | Session wrap-up — create WORKLOG · archive · flip 3 docs to ✅E, then go on to `/commit-up` for the local commit (see Usage for when it stops first). Never pushes |
| `/commit-up` | Close the work in one request — slim over-threshold session documents, run the audit only when it is due, commit work and records by explicit path, report. Never pushes |
| `/audit` | Direction check — 10-item review: priority · Gate process · doc sync |
| `/doc-cleanup` | Slim documents — migrate completed sessions to archive |
| `/harness-update` | Full upgrade — compare version → show CHANGELOG → 12-axis checklist → approve once → batch update and local commit (HARNESS zone reconcile is Axis A) |
| `/harness-feedback` | Send this PC's harness usage summary to the engine server over SSH — set the address once; a Stop hook then sends when due |
| `/vault-ref` | In projects that receive the vault excerpt, find and read this topic's vault notes, judge staleness by each block's 「YYYY-MM-DD 기준」 date, and record a `### 볼트 참조` section — Gate A calls it; the vault is only read |
| `/project-tools` | Pick the outside tools (skills, MCP servers, commands) that fit this project from your Obsidian tool register and the harness list, install the ones you approve, and connect them so the Gates call them — once per project |
| `/init` | Initialize new project — create sentinel zones · stubs · wire hooks for a source copy |

---

### Hooks

Hooks run automatically at session start and around each Claude Code response and tool call (SessionStart, Stop, PreToolUse, PostToolUse, UserPromptExpansion).

| File | Type | Role |
|------|------|------|
| `vault-context.py` | SessionStart | Projects that turn on `vault_ref` in `.claude/harness-answers.yml` get an Obsidian vault excerpt at session start and after compaction — vault path and last commit time, chosen sections, the latest daily section or tagged lines, the latest matching section of an archive note when `archive_note` is set, notes linking the hub — under 8,000 characters, never reading `90 Private`. Prints nothing when off (the default) |
| `master-plan-stale-guard.py` | Stop | Detects mismatch between `00_MASTER_PLAN.md` L7 session ID and `CURRENT_SESSION.md` |
| `gate-a-sync-guard.py` | Stop | Detects missing required fields (e.g. `작업 의도`) while Gate A approval is pending |
| `gate-e-sync-guard.py` | Stop | Detects ✅E inconsistency between `SESSION_INDEX.md` and `CURRENT_SESSION.md` after Gate E, and sends the session back when this conversation wrote ✅E without a Gate D record; asks once when a closed cycle has no session-ledger line |
| `error-topics-guard.py` | Stop | Detects missing error records after Gate E |
| `test-tampering-guard.py` | Stop | Detects reward-hacking patterns at the end of every response (4 types: `@Disabled` · reduced assertions · mock reduction · CI tampering) in uncommitted test files and — once per session, as a warning — in commits made during the session. An uncommitted CI config change stops the response, once per change in a conversation |
| `harness-feedback-sync.py` | Stop | Sends this PC's usage summary to the engine server over SSH when due (a new harness internal error · 10 changed sessions · 14 days), checking at most every 6 h in a detached process; does nothing until `/harness-feedback` sets an address |
| `session-dashboard-sync.py` | PostToolUse · Stop | Redraws `session-dashboard.html` after each Edit/Write and when a response ends — session documents edited with shell commands are picked up there. The file is written only when its content changes, so 「마지막 업데이트」 is the last time the content changed |
| `docker-command-guard.py` | PreToolUse | Blocks invalid Docker commands (`-it`, wrong container names, etc.) |
| `commit-msg-guard.py` | PreToolUse | Validates `git commit -m` messages against Korean Conventional Commits format |
| `test-write-guard.py` | PreToolUse | During Gate D, asks before any edit to a test file — no passing by weakening tests. In a continuous run it refuses instead: nobody is there to answer |
| `lane-scope-guard.py` | PreToolUse · UserPromptExpansion | Autonomous-lane sessions only: asks before writing a 멈춤 path (`.claude/`, git hooks, schema, `.env*`, configured `protected_paths`); at Gate E compares the real diff with the plan, stops the session on a 멈춤 path or a file outside the plan and flags the rest, including unplanned edits to the root Layer 2 docs the Gates fill (fail-closed). When the committed settings leave the lane off and the plan does not say 자율, Gate E treats 「자율 레인 승인」 as the review lane: it goes on with a one-line notice and no diff comparison, or is sent back to `/gate-d` without stopping the session when Gate D is not recorded (the question before writing still appears; settings it cannot verify still stop) |
| `fresh-cycle-notice.py` | UserPromptSubmit · SessionStart | When you hand work over until a set time (「내일 오전 10시까지 계속 진행해라」), it gives Claude the continuous-run rules, and again after a compaction. Projects without harness session documents get nothing |

> **Design note — the harness does not block edits before Gate A approval (2026-09-23).**
> A `claude-gate-guard.py` used to sit on PreToolUse and refuse edits while a session
> was still in Gate A. It was removed rather than repaired, because it exempted
> `.claude/`, `.github/`, `CURRENT_SESSION` and **every `.md` file**, and branched only
> on `tool_name == "Bash"` — so PowerShell calls passed unjudged. What it actually
> caught was close to nothing, while any real tightening would have blocked the
> harness from editing itself and raised the cost of a false positive (a guard with
> 22 false positives and 0 true positives was already removed on 2026-07-27).
>
> Gate order is therefore held by **procedure (the gate skills) and Stop-time checks**,
> not by pre-emptive blocking. `gate-a-sync-guard` still refuses to let a response end
> while Gate A is in progress and the session document is missing required fields.
> "No code before approval" is a rule the operator follows, not one the tooling enforces.

---

### Installation

#### Method 1 — Claude Code Marketplace (easiest)

Claude Code 커뮤니티 마켓플레이스에서 직접 설치:

```
/plugin marketplace add park-jongbeom/patrick-work-harness
/plugin install patrick-work-harness
```

Skills **and hooks** are both registered. Hooks come from the plugin's own
`hooks/hooks.json`, which resolves paths via `${CLAUDE_PLUGIN_ROOT}` — so this
method **does not touch your global `~/.claude/settings.json`**.

> Before v1.4.0 that file did not exist, so a marketplace install registered
> **zero hooks** while appearing to succeed.

#### Method 2 — install.sh (recommended)

```bash
# Install latest release into the current project
curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash

# Pin a specific version
curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --version v1.0.1

# Specify install path
curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --target /path/to/your/project

# Install from a local checkout instead of downloading a release (offline, testing)
./install.sh --source /path/to/patrick-work-harness --target /path/to/your/project
```

`install.sh` needs `bash`, `python3` and `curl` (for a release download); it uses `rsync` when present and falls back to
`python3` otherwise (Git Bash on Windows, minimal containers).

A release download is checked: from v1.19.0 each release carries its own tarball and its `.tar.gz.sha256`, and `install.sh`
stops if the tarball does not match. The tarball comes from `git archive` and `gzip -n`, so `./release-assets.sh vX.Y.Z` in a
clone rebuilds the same bytes with the same git and gzip. Older releases have no checksum; `install.sh` then downloads GitHub's source archive and says the check was skipped.
The checksum guards against a broken or swapped download, not against a compromised repository (both come from GitHub).

`install.sh` rewrites the `${CLAUDE_PLUGIN_ROOT}/hooks/` paths inside the copied skills to the installed hooks folder
(`~/.claude/hooks/patrick-work-harness/`). Claude Code fills that variable in only for plugin skills; in a skill copied into
a project it is empty, and the Gate D facts block, Gate E review card and session ledger commands would fail.

When a release drops a hook, `install.sh` also takes its entry out of `~/.claude/settings.json` and of the target project's
`.claude/settings.json` and `settings.local.json` (a backup is kept). It leaves an empty script under the old name, so an entry
left in another project does nothing instead of blocking every call.

If you wire the hooks per project instead of in `~/.claude/settings.json`, a reinstall keeps it that way: when the hooks folder is already
installed and `~/.claude/settings.json` wires none of its hooks, `install.sh` updates the files, leaves the wiring alone and says so.
Registering them globally as well would run each hook twice. Hooks added by a later release are not wired for you on such a PC — copy
their entries from `hooks.json` in the hooks folder, with `${CLAUDE_PLUGIN_ROOT}/hooks` replaced by that folder's absolute path (the
variable is empty outside a plugin). To switch to global wiring, remove the entries from your projects first, then run
`install.sh --wire-global`.

On such a PC, preview the update first. `install.sh` recognizes an existing install by the marker file `.harness-owned` in the hooks
folder. If the hooks were copied there by hand, there is no marker, and the first install registers them globally too.

`install.sh --target <project>` ends by listing the hooks that project runs twice (registered in both places in different words), the
ones registered nowhere, and the entries whose script is missing on this PC. `/harness-update` shows the same list. Neither changes a
settings file for it — the list says what you lose on each side you could remove.

```bash
curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --target ~ --no-skills --dry-run
```

- 「전역 등록 건너뜀」 (global wiring skipped): run the same command without `--dry-run`.
- 「훅 등록 예정」 (hooks will be registered): the marker is missing. Close Claude Code, run the command without `--dry-run`, then copy the
  backup it names (`~/.claude/settings.json.bak-<time>`) back over `~/.claude/settings.json`. If it names no backup, you had no global
  settings file before; delete the new `~/.claude/settings.json` instead. This is needed only once — that install leaves the marker, so
  later ones skip the global wiring.

Files created after installation:

```
your-project/
└── .claude/
    └── skills/          ← 10 slash commands
        ├── gate-a/
        ├── gate-b/
        ├── ...
        └── harness-update/
~/.claude/
└── hooks/
    └── patrick-work-harness/   ← hook files and shared modules
        ├── master-plan-stale-guard.py
        ├── gate-e-sync-guard.py
        └── ...
```

#### Method 2 — Initialize with /init (if already installed)

To add HARNESS zones to an existing project:

```
/init
```

Creates `CLAUDE.md` sentinel zones · `SESSION_INDEX.md` · `CURRENT_SESSION.md` stubs in one go. Hooks come from the plugin or `install.sh`; `/init` wires them into the project only for a hand-copied source install.

#### Method 3 — Manual install

```bash
git clone https://github.com/park-jongbeom/patrick-work-harness.git
cd patrick-work-harness

./install.sh --source "$PWD" --target /your-project
```

This installs from your clone instead of a release: skills go into the project, hooks into
`~/.claude/hooks/patrick-work-harness/`, and the hooks are wired in `~/.claude/settings.json`.

---

### Usage

#### Starting a session — Gate A (plan)

When starting new work:

```
/gate-a
```

Claude Code automatically reads `00_MASTER_PLAN.md` · `SESSION_INDEX.md` · `CURRENT_SESSION.md` and builds a change plan.  
**Gate A tells Claude to stop and wait for your approval before changing code** — a procedure, not a hard block: no hook
stops an early edit (see the design note above). When two or more ways would end in a different result for you and nothing
settles which, it asks you which way to take before writing the plan. If you did not name a task, it picks one that can start now,
plans it, and lists the other candidates at the approval. In the same response Gate B verifies the plan —
the work areas it touches, the checks those turn on, and a fresh-context review when one is due — and then asks for the approval.

How to approve:
```
Gate A 승인
```
or
```
계획대로 구현
```

#### Gate C → D → E (implement · verify · record)

```
/gate-c   ← implement (exactly per Gate A plan) — starts on the approval, then goes on to Gate D by itself
/gate-d   ← verify (test execution · failure classification), then stops for you
/gate-e   ← record (WORKLOG + archive), then document cleanup and the local commit
```

「Gate E 진행」 closes the cycle in one go: Gate E records it and calls `/commit-up`, which slims the session documents
when they are over threshold, runs `/audit` only when it is due (and says so when it skips it), commits work and records
separately by explicit path, and reports what it left out. It does not push — you say when;
「Gate E 진행하고 올려라」 asks for both at once.

Gate E stops before the commit at the end of a C~E or D~E batch (you have not seen Gate D's result yet), when you answered
the review card with 「지적」 or the Gate D record is missing, when a due `/audit` ends in a FAIL, when you say 「Gate E 만」 or 「커밋은 하지 마라」, and when your
`CLAUDE.md` makes commits wait for a request. Then say 「커밋하고 정리해라」 or run `/commit-up` yourself. (A loop with a target
Phase commits in its own order; work handed over until a set time covers local commits.)

**All work runs A→B→C→D→E.** Gate D is where tests are planned, run and classified, and where the
`## Verification Checklist` marker that Gate C leaves behind gets filled — it is not an optional
refactor step. (Pre-2026-09-24 this README said simple work could take A→B→C→E; that path skipped
the only gate that runs tests.)

#### Outside skills (companion skills)

Skills published by Anthropic, Vercel, Supabase, Sentry and others can take part in the Gates. Install one, and Gate B names it for
the areas your plan touches (`보조 스킬 — web-design-guidelines(Gate D W5)`), and the named Gate calls it. Nothing
installed, nothing printed. The Gate's own rules win over the skill's. The list, sources, install commands and the popular skills left
out (with reasons) are in [`skills/gate-b/COMPANIONS.md`](skills/gate-b/COMPANIONS.md). To use your own skill for an area, add
`companion_skills:` to `.claude/harness-answers.yml`.

`/project-tools` does the picking for you. If your Obsidian vault has a table of the tools you use — a header row with `id`, `종류` (kind), `상태`
(status), `확인` (check: `skill:<name>` or `command:<name>`), plus `무엇` (what), `출처` (source) and `판` (version) — it reads that too, shows what fits this project and
what is already installed but never called, and writes the answer into the project so you do not have to ask again.

#### Continuous run — hand work over until a set time

Say it in one sentence with a clock time and 「계속」 or 「멈추지 말고」: 「내일 오전 10시까지 멈추지 말고 계속 진행해라」. Claude writes the end time at
the top of `CURRENT_SESSION.md` and repeats plan → verification → local commit for the next piece of work until then, without approval stops or
questions. It ends early when everything left waits for a person, and closes with one report. No setting is needed.

- **What 「모두 승인」 covers**: plans, choices, local commits, and pushing or deploying to a place this project has already pushed or deployed to.
- **What it does not cover** — name it in the sentence, or it is skipped and listed under 「남긴 일」: deleting or converting production data, anything
  that costs money, messages to people, secrets · accounts · permissions, a first push, deployment or publication to a new place.
- These are instructions to the model, not a block. Code that fails verification is set aside in a named `git stash`, never committed. A file that
  holds a secret is not committed or pushed under any approval.
- 「멈춰」 ends it. Permission prompts from your own settings (for example `ask` on `git push`) still wait for you. Cycles are recorded as 「연속」 in the
  session ledger. A dropped connection still stops the conversation.
- To keep the scope guard and review cards, use 「자율 레인 승인: Phase N 까지」 below instead.

#### Autonomous lane (opt-in)

1. Set `enabled: true` under `autonomous_lane:` in `.claude/harness-answers.yml` and **commit** it — the lane reads the setting
   at the plan's base commit, so a session cannot switch itself on. `archive_path` must be set; the card ledger lives there.
2. Run `/gate-a` as usual. If the plan's `### 레인 판정` says 자율, reply 「자율 레인 승인」 for one cycle, or
   「자율 레인 승인: Phase N 까지」 to loop until Phase N's completion criteria are checked (needs a `plan_tier: "1"` plan
   document; `max_cycles` caps the cycles, default 10). 「Gate A 승인」 keeps the review lane. Typing anything during a loop
   ends it.
3. One cycle: Gate E shows a review card — acceptance commands re-run by script, diff counts, the scope check and flags. Reply
   「카드 승인」 or 「지적: 심각|경미 — …」. A loop: each cycle checks the criteria it met, makes a card, commits locally and asks
   `lane_card.py next` whether to go on; when the loop stops (goal reached, cap, or 막힘) you get every card at once — reply
   「모두 승인」 or 「{세션 ID} 지적: 심각|경미 — …」. `lane_card.py pending` in the installed hooks folder lists cards still
   waiting for a verdict.
4. The loop commits but never pushes. To have Claude Code ask before any push, add
   `"permissions": {"ask": ["Bash(git push:*)"]}` to `.claude/settings.json`.

#### Measuring how the harness is used

`python3 hooks/harness_report.py` reads Claude Code's conversation transcripts (`~/.claude/projects`) and writes a
report: per session, which harness copy ran (plugin, `install.sh`, or a source copy), the models used, the Gate order,
and per guard how often it fired, asked, denied, blocked or warned — including whether you allowed or denied each
confirmation prompt — plus warnings repeated within one session, and how each Gate B round went
(plan verification rounds and whether verification changed the plan; for older rounds: notice, confirmed with 「진행」, answered or changed the plan, skipped partway, skipped, or no answer). It also accounts for the context: compactions (auto or
manual), the context already carried into each Gate A, the share of harness skill bodies up to each compaction, what
fills the context (tool results per tool, skill bodies, your input, model output — images counted apart), how
harness skills were loaded again (typed, Skill call with or without arguments, duplicates), and code edits made before
Gate A approval or outside a Gate cycle. Run from this repository it also shows how far each
pending prediction in `DECISION_LOG.md` has come. It only reads; the output contains project names and conversation
snippets, so it is written outside any repository (`~/.claude/harness-reports/<date>/`). Transcripts are deleted after
30 days unless `cleanupPeriodDays` is raised (see `/init` Step 6-b).

When the work runs on another computer, run `/harness-feedback` there once to set an SSH address; its Stop hook then
sends the session rows when due, and `python3 hooks/harness-feedback-sync.py receive` here builds the report from every
received file and checks the predictions against this repository's `DECISION_LOG.md` without the transcripts. Copying
a report folder by hand and running `python3 hooks/harness_report.py --sessions <copied>/sessions.jsonl` still works.
The hook reads every project on that computer, not only the one it is wired in — a project whose sessions must stay
there goes on its exclude list (`harness-feedback-sync.py exclude '<pattern>'`).

#### Direction check — /audit

Every 3 sessions or at a chain transition:

```
/audit
```

Reviews 10 items including priority alignment · Gate process · document sync, and reports WARN/FAIL.

#### Upgrade the harness — /harness-update

```
/harness-update
```

Compares the current `_engine_version` with the latest, shows the CHANGELOG, and batch-updates 12 axes (the project's skill copies first, then HARNESS zone, hooks, dashboard, stubs, Layer 2 docs, lesson store, settings, old Gate descriptions the project wrote itself) after one approval, then commits the changed files locally — it never pushes; add 「커밋 없이」 to the approval to skip the commit. Skills are copied per project while hooks are one set per PC; when the copies lag behind, the top line of the dashboard says so.

```
/harness-update --check   ← checklist only, no file changes
```

---

### Changelog

Version history lives in [`CHANGELOG.md`](CHANGELOG.md) and [GitHub Releases](https://github.com/park-jongbeom/patrick-work-harness/releases) (both derived from commit history). It is intentionally **not duplicated here** to keep this README concise.

---

### License

MIT


---

## 한국어

Claude Code 기반 소프트웨어 개발 프로세스 자동화 하네스입니다.  
AI가 계획 승인 전에 코드를 작성하는 가장 흔한 실패 패턴을 겨냥합니다 — 계획을 따로 한 단계로 두고, 응답이 끝날 때 세션
기록을 검사합니다. Claude 가 따르도록 지시한 절차이지 사전 차단은 아닙니다(아래 설계 원칙 참고).  
**Gate A~E 5단계 프로세스**와 **Stop hook 품질 가드**를 슬래시 커맨드로 제공합니다.

### 이 도구는?

AI 코딩 도구(Claude Code)를 사용할 때 발생하는 공통 문제를 구조적으로 해결합니다.

| 문제 | 하네스의 해결 |
|------|--------------|
| 계획 없이 바로 코드 변경 | Gate A — 변경 파일·Step·범위 사전 승인 |
| 검증을 AI 자기 판단으로 종료 | Gate D — 외부 실행 신호(테스트 PASS/FAIL)로만 닫힘 |
| 테스트를 무력화해 통과 위장 | `test-tampering-guard` Stop hook 실시간 감지 |
| 완료 기록이 흩어져 추적 불가 | Gate E — WORKLOG + archive 자동 생성 |
| 문서가 세션마다 스테일 | `master-plan-stale-guard` 등 5종 가드 훅 |
| 이 종류의 작업이 무엇을 깨뜨리는지 보지 않고 계획이 승인됨 | Gate B(계획 검증) — 승인 전에 스크립트가 계획의 작업 영역(백엔드·웹·모바일·DB·배포·배치·CLI·AI·문서 — 프로젝트마다 선언)을 읽고, 맞는 점검 항목만 켠다(보안·실패와 재시도·멱등성·동시성·실사용 동작 …). 보안·멱등성·동시성 항목이 켜졌거나 되돌리기 어려운 변경이면 새 문맥 검토자가 계획을 읽는다. Gate D 는 항목마다 실행하고 검증하지 못한 것을 따로 적는다 |

#### 프로세스 흐름

```
/gate-a  →  /gate-b  →  사용자 승인  →  /gate-c  →  /gate-d  →  /gate-e
  계획      계획 검증        ↑            구현     검증+리팩터     기록
                         변경 없음
```

승인하면 Gate C 가 Gate D 까지 이어 가고, 사람은 검증된 결과를 판정한다. 구현 뒤에 멈추는 것은 계획이 더는 맞지 않을 때(계획 밖
파일·명세와 시험의 충돌), 사용자가 먼저 할 일이 있을 때, 되돌리기 어려운 변경일 때, 「구현까지만」이라고 했을 때다. Gate D 는 건너뛰지 않는다. 「C~E 일괄」이라고
하면 Gate D 뒤의 정지도 뺀다. 단 위험 세션(보안·마이그레이션·공개 API·비가역·저장소 간 작업)과 검증이 실패한 경우는 예외다 —
`skills/gate-c/SKILL.md` §Batch runs.

**모델과 effort 는 사용자가 고른다.** 어느 Gate 도 모델을 배정하거나 검사하지 않는다. 세션을 시작할 때 하나를 골라 끝까지 쓴다 —
중간에 바꾸면 대화 전체를 캐시 없이 다시 읽는다. 계획·구현·검증은 세션의 effort 로 돌고, 기록·정리 스킬만 스스로 `low` 로 돈다
(`skills/SKILL_DETAIL.md` §Model and Effort).

**두 레인 (기본은 꺼짐).** Gate A 는 계획마다 레인도 정한다. 푸시·배포, 데이터 삭제, 비밀값, 스키마·저장 데이터, `.claude/`·git
훅, 둘 이상의 저장소에 닿거나 수락 명령이 없는 계획은 위의 검토 레인으로 간다. 그 밖의 계획은 **자율 레인**으로 갈 수 있다 —
시험·의존성·인증 코드·공개 계약 같은 트리거는 멈추지 않고 검토 카드에 표시된다. 「자율 레인 승인」 뒤 C → D → E 를 멈추지 않고
진행하고, `lane-scope-guard.py` 가 실제 diff 를 계획과 대조하며, 사람은 검토 카드를 판정한다. 「자율 레인 승인: Phase N 까지」면
사이클마다 계획 하나·로컬 커밋 하나·카드 한 장으로 계획 문서의 Phase N 완료 기준이 다 찰 때까지 반복하고, 사람은 끝에서 카드를
한꺼번에 판정한다. 프로젝트마다 켜야 한다 — 아래 사용법, `skills/gate-a/SKILL.md` §0-Lane, `skills/SKILL_DETAIL.md` §Lane Loop.

| Gate | 역할 | 설명 |
|------|------|------|
| A | **계획** | 파일별 변경 계획 — 범위·Step·위험 점검. 승인 전 코드 변경 없음(절차 규칙이며 사전 차단 훅은 없다 — 위 설계 원칙 참고). |
| B | **계획 검증** | Gate A 응답 안에서 승인 전에 — `skills/gate-b/CHECKLIST.md` 의 영역별 점검 항목에 계획이 답하고 Gate D 가 돌릴 검증을 적는다. 조건부 새 문맥 검토. 승인에서만 멈춘다. |
| C | **구현** | 코드 구현 — Gate A 계획 그대로. 새로 쓰거나 바꾼 시험만 돌리고 Gate D 로 이어 간다. |
| D | **검증 + 리팩터** | 검증 루프와 Gate B 항목 실행(못 한 것은 「검증 못 함」), 이후 조건부 리팩터 (실패 항목·리뷰 지적 3건 이상 또는 명시적 요청 시 실행). |
| E | **기록** | WORKLOG + 장문 archive 생성. 3문서 ✅E 전환. |

---

### 스킬 (슬래시 커맨드)

| 커맨드 | 역할 |
|--------|------|
| `/gate-a` | 변경 계획 수립 — 파일·Step·범위 점검·승인 대기 |
| `/gate-b` | 승인 전 계획 검증 — 영역별 점검 항목·되돌리기 판정·조건부 새 문맥 검토 |
| `/gate-c` | 코드 구현 — Gate A 계획 그대로 구현한 뒤 `/gate-d` 로 이어 간다 |
| `/gate-d` | 검증 — 시험 실행·실패 분류(FIX-B/DEP)·Gate B 항목 |
| `/gate-e` | 세션 정리 — WORKLOG·archive 생성·3문서 ✅E 갱신 뒤 `/commit-up` 으로 이어 로컬 커밋까지(먼저 멈추는 경우는 사용법 참고). 푸시는 하지 않음 |
| `/commit-up` | 한 마디로 마무리 — 임계값 넘은 세션 문서 정리, 차례가 됐을 때만 audit, 작업과 기록을 경로 지정해 커밋, 결과 보고. 푸시는 하지 않음 |
| `/audit` | 방향성 점검 — 우선순위·Gate 프로세스·문서 동기화 10항목 |
| `/doc-cleanup` | 문서 슬림화 — 완료 세션 archive 이관·임계값 초과 정리 |
| `/harness-update` | 전체 업그레이드 — 버전 비교→CHANGELOG 표시→12 axis 체크리스트→승인 한 번→일괄 갱신과 로컬 커밋 (HARNESS zone 갱신은 Axis A) |
| `/harness-feedback` | 이 PC 의 하네스 사용 기록 요약을 SSH 로 엔진 서버에 보냄 — 주소를 한 번 넣으면 이후 응답 종료 훅이 조건이 찰 때 보냄 |
| `/vault-ref` | 볼트 발췌를 받은 프로젝트에서 이 작업 주제의 볼트 노트를 찾아 읽고, 블록의 「YYYY-MM-DD 기준」 날짜로 낡음을 판정해 `### 볼트 참조` 로 남김 — Gate A 가 부른다, 볼트는 읽기만 |
| `/project-tools` | 옵시디언의 도구 대장과 하네스 목록에서 이 프로젝트에 맞는 도구(스킬·MCP·명령)를 골라, 승인한 것만 설치하고 Gate 가 부르게 이음 — 프로젝트마다 한 번 |
| `/init` | 신규 프로젝트 초기화 — sentinel 2구역·stub 생성·소스 사본의 hook 배선 |

---

### 훅 목록

훅은 세션 시작과 Claude Code 응답·도구 호출 전후에 자동 실행됩니다(SessionStart·Stop·PreToolUse·PostToolUse·UserPromptExpansion).

| 파일 | 종류 | 역할 |
|------|------|------|
| `vault-context.py` | SessionStart | `.claude/harness-answers.yml` 의 `vault_ref` 를 켠 프로젝트는 세션 시작·압축 때 옵시디언 볼트 발췌를 받는다 — 볼트 경로와 마지막 커밋 시각, 지정한 절, 최근 데일리의 소절이나 태그 줄, `archive_note` 를 적으면 보관 노트의 가장 최근 보관 절, 허브를 링크하는 노트. 8,000글자 아래, `90 Private` 는 읽지 않음. 꺼져 있으면(기본) 아무것도 내지 않음 |
| `master-plan-stale-guard.py` | Stop | `00_MASTER_PLAN.md` L7 세션 ID ↔ `CURRENT_SESSION.md` 불일치 감지 |
| `gate-a-sync-guard.py` | Stop | Gate A 승인 대기 시 필수 필드(`작업 의도` 등) 누락 감지 |
| `gate-e-sync-guard.py` | Stop | Gate E 후 `SESSION_INDEX.md` ↔ `CURRENT_SESSION.md` ✅E 불일치 감지, 이 대화가 Gate D 기록 없이 ✅E 를 쓰면 되돌려 보냄, 닫은 회차가 세션 원장에 없으면 한 번 물음 |
| `error-topics-guard.py` | Stop | Gate E 오류 기록 누락 감지 |
| `test-tampering-guard.py` | Stop | 응답이 끝날 때마다 reward-hacking 패턴 감지 (4종: `@Disabled`·단언 감소·mock 축소·CI 변조). 커밋 안 된 시험 파일 전체와, 이번 세션에서 한 커밋(세션당 한 번 경고). 커밋 안 된 CI 설정 변경에는 응답을 멈추되, 같은 변경에는 한 대화에서 한 번만 멈춘다 |
| `harness-feedback-sync.py` | Stop | 조건이 차면(새 하네스 내부 오류·바뀐 세션 10개·14일) 이 PC 의 사용 기록 요약을 SSH 로 엔진 서버에 보냄. 6시간에 한 번 떼어 낸 프로세스로 판정하고, `/harness-feedback` 로 주소를 넣기 전에는 아무것도 하지 않음 |
| `session-dashboard-sync.py` | PostToolUse · Stop | Edit·Write 뒤와 응답이 끝날 때 `session-dashboard.html` 을 다시 그림 — 셸 명령으로 고친 세션 문서는 응답 끝에 반영된다. 내용이 바뀌었을 때만 파일을 쓰므로 「마지막 업데이트」는 내용이 마지막으로 바뀐 때다 |
| `docker-command-guard.py` | PreToolUse | 잘못된 Docker 명령 실행 차단 (`-it`, 잘못된 컨테이너명 등) |
| `commit-msg-guard.py` | PreToolUse | `git commit -m` 메시지의 한국어 Conventional Commits 형식 검증 |
| `test-write-guard.py` | PreToolUse | Gate D 중 시험 파일 편집 전에 확인 — 시험을 약하게 고쳐 통과시키지 못하게. 연속 작업 중에는 답할 사람이 없어 묻지 않고 거부한다 |
| `lane-scope-guard.py` | PreToolUse · UserPromptExpansion | 자율 레인 세션에서만: 멈춤 경로(`.claude/`·git 훅·스키마·`.env*`·설정의 `protected_paths`) 쓰기 전 확인, Gate E 진입 때 실제 diff 를 계획과 대조해 멈춤 경로나 계획 밖 파일이면 세션을 멈추고 나머지는 표시 — Gate 가 채우는 맨 위 Layer 2 문서를 계획 없이 고친 것도 표시만 한다(확인할 수 없으면 막음). 커밋된 설정에서 레인이 꺼져 있고 계획도 자율이 아니면 「자율 레인 승인」이라고 말해도 Gate E 는 검토 레인으로 본다 — diff 대조 없이 한 줄로 알리고 지나가며, Gate D 기록이 없으면 세션을 멈추지 않고 `/gate-d` 로 되돌려 보낸다(쓰기 전 확인은 그대로 묻고, 설정을 확인할 수 없으면 멈춘다) |
| `fresh-cycle-notice.py` | UserPromptSubmit · SessionStart | 시각을 정해 작업을 맡기면(「내일 오전 10시까지 계속 진행해라」) 연속 작업 규칙을 건네고, 대화가 압축된 뒤에도 다시 건넨다. 하네스 세션 문서가 없는 프로젝트에는 아무것도 건네지 않는다 |

> **설계 원칙 — 이 하네스는 Gate A 승인 전 편집을 기계로 막지 않는다 (2026-09-23).**
> 예전에는 `claude-gate-guard.py` 가 PreToolUse 에서 Gate A 진행 중의 코드 편집을
> 거부했다. 고쳐 살리지 않고 **제거**한 이유는 그것이 실제로 막는 것이 거의 없었기
> 때문이다. `.claude/`·`.github/`·`CURRENT_SESSION`·**모든 `.md`** 가 면제였고,
> 코드가 `tool_name == "Bash"` 로만 분기해 PowerShell 호출은 판정 없이 지나갔다.
> 반대로 면제를 걷어내 제대로 조이면 **하네스가 자기 자신을 고치는 것까지 막히고**
> 오탐 비용이 커진다 — 2026-07-27 에 오탐 22·정탐 0 인 가드를 이미 같은 이유로 뺐다.
>
> 그래서 Gate 순서는 **절차(게이트 스킬)와 Stop 시점 검사**가 지킨다. 사전 차단은 하지
> 않는다. `gate-a-sync-guard` 는 Gate A 진행 중에 세션 문서 필수 필드가 비어 있으면
> 응답 종료를 막는다. **「승인 전 코드 금지」는 작업자가 지키는 규칙이지 도구가 강제하는
> 규칙이 아니다** — 문서가 이를 강제라고 말하면 안 된다.

---

### 설치

#### 방법 1 — Claude Code 마켓플레이스 (가장 간단)

```
/plugin marketplace add park-jongbeom/patrick-work-harness
/plugin install patrick-work-harness
```

스킬과 **훅이 함께** 등록된다. 훅은 플러그인 자신의 `hooks/hooks.json` 에서 오고 경로를
`${CLAUDE_PLUGIN_ROOT}` 로 풀기 때문에, **전역 `~/.claude/settings.json` 을 건드리지 않는다.**

> v1.4.0 이전에는 그 파일이 없어서, 마켓플레이스로 설치하면 **훅이 0개**로 들어가면서도
> 설치는 성공한 것처럼 보였다.

#### 방법 2 — install.sh

전역 `settings.json` 에 훅을 직접 등록하는 방식이다. 마켓플레이스를 쓰지 않을 때 선택한다.
**수정 전에 타임스탬프 백업을 남기고, 배포본에 없는 스킬을 지우지 않는다**(v1.4.0).

```bash
# 최신 릴리즈를 현재 프로젝트에 설치
curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash

# 특정 버전 지정
curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --version v1.0.1

# 설치 경로 지정
curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --target /path/to/your/project

# 릴리스를 내려받지 않고 로컬 체크아웃에서 설치(오프라인·시험용)
./install.sh --source /path/to/patrick-work-harness --target /path/to/your/project
```

`install.sh` 는 `bash`·`python3`·`curl`(릴리스 내려받기)이 필요하다. `rsync` 가 있으면 쓰고, 없으면(Windows Git Bash, 최소 컨테이너)
`python3` 으로 같은 규칙대로 복사한다.

릴리스 내려받기는 검증한다 — v1.19.0 부터 릴리스마다 자체 압축 파일과 그 `.tar.gz.sha256` 이 올라가고, `install.sh` 는 압축 파일이 맞지 않으면
멈춘다. 압축 파일은 `git archive` 와 `gzip -n` 으로 만들어, 같은 git·gzip 이면 클론에서 `./release-assets.sh vX.Y.Z` 로 같은 바이트를 다시 만든다. 그 전 릴리스에는 체크섬이 없어
GitHub 소스 압축본을 받고 검증을 건너뛰었다고 출력한다. 체크섬은 깨지거나 바뀐 내려받기를 막을 뿐, 저장소 자체가 털린 경우는 막지 못한다
(둘 다 GitHub 에서 온다).

`install.sh` 는 복사한 스킬 안의 `${CLAUDE_PLUGIN_ROOT}/hooks/` 경로를 훅 설치 폴더(`~/.claude/hooks/patrick-work-harness/`)로 바꿔 쓴다.
Claude Code 는 이 변수를 플러그인 스킬에서만 채우고, 프로젝트에 복사한 스킬에서는 빈 문자열이라 Gate D 사실 블록·Gate E 검토 카드·
세션 원장 명령이 실패한다.

없앤 훅의 등록은 `~/.claude/settings.json` 과 대상 프로젝트의 `.claude/settings.json`·`settings.local.json` 에서 지운다(백업을 남긴다).
옛 이름에는 빈 스크립트를 두어, 다른 프로젝트에 남은 등록이 호출을 막지 않고 아무 일도 하지 않게 한다.

훅을 `~/.claude/settings.json` 이 아니라 프로젝트마다 등록해 쓰는 PC 에서는 다시 설치해도 그 배치를 지킨다. 훅 폴더가 이미 깔려 있고
`~/.claude/settings.json` 에 그 폴더의 훅이 하나도 없으면, 파일만 새것으로 바꾸고 등록은 건너뛴 뒤 화면에 알린다. 전역에도 등록하면 같은
훅이 두 번 돌기 때문이다. 이런 PC 에서는 나중 판에서 새로 생긴 훅이 저절로 걸리지 않는다 — 훅 폴더의 `hooks.json` 에서 그 항목을 옮겨
적되 `${CLAUDE_PLUGIN_ROOT}/hooks` 는 그 폴더의 절대경로로 바꾼다(플러그인이 아니면 그 변수는 비어 있다).
전역 등록으로 바꾸려면 프로젝트의 등록을 먼저 지우고 `install.sh --wire-global` 을 돌린다.

이런 PC 에서는 먼저 미리보기로 확인한다. `install.sh` 는 훅 폴더의 표식 파일 `.harness-owned` 로 이미 깔린 PC 인지 안다. 훅을 손으로 복사해
둔 PC 에는 이 표식이 없어서, 첫 설치가 전역에도 등록한다.

`install.sh --target <프로젝트>` 는 끝에서 그 프로젝트의 두 번 도는 훅(두 곳에 다른 글로 등록된 것), 어디에도 등록되지 않은 훅, 스크립트가
이 PC 에 없는 등록을 알린다. `/harness-update` 도 같은 목록을 보인다. 이 때문에 설정을 고치지는 않는다 — 어느 쪽을 지우면 무엇이
달라지는지만 적는다.

```bash
curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --target ~ --no-skills --dry-run
```

- 「전역 등록 건너뜀」이 나오면 같은 명령을 `--dry-run` 없이 돌린다.
- 「훅 등록 예정」이 나오면 표식이 없는 것이다. Claude Code 를 닫고 `--dry-run` 없이 돌린 뒤, 화면에 나온 백업(`~/.claude/settings.json.bak-<시각>`)을
  `~/.claude/settings.json` 에 덮어 되돌린다. 백업이 안 나왔으면 원래 전역 설정이 없던 것이니, 새로 생긴 `~/.claude/settings.json` 을 지운다.
  한 번만 하면 된다 — 그 설치가 표식을 남겨 다음부터는 전역 등록을 건너뛴다.

설치 후 생성되는 파일:

```
your-project/
└── .claude/
    └── skills/          ← 슬래시 커맨드 10종
        ├── gate-a/
        ├── gate-b/
        ├── ...
        └── harness-update/
~/.claude/
└── hooks/
    └── patrick-work-harness/   ← 훅 파일과 공용 모듈
        ├── master-plan-stale-guard.py
        ├── gate-e-sync-guard.py
        └── ...
```

#### 방법 2 — /init 스킬로 초기화 (이미 설치된 경우)

기존 프로젝트에 HARNESS zone을 추가할 때:

```
/init
```

`CLAUDE.md` sentinel 2구역·`SESSION_INDEX.md`·`CURRENT_SESSION.md` stub 을 일괄 생성합니다. 훅은 플러그인이나 `install.sh` 가 걸고, `/init` 은 손으로 복사한 원본 설치에서만 프로젝트에 훅을 겁니다.

#### 방법 3 — 수동 설치

```bash
git clone https://github.com/park-jongbeom/patrick-work-harness.git
cd patrick-work-harness

./install.sh --source "$PWD" --target /your-project
```

릴리스 대신 내려받은 사본으로 설치한다. 스킬은 프로젝트에, 훅은 `~/.claude/hooks/patrick-work-harness/` 에 들어가고
`~/.claude/settings.json` 에 배선된다.

---

### 사용법

#### 세션 시작 — Gate A (계획)

새 작업을 시작할 때:

```
/gate-a
```

Claude Code가 자동으로 `00_MASTER_PLAN.md`·`SESSION_INDEX.md`·`CURRENT_SESSION.md`를 읽고 변경 계획을 수립합니다.  
**Gate A 는 코드를 바꾸기 전에 멈추고 사용자 승인을 기다리라고 Claude 에게 지시합니다** — 절차이며, 이른 편집을 막는 훅은
없습니다(위 설계 원칙 참고). 결과가 달라지는 길이 둘 이상이고 정해진 것이 없으면, 계획을 쓰기 전에 어느 길로 갈지 먼저 묻습니다. 어떤 작업인지 말하지 않았으면
지금 시작할 수 있는 작업을 골라 계획하고, 승인을 요청할 때 다른 후보를 함께 보입니다. 같은 응답에서
Gate B 가 계획을 검증하고(닿는 작업 영역·그 영역이 켜는 점검 항목·필요할 때 새 문맥 검토) 승인을 요청합니다.

승인 방법:
```
Gate A 승인
```
또는
```
계획대로 구현
```

#### Gate C → D → E (구현·검증·기록)

```
/gate-c   ← 구현 (Gate A 계획 그대로) — 승인하면 시작하고 Gate D 로 스스로 이어 간다
/gate-d   ← 검증 (시험 실행·실패 분류) 뒤 확인을 기다린다
/gate-e   ← 기록 (WORKLOG + archive) 뒤 문서 정리와 로컬 커밋까지
```

「Gate E 진행」 한 마디로 회차를 마무리합니다. Gate E 가 기록한 뒤 `/commit-up` 을 부릅니다. 세션 문서가 임계값을 넘었으면 정리하고,
`/audit` 은 차례가 됐을 때만 돌리며(건너뛰면 건너뛰었다고 적습니다), 작업과 기록을 경로를 지정해 따로 커밋하고, 담지 않은
파일을 보고합니다. 푸시는 하지 않습니다 — 올리기까지 한 번에 시키려면 「Gate E 진행하고 올려라」라고 합니다.

이런 때에는 커밋 앞에서 멈춥니다: 「C~E 일괄」·「D~E 일괄」의 끝(Gate D 결과를 아직 보지 않았습니다), 검토 카드에 「지적」으로 답했거나
Gate D 기록이 없을 때, 차례가 된 `/audit` 이 FAIL 로 끝났을 때, 「Gate E 만」·「커밋은 하지 마라」라고 했을 때, 프로젝트의 `CLAUDE.md` 가 커밋은 시킬 때만 하라고 할 때. 그때는
「커밋하고 정리해라」 한 마디(또는 `/commit-up`)로 이어 갑니다. (목표 Phase 반복은 자기 차례로 커밋하고, 시각을 정해 맡긴 작업은 맡긴 말이
로컬 커밋을 포함합니다.)

**모든 작업은 A→B→C→D→E 를 따릅니다.** Gate D 는 시험을 계획·실행하고 실패를 분류하는 단계이며,
Gate C 가 남긴 `## Verification Checklist` 표식을 채우는 곳입니다 — 선택적인 리팩터 단계가 아닙니다.
(2026-09-24 이전 이 문서는 단순 작업에 A→B→C→E 를 안내했는데, 그 경로는 **시험을 돌리는 유일한
게이트를 건너뜁니다.**)

#### 외부 스킬 연결 (보조 스킬)

Anthropic·Vercel·Supabase·Sentry 등이 공개한 스킬을 Gate 안에서 쓸 수 있습니다. 스킬을 설치해 두면 Gate B 가 계획이 닿는
영역에 맞는 것을 한 줄로 적고(`보조 스킬 — web-design-guidelines(Gate D W5)`), 그때가 되면 Gate C 나 Gate D 가 부릅니다.
설치한 것이 없으면 아무것도 나오지 않습니다. 스킬의 지시가 Gate 규칙과 다르면 Gate 규칙을 따릅니다. 목록·출처·설치 명령과,
인기 있지만 잇지 않은 스킬의 이유는 [`skills/gate-b/COMPANIONS.md`](skills/gate-b/COMPANIONS.md) 에 있습니다. 자기 스킬을
쓰려면 `.claude/harness-answers.yml` 에 `companion_skills:` 를 적습니다.

고르는 일은 `/project-tools` 가 합니다. 옵시디언 볼트에 쓰는 도구를 적은 표가 있으면 — 머리에 `id` · `종류` · `상태` · `확인`(`skill:이름` 이나 `command:이름`)
칸이 있고, `무엇` · `출처` · `판` 칸도 읽습니다 — 그것까지 보고 이 프로젝트에 맞는 것과 설치돼 있는데 한 번도 불리지 않는 것을 보여 줍니다. 승인한 것은
프로젝트 파일에 적혀, 작업마다 「기록해 둔 도구를 확인해라」라고 다시 말하지 않아도 됩니다.

#### 연속 작업 — 시각을 정해 맡기기

시각과 「계속」 또는 「멈추지 말고」를 한 문장에 씁니다: 「내일 오전 10시까지 멈추지 말고 계속 진행해라」. Claude 가 `CURRENT_SESSION.md` 머리에 끝
시각을 적고, 그때까지 다음 작업의 계획 → 검증 → 로컬 커밋을 되풀이합니다. 승인을 기다리거나 묻지 않습니다. 남은 일이 모두 사람을 기다리면 먼저
끝내고, 끝에 한 번 보고합니다. 따로 켤 설정은 없습니다.

- **「모두 승인」에 드는 것**: 계획, 방향 고르기, 로컬 커밋, 이 프로젝트가 전에 push 하거나 배포한 적 있는 같은 곳으로의 push 와 배포.
- **들지 않는 것** — 문장에 콕 집어 적지 않으면 하지 않고 「남긴 일」에 적습니다: 운영 데이터의 삭제와 변환, 돈이 드는 일, 사람에게 가는 메시지,
  비밀값 · 계정 · 권한, 처음 가는 곳으로의 push · 배포 · 공개.
- 모델에게 주는 규칙이지 막는 장치가 아닙니다. 검증을 통과하지 못한 코드는 커밋하지 않고 이름을 붙인 `git stash` 로 치워 둡니다. 비밀값이 든
  파일은 어떤 승인이 있어도 커밋하거나 push 하지 않습니다.
- 「멈춰」라고 하면 끝납니다. 내 설정이 띄우는 권한 확인 창(예: `git push` 의 `ask`)은 그대로 기다립니다. 세션 원장에는 「연속」으로 남습니다. 접속이
  끊긴 대화는 그대로 멈춥니다.
- 범위 가드와 검토 카드를 지키고 싶으면 아래 「자율 레인 승인: Phase N 까지」를 씁니다.

#### 자율 레인 (선택)

1. `.claude/harness-answers.yml` 의 `autonomous_lane:` 아래 `enabled: true` 로 바꾸고 **커밋**한다 — 레인은 계획의 기준 커밋에
   있는 설정을 읽으므로 세션이 스스로 켤 수 없다. 카드 원장이 `archive_path` 에 쌓이므로 그 값이 있어야 한다.
2. 평소처럼 `/gate-a`. 계획의 `### 레인 판정` 이 자율이면 한 사이클은 「자율 레인 승인」, 반복은 「자율 레인 승인: Phase N 까지」로
   답한다(계획 문서가 `plan_tier: "1"` 이어야 하고, 사이클 수 상한은 `max_cycles`, 기본 10). 「Gate A 승인」은 검토 레인이다.
   반복 중 아무 글이나 치면 반복이 끝난다.
3. 한 사이클이면 Gate E 에서 검토 카드가 나온다 — 스크립트가 다시 돌린 수락 명령 결과, diff 수치, 범위 판정, 깃발. 「카드 승인」
   또는 「지적: 심각|경미 — …」로 답한다. 반복이면 사이클마다 채운 완료 기준을 체크하고 카드를 만들고 로컬 커밋한 뒤
   `lane_card.py next` 로 이어 갈지 정한다. 멈추면(목표 도달·상한·막힘) 카드를 한꺼번에 보여 주고, 「모두 승인」 또는
   「{세션 ID} 지적: 심각|경미 — …」로 답한다. 설치된 훅 폴더의 `lane_card.py pending` 이 판정 없는 카드를 보여 준다.
4. 반복은 커밋만 하고 푸시하지 않는다. 푸시 전에 늘 묻게 하려면 `.claude/settings.json` 에
   `"permissions": {"ask": ["Bash(git push:*)"]}` 를 넣는다.

#### 하네스 사용 측정

`python3 hooks/harness_report.py` 는 Claude Code 대화 기록(`~/.claude/projects`)을 읽어 보고서를 만든다. 세션마다 어느
하네스 사본이 돌았는지(플러그인·`install.sh`·원본 사본), 쓰인 모델, Gate 순서, 가드별 발동·묻기·거부·차단·알림 수와
확인 창에 사용자가 허용했는지 거부했는지, 한 세션 안에서 반복된 경고, Gate B 회차가 어떻게 끝났는지(계획 검증 회차와 검증이 계획을 바꿨는지, 옛 회차는 알림·「진행」으로 확인·답하거나 계획 변경·일부 답 뒤
스킵·스킵·답 없음)를 센다. 문맥도 센다 — 압축(자동·수동), Gate A 를 부를 때 이미 실려 있던 문맥, 압축까지의 하네스 스킬
본문 몫, 문맥을 채운 것(도구별 결과·스킬 본문·사용자 입력·모델 출력, 이미지는 따로), 하네스 스킬이 다시 실린 방식(직접
입력·인자 유무·겹친 적재), Gate A 승인 전이나 Gate 회차 밖에서 한 코드 편집. 이 저장소에서 돌리면 `DECISION_LOG.md` 의
대기 예측이 확인 시점까지 얼마나 왔는지도 보여 준다. 보고서 맨 위 「주간 추이」는 Gate 가 있는 세션을 주 단위로 묶어
회차당 응답·가드 차단·재발·사람 지적·압축을 직전 4주와 비교하고, 크게 뛴 주는 모델·Claude Code 변화 알림으로 화면에도
찍는다(주 모델이 바뀐 주면 그 모델 이름부터 말한다) — 하네스가 실수를 걸러 내면 사람은 모델이 바뀐 것을 못 느끼고 그 대가만 늘기 때문이다. 읽기만 하고, 결과에 프로젝트
이름과 대화 조각이 들어가므로 저장소 밖(`~/.claude/harness-reports/<날짜>/`)에 쓴다. 대화 기록은 `cleanupPeriodDays` 를 늘리지 않으면 30일 뒤 지워진다
(`/init` 6-b 단계).

작업이 다른 컴퓨터에서 돌면 그쪽에서 `/harness-feedback` 로 SSH 주소를 한 번 넣는다. 그 뒤 응답 종료 훅이 조건이 찰 때
세션 행을 보내고, 이쪽의 `python3 hooks/harness-feedback-sync.py receive` 가 받은 파일 전부로 보고서를 만들어 대화 기록
없이 이 저장소의 `DECISION_LOG.md` 예측과 맞댄다. 보고서 폴더를 손으로 복사해 `python3 hooks/harness_report.py
--sessions <복사한 폴더>/sessions.jsonl` 로 돌리는 방법도 그대로 된다. 훅은 걸린 프로젝트만이 아니라 그 컴퓨터의 모든
프로젝트 기록을 읽는다 — 밖으로 나가면 안 되는 프로젝트는 제외 목록에 넣는다(`harness-feedback-sync.py exclude '<패턴>'`).

#### 방향성 점검 — /audit

3세션마다 또는 체인 전환 시:

```
/audit
```

우선순위 정합·Gate 프로세스·문서 동기화 등 10항목을 점검하고 WARN/FAIL을 리포트합니다.

#### 하네스 업그레이드 — /harness-update

```
/harness-update
```

현재 `_engine_version`과 최신 버전을 비교해 CHANGELOG를 보여주고, 승인을 한 번 받아 12 axis를 일괄 갱신하고 바뀐 파일을 로컬에 커밋합니다(push 는 하지 않음, 커밋이 싫으면 승인에 「커밋 없이」를 덧붙임). 프로젝트가 직접 쓴 README·`CLAUDE.md` 의 옛 Gate 설명도 함께 고칩니다. 스킬은 프로젝트마다 사본이라 먼저 새 판으로 바꿉니다 — 훅만 새 판이고 스킬이 옛 판이면 대시보드 맨 윗줄에 「이 프로젝트의 스킬은 옛 판」이라고 나옵니다.

```
/harness-update --check   ← 파일 변경 없이 체크리스트만 확인
```

---

### 업데이트 이력

버전 이력은 [`CHANGELOG.md`](CHANGELOG.md)와 [GitHub Releases](https://github.com/park-jongbeom/patrick-work-harness/releases)에 있습니다(둘 다 커밋 이력 기반). README 비대화 방지를 위해 **여기에 중복 기재하지 않습니다**.

---

### 라이선스

MIT

