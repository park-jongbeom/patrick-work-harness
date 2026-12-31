---
name: harness-update
description: "Upgrade an existing harness-initialized repo to the latest engine release. Shows what changed (CHANGELOG), checks what needs applying (checklist), then applies on approval. Use on '/harness-update', 'harness upgrade', '하네스 업데이트', or when _engine_version is behind the latest release."
---

# /harness-update Skill — Harness Full Upgrade

> Implements the full harness upgrade path: version check → CHANGELOG → checklist → one approval → apply and commit.
> Analogous to `npm update` / `brew upgrade` — upgrades the entire installed harness, not just `CLAUDE.md`.
> Prerequisite: `/init` has been run (`.claude/harness-answers.yml` exists).

## When to Use

- After a new harness release is available (patrick-work-harness tag bump)
- When the dashboard, hook wiring or session stubs are missing on an existing init'd repo
- To verify whether a repo is fully up to date without applying changes (`--check` mode)

## Invocation Modes

| Mode | How to invoke | Effect |
|------|---------------|--------|
| **Default (upgrade)** | `/harness-update` | Steps 1→7 — check, report, await one approval, apply, commit locally |
| **Check only** | `/harness-update --check` | Steps 1→3 only — report without writing |

---

## Step 1 — Read provenance and resolve engine version

Read `.claude/harness-answers.yml` in the **current working repo** (the repo Claude Code is opened in):
- `_engine_version`: version at last `/init` or `/harness-update` run
- `session_docs`: bool — whether session stubs (SESSION_INDEX / CURRENT_SESSION) are expected
- `plan_tier`: `"1"` or `"2"` — read only, never re-prompted here (changing tiers is a manual, explicit action, not an upgrade concern). **Field absent** (repo initialized before this field existed) → treat as `plan_tier: "2"`, not an error and not a reason to halt.

Resolve the latest engine version via this priority order:

1. `${CLAUDE_PLUGIN_ROOT}/plugin.json` → `version` (plugin-install topology)
2. Local patrick-work-harness clone: search for `plugin.json` under common paths
   (`<로컬 하네스 체크아웃>/plugin.json`, `~/.claude/plugins/*/plugin.json`)
3. If neither is found: halt with "Cannot resolve engine version — ensure CLAUDE_PLUGIN_ROOT is set or patrick-work-harness is cloned locally."

### Step 1-b — Cross-check the provenance field against what is actually installed

🔴 **The `_engine_version` field can be wrong.** It is written by `/init` and `/harness-update`, and
until 2026-09-24 `install.sh` did not touch it at all — so a repo installed via the script kept the
old value while the hooks on disk were newer (real case: field `1.3.4`, hooks v1.4.1). Judging from
the field alone then tells the user to re-install what is already installed.

Before applying the comparison table below, read the **install marker** and compare:

```bash
# Written by install.sh since v1.4.2 (HARNESS-INSTALL-PROVENANCE-2)
grep '^version:' ~/.claude/hooks/patrick-work-harness/.harness-owned | cut -d' ' -f2
```

| Marker vs field | Action |
|---|---|
| Marker **absent** (pre-v1.4.2 install, or hooks not installed) | Proceed with the field alone, and say so in the output: 「설치 표식이 없어 provenance 필드만으로 판정합니다」 |
| Marker **== field** | Field is trustworthy → proceed to the table below |
| Marker **above the field**, and the project holds skill copies (`.claude/skills/gate-a/SKILL.md`) | The project is behind: hooks are one set per PC, skills are copied into each project, and someone updated the PC from another one. **Keep the field** (raising it first would call old skills current), take the marker as `latest`, go to Step 2 — Axis K brings the copies up |
| Marker **!= field**, any other case | 🔴 **Report both and treat the marker as authoritative for what is on disk**: 「설치본은 {marker} 인데 provenance 필드는 {field} 입니다 — 필드를 {marker} 로 맞춘 뒤 진행합니다」. Fix the field first, then re-evaluate |

> **Why the marker wins**: the field records *what a skill last claimed*; the marker records *what the
> installer actually wrote*. When they disagree, the files on disk are the ground truth.

| Comparison | Action |
|------------|--------|
| `_engine_version == latest` | Output "✅ 이미 최신 버전 ({ver}) — 체크리스트만 실행합니다." then jump to Step 3 (checklist only, no zone rewrite) |
| `_engine_version < latest` | Proceed to Step 2 |
| `_engine_version > latest` | Halt: "⚠️ provenance가 설치 버전보다 높습니다 — 수동 확인 필요." |

