# Companion skills — outside skills the Gates call when installed

Not loaded with any skill. `hooks/companion_skills.py` holds the same names (engine lint rule 51 compares them); the rules for using one are in
`SKILL_DETAIL.md §Companion Skills`. 별 수와 커밋은 2026-12-21 에 확인했다.

## 잇는 스킬

설치돼 있으면 Gate B 가 「보조 스킬 —」 한 줄에 적고, 적힌 때에 Gate C·D 가 부른다. 설치하지 않으면 아무 일도 없다.

| 영역 | 스킬 | 출처 (별) | 하는 일 | 부르는 때 | 라이선스 | 읽어 본 커밋 |
|---|---|---|---|---|---|---|
| common | `systematic-debugging` | `obra/superpowers` `skills/systematic-debugging` (34만) | 원인을 찾기 전에 고치지 않게 한다 — 재현, 최근 변경, 가설 하나씩 | Gate D 2-B 에서 같은 오류가 두 번 나 멈출 때 | MIT | `522986d` |
| common | `diagnosing-bugs` (위와 둘 중 하나) | `mattpocock/skills` `skills/engineering/diagnosing-bugs` (35만) | 버그를 빨간불로 만드는 명령부터 만들고 좁힌다 | 위와 같음 | MIT | `6634aff` |
| web | `react-best-practices` | `vercel-labs/agent-skills` `skills/react-best-practices` (3.6만) | React·Next.js 성능 규칙 70개 | Gate C, React 코드를 쓰기 전 | MIT | `18e8440` |
| web | `web-design-guidelines` | `vercel-labs/agent-skills` `skills/web-design-guidelines` (3.6만) | 접근성·포커스·폼·모바일 규칙을 `파일:줄` 로 짚는다 | Gate D W5 | MIT | `18e8440` |
| web | `webapp-testing` | `anthropics/skills` `skills/webapp-testing` (21만) | 서버를 띄우고 Playwright 로 화면을 돌린다(Python Playwright 필요) | Gate D W1·W2 | Apache-2.0 | `c82f95b` |
| db | `supabase-postgres-best-practices` | `supabase/agent-skills` `skills/supabase-postgres-best-practices` (3천) | PostgreSQL 색인·잠금·RLS·스키마 규칙 | Gate C, 스키마나 질의를 쓰기 전 | MIT | `c9be0e9` |
| deploy | `gha-security-review` | `getsentry/skills` `skills/gha-security-review` (1천) | GitHub Actions 를 실제 공격 경로가 있는 것만 짚는다 | Gate D I4 | Apache-2.0 | `c6bfe45` |

이 표와 볼트의 도구 대장에서 이 프로젝트에 맞는 것을 고르고 설치하는 일은 `/project-tools` 가 한다.
다른 스킬을 쓰거나 한 영역을 끄려면 프로젝트의 `.claude/harness-answers.yml` 에 적는다. 적은 영역은 위 표 대신 그 목록을 쓴다.
부르는 때는 이름 뒤 괄호에 적는다 — 코드를 쓰기 전에 볼 규칙이면 `Gate C …`, 점검이면 `Gate D` 와 점검표의 행 ID. 적지 않으면 Gate D 가 그
영역의 첫 행을 돌리기 전에 부른다. 플러그인의 스킬은 `플러그인:스킬` 로 적는다.

```yaml
companion_skills:
  docs: ["our-doc-check"]
  mobile: ["flutter-rules(Gate C 화면 코드)", "our-app-check(Gate D M1·M2)"]
  web: []
```

## 설치

스킬 폴더 하나만 복사한다. 모든 프로젝트에서 쓰려면 `~/.claude/skills/`, 한 프로젝트면 그 저장소의 `.claude/skills/` 에 둔다.
설치한 스킬은 설명 한 단락이 모든 대화에 실리므로 쓸 것만 넣는다.

```bash
# 예: web-design-guidelines — 표의 저장소·경로·커밋으로 바꿔 쓴다
tmp=$(mktemp -d) && git clone -q https://github.com/vercel-labs/agent-skills "$tmp/repo" && git -C "$tmp/repo" checkout -q 18e8440 \
  && mkdir -p ~/.claude/skills && cp -r "$tmp/repo/skills/web-design-guidelines" ~/.claude/skills/
```

`systematic-debugging` 은 `SKILL.md` 의 두 줄(177·189행)이 같은 플러그인의 다른 스킬(`superpowers:test-driven-development`,
`superpowers:verification-before-completion`)을 부른다. 폴더 하나만 복사하면 없는 스킬이라, 복사하면서 그 두 줄을 할 일로 바꾼다.
새 판으로 다시 복사하면 원래대로 돌아가므로 이 명령을 다시 쓴다. 표의 나머지 여섯 개에는 다른 스킬을 부르는 줄이 없다(2026-12-30, 표의 커밋).

