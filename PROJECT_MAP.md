# PROJECT_MAP — patrick-work-harness

## Directory Structure (top 2 levels)

```
patrick-work-harness/
├── .claude-plugin/
│   ├── marketplace.json      # Community marketplace registration
│   └── plugin.json           # Plugin metadata (version, author, keywords)
├── hooks/                    # SessionStart / Stop / PreToolUse event handlers (Python)
├── skills/                   # Gate A–E + utility skill definitions
│   ├── audit/
│   ├── commit-up/
│   ├── doc-cleanup/
│   ├── gate-a/
│   ├── gate-b/
│   ├── gate-c/
│   ├── gate-d/
│   ├── gate-e/
│   ├── harness-feedback/
│   ├── harness-update/
│   ├── init/
│   ├── vault-ref/
│   ├── project-tools/
│   └── SKILL_DETAIL.md       # Shared detail (plan-doc update, model and effort, lanes, companion skills)
├── CHANGELOG.md
├── README.md
├── RELEASE_POLICY.md
├── install.sh                # CLI installer (--version / --target / --dry-run)
├── plugin.json               # Root plugin descriptor
├── release-assets.sh         # Release tarball + .sha256 (install.sh verifies them)
└── sync-from-source.sh       # Source → deploy sync helper
```

## Technology Stack

- **Runtime**: Python 3.x (hooks), Markdown (skills)
- **Test**: pytest (hooks unit tests)
- **CI/CD**: 없음 — 시험은 릴리스 전에 로컬과 깨끗한 컨테이너에서 돌린다(`RELEASE_POLICY.md`). 배포 워크플로는 2026-07-20 에 뺐다
- **Plugin system**: Claude Code plugin spec (`.claude-plugin/`)

## Module List

### Skills (12종)

| Skill | File |
|-------|------|
| audit | `skills/audit/SKILL.md` |
| commit-up | `skills/commit-up/SKILL.md` |
| doc-cleanup | `skills/doc-cleanup/SKILL.md` |
| gate-a | `skills/gate-a/SKILL.md` |
| gate-b | `skills/gate-b/SKILL.md` · 영역별 점검표 `skills/gate-b/CHECKLIST.md` · 보조 스킬 표 `skills/gate-b/COMPANIONS.md` |
| gate-c | `skills/gate-c/SKILL.md` |
| gate-d | `skills/gate-d/SKILL.md` |
| gate-e | `skills/gate-e/SKILL.md` |
| harness-feedback | `skills/harness-feedback/SKILL.md` |
| harness-update | `skills/harness-update/SKILL.md` |
| init | `skills/init/SKILL.md` |
| vault-ref | `skills/vault-ref/SKILL.md` |
| project-tools | `skills/project-tools/SKILL.md` |

### Hooks (`hooks/hooks.json` 에 배선)

| Hook | Role |
|------|------|
| `commit-msg-guard.py` | 커밋 메시지 형식 검사 |
| `docker-command-guard.py` | 잘못된 docker 명령 차단 |
| `error-topics-guard.py` | 오류 주제 파일 동기화 |
| `fresh-cycle-notice.py` | 시각을 정해 연속 작업을 맡기면 이어 가는 규칙을 건네고, 대화가 압축된 뒤에도 다시 건넨다 |
| `gate-a-sync-guard.py` | Gate A 승인 대기 일관성 |
| `gate-e-sync-guard.py` | Gate E ✅ 완료 일관성, Gate D 기록 확인 |
| `harness-feedback-sync.py` | 사용 기록 요약을 조건이 차면 SSH 로 엔진 서버에 전송(설정·받기 명령 포함) |
| `lane-scope-guard.py` | 자율 레인 범위 검사 |
| `master-plan-stale-guard.py` | 마스터 플랜 스테일 감지 |
| `session-dashboard-sync.py` | session-dashboard.html 자동 갱신 |
| `test-tampering-guard.py` | reward-hacking 탐지 |
| `test-write-guard.py` | 시험 파일 쓰기 전 확인 |
| `vault-context.py` | 세션 시작·압축 때 옵시디언 볼트 발췌(`vault_ref` 를 켠 프로젝트만) |

### Tools and modules (배선 없음)

| File | Role |
|------|------|
| `gate_b_trigger.py` | 되돌리기 어려운 변경 판정(Gate B Step 3). Gate B 블록에 「보조 스킬 —」 줄이 없으면 세션 문서에 넣는다 |
| `gate_areas.py` | 계획의 변경 파일 → 검증 영역(`verify_areas` 선언·기본 경로, Gate B Step 0) |
| `companion_skills.py` | 설치된 외부 스킬 가운데 맞은 영역의 것 → 「보조 스킬 —」 줄(`gate_areas.py` 가 찍는다) |
| `project_tools.py` | 볼트의 도구 대장 · 하네스 목록 → 이 프로젝트에 설치 · 연결할 수 있는 도구 목록(project-tools 스킬이 읽는다) |
| `continuous_run.py` | 시각을 정해 맡긴 연속 작업의 규칙 글과, 지금 그 안에 있는지의 판정. 등록하지 않는다 |
| `fresh_review.py` | Gate B 새 문맥 검토 준비(되돌리기 어려움·● 항목·R) |
| `gate_transcript.py` | 대화 기록에서 Gate 호출·쓰기 판정 |
| `harness_report.py` · `report_metrics.py` · `report_trend.py` · `skill_usage_aggregator.py` | 사용 보고서(수동 실행) — 예측표 줄 · 주간 추이 |
| `lane_card.py` · `session_ledger.py` · `report_facts.py` | 자율 레인 카드·세션 원장·변경 사실 |
| `session_dashboard_parsers.py` · `session_dashboard_renderer.py` | 대시보드 파서·렌더러 |
| `plan_gaps.py` | 계획 검증(Gate B)에서 빠진 것과 그 알림 글 — 대시보드와 세션 원장이 부른다 |
| `hook_wiring.py` | 겹친 훅 · 빠진 훅 · 못 도는 등록을 알린다(`install.sh` 끝과 harness-update 스킬 Step 3, 읽기만) |
| `run_all_tests.py` | 전체 시험 실행 |

### Config

| File | Role |
|------|------|
| `plugin.json` | 루트 플러그인 디스크립터 |
| `.claude-plugin/plugin.json` | 플러그인 메타데이터 |
| `.claude-plugin/marketplace.json` | 마켓플레이스 등록 |