---

## Step 2 — Display CHANGELOG

Read `CHANGELOG.md` from the engine source (same directory as `plugin.json` resolved in Step 1).

Extract all version sections **newer than `_engine_version`** (sections between `## [X.Y.Z]` headers where X.Y.Z > _engine_version, semver order).

Output format:
```
── 변경 내역 ({_engine_version} → {latest}) ──────────
  ## [1.0.1] - 2026-06-26
    Added: /harness-update 스킬 (버전 확인→체크리스트→승인→일괄 갱신)
  ...
──────────────────────────────────────────────────────
```

If `CHANGELOG.md` is absent or the section is empty, output "변경 내역 없음 (CHANGELOG 미존재)" and continue.

---

## Step 3 — Checklist: what needs applying

The project holds skill copies older than `latest` (Axis K) → first read that release's own version of this skill and use its checklist, or an axis it added needs a second approval after K:
`https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/v{latest}/skills/harness-update/SKILL.md` (no network → `git -C <clone> show v{latest}:skills/harness-update/SKILL.md`).

Inspect the current repo state across 12 axes (A–L). Mark each ✅ (ok) or ❌ (needs update):

| # | Axis | Check | Needs update condition |
|---|------|-------|------------------------|
| A | **HARNESS zone** | `CLAUDE.md` contains `<!-- HARNESS:START v{latest} -->` and the zone's `Chat replies =` line matches `reply_language` in `harness-answers.yml` | Version tag differs from `latest`, or the language line differs — the user switched `reply_language`. No `HARNESS:START` line at all → ➖, not ❌: Axis L covers that file |
| B | **Hook wiring** | Plugin or `install.sh` install (`${CLAUDE_PLUGIN_ROOT}/hooks/session-dashboard-sync.py` exists): the project's `.claude/settings.json` has no entry containing `${CLAUDE_PLUGIN_ROOT}`. Source copy: the Stop array has `session-dashboard-sync.py` (first), `gate-e-sync-guard.py`, `error-topics-guard.py` with absolute paths (`error-topics-guard.py` optional when `harness-answers.yml` has neither `code_repos` nor `error_topics_path`) | A `${CLAUDE_PLUGIN_ROOT}` entry exists in the project settings, a source copy is missing a required guard, or `.claude/settings.json` or `.claude/settings.local.json` wires a retired hook (listed below) |
| C | **session-dashboard.html** | File exists at repo root, and git tracks it or ignores it (`git ls-files session-dashboard.html`, `git check-ignore session-dashboard.html`) | Absent, or neither tracked nor ignored — the hook redraws it, so it stays in every `git status` |
| D | **Session stubs** | `${SESSION_INDEX_FILE}` and `${CURRENT_SESSION_FILE}` exist at repo root, and the header of `${CURRENT_SESSION_FILE}` has a `> **세션 ID**:` line | Either absent AND `session_docs: true` in harness-answers.yml, or the line is missing (an ID in a table cell does not count) — every guard then passes in silence and the ledger rows have no name |
| E | **Layer 2 docs status** | No `DOC_INDEX.md`, or every Layer 2 row in it shows `Skeleton` or better (not `Pending`) | `DOC_INDEX.md` exists and a Layer 2 row still shows `Pending` — no `DOC_INDEX.md` means the project chose `--docs=minimal/none`, which is ✅ |
| F | **Lesson store** | `harness-answers.yml` sets `error_topics_path` or `code_repos`, and that folder has `README.md` (`/init` Step 4-b) | Neither field set, or the folder is absent — the Gate A lesson lookup and `error-topics-guard.py` then find nothing and stay silent |
| G | **Autonomous-lane setting** | `harness-answers.yml` has an `autonomous_lane:` block | Block absent — every plan then takes the review lane, which is safe but leaves the setting invisible |
| H | **Vault reference setting** | `harness-answers.yml` has a `vault_ref:` block, and neither `.claude/settings.json` nor `.claude/settings.local.json` has a `SessionStart` entry running a `vault-context.py` outside the harness hooks folder | Block absent, or such an entry exists — an earlier per-project copy of the excerpt hook; next to the harness hook it puts the excerpt in twice — or the block lacks a key from the Axis H added-keys list (neither the key nor its `# key:` comment line) |
| I | **Verify areas setting** | `harness-answers.yml` has a `verify_areas:` block | Block absent — Gate B then recognises only docs·db·deploy·native mobile folders and lists the rest as 미분류 |
| J | **Retired skills** | Neither `.claude/skills/` nor `~/.claude/skills/` holds a harness copy of a retired skill (Axis J list) | One is there — `install.sh` never deletes a skill, so the old copy keeps loading and answers requests meant for the current ones |
| K | **Project skill copies** (apply first) | No `.claude/skills/gate-a/SKILL.md` (a plugin install), or `_engine_version` as first read in Step 1 equals `latest` | The copies are from an older release — every Gate in this project still follows it, whatever version the hooks are |
| L | **The project's own Gate text** | Outside the HARNESS zone, no line of the project's rule files and guides contradicts the Gate table in `/init` Step 4 (Axis L command) | A line still describes an older flow — approval before Gate B, Gate B as a comprehension check or a notice, a wait for the user after Gate C |