```bash
tmp=$(mktemp -d) && git clone -q https://github.com/obra/superpowers "$tmp/repo" && git -C "$tmp/repo" checkout -q 522986d \
  && mkdir -p ~/.claude/skills && cp -r "$tmp/repo/skills/systematic-debugging" ~/.claude/skills/ \
  && sed -e 's/Use the `superpowers:test-driven-development` skill.*/Run it before the fix: it must fail for the reported reason, not for a typo or a missing setup/' \
         -e 's/Use the `superpowers:verification-before-completion` skill.*/Re-run the failing case and read its output before claiming success/' \
         "$tmp/repo/skills/systematic-debugging/SKILL.md" > ~/.claude/skills/systematic-debugging/SKILL.md
grep -rn 'superpowers:' ~/.claude/skills/systematic-debugging   # 아무것도 나오지 않아야 한다
```

표의 커밋이 아닌 판을 넣을 때는 먼저 읽는다 — 스킬은 모델에게 주는 지시이고 스크립트도 함께 온다.

- 머리말의 `hooks:` 와 본문의 `` !`명령` `` 은 묻지 않고 실행된다.
- `scripts/` 가 무엇을 읽고 어디로 보내는지, 밖에서 지시문을 내려받는 곳이 있는지 본다.
- `CLAUDE.md`·`settings.json`·메모리를 고치라는 지시가 있으면 넣지 않는다.

위 표의 공개 스킬 일곱 개에는 저절로 실행되는 명령, 밖으로 보내는 스크립트, 설정을 고치라는 지시가 없었다(2026-12-21, 표의 커밋).
`webapp-testing` 의 `with_server.py` 는 건네준 서버 명령을 셸로 실행한다.

## 살펴보고 잇지 않은 것

| 스킬 | 까닭 |
|---|---|
| `superpowers` 플러그인 전체 (34만) | 세션 시작 훅이 「1% 라도 맞으면 꼭 스킬을 부르라」를 넣고, 자기 계획·구현·검토 순서가 Gate 와 겹친다. 위 표의 스킬 하나만 복사한다 |
| `gstack` (15만) | 계획·검토·배포까지 자기 순서가 있고 스킬 하나가 최대 7만 8천 자다 |
| `grilling`·`interview-me`·`brainstorming` | Gate A 의 방향 질문이 같은 일을 한다 |
| `doubt-driven-development`·`ce-doc-review` | Gate B 의 새 문맥 검토가 같은 일을 한다 |
| `verification-before-completion`·`test-driven-development` | Gate C 의 새 시험 실행과 Gate D 의 근거 규칙이 맡는다 |
| `code-review`·`pr-review-toolkit`·`code-simplifier` | 큰 변경은 Gate C 끝에서 내장 `/code-review` 를 이미 부른다 |
| `differential-review` (Trail of Bits) | 저장소에 보고서 파일을 꼭 만들고, 작은 변경에도 약 30분을 잡는다 |
| `variant-analysis`·`property-based-testing` (Trail of Bits) | 좋은 스킬이지만 기록에 근거가 없다. 사람 지적 106건 중 가까운 것은 사용처를 놓친 5건이고 C1 이 맡는다 |
| `claude-security` (Anthropic)·`security-audit` (Cloudflare, 9만) | 저장소 전체를 보는 점검이라 회차마다 부르지 않는다. 출시 전에 사람이 부른다(`/audit` 이 한 줄로 권한다) |
| `frontend-design` (Anthropic) 같은 디자인 스킬 | 디자인 방향은 계획 전에 정한다. Gate C 에서 부르면 계획 밖 변경이 된다 — 새 화면이면 `/gate-a` 앞에서 부른다 |
| `doc-verification` (개인 스킬) | 2026-12-21 에 이었다가 2026-12-25 에 뺐다 — 이어진 10회차에서 문서를 고치게 한 지적이 1건 이하였다. 그 스킬에서 쓸모가 확인된 것(새 검토자, 바뀐 줄만 다시 보기, 횟수 상한)은 점검표의 DOC 행과 `SKILL_DETAIL.md §Deliverable Document Checks` 에 옮겼다. 자기 문서 스킬을 부르려면 `companion_skills` 의 `docs` 에 적는다 |
| `skill-creator` (Anthropic)·`skill-scanner` (Sentry) | 스킬을 만들거나 설치 전에 살필 때 사람이 부른다 |
| Google·Microsoft·AWS·Stripe·Expo·Flutter 스킬 | 그 제품을 쓰는 프로젝트에만 맞는다. 필요하면 `companion_skills` 에 적는다 |
