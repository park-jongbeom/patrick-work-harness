---
name: project-tools
description: "Picks the outside tools (skills, MCP servers, commands) that fit this project from the user's Obsidian tool register and the harness list, installs the approved ones and connects them so the Gates call them by themselves. Use on '/project-tools', '프로젝트 도구', '도구 설치', '옵시디언에 기록된 도구를 체크하고'."
---

# /project-tools — pick, install and connect tools for this project

> One run per project replaces asking for it before each task: what is chosen is written into the project's files, and Gate B, C and D
> read it there. Run it again when the register or the kind of work changes.

## Step 1. List

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/hooks/project_tools.py" "$PWD"
```

(A source copy: its own `hooks/` path.) It only reads. Propose nothing that it did not print — the rest of the register is vault-only scripts, settings,
rules and tools not built yet. No vault found → ask for the folder once and run again with `--vault '<folder>'`; the user has none → go on with the harness list.
Do not open the register note as well: every line you need is printed.

## Step 2. Match

Read what the project is: `CLAUDE.md` (project part), the stack in `.claude/harness-answers.yml`, the open work in the plan document, and the
top-level folders. Then judge every printed tool: **what work in this project calls for it** — name the file, folder or open task. No such work → 「맞지 않음」.

- 「설치됨」 without 「연결됨」 is the common case: the tool is on this PC and nothing in this project calls it. Connecting costs nothing to load.
- A project area that `verify_areas` does not declare hides its tools (screens in a backend project → no `web` line in Gate B). Say which line to add.
- An installed skill puts its description into every conversation on this PC. Install only what this project will use this month.
- 자리 업무 (documents, research) fits a project only when it has that work, not because it might.

## Step 3. Ask once

Show one table — `도구 | 이 프로젝트에서 쓸 일 | 할 일(설치 · 연결) | 언제 불리나` — then one line of the ones that do not fit, with the reason in a few words. Under
it, print each install command in full and the exact lines you will write to each file. Ask which to do, and wait. Nothing is installed or written before the answer.
Nothing to do → say so and stop.

## Step 4. Install (approved ones only)

| 꼴 | How |
|---|---|
| skill, in the harness list | the command in `../gate-b/COMPANIONS.md` §설치 with that row's repository, path and commit |
| skill, kept in the vault | a link: `ln -s '<vault>/<path>' ~/.claude/skills/<name>` |
| skill, from another repository | the same clone command with the source and commit in the 출처 · 판 cells. Before copying, read it for the three things at the end of COMPANIONS.md §설치 |
| MCP | `claude mcp add` with the address from 출처. `--scope local` when only this project uses it, `--scope user` when the register says every project |
| plugin · command | the command written in 출처. None written → do not make one up: say what is missing |

- No source, or no commit for a public repository → 「설치 못 함 — 출처·판이 적히지 않음」. Never install by name from a search or a skill directory: known skills have malicious copies.
- A folder of that name already exists → do not overwrite it. Show the difference and ask.
- Run the lister again: the tool must say 「설치됨」. It appears in a new conversation (skills: usually at once), so say that too.

## Step 5. Connect

1. **A skill with a time in the Gates** → `companion_skills` in `.claude/harness-answers.yml`, with when to call it: `"<name>(Gate C <what code>)"` before
   writing code, `"<name>(Gate D <row IDs>)"` for a check. A listed area **replaces** the built-in list, so copy in the skills the lister shows for that area
   under 「지금 Gate 가 부르는 것」. Already called → nothing to write.
2. **A missing area** → one line under `verify_areas`, folders ending in `/**`: `  web: ["web/src/**", "tests/web/**"]` (`"web/src"` matches nothing). Areas you do not
   declare keep the built-in paths, so declare only the missing one. Area names: backend, db, web, mobile, deploy, batch, cli, ai, docs.
3. **Everything else** (an MCP server, a command, a skill used before planning or for research) → a `## 이 프로젝트의 도구` section in `CLAUDE.md`,
   outside the HARNESS zone: one line per tool, `- \`<name>\` — <when to use it here>`, at most five lines. This file loads in every conversation.
4. Run the lister once more and show 「지금 Gate 가 부르는 것」 before and after. 「맞는 파일이 없는 선언」 for an area you wrote → fix the pattern.

## Never

- Edit or commit the vault. A row that is wrong or missing → tell the user the line to add.
- Remove a tool, or turn one off for other projects.
- Commit. The changed files go with the next commit the user asks for.

## Report

`도구 — 설치 a개 · 연결 b개 · 맞지 않음 c개 · 못 함 d개(<이유>)`, the files changed, and how to undo (delete the folder or link, `claude mcp remove <name>`, remove the lines).