Then count where each harness hook is registered, from the repo root:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/hooks/hook_wiring.py"
```

No script there (a source copy) → that copy's `hooks/hook_wiring.py`, else `~/.claude/hooks/patrick-work-harness/hook_wiring.py`; in none of them → output "훅 등록은 점검하지 못했다 (hook_wiring.py 없음)" and go on.

Put its lines under the table as they are — with every row ✅ and in `--check` mode too. They are a notice, not a ❌: leave them out of the Step 4 count and change nothing for them in Step 5. When a row above already marks the same entry ❌ (B: a missing Stop guard or a `${CLAUDE_PLUGIN_ROOT}` entry, H: a per-project `vault-context.py`), that row decides. If the user then says which side to remove, edit only that settings file.

Output the checklist table with ✅/❌ per row, then:
- If all ✅: "모든 항목 최신 상태 — 갱신 불필요합니다."
- If `--check` mode: stop here (no file writes).
- If ≥1 ❌: list the items needing update and proceed to Step 4.

---

## Step 4 — Await user approval

Output:
```
위 {N}항목을 적용하고, 바뀐 파일을 이 저장소에 로컬 커밋하겠습니다 (push 하지 않음).
「harness-update 승인」으로 응답하면 실행합니다. 뺄 항목은 번호로, 커밋을 빼려면 「커밋 없이」라고 덧붙여 주세요.
```

Everything this run will change belongs in this one approval, with the old and new wording of each line — a leftover named only in the closing report costs the user another request and another commit.

**STOP — await user response before any file writes.**

Recognized approval phrases: 「harness-update 승인」「승인」「적용」「진행」.
An approval that leaves items out → apply the rest. On any other response, abort with "갱신을 취소했습니다."

---

## Step 5 — Apply updates (checklist-driven, conditional per axis)

Execute only the axes marked ❌ in Step 3. Axes already ✅ are skipped silently. K goes first: the other axes use the templates it brings.
Before the first write keep the output of `git status --short` — Step 7 needs to know what was already changed.

### Axis K — Project skill copies

1. `git status --short .claude/skills` shows a change → stop and ask; the next step overwrites the harness skills. A committed local
   edit to a harness skill is overwritten too: list it in the Step 4 approval (`git log --oneline -- .claude/skills`), git keeps the old text.
2. Run the installer of that release, skills only. Hooks are shared by every project on this PC, so leave them out:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/v{latest}/install.sh | bash -s -- --version v{latest} --target "$PWD" --no-hooks
   ```
   No network → a local clone checked out at that tag: `<clone>/install.sh --source <clone> --target "$PWD" --no-hooks`.
   A release newer than `latest` exists → say so. Moving to it means running the installer without `--no-hooks`, which changes the hooks of every project; the user decides.
3. `git diff --stat -- .claude/skills` must list files (`git status --short` shows the new files a release added). Then go on with the axes of the new `.claude/skills/harness-update/SKILL.md`, already read in Step 3.

### Axis A — HARNESS zone reconcile

Reconcile the HARNESS zone:
- Locate `<!-- HARNESS:START` … `<!-- HARNESS:END -->` sentinels in `CLAUDE.md`
- If the zone holds a `## Build · Test` section (an older `/init` put it there), move it verbatim to right below `<!-- PROJECT-OWNED below -->` first. Those are the project's own commands, and Gate D copies them
- Overwrite the zone wholesale with the current engine template, substituting `project_repo` and `reply_language` from `harness-answers.yml` (how `reply_language` renders → `/init` Step 4 zone rules)
- `reply_language` absent → render `ko` and append `reply_language: "ko"   # ko | en — chat replies only` to `harness-answers.yml`, so the setting is visible
- Update version tag to `<!-- HARNESS:START v{latest} -->`
- Everything after `<!-- PROJECT-OWNED below -->` is never touched

