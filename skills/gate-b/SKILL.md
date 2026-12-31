---
name: gate-b
description: "Plan verification before the Gate A approval — picks the plan's work areas, turns on the matching checks, answers them with evidence, and runs a fresh-context review when security·idempotency·concurrency checks are on or the change is hard to undo. Gate A calls it in the same response; also on 'Gate B', '계획 검증'."
---

# Gate B Procedure — Plan verification

> **Purpose**: check the plan before the user approves it — against the checks that fit **this** work (a mobile change gets lifecycle checks, not web ones), with answers a command or a file line backs. Gate D later runs the same rows.
> **Location**: gate-a writes the plan → **this gate, in the same response** → the user approves once → gate-c.

## Step 0. Areas

Run `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/gate_areas.py" "${CURRENT_SESSION_FILE}"`. It reads the plan's changed files and the project's `verify_areas` (`.claude/harness-answers.yml`) and prints the areas, the 미분류 files, and 「선언 없음」 when nothing is declared. A 「먼저 고칠 것」 line → fix that in the document first.

- An area the script matched stays on unless you write why it does not apply.
- Add an area the paths cannot show (a front-end file that handles auth tokens → `backend` B1) with a one-line reason, then run the script again with `--add <area>` at the end: its 「보조 스킬 —」 line covers the added area too.
- 미분류 files get the common axes only, unless you add an area.
- A 「보조 스킬 —」 line names installed outside skills that fit these areas, each with when to call it. Copy it into the block as printed — Gate C and Gate D read it there, not here. Take a skill out only with a reason, on its own line: `- 뺀 보조 스킬: <name> — <reason>`. No line → none is installed for these areas; do not suggest one.

## Step 1. Turn on checks

Do not open `CHECKLIST.md`, also not while planning — print the areas that are on:

`python3 "${CLAUDE_PLUGIN_ROOT}/hooks/gate_areas.py" --checks "${CLAUDE_SKILL_DIR}/CHECKLIST.md" common <area> <area>`

It ends with the row titles of the areas left out: one fits this plan → add that area (Step 0) and print it too. No table printed → `Read` the file. Turn on C1~C4 and C8, then every row of the common axes and the chosen areas whose 적용 조건 holds. Do not list rows that are off.

## Step 2. Answer, and write the block

For each row that is on, write 계획의 답 — a plan sentence, a `file:line`, or the output of a command you ran in this session. No answer → fix the plan in the Gate A block (and the plan documents) until there is one; that is a plan change.

**Write the block to `${CURRENT_SESSION_FILE}` now**, after the Gate A block — Steps 3~4 run scripts that read the file, not your reply:

```
## Gate B — 계획 검증 (YYYY-MM-DD)

### 검증 영역
- <gate_areas.py output lines>
- 더한 영역: <area> — <reason> / 뺀 영역: <area> — <reason>   (only if any)

### 켠 관점
- 켠 관점: <short names> (<IDs>) — 조건 불충족으로 제외 n개

### 검증 항목
| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |
|---|---|---|---|---|
| C1 | 사실 주장·영향 범위 | … | … | — |
```

The 검토자 cell copies the checklist's column (●, 기계, —); a conditional cell is decided now and written as ● or — (C4 is ● only when Step 3 says 발동). The 켠 관점 line names the perspectives in words — naming the perspective is what raises detection, not the number of rows.

## Step 3. Hard to undo?

Run `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/gate_b_trigger.py" "${CURRENT_SESSION_FILE}"` and add its line under `### 되돌리기 판정`.

A block without the 「보조 스킬 —」 line gets it here: the script writes it under `### 검증 영역`, leaves out what a 「뺀 보조 스킬」·「뺀 영역」 line names, and says 「블록에 넣음 — …」 on stderr. The file has changed then — Read it again before the next edit. 「넣지 못함 — …」 → copy the line yourself.

| Output | Meaning |
|--------|---------|
| `발동 — …` | Stored data or schema, auth·permissions·payment, deploys, or a rollback that leaves something behind. You may not downgrade it. C4 becomes ●. |
| `미발동 — …` | Git can revert it. Add 발동 yourself only for something hard to undo the script cannot see, and say what. |
| `판정 불가 — …` | Apply the same rule yourself. |

## Step 4. Fresh-context review (conditional)

Run `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/fresh_review.py" "${CURRENT_SESSION_FILE}"` and follow its output. It fires when a ● row is on, the hard-to-undo line is 발동, or the plan's R ≥ 6; it passes the reviewer the plan and the checks that are on, not your answers. It writes nothing when it does not fire.

## Step 5. Record and stop

Under `### 되돌리기 판정` add `- **계획 변경**: 있음 — <what the verification changed> / 없음`. The usage report counts this line.

Then update the plan document(s) (tier-aware, `../SKILL_DETAIL.md §Plan-Doc Update Pattern`) and `${SESSION_INDEX_FILE}` if the plan changed, and **STOP for the Gate A approval** — the only stop between the plan and the implementation.

- **Autonomous lane** (`§Lane Loop` included): Gate B runs on every plan. A 올림, or a changed file list after review, is 막힘 — stop. Otherwise continue as the lane allows.
- A plan approved under the old order (no `## Gate B` block) runs this gate first — `gate-c/SKILL.md` Step 0.

---

## Final output

End the response with this block:

```
---
**다음 단계**: Gate A·B 검토 후 「Gate A 승인」또는 「계획대로 구현」으로 승인하면 구현(`/gate-c`)하고 이어서 검증(`/gate-d`)까지 한 뒤 결과를 보고합니다.
```

Inside the block, before 다음 단계, add only what applies:

- **The verification changed the plan** (files, execution order, rollback, or a 올림): `**검증이 바꾼 것**: <one line each>` — first, so the user sees it before approving.
- **Gate A chose the task** (`**고른 작업**` in `### 방향`): `**이 작업을 고른 까닭**: … · **다른 후보**: … — 다른 것을 원하시면 그 이름을 말씀해 주세요`.
- **Hard-to-undo 발동**: `**되돌리기 어려운 변경**: <reason>`, under it `**가장 깨지기 쉬운 곳**: <the briefing item in one sentence>`, and end the 다음 단계 line with 「구현 뒤 검증 전에 한 번 멈춥니다」 — Gate C stops there after 「Gate A 승인」 (the autonomous lane does not; its card shows it).
- **The plan proposes a split** (`### Gate A 범위 점검`): `**나눌 수 있음**: -a … / -b … — 「-a 만 승인」이면 그 부분만 구현하고 나머지는 다음 작업으로 남깁니다`.
- **A ● row is 검증 못 함 in plan** (the environment cannot run it): `**사람이 확인할 것**: <ID> — <the check>`.
- **The plan's lane is 자율**: `**자율 레인**: 「자율 레인 승인」이면 사람 정지 없이 구현·검증하고 검토 카드를 받습니다. 「자율 레인 승인: Phase N 까지」면 그 Phase 까지 반복합니다. 「Gate A 승인」은 검토 레인입니다.`
