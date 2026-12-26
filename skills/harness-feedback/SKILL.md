---
name: harness-feedback
description: "Sends this PC's harness usage summary to the engine maintainer's server over SSH, and sets up the automatic sending. Use on '/harness-feedback', '사용 기록 보내', '하네스 기록 전송', '보고서 보내기', or when asked where the harness usage data goes."
effort: low
---

# /harness-feedback — send the usage summary to the engine server

> The engine is improved from evidence in real work, and that evidence lives only in this PC's transcripts, which Claude Code
> deletes after 30 days. This skill sets up and runs `harness-feedback-sync.py`, which sends a summary — never transcripts or code.

## What is sent, where, and when

- **What**: the session rows `harness_report.py` builds from the last 30 days (Gate order, guard counts and errors, Gate B
  answers, fresh-context review counts, context cost — compactions, context per Gate A, what fills it by tool name and
  character count, how skills were reloaded, Claude Code version, code edits before Gate A approval). Each row carries the
  project name, guard notice text and the engine version the session started with. Before sending, notice text from hooks outside
  the harness is dropped (hook name and count stay) — except the first line of a block reason (up to 3 per hook, 120 characters,
  paths and file names removed), sent to find project rules worth turning into scripts — paths and file names in harness notices become `<경로>`·`<파일>`, and
  the folder name (the PC's full path) is emptied. Engine hooks' own error text (last line) and lane-guard reasons go with
  their paths and file names removed, and so does the reason of each new lesson marked `- **범위**: 엔진 후보: …` (up to 5
  per session, 120 characters, never the lesson title) so the engine maintainer sees it; for an unreadable fresh-review run only the output line count and the command's
  shape (program names, no arguments or quoted text) go — never the command or its output. One file per send, first line = PC name,
  time, reason, engine version, when each engine version was first seen on this PC, and per project an autonomous-lane card
  ledger summary — counts only (cards, verdicts, unjudged, `fix`·`revert` commits on a card's files within 14 days); no card
  IDs, file names or commit subjects. The working folder used to find each ledger is not sent.
- **Every project on this PC, not only the one with the hook**: the hook reads all of `~/.claude/projects`. A project whose
  sessions must not leave this PC (another line of work, customer data) goes on the exclude list —
  `python3 "$S" exclude '<pattern>'`, a glob matched case-insensitively against the `~/.claude/projects` folder name or
  the project name. Excluded sessions are neither counted for the send conditions nor sent; `status` shows the list.
- **Where**: one SSH address, `[user@]host[:folder]` (folder defaults to `harness-inbox`). It uses this PC's own SSH
  config and keys with `BatchMode=yes` — it never asks for a password. For a port or key, put a `Host` alias in
  `~/.ssh/config` and use the alias. The address is stored only in `~/.claude/harness-feedback/config.json`.
- **When (automatic)**: the Stop hook checks at most once every 6 hours, in a detached process. It sends when, since the last
  send, there is ≥ 1 new harness internal error (an engine hook execution error or a fresh-review script failure), ≥ 10
  changed sessions, or 14 days have passed with ≥ 1 changed session. A failed send is logged and retried at the next check.

## Procedure

`S="${CLAUDE_PLUGIN_ROOT}/hooks/harness-feedback-sync.py"`

1. Run `python3 "$S" status` and show the user its lines. Before the first send, ask whether any project must be left out
   and add it with `exclude` — it can be set before the address.
2. **No address yet** → ask the user for the address (`[user@]host[:folder]`), then run `python3 "$S" setup <address>`.
   On 「실패」, explain the cause from its message — the usual ones:
   - host key not yet trusted → the user runs `ssh <host>` once in a terminal and accepts the key
   - no key for that host, or the key needs a passphrase without an agent → `BatchMode` cannot use it
   - the folder is not writable on the server
   Do not edit `~/.ssh` yourself.
3. **Send now** only when the user asked to send, or right after a successful setup when the user agrees:
   `python3 "$S" send`. Use `send --dry-run` first if the user wants to see what would go.
4. Report the result line (「보냄 — …」 or 「실패 — …」) as it is.

To stop automatic sending, delete `~/.claude/harness-feedback/config.json` (the exclude list goes with it). To leave out
one project instead, use `exclude`; `exclude --remove '<pattern>'` takes it back. The log is `~/.claude/harness-feedback/send.log`.

## On the receiving server

`python3 hooks/harness-feedback-sync.py receive [--inbox ~/harness-inbox] [--out <folder>]` builds the usage report from
every received file and checks it against `DECISION_LOG.md`. A session sent several times is counted once (latest row).
Read the `## 주간 추이` section at the top of the report first: its alert lines (also printed on screen) flag weeks
whose per-cycle responses, guard blocks, recurrences, findings or compactions jumped against the previous 4 weeks. 「주 모델이 바뀌었다」 = look at the new model first.