If sentinels are absent: the project wrote its own `CLAUDE.md`. Do not add a zone and do not send the user to `/init` (it is for new repos); say 「HARNESS 구역 없음 — L 로 확인」 and let Axis L correct the lines that contradict the current flow.

### Axis B — Hook wiring (check, then fix)

Same three checks as `/init` Step 6 — a script on disk alone does not mean the guards are wired:

```bash
ls "${CLAUDE_PLUGIN_ROOT}/hooks/session-dashboard-sync.py"
ls "${CLAUDE_PLUGIN_ROOT}/hooks/../skills/init/SKILL.md"
grep -h "session-dashboard-sync.py" ~/.claude/settings.json .claude/settings.json .claude/settings.local.json 2>/dev/null | grep -vc 'CLAUDE_PLUGIN_ROOT'
```

- **The second `ls` finds the file (the plugin), or the count is 1 or more (the guards are wired).** In the project's
  `.claude/settings.json`, **remove** every hook entry whose command contains `${CLAUDE_PLUGIN_ROOT}` — an earlier `/init` added them,
  and Claude Code refuses that variable in `settings.json`, so they never ran and logged a failed hook at every response. List the
  entries you will remove in the Step 4 approval. Leave every other entry untouched.
- **Otherwise nothing wires them** (a source copy, or scripts left unregistered by `install.sh --no-hooks` or a hand copy). Make sure
  the 3 Stop guards are wired with the **absolute path** of the folder that holds the scripts — the one `ls` found, else that copy's
  `hooks/` folder (`/init` Step 6 JSON shape), `session-dashboard-sync.py` first; prepend only the missing ones and keep existing
  entries.

- **In both cases**, remove every hook entry in the project's `.claude/settings.json` and `.claude/settings.local.json` whose script is a retired hook —
  `comprehension-ledger-stale-guard.py`, `comprehension-pending-guard.py`, `claude-gate-guard.py` or `skill-usage-auto.py` — and list them in the Step 4 approval. Leave every other
  entry untouched.
- **Hook files stay — this skill never deletes one.** If the user wants a hook's files gone (a retired hook, an earlier per-project copy), give
  the order: take its settings entry out first, then delete the files from a new session, once no Claude Code session opened before that
  settings change is still running in the repo. A missing PreToolUse script blocks every tool call, and an older session may still call it — a
  project that deleted the files first had every Bash and Edit call blocked.

Never write `${CLAUDE_PLUGIN_ROOT}` into a settings file.

### Axis C — Generate session-dashboard.html

Run the sync script once manually:
```bash
CLAUDE_PROJECT_DIR=<repo root> python3 "${CLAUDE_PLUGIN_ROOT}/hooks/session-dashboard-sync.py"
```

If `CLAUDE_PLUGIN_ROOT` is unavailable (a source copy), use that copy's `hooks/` folder — the absolute path already wired in `.claude/settings.json`:
```bash
CLAUDE_PROJECT_DIR=<repo root> python3 <source copy>/hooks/session-dashboard-sync.py
```

Confirm `session-dashboard.html` exists at the repo root after execution.

Neither tracked nor ignored → add `/session-dashboard.html` to the root `.gitignore`. Tracked → leave it; that project chose to commit it.

### Axis D — Create session stubs

The file exists without a `> **세션 ID**:` line → add it above `> **현재 상태**:` with the ID the document already gives (its table, else `(미정 — /gate-a로 시작)`); change nothing else in it.

Create stubs only when `session_docs: true` in `harness-answers.yml` AND stub(s) are absent.

Create missing stubs using the same templates as `/init` Step 5:

**${SESSION_INDEX_FILE}** stub:
```markdown
---
project: "{project_repo}"
last_updated: "{YYYY-MM-DD}"
gate: "신규 — 다음 작업 시 /gate-a로 시작"
sessions_since_audit: 0
last_audit_date: ""
priority_note: ""
next_action: "새 작업 시 /gate-a로 시작."
---

# 세션 인덱스

| 세션 ID | 제목 | 저장소 | 상태 |
|---------|------|--------|------|
```

**${CURRENT_SESSION_FILE}** stub:
```markdown
# 현재 세션 상태

> **세션 ID**: (미정 — /gate-a로 시작)
> **현재 상태**: 신규
> **직전 세션**: —

> **세션 주제**: harness-update 백필 적용 완료 — 다음 작업 시 /gate-a로 시작
```

After writing, verify both files exist (`ls` check). If either is absent after write, retry once.

### Axis E — Layer 2 document skeletons

For each `Pending` row in `DOC_INDEX.md`, create that file's skeleton as `/init` Step 9 does and set the row to `Skeleton`. Do not create documents the index does not list.

### Axis F — Lesson store

Ask the user where Gate E should record lessons (default `error_topics_path: "docs/rules/error_topics"`; a multi-repo workspace may list `code_repos` instead), write the field into `harness-answers.yml`, then create the folder `README.md` with the `/init` Step 4-b template. For `code_repos`, create files inside sibling repositories only after the user confirms those paths. Existing entries are never rewritten.

### Axis G — Autonomous-lane setting

Append the `/init` Step 3 `autonomous_lane:` block with `enabled: false`. Do not turn it on here — say that the user can set
`enabled: true` and commit the file to opt in (`gate-a/SKILL.md §0-Lane`), and that the lane also needs `archive_path` for the card
ledger. The lane guard itself arrives with the plugin update; a user who installed with `install.sh` must re-run it to wire the guard.
On a PC that wires hooks per project `install.sh` leaves the wiring alone: copy the `lane-scope-guard.py` entries from `${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` into this project's settings, writing each command as `python3 "<absolute hooks folder>/lane-scope-guard.py"`, even when Axis B counts the hooks as wired.

### Axis H — Vault reference setting

- Block absent and no earlier copy → append the `/init` Step 3 `vault_ref:` block with `enabled: false`, and say how to turn it on
  (`/init` Step 2 `vault_ref` row).
- An earlier per-project copy is wired → read that hook's constants (vault path, notes, section heads, daily sub-heading or tag) and
  propose the equivalent `vault_ref:` block with `enabled: true`, plus removing that `SessionStart` entry. Put the copy's values and the
  proposed block side by side in the Step 4 approval. Leave the copy's files in place — the user decides whether to delete them.
- Block present → for each added key below that the block lacks (neither `key:` nor `# key:` line): block on → in the Step 4
  approval show the key with its `/init` Step 3 template comment and ask for the value; an answer → append the key line at the end of the block, blank →
  append the template's commented line. Block off → append the commented line, no question. Never change a key already there.

  | Added key | Since | Ask |
  |---|---|---|
  | `archive_note` | v1.35.0 | the vault-relative note (with `.md`) where old open items moved out of the dailies are kept — not under `90 Private` |
  | `daily_tag` | asked since v2.16.0 | skip a block without a `daily_head:` line: the tag that marks this project's lines in the dailies — used when a daily lacks the heading |
- `tools_note` is not asked: `/project-tools` finds the tool table by itself. In the report say once that `/project-tools` connects the user's recorded
  tools to this project's Gates, unless `companion_skills:` or a 「이 프로젝트의 도구」 section is already there.
- When the block ends up on, follow `/init` 6-c steps 1 and 3 (read access for the vault folder, check the header).

### Axis I — Verify areas setting

- Block absent → scan the repo as `/init` Step 1 does and propose a `verify_areas:` block (`/init` Step 2 `verify_areas` row: area names,
  the scan signals, the folders) in the Step 4 approval. Append it with the `/init` Step 3 comment line above it. Never guess an area the
  scan did not show — the user adds it.
- Block present → leave it. A name outside the list shows as 「모르는 영역 이름」 when `gate_areas.py` runs; mention it in the approval.
- A `learning_path` key stays as it is — the comprehension ledger it pointed at is retired (the lane guard still treats the folder as a
  document folder), and removing it is the user's choice.

### Axis J — Retired skills

The harness dropped `error-log`, `doc-update`, `comprehend-gate` and `export-roles`. A project set up before that keeps the copies, and their
descriptions still match everyday requests — `doc-update` answers 「하네스 업데이트」, `comprehend-gate` answers the 「발동」 that Gate B prints today.

- Run `ls .claude/skills ~/.claude/skills` and `Read` the `SKILL.md` of each folder with one of those names. It is the harness copy when it
  speaks of the harness Gates, `CURRENT_SESSION` or `_engine_version`. The user's own skill under the same name stays — say so in the report.
  A folder with any other name is not this axis's business.
- Search the project's `CLAUDE.md`, `.claude/rules/` and `.claude/harness-answers.yml` for the names you will remove. A line that sends the
  reader to a removed skill goes into the approval with its new wording (`error-log` → Gate E records errors itself, `doc-update` →
  `/harness-update`, `comprehend-gate` → Gate B).
- List every folder and line in the Step 4 approval. Then: committed and unchanged in git → delete the folder, the history keeps it. Not in
  git, or changed since the last commit → move it to a `retired-skills/` folder beside that `skills/` folder and say where it went.

### Axis L — The project's own Gate text

Axis A rewrites only the zone. A Gate table the project wrote itself — in `README.md`, or in a `CLAUDE.md` without a zone — keeps telling readers the old flow.

```bash
git grep -nE 'Gate ?[A-E]\b|/gate-[a-e]|^\| *\**[A-E]\** *\|' -- CLAUDE.md AGENTS.md .claude/rules ':(glob)**/README*.md' ':(glob)**/CONTRIBUTING*.md'
```

- Compare each hit with the Gate table in `/init` Step 4, row by row, a table in another language or wording too: A's plan is approved after B has checked it, B checks the plan, C goes on to D, D waits for the user.
- Put each old line and its new wording, in that file's language, in the Step 4 approval. Change those lines only.
- A rule of the project's own about a Gate (which tests run where, an extra check) is not old flow → leave it. It cannot be followed together with the current flow → show it and ask.
- Session documents, plans, WORKLOG, archives and decision logs record what happened then → never touch them.

---

## Step 6 — Update `_engine_version`

Write `_engine_version: "{latest}"` back to `.claude/harness-answers.yml` — only when Axis K is ✅ or was applied. The field says which release this project's skills are; the user left K out → leave it.
All other fields remain unchanged.

---

## Step 7 — Commit locally

The Step 4 approval covers this commit. Skip it when the user said 「커밋 없이」 or this is not a git repository, and say so.

- Stage by explicit path: the files this run changed, plus what an earlier `install.sh` left uncommitted in `.claude/skills/` and `harness-answers.yml`. Never `git add -A`.
- A file that already held someone's other uncommitted change before Step 5 → leave it unstaged and name it in the report; the work it belongs to commits it.
- One commit in the project's message convention (default `chore(harness): {latest} 로 갱신`). Never push.
- Report the hash, the files left out and why, and what changes for the user from the next Gate A. The update is then finished: do not close by asking for another edit or commit.

---

## Verification Checklist (after /harness-update)

- [ ] C1: `harness-answers.yml` → `_engine_version` equals latest engine version
- [ ] C2: `CLAUDE.md` HARNESS zone version tag matches latest: `<!-- HARNESS:START v{latest} -->`, and its `Chat replies =` line matches `reply_language` — or `CLAUDE.md` has no zone
- [ ] C3: no settings file contains `${CLAUDE_PLUGIN_ROOT}`; a source copy has the 3 Stop guards with absolute paths, `session-dashboard-sync.py` first
- [ ] C4: `session-dashboard.html` exists at repo root and is tracked or ignored
- [ ] C5: Already-up-to-date repo exits cleanly at Step 1 with "✅ 이미 최신 버전"
- [ ] C6: `--check` mode produces no file writes (read-only confirmed by grep)
- [ ] C7: `harness-answers.yml` sets `error_topics_path` or `code_repos`, and the lesson store `README.md` exists
- [ ] C8: `harness-answers.yml` has a `vault_ref:` block with every Axis H added key (set or commented), and no project settings file wires a `vault-context.py` outside the harness hooks folder
- [ ] C9: `harness-answers.yml` has a `verify_areas:` block whose area names are all in the `/init` Step 2 list
- [ ] C10: no harness copy of an Axis J skill is left in `.claude/skills/` or `~/.claude/skills/`, and no project rule file sends the reader to one
- [ ] C11: with skill copies in the project, `git log -1 -- .claude/skills` or the working tree shows them changed by this run when Axis K was ❌
- [ ] C12: the Axis L command finds no line that contradicts the Gate table in `/init` Step 4
- [ ] C13: `git status --short` shows nothing this run changed, except the files named in the report

---

## Notes

- `/harness-update` is **explicit-invoke only** (D-4 decision). The SessionStart hook may detect version mismatch and *notify*, but reconciliation requires explicit invocation.
- Idempotent: re-running when already up to date exits cleanly at Step 1 or reports all-✅ at Step 3.
- **Relation to `/init`**: `/init` is for new repos. Never run it on an existing repo to apply updates.
