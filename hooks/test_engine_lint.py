#!/usr/bin/env python3
"""엔진 배포 파일 일관성 린트 (HARNESS-LINT-1, 2026-10-21).

배포되는 파일(skills/ 전체, hooks/ 의 시험 아닌 파일)에서 아래 결함을 결정적으로 잡는다.
같은 결함이 문구 수정으로 세 번 되풀이됐기 때문에 글이 아니라 시험으로 묶는다
(Gate 역할 표기 3회, 제품명 잔존 반복 — 하네스 개선 Harness2 도입 검증 보고서).

  1. 소스 저장소 전용 이름 — 목록은 커밋하지 않는 `sync-from-source.local` 의 `name` 줄에서 읽고 추적 중인 모든 파일을 본다
     (공개 저장소에 이름을 적지 않는다, 2026-11-05). 목록이 없는 곳(깨끗한 컨테이너)에서는 건너뛴다 — 이름은 동기화로만
     들어오고, 동기화와 릴리스 전 시험은 목록이 있는 작업 서버에서 돈다.
  2. 은퇴한 스킬 참조 — /error-log · /doc-update · /comprehend-gate · /export-roles.
  3. 어떤 설치 경로도 만들지 않는 파일 참조 — HARNESS_EVOLUTION_LOG.
  4. 프로젝트에 있을 수도 없을 수도 있는 파일(CLAUDE_DETAIL.md) 은 「없으면 건너뛴다」는
     단서와 함께만 언급한다.
  5. 소스 쪽 저장소 수를 박은 표현 — 「세 저장소」「three repositories」.
  6. 훅이 발동 표지로 읽는 문자열(self-debug N회 · FIX-B N건)을 쓰라고 지시하는 스킬이 있다.
  7. 스킬이 `${CLAUDE_SKILL_DIR}/<파일>` 로 부르는 파일이 실제로 같이 배포된다.
  8. 일괄 실행 문구(「C~E 일괄」「D~E 일괄」)가 쓰이면 gate-c 에 그 정의 절이 있다 (S4, 2026-10-22).
  9. 정의되지 않은 일괄 문구(예: 「B~E 일괄」)를 쓰지 않는다.
 10. Gate D 를 선택 단계처럼 표시하지 않는다 — `(/gate-d)`, 「Gate C or Gate D」. D 는 생략 불가(2026-10-22 결정).
 11. Gate 스킬이 dashboard-sync 배선을 말하면 `hooks/hooks.json` 의 실제 이벤트를 함께 말한다 (S5a, 2026-10-22 —
     「항상 Stop 첫 항목」이라 적었지만 플러그인·install.sh 는 PostToolUse 에 배선한다). /init·/harness-update 는
     자기 배선(Stop)을 설명하므로 제외.
 12. 한 스킬 안에 같은 코드 블록(3줄 이상)이 두 번 나오지 않는다.
 13. 스킬이 주는 CURRENT_SESSION 틀은 훅이 읽는 한글 라벨(`**세션 ID**`·`**현재 상태**`)을 쓰고 영문 라벨을 쓰지 않는다
     (S5b, 2026-10-22 — /init 틀이 영문이라 그 틀대로 쓴 문서는 가드·대시보드가 세션을 못 찾았다).
 14. `/gate-x ← 역할` 표기는 현행 역할(A 계획·B 계획 검증·C 구현·D 검증·E 기록)과 맞는다 (S5b — README 사용법이 B=구현 옛 체계였다.
     B 는 2026-12-18 이해도 → 계획 검증, GATE-B-VERIFY-1).
 15. gate-a 의 `### 레인 판정` 예시는 `parse_lane_decision` 이 새 형식(멈춤·표시 트리거)의 「자율」로 읽는다 (S6, 2026-10-22,
     LANE-LOOP-1-c 2026-11-24 — 레인 범위 훅이 이 파서로
     계획을 읽으므로, 스킬이 가르치는 형식과 파서가 어긋나면 자율 레인이 아무 말 없이 영영 열리지 않거나 잘못 열린다).
     그 예시의 수락 명령은 명령 하나로만 읽힌다 — 카드는 이 칸의 백틱을 모두 명령으로 돌린다 (LANE-ACCEPT-FORM-1, 2026-12-23).
 16. 「자율 레인 승인」을 말하는 스킬이 있으면 gate-c 에 그 절차 절(`## Autonomous lane (자율 레인)`)이 있다 (S8c).
 17. `hooks/hooks.json` 에 배선된 훅은 README 훅 표(영문·한글)에 모두 있고, 종류 칸의 이벤트가 실제 배선과 같다 (S8c —
     표에 훅 3개가 빠져 있었고 dashboard-sync 를 Stop 이라 적었다. S5a 는 스킬 문구만 고쳐 README 를 놓쳤다).
 18. 스킬이 `${CLAUDE_PLUGIN_ROOT}/hooks/<파일>`·`${CLAUDE_PLUGIN_ROOT}/plugin.json` 으로 부르는 파일이 실제로 있다 (A1, 2026-10-22 —
     install.sh 가 이 경로를 훅 설치 폴더로 바꿔 쓰므로, 이름이 바뀌면 플러그인·install.sh 설치가 함께 깨진다).
 19. 스킬이 보여 주는 settings.json 훅 예시(`"command": …`)에 `${CLAUDE_PLUGIN_ROOT}` 를 쓰지 않는다 (A2, 2026-10-22 — Claude Code 는
     settings.json 의 훅에서 이 변수를 거부한다: 「only available in hooks defined in a plugin's hooks/hooks.json file」. `/init` 이
     그렇게 배선한 훅은 한 번도 돌지 않고 응답마다 훅 오류만 남겼다).

 20·21. (2026-12-18 삭제 — 이해도 질문·원장이 사라져 대상이 없다, GATE-B-VERIFY-1.)

 22. Gate B 의 판정은 스크립트가 낸다 — gate-b 가 `gate_areas.py`(영역)·`gate_b_trigger.py`(되돌리기)·`fresh_review.py`(검토자)를 부르고,
     옛 3단계 위험 분류를 쓰지 않는다 (2026-11-05 — 표에 migration 이 있어도 모델이 운영 마이그레이션을 「일반」으로 판정했다). gate-a 는
     계획을 문서에 쓰는 Step 2 뒤에 `/gate-b` 를 부른다 (2026-12-15 — 쓰기 전에 돌려 실행 353회 중 28회가 「판정 불가」).

 23. 은퇴한 훅은 돌아오지 않는다 — 파일·hooks.json·NEW_HOOKS 에 없고, install.sh 가 남은 배선을 지우고, sync-from-source.sh 가 원본에서 다시 들여오지
     않고, /harness-update 가 프로젝트 배선을 지운다 (2026-11-05). 스킬은 은퇴한 훅을 쓰는 것처럼 말하지 않는다.

 24. 스킬은 `git restore .` 를 지시하지 않는다 — Gate C 의 구현은 커밋 전이라 함께 사라진다 (2026-11-05).
 25. 프로젝트가 채우는 Build · Test 표는 /harness-update 가 덮어쓰는 HARNESS 구역 밖에 있고, 옛 구역의 표는 덮어쓰기 전에 옮긴다 (2026-11-05).
 26. 공개 스크립트에 작업 서버의 절대경로를 박지 않는다 — install.sh·sync-from-source.sh 는 배포되지 않아 규칙 2 가 보지 않는다 (2026-11-05).
 27. gate-b 는 마지막에 Gate A 승인을 기다린다 — 계획과 구현 사이의 정지는 그 하나다 (2026-12-18, GATE-B-VERIFY-1 — 예전에는
     미발동이면 gate-c 로 이어 갔다. Gate B 가 승인 앞으로 옮겨 승인 자리가 곧 Gate B 의 끝이다).

 28. Gate 산출물은 대시보드 위쪽이 보이거나, 훅·파서가 읽거나, 다음 Gate 가 쓸 때만 둔다 — 읽는 곳 없다고 확인한 항목이 돌아오지 않는다 (2026-11-05, 사용자는
     대시보드 맨 위로 판단한다).
 29. Gate 스킬 다섯 개의 합이 예산을 넘지 않는다. 스킬 본문은 부를 때마다 문맥에 실린다 — 늘리려면 하나를 빼거나 SKILL_DETAIL 로 옮긴다 (2026-11-05).

 30. 스킬은 정의되지 않은 `${HARNESS_PLANS_DIR}` 를 쓰지 않고 `archive_path`·`worklog_path` 를 쓴다 — 실제 설정에서 두 값은 그 경로와 같았고,
     엔진 실행에서는 변수 해석이 갈려 아카이브가 한 단계 더 들어갔다 (2026-11-05).
 31. Gate E 는 아카이브 첫 줄에 `final_status:` 를 쓴다 — gate-a·doc-cleanup 이 읽는데 쓰는 지시가 없었고, doc-cleanup 은 인덱스의 ✅E 행을
     먼저 지워 이 필드가 마지막 근거다 (2026-11-05).
 32. 스킬은 모델을 배정하거나 검사하지 않는다 — 「권장 모델」·「모델 검증」·`/model {`·R-13 이 없다 (2026-12-22, OFFICIAL-ALIGN-1.
     검사 줄은 석 달 동안 581번 찍히고 0번 멈췄고, 대화 중간의 모델 전환은 캐시와 앞선 추론을 버린다). 머리의 `effort:` 는 사용자가
     고른 수준을 덮으므로 `low`(기록·정리 스킬)만 허용한다.
 33. 배포 파이썬은 텍스트 파이프·파일을 열 때 인코딩을 적는다 — 적지 않으면 한국어 윈도에서 cp949 로 읽혀 한글에서 죽는다. 변조 가드가
     한국어 윈도 PC 의 한글 문서 프로젝트에서 10/22 부터 Stop 680회를 이렇게 실패해 검사가 통째로 빠졌다 (2026-11-06).
 34. install.sh 의 따옴표 없는 heredoc(변수를 펼치는 파이썬 블록) 안에는 백틱·`$(` 를 쓰지 않는다 — 주석이라도 bash 가 명령으로 실행한다.
     설치 때마다 주석 속 `python3 없는파일.py` 가 실제로 돌았다 (2026-11-06).
 35. README·ARCHITECTURE·PROJECT_MAP 은 Gate A 승인 전 편집을 도구가 막는다고 말하지 않는다 — 막는 훅은 2026-09 에 뺐고(오탐·Bash 우회)
     같은 README 의 설계 원칙이 「강제라고 말하면 안 된다」고 적었는데도 머리말 네 곳이 「막는다·일어나지 않는다」고 약속했다. 외부 평가가
     짚었다 (2026-11-10).
 36. PROJECT_MAP 이 가리키는 저장소 경로와 구조도의 이름은 실제로 있다 — 2026-07-20 에 뺀 `.github/workflows/` 를 CI 라고 적고 있었다
     (2026-11-10).
 37. 마무리 스킬(`/commit-up`)은 넓게 담지도 올리지도 않는다 — `git add -A`·`git add .`·`git commit -a`·`git push` 는 금지 문장으로만 나오고,
     doc-cleanup·audit 은 Skill 도구로 부른다(직접 입력한 명령은 스킬 본문을 회차마다 다시 싣는다). audit 문턱은 gate-e 와, 문서 임계값은
     doc-cleanup 과 같고, Gate E 의 끝 안내가 이 스킬을 가리킨다 (2026-11-11 — 실제 마무리 구간 15개에서 같은 입력을 회차마다 손으로 쳤고,
     「정리」로 한 일과 audit 을 건너뛴 사실의 표시가 매번 달랐다).
 37-b. 다음 작업은 새 대화(`/clear`)에서 시작하라고 마무리 블록과 Gate E 끝 안내가 말한다 (2026-11-12 — 받은 자료의 하네스 대화
     둘이 11-09~11-12 를 이어 써 회차 시작 때 이미 36만~46만 토큰이 실려 있었다).
 38. `next_action` 을 쓰는 스킬(gate-e·commit-up)은 값을 통째로 바꾸고 끝난 항목을 빼라고 말한다 — 지시가 없어 끝난 항목이 이어 붙어
     실제 인덱스에서 1,000 바이트를 넘었고 대시보드 머리 칸이 화면 높이를 넘었다 (2026-11-11).
 39. /init 이 만드는 Layer 2 골격의 `<!-- Gate X에서 채워짐 -->` 표지는 Step 9 표의 「Updated by」 Gate 와 맞는다 (2026-12-08 —
     API_SPEC 골격이 옛 체계(B = 구현)의 「Gate B」로 남아 노트북 프로젝트 적용 때 다시 짚였다. 같은 템플릿의 Gate 표가 옛 체계였던
     이슈 #4 에 이은 둘째다).
 40. /init 의 `vault_ref:` 틀에 처음 판(v1.26.0) 뒤에 넣은 키는 /harness-update Axis H 가 이름으로 다룬다 — 이미 블록이 있는 프로젝트에
     새 키를 건네는 길은 그것뿐이다 (2026-12-10 — v1.35.0 의 `archive_note` 가 Axis H 에 없어 갱신해도 홈페이지 두 작업 폴더에 닿지
     않았다).
 41. 시험 파일(`hooks/test_*.py`)의 실행 줄(`if __name__ == "__main__":`)은 하나이고 파일의 마지막 문장이다 — 그 아래에 붙인 시험은
     파일을 바로 돌리면 돌지 않고도 「OK」로 끝나고, 전체 러너는 파일을 불러와 돌려 이것을 못 본다 (2026-12-15 — 세 파일에서 시험
     324개 중 223개가 이렇게 빠졌고, 작업 기록의 「보고서 시험 59 통과」가 일부만 돌린 수였다).
 42. 큰 변경의 `/code-review`(R-14)는 Gate C 끝에서 돈다 — gate-c Step 1 이 리뷰를 부르고 `코드 리뷰:` 줄을 남기며, gate-d 3-B 는 gate-c 를
     가리키고 같은 이름의 줄을 인용한다 (2026-12-15 — Gate D 에서 돌면 시험 파일이 읽기 전용이라, 리뷰로 코드를 고친 세션 14개 중 6개가
     고친 것의 시험을 다음 세션으로 넘겼다. 줄 이름이 어긋나면 Gate D 가 줄을 못 찾아 리뷰를 한 번 더 돌린다).
 43. `RELEASE_POLICY.md` 의 커밋 명령 예시(`git commit -m "…"`) 제목은 한글을 담는다 — CLAUDE.md 의 「한국어 Conventional Commits
     `타입(범위): 한글 제목`」과 맞춘다 (2026-12-15 — 릴리스 절차 4단계 예시가 영어라, 그 규칙이 생긴 10-15 뒤 한글 없는 커밋 제목
     58개가 모두 버전 커밋이었고 그 밖의 커밋은 0개였다. audit 가 하루에 세 번 경고했다).
 44. `DECISION_LOG.md` 에 2026-12-16 부터 적은 결정은 확인 시점 줄에 `YYYY-MM-DD` 날짜가 있다 — 「다음 릴리스 3회」는 릴리스가 몰려 창이
     1시간~7일로 들쭉날쭉했고, 날짜 없이 사건만 적은 대기 예측 78건 중 40건은 audit 9(c)가 지난 것을 가리지 못해 중앙값 48일째 비어
     있었다 (2026-12-16). 옛 항목은 보지 않는다 — 결과를 보기 전에 정한 기준을 뒤에 바꾸지 않는다.
 45. `DECISION_LOG.md` 의 결정 항목마다 줄 머리 `- **결과**:` 줄이 하나 이상 있다 — 사용 보고서는 결과 줄이 있고 빈 항목만 대기
     예측으로 세어, 결과 줄을 빠뜨린 2026-12-10 항목은 예측표·판정 대기 목록·METRICS 짝 시험에 모두 나오지 않았다 (2026-12-16).
     옛 항목도 본다 — 빈 줄 하나는 결과를 보기 전에 정한 기준을 바꾸지 않는다. 결과 줄을 두 번 쓴 옛 항목이 있어 「하나 이상」이다.
 46. `vault-ref` 의 git 명령 틀은 자리표시(`<…>`)를 작은따옴표로 감싼다 — 노트 이름은 볼트에서 온 글이고, 큰따옴표 안의 `$(…)`·백틱은
     셸이 실행한다 (2026-12-17 — 보안 점검에서 찾아 임시 저장소로 재현했다).
 47. gate-a 의 `0-Direction` 은 계획을 쓰는 단계보다 앞에 있고, 묻는 조건·묻지 않는 조건·자율 레인 예외·`### 방향` 기록을 담는다. 자율 레인
     예외가 가리키는 「Choices the plan leaves open」 규칙은 `SKILL_DETAIL.md` `§Lane Loop` 에 있다 (2026-12-17 — 방향을 언제 묻는지 정한
     글이 없어 Gate A 272회 중 방식이나 사실을 물은 것이 75회였다. 예외가 빠지면 사람이 없는 반복이 질문에서 멈춘다).
 48. `hooks.json` 에 걸린 훅은 표준 입력을 바이트로 읽고(`sys.stdin.buffer`), 종료 코드 2 로 막으며 이유를 stderr 에 쓰는 훅은 stderr 를
     UTF-8·`backslashreplace` 로 고정한다 — 한국어 윈도는 cp949 라 한글이 든 입력을 못 읽고, 못 읽으면 통과시키는 가드가 조용히 꺼진다 (2026-12-17 — 실제
     커밋 명령 1,234개를 cp949 로 풀어 1,173개를 못 읽었다. 시험 도우미는 한글을 `\\uXXXX` 로 바꿔 보내 드러나지 않았다).
 49. 스킬·README 에 은퇴한 미니멀리즘 래더(포니테일)의 낱말이 돌아오지 않는다 — `ponytail`·`미니멀리즘 래더`·`0-Ladder`·`R-4-6`
     (2026-12-18, LADDER-REMOVE-1 — 결과를 읽는 코드도 사람 확인도 없는 산출물이었다).
 50. `skills/gate-b/CHECKLIST.md` 의 절 이름(`## <name> —`)은 `common` 과 `gate_areas.AREAS` 와 같고, 항목 ID 는 한 번씩만 나온다 —
     영역 스크립트가 켠 영역에 점검표 절이 없으면 그 영역의 검증이 조용히 빠진다 (2026-12-18, GATE-B-VERIFY-1).
 51. 외부 스킬은 `companion_skills.py` 의 「보조 스킬 —」 줄로만 잇는다 — 아는 이름과 영역이 `COMPANIONS.md` 표와 같고, 적힌 행이 점검표의
     그 영역에 있고, gate-b·c·d 가 그 줄을 다루고, 점검표는 스킬 이름을 부르지 않는다 (2026-12-21, COMPANION-SKILL-1 — 점검표에
     적은 「문서 검증 스킬로 돌린다」는 Gate D 가 읽지 않는 자리라, 문서 행을 켠 회차 6개에서 한 번도 불리지 않았다). 항목 ID 의
     머리글자와 영역의 짝(`gate_areas.ROW_AREAS`)도 점검표와 같다 — 어긋나면 빠진 줄을 채울 때 그 영역의 스킬이 빠진다 (2026-12-24, COMPANION-LINE-1).
 52. 가드의 상태 폴더 고르기 함수 `state_dir()` 는 `STATE_DIR_HOOKS` 의 다섯 훅에 글자까지 같게 있다 — 공용 모듈 대신 각 훅에
     복사했고(사용자 선택 2026-12-22, 모듈을 못 불러오면 조용히 임시 폴더로 돌아가는 길이 하나 더 생긴다), 한 곳만 고치면 폴백이
     어긋난다 (SEC-FIX-4-b-2).
 53. 배포 파이썬은 공유 임시 폴더 경로를 `state_dir()` 안에서만 얻는다 — `gettempdir`(어떻게 불러오든)·`tempfile.tempdir`·문자열
     `TMPDIR`/`TEMP`/`TMP`·`/tmp` 로 시작하는 문자열(독스트링 제외). 짐작할 수 있는 이름을 그 폴더에 두면 같은 PC 의 다른 계정이 먼저
     파일을 둬 가드를 끌 수 있었다(2026-12-17 보안 점검, SEC-FIX-4). `mkdtemp` 는 이름이 무작위라 보지 않는다. 예외는
     `TEMP_DIR_EXCEPTIONS` 에 이유와 함께 둔다 (SEC-FIX-4-b-2).
 54. Gate C 는 멈추지 않고 Gate D 로 이어 가고, 멈추는 경우 다섯을 적어 둔다. README·`/init` 틀이 옛 「Gate C 뒤 확인 대기」를 말하지
     않는다 (2026-12-22, OFFICIAL-ALIGN-1 — 멈춤 263번 중 226번의 답이 이어 가라는 말뿐이었다). Gate D 뒤의 정지는 남는다.
 55. 은퇴한 스킬은 돌아오지 않고, `/harness-update` 의 점검표와 Axis J 가 그 이름을 모두 다룬다 — install.sh 는 스킬을 지우지 않아 옛
     사본이 프로젝트에 남아 계속 불린다. 점검표의 축 수는 본문과 README 가 말하는 수와 같다 (2026-12-22, RETIRED-SKILL-1 — 서버
     프로젝트 두 곳에 은퇴한 스킬 사본 넷이 여섯 달 남아 있었고, README 는 축이 9개인데 8개라고 적었다).
 56. 검증은 Gate D 다 — 스킬이 검증 점검표·DEP 재검증·FIX-B/DEP 의 출처를 Gate C 라고 부르지 않는다 (2026-12-22, RETIRED-SKILL-1 —
     C 가 검증이던 옛 순서의 말이 네 스킬에 남아 있었다).
 57. 배포 파이썬이 세션 문서의 `**세션 ID**` 머리 줄을 읽는 식은 `SESSION_ID_CHARS` 한 가지다 — 다섯 파일이 세 가지 글자 집합으로 따로
     읽어, 날짜로 시작하는 이름(`2026-12-24_TURN-2`)이 원장과 대시보드에 날짜만 남고 교훈 가드는 검사하지 않았다
     (2026-12-24, SESSION-ID-DATE-1 · LESSON-GUARD-NONE-1). 계획 표의 칸과 인덱스 문서의 `status:` 를 읽는 식은 이름이
     아닌 글(「합계」 · `✅E`)을 걸러야 해서 일부러 좁다 — 보지 않는다.
 58. Gate E 는 로컬 커밋까지 이어 가고, 커밋하면 안 되는 경우를 모두 적어 둔다. Gate D 의 끝 안내가 그것을 먼저 알리고, 일괄 실행은
     커밋 앞에서 끝나며, `/commit-up` 이 부른 `doc-cleanup` 은 끝 블록을 내지 않는다 (2026-12-25, CLOSE-COMMIT-1 — Gate E 뒤에
     멈춘 271번 중 261번의 답이 커밋 지시였다. 막는 장치가 아니라 글이라, 한 스킬만 고치면 조용히 어긋난다).
 59. gate-a 는 계획을 쓰기 직전에 세션 문서의 머리를 다시 읽고, 다른 창의 열린 세션이면 `SKILL_DETAIL.md` `§Another Window's Session`
     대로 `HOLD_` 파일에 쓴다. `/commit-up` 은 그런 세션 문서를 커밋에서 뺀다 (2026-12-29, TWO-WINDOWS-1 — 한 창이 9분 전에 읽은 것을
     믿고 다른 창의 계획을 셸 명령으로 덮어썼다. 시작할 때 읽는 것만으로는 그사이의 쓰기를 못 본다).
 60. 새 시험이 코드의 잘못을 알아채는지는 Gate C 에서 일부러 망가뜨려 본다 — gate-c 가 `SKILL_DETAIL.md`
     `§Breaking the Code on Purpose` 를 가리키고 기록 줄을 남기며, 그 절은 사본에서만 망가뜨리고 있던 기대값은 바꾸지 않게 한다.
     새 시험을 한꺼번에 여러 번 돌리는 명령도 그 절에 있고, 적힌 그대로 돌려 실패한 시험의 기록이 남는다(같은 날, RUN-AT-ONCE-1).
     사본에서는 파이썬의 컴파일 결과를 끈다 — 앞의 망가뜨린 코드로 판정하지 않게(2026-12-30, STALE-PYC-1).
     Gate 스킬이 다른 Gate 에 맡긴다고 적은 일은 맡은 쪽에도 있어야 한다 (2026-12-29, BREAK-IN-C-1 — gate-c 는 「변이는
     Gate D 에 남는다」고 했는데 gate-d 에는 한 글자도 없었고, Gate D 는 시험을 못 고쳐 찾은 구멍 6건이 모두 뒤로 밀렸다).
 61. 스킬이 가리키는 참고 글은 스킬 폴더에서 바로 열린다 — `skills/<이름>/SKILL.md` 는 공용 상세를 `../SKILL_DETAIL.md` 로 적고, 뒤에
     적은 `§절` 은 그 파일에 있다. gate-b 는 점검표를 통째로 읽지 않고 `gate_areas.py --checks` 로 켜진 영역만 찍는다
     (2026-12-29, CHECKS-PRINT-1 — 이름만 적혀 있어 읽기 133번 중 39번이 없는 자리를 보았고, 점검표는 50번 중 22번을 통째로 읽었다).
 62. 스킬이 `git diff` 로 확인하라고 하면 같은 줄에서 새 파일을 어떻게 보는지도 말한다 — `git diff` 는 추적 안 된 새 파일을 빼놓는다. 계획을
     치우는 `git stash push` 는 `git status` 에 나온 파일만 준다(2026-12-29, DIFF-NEWFILE-1 — 비밀값 검사 · 되돌리기 확인 · 검토 카드가
     같은 까닭으로 새 파일을 못 봤고, 아직 안 만든 파일이 끼면 stash 가 아무것도 치우지 않았다). 「diff 에서 … grep」처럼
     명령 없이 적은 줄도 본다(같은 날, XSS-NEWFILE-1).
 63. audit 은 인수인계 절에 자기 항목을 하나만 두고 남은 조치를 옮긴다 — Step 4-b · 정리 후보(9번) · 허용 범위 목록이 같은 말을 한다
     (2026-12-30, AUDIT-ONE-ENTRY-1 — 회차마다 줄을 더하기만 해 한 프로젝트에 13개가 쌓였고, 9번 경고 21번 중 16번이 그 줄이었다).
 64. audit 9번은 `CLAUDE.md` 의 크기를 글자 수로 재고, 넘으면 `paths:` 가 달린 `.claude/rules/` 로 옮기게 한다 (2026-12-30,
     CLAUDE-MD-SIZE-1 — 한 프로젝트에서 6주 만에 4KB 가 83KB 가 됐는데 144줄이라 드러나지 않았다. 대화를 열 때마다 통째로 실린다).
 65. 화면 점검은 자판이 올라온 높이를 찍고(W1), 화면을 만들지 않은 검토자에게 사용자의 말과 캡처만 준다(W7) — 가리키는 절이 있고, 그 절이 한 번만
     돌게 한다 (2026-12-30, SCREEN-TASK-1)
 66. audit 은 앞 audit 뒤의 변경 전부를 diff 로 보고 판정하며, 보지 않은 항목은 ✅ 가 아니라 「확인 못 함」으로 적고, 결과를 적은 뒤에만 횟수를
     0으로 내린다 (2026-12-30, AUDIT-EVIDENCE-1 — 4번이 「이번 세션에 쓴 코드」만 보라고 해서 앞 세션이 넣은 금지 주소를 통과시켰다)
 67. `/harness-update` 의 점검표 줄마다 고치는 절(`### Axis X`)이 있고, 프로젝트의 스킬 사본을 새 판으로 바꾸는 항목(K)이 먼저 돈다 —
     사본을 두고 판 번호만 올리지 않는다 (2026-12-30, SKILL-COPY-STALE-1 — 점검표에 스킬 사본이 없었는데 CHANGELOG 는 바뀐다고 적었다)
 68. 시킨 작업이 없으면 Gate A 가 묻지 않고 하나를 골라 계획하고, 고른 까닭과 다른 후보를 승인 자리에서 보인다. 앞 회차는 `next_action` 에
     시작할 수 있는 작업을 남긴다 (2026-12-30, NEXT-TASK-PICK-1 — 21번 물어 20번이 첫째 안이었고, 한 번은 163분을 기다렸다)
 69. `/harness-update` 는 승인 한 번으로 끝난다 — 승인 문구가 로컬 커밋을 말하고, 마지막 단계가 이번에 바꾼 파일만 커밋하며, 프로젝트가 직접 쓴
     옛 Gate 설명(L)과 git 이 추적도 제외도 하지 않는 대시보드(C)를 점검표가 본다. 구역이 없는 기존 저장소를 /init 으로 보내지 않는다
     (2026-12-30, HUPD-ONE-GO-1 — 첫 실제 갱신에서 승인 뒤에 사용자가 다섯 번을 더 시켰다)
 70. 훅은 세션을 `> **세션 ID**:` 줄로만 찾는다 — Gate A 가 그 줄을 쓰라 하고, Gate B 는 `gate_areas.py` 가 빠졌다고 알리면 먼저 고치며,
     `/harness-update` D 가 이미 있는 문서에도 그 줄을 본다 (2026-12-31, SESSION-ID-LINE-1 — 줄의 이름을 /init 만 말해, 프로젝트 둘의 원장 20줄이
     이름 없이 남고 가드가 모두 조용히 지나갔다)

ENGINE_LINT_ROOT 로 다른 트리(예: `git archive` 로 푼 과거 커밋)를 검사할 수 있다.
"""
import ast
import collections
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(os.environ.get("ENGINE_LINT_ROOT") or pathlib.Path(__file__).resolve().parent.parent)
RETIRED_SKILLS = ("error-log", "doc-update", "comprehend-gate", "export-roles")
NEVER_CREATED = ("HARNESS_EVOLUTION_LOG",)
OPTIONAL_PROJECT_FILES = ("CLAUDE_DETAIL.md",)
OPTIONAL_QUALIFIERS = ("skip", "N/A", "2>/dev/null", "if present", "if your project")


def shipped_files():
    files = sorted(p for p in (ROOT / "skills").rglob("*") if p.is_file() and p.suffix in (".md", ".py"))
    files += sorted(p for p in (ROOT / "hooks").glob("*") if p.is_file()
                    and p.suffix in (".py", ".json") and not p.name.startswith("test_"))
    return files


def lines_of(path):
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def hits(pattern, files=None):
    rx = re.compile(pattern)
    out = []
    for f in files or shipped_files():
        for i, line in enumerate(lines_of(f), 1):
            if rx.search(line):
                out.append(f"{f.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
    return out


GATE_B = ROOT / "skills" / "gate-b" / "SKILL.md"
#: 규칙 35 — 승인 전 편집을 도구가 막는다는 주장. 부정문(「막지 않는다」「does not block」)은 걸리지 않게 동사를 좁혔다.
ENFORCEMENT_CLAIMS = (r"(?i)\bprevents?\b[^.\n]*before (?:a|the) plan is approved",
                      r"승인\s*전[^\n]*(?:차단합니다|막습니다|막는다)",
                      r"승인\s*전까지[^\n]*(?:일어나지|발생하지)\s*않",
                      r"(?i)\bno code (?:changes?|edits?)\b[^.\n]*\b(?:until|before)\b[^.\n]*approv")


def repo_names():
    """저장소 안의 파일·폴더 이름과 상대 경로(.git·__pycache__ 제외). git 이 없는 트리(ENGINE_LINT_ROOT)에서도 돈다."""
    names, paths = set(), set()
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        rel = pathlib.Path(base).relative_to(ROOT)
        for n in dirs + files:
            names.add(n)
            paths.add((rel / n).as_posix())
    return names, paths
#: Gate A~E 본문 바이트 합의 상한. 2026-12-22 축소(73,888 → 약 60,300) 뒤 값에 여유를 조금 둔 것이다.
GATE_SKILLS_BUDGET = 62_000
RETIRED_HOOKS = ("claude-gate-guard.py", "comprehension-ledger-stale-guard.py", "comprehension-pending-guard.py",
                 "skill-usage-auto.py")
BATCH_DEFINITION_HEADING = "## Batch runs (C~E·D~E 일괄)"
DEFINED_BATCHES = {"C~E", "D~E"}
AUTONOMOUS_HEADING = "## Autonomous lane (자율 레인)"
HOOK_EVENTS = ("PreToolUse", "PostToolUse", "Stop", "UserPromptExpansion", "UserPromptSubmit", "SessionStart")
STUB_LABELS = ("> **세션 ID**:", "> **현재 상태**:")
ENGLISH_STUB_LABELS = r"\*\*Session ID\*\*|\*\*Status\*\*:|\|\s*(?:Current Gate|Gate Progress|Start Date)\s*\|"
GATE_ROLE_WORDS = {
    "a": ("plan", "계획"), "b": ("plan verif", "계획 검증"), "c": ("implement", "구현"),
    "d": ("verif", "test", "검증", "시험"), "e": ("record", "session wrap", "기록", "세션 정리"),
}


def skills_and_readme():
    return [p for p in (ROOT / "skills").rglob("SKILL.md")] + [ROOT / "README.md"]


PRIVATE_NAMES = ROOT / "sync-from-source.local"


def private_names_pattern():
    """`sync-from-source.local` 의 `name` 줄을 하나의 정규식으로. 파일이 없으면 None."""
    try:
        lines = PRIVATE_NAMES.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    names = [l.split(None, 1)[1].strip() for l in lines if l.startswith("name ") and l.split(None, 1)[1:]]
    return "|".join(names) or None


STATE_DIR_HOOKS = ("hooks/error-topics-guard.py", "hooks/gate-a-sync-guard.py", "hooks/gate-e-sync-guard.py",
                   "hooks/master-plan-stale-guard.py", "hooks/test-tampering-guard.py")
# (파일, 감싼 함수) — 공유 임시 폴더를 state_dir() 밖에서 써도 되는 곳과 그 이유.
TEMP_DIR_EXCEPTIONS = {
    # 「검사 위치 모름」 알림 표시 — 이름이 작업 세션 ID 라 홈에 두면 영원히 남아 같은 ID 를 다시 쓰는 세션에서 알림이
    # 사라진다(SEC-FIX-4-b-1). 막기·통과에는 닿지 않는다. 새로 만들 때만 쓰고 링크를 따라가지 않는다(SEC-FIX-4-b-3).
    ("hooks/error-topics-guard.py", "main"),
}
# 세션 문서 머리 줄의 이름 — 영문자나 숫자로 시작하고 밑줄 · 하이픈을 끝까지 읽는다. `\w` 라서 한글도 이름이다: 영문자로 좁히면
# `2026-12-24_로그인-1` 이 다시 날짜에서 끊긴다. 머리 줄은 `이름 (주제)` 꼴이라 이름에 조사를 붙여 쓴 줄은 실제 문서 823개에 0이었다.
SESSION_ID_CHARS = r"([A-Za-z0-9][\w\-]*)"


def tracked_files():
    import subprocess
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True).stdout.split("\n")
    return [ROOT / f for f in out if f and (ROOT / f).is_file()]


class EngineLint(unittest.TestCase):
    def test_no_source_repo_names_in_tracked_files(self):
        pattern = private_names_pattern()
        if not pattern:
            self.skipTest("sync-from-source.local 이 없다 — 원본 쪽 이름 검사는 작업 서버에서만 돈다")
        found = hits(pattern, files=tracked_files())
        self.assertEqual(found, [], "소스 저장소 전용 이름이 배포 파일에 남아 있음:\n" + "\n".join(found))

    def test_no_private_server_paths_in_tracked_files(self):
        """작업 서버의 디스크·계정 경로가 배포 파일에 박히지 않는다 (2026-10-29 대조 검증에서 집계기 코드에서 발견)."""
        # 배포 파일만이 아니라 공개되는 추적 파일 전체를 본다(2026-11-05 — CHANGELOG 에 남은 1줄을 놓쳤다).
        # 시험 파일은 일부러 가짜 계정 경로(`/home/u/…`)를 쓴다.
        files = [f for f in tracked_files() if not f.name.startswith("test_") and "fixtures" not in f.parts]
        found = hits(r"/(?:media|mnt|srv)/[\w.-]+/|/home/[\w.-]+(?![\w.-])|(?<![\w/])media-\w+-\w+", files=files)
        self.assertEqual(found, [], "작업 서버 경로가 배포 파일에 남아 있음:\n" + "\n".join(found))

    def test_no_retired_skill_references(self):
        found = hits(r"/(?:%s)\b" % "|".join(map(re.escape, RETIRED_SKILLS)))
        self.assertEqual(found, [], "은퇴한 스킬을 가리킴:\n" + "\n".join(found))

    def test_no_references_to_files_nothing_creates(self):
        found = hits("|".join(map(re.escape, NEVER_CREATED)))
        self.assertEqual(found, [], "어느 설치 경로도 만들지 않는 파일을 가리킴:\n" + "\n".join(found))

    def test_update_removes_retired_skills(self):
        update = (ROOT / "skills" / "harness-update" / "SKILL.md").read_text(encoding="utf-8")
        axis_j = re.search(r"^### Axis J.*?(?=^### Axis|^---)", update, re.S | re.M)
        self.assertTrue(axis_j, "/harness-update 에 은퇴한 스킬을 치우는 절차(Axis J)가 없음")
        for name in RETIRED_SKILLS:
            self.assertFalse((ROOT / "skills" / name).exists(), name)
            self.assertIn(f"`{name}`", axis_j.group(0), name)
        self.assertRegex(update, r"\| J \| \*\*Retired skills", "점검표에 줄이 없으면 Step 5 가 이 축을 실행하지 않는다")

    def test_update_brings_the_project_skill_copies_first(self):
        text = (ROOT / "skills" / "harness-update" / "SKILL.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| ([A-Z]) \| \*\*", text, re.M)
        sections = re.findall(r"^### Axis ([A-Z]) ", text, re.M)
        self.assertEqual(sorted(rows), sorted(sections), "점검표의 항목과 고치는 절이 어긋남")
        self.assertEqual(sections[:1], ["K"], "스킬 사본을 바꾸는 절이 맨 앞이 아님")
        axis_k = text[text.index("### Axis K"):text.index("### Axis A")]
        for needle in ("--version v{latest}", "--no-hooks", "git status --short .claude/skills"):
            self.assertIn(needle, axis_k, "스킬만 그 판으로 바꾸는 명령이나 고친 것을 지키는 확인이 빠짐")
        self.assertIn("**Keep the field**", text, "훅의 판을 보고 스킬의 판 번호를 먼저 올림")
        step6 = text[text.index("## Step 6"):text.index("## Verification Checklist")]
        self.assertIn("only when Axis K is ✅ or was applied", step6, "사본을 바꾸지 않고 판 번호를 올릴 수 있음")

    def test_skills_ask_for_the_session_id_line(self):
        read = lambda name: (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        label = "`> **세션 ID**:"
        self.assertIn(label, read("gate-a"), "Gate A 가 세션 ID 줄을 쓰라고 하지 않음")
        self.assertIn("`| 착수일 |`", read("gate-a"), "gate-a-sync-guard 가 찾는 칸을 말하지 않음 — 승인 요청 뒤에 응답이 하나 더 붙는다")
        self.assertIn("먼저 고칠 것", read("gate-b"), "gate_areas.py 가 알린 것을 고치라고 하지 않음")
        update = read("harness-update")
        row = re.search(r"^\| D \| .*$", update, re.M)
        axis_d = re.search(r"^### Axis D.*?(?=^### Axis E)", update, re.S | re.M)
        self.assertTrue(row and axis_d, "/harness-update 의 D 를 못 찾음")
        self.assertIn(label, row.group(0), "세션 문서가 있기만 하면 통과함")
        self.assertIn(label, axis_d.group(0), "빠진 줄을 넣는 방법이 없음")

    def test_update_finishes_with_one_approval(self):
        text = (ROOT / "skills" / "harness-update" / "SKILL.md").read_text(encoding="utf-8")

        def part(start, end):
            self.assertIn(start, text, "절 이름이 바뀜 — 이 단언의 기준을 고친다")
            return text[text.index(start):text.index(end, text.index(start))]

        self.assertIn("v{latest}/skills/harness-update/SKILL.md", part("## Step 3", "## Step 4"), "새 판의 점검표를 승인 앞에서 읽지 않음")
        self.assertIn("로컬 커밋하겠습니다 (push 하지 않음)", part("## Step 4", "## Step 5"), "승인 문구가 커밋을 말하지 않음")
        self.assertIn("git status --short", part("## Step 5", "### Axis K"), "이미 바뀌어 있던 파일을 적어 두지 않음")
        commit = part("## Step 7", "## Verification Checklist")
        for needle in ("Never `git add -A`", "Never push", "leave it unstaged and name it"):
            self.assertIn(needle, commit, "커밋 단계가 남의 변경이나 push 를 막지 않음")
        axis_a = part("### Axis A", "### Axis B")
        self.assertNotIn("먼저 실행하세요", axis_a, "구역이 없는 기존 저장소를 /init 으로 보냄")
        self.assertIn("Axis L", axis_a, "구역이 없을 때 볼 항목을 가리키지 않음")
        self.assertIn(".gitignore", part("### Axis C", "### Axis D"), "대시보드가 git status 에 계속 남음")
        axis_l = part("### Axis L", "## Step 6")
        for needle in ("git grep", "README*.md", "`/init` Step 4"):
            self.assertIn(needle, axis_l, "프로젝트가 쓴 Gate 설명을 찾거나 견줄 기준이 빠짐")

    def test_update_axis_count_matches_the_checklist(self):
        update = (ROOT / "skills" / "harness-update" / "SKILL.md").read_text(encoding="utf-8")
        axes = re.findall(r"^\| ([A-Z]) \| \*\*", update, re.M)
        self.assertEqual(axes, [chr(65 + i) for i in range(len(axes))], "축 글자가 차례대로가 아님")
        self.assertIn(f"{len(axes)} axes (A–{axes[-1]})", update)
        said = re.findall(r"(\d+)[- ]axis", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertTrue(said, "README 에서 축 수를 못 찾음 — 정규식을 본다")
        self.assertEqual(set(said), {str(len(axes))}, "README 가 말하는 축 수가 점검표와 다름")

    def test_verification_is_not_called_gate_c(self):
        found = hits(r"Verification Checklist \(for Gate C|re-verif\w+ at the (?:first|next) (?:session's )?Gate C|"
                     r"Gate C(?:'s)? FIX-B|FIX-B[^|\n]{0,20} (?:from|of) Gate C\b")
        self.assertEqual(found, [], "검증(Gate D)을 Gate C 라고 부름:\n" + "\n".join(found))

    def test_optional_project_files_are_qualified(self):
        bad = []
        for f in shipped_files():
            for i, line in enumerate(lines_of(f), 1):
                if any(name in line for name in OPTIONAL_PROJECT_FILES) and \
                        not any(q in line for q in OPTIONAL_QUALIFIERS):
                    bad.append(f"{f.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
        self.assertEqual(bad, [], "없을 수도 있는 프로젝트 파일을 단서 없이 가리킴:\n" + "\n".join(bad))

    def test_no_hardcoded_repository_count(self):
        found = hits(r"세 저장소|3개 저장소|three repositories")
        self.assertEqual(found, [], "소스 쪽 저장소 수를 박은 표현:\n" + "\n".join(found))

    def test_guard_trigger_markers_are_instructed_by_a_skill(self):
        skills_text = "\n".join("\n".join(lines_of(p)) for p in (ROOT / "skills").rglob("SKILL.md"))
        for marker in ("self-debug N회", "FIX-B N건"):
            self.assertIn(marker, skills_text,
                          f"error-topics-guard 가 읽는 표지 「{marker}」를 쓰라고 지시하는 스킬이 없음")

    def test_skill_dir_references_exist(self):
        missing = []
        for skill_md in (ROOT / "skills").rglob("SKILL.md"):
            for i, line in enumerate(lines_of(skill_md), 1):
                for rel in re.findall(r"\$\{CLAUDE_SKILL_DIR\}/([\w./-]+)", line):
                    if not (skill_md.parent / rel).is_file():
                        missing.append(f"{skill_md.relative_to(ROOT)}:{i}: {rel}")
        self.assertEqual(missing, [], "스킬이 부르는 번들 파일이 없음:\n" + "\n".join(missing))

    def test_batch_phrases_have_a_definition(self):
        used = hits(r"[A-E]~E 일괄", files=skills_and_readme())
        if not used:
            return
        gate_c = (ROOT / "skills" / "gate-c" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(BATCH_DEFINITION_HEADING, gate_c.splitlines(),
                      "일괄 문구가 쓰이는데 gate-c 에 정의 절이 없음:\n" + "\n".join(used))

    def test_no_undefined_batch_phrases(self):
        bad = [h for h in hits(r"[A-E]~E 일괄", files=skills_and_readme())
               if any(m not in DEFINED_BATCHES for m in re.findall(r"([A-E]~E) 일괄", h))]
        self.assertEqual(bad, [], "정의되지 않은 일괄 문구:\n" + "\n".join(bad))

    def test_gate_d_is_not_marked_optional(self):
        found = hits(r"\(/gate-d\)|Gate C or Gate D|Gate B → C → E", files=skills_and_readme())
        self.assertEqual(found, [], "Gate D 를 선택 단계처럼 표시함:\n" + "\n".join(found))

    def test_dashboard_sync_wiring_claims_match_hooks_json(self):
        cfg = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        events = {ev for ev, groups in cfg.get("hooks", {}).items()
                  for g in groups for h in g.get("hooks", []) if "session-dashboard-sync" in h.get("command", "")}
        self.assertTrue(events, "hooks.json 에 session-dashboard-sync 배선이 없음")
        bad = []
        for name in ("gate-a", "gate-b", "gate-c", "gate-d", "gate-e"):
            path = ROOT / "skills" / name / "SKILL.md"
            for i, line in enumerate(lines_of(path), 1):
                if "session-dashboard-sync" in line and ("Stop" in line or "PostToolUse" in line) \
                        and not all(ev in line for ev in events):
                    bad.append(f"{path.relative_to(ROOT)}:{i}: {line.strip()[:110]}")
        self.assertEqual(bad, [], f"hooks.json 배선({sorted(events)})과 다른 주장:\n" + "\n".join(bad))

    def test_no_duplicate_code_blocks_within_a_skill(self):
        dup = []
        for path in (ROOT / "skills").rglob("SKILL.md"):
            blocks = re.findall(r"```[^\n]*\n(.*?)```", path.read_text(encoding="utf-8"), re.S)
            counts = collections.Counter(b.strip() for b in blocks if b.strip().count("\n") >= 2)
            dup += [f"{path.relative_to(ROOT)}: {k.splitlines()[0][:60]!r} ×{v}" for k, v in counts.items() if v > 1]
        self.assertEqual(dup, [], "같은 코드 블록이 한 스킬에 두 번 이상:\n" + "\n".join(dup))

    def test_current_session_stubs_use_labels_hooks_parse(self):
        hooks_src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "hooks").glob("*.py")
                              if not p.name.startswith("test_"))
        for label in STUB_LABELS:
            self.assertTrue(label[2:].replace("*", "\\*") in hooks_src, f"훅이 더는 {label} 를 읽지 않음 — 이 규칙을 고칠 것")
        bad = []
        for path in (ROOT / "skills").rglob("SKILL.md"):
            for block in re.findall(r"```[^\n]*\n(.*?)```", path.read_text(encoding="utf-8"), re.S):
                if "Session ID**" not in block and "세션 ID**:" not in block:
                    continue
                missing = [l for l in STUB_LABELS if l not in block]
                english = re.findall(ENGLISH_STUB_LABELS, block)
                if missing or english:
                    bad.append(f"{path.relative_to(ROOT)}: 빠진 라벨 {missing}, 영문 라벨 {english}")
        self.assertEqual(bad, [], "CURRENT_SESSION 틀이 훅이 읽는 라벨과 다름:\n" + "\n".join(bad))

    def test_gate_role_arrows_match_current_roles(self):
        bad = []
        for path in skills_and_readme():
            for i, line in enumerate(lines_of(path), 1):
                m = re.search(r"/gate-([a-e])\s*←\s*(.+)", line)
                if m and not m.group(2).lower().startswith(GATE_ROLE_WORDS[m.group(1)]):
                    bad.append(f"{path.relative_to(ROOT)}:{i}: {line.strip()[:100]}")
        self.assertEqual(bad, [], "Gate 역할 표기가 현행 체계(A 계획·B 계획 검증·C 구현·D 검증·E 기록)와 다름:\n" + "\n".join(bad))

    def test_gate_a_lane_example_parses_as_autonomous(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("sdp_lint", ROOT / "hooks" / "session_dashboard_parsers.py")
        sdp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sdp)
        detail = (ROOT / "skills" / "SKILL_DETAIL.md").read_text(encoding="utf-8")
        examples = [b for b in re.findall(r"```markdown\n(.*?)```", detail, re.S) if "### 레인 판정" in b]
        self.assertEqual(len(examples), 1, "SKILL_DETAIL 에 `### 레인 판정` 예시 블록이 정확히 하나 있어야 함")
        for label in sdp.LANE_LABELS:
            self.assertIn(f"- **{label}**:", examples[0], f"예시에 파서 라벨 「{label}」 이 없음")
        doc = "## Gate A 계획\n\n" + examples[0] + "\n### 변경 파일 (1개)\n\n1. `src/x.py` (수정)\n"
        d = sdp.parse_lane_decision(doc)
        self.assertEqual((d["lane"], d["reasons"]), ("자율", []), "gate-a 예시를 파서가 자율로 읽지 못함")
        self.assertEqual(d["acceptance"], ["python3 -m pytest tests/test_slug.py -q"],
                         "예시의 수락 명령 칸에서 명령이 아닌 글이 백틱에 들었다 — 카드가 그것도 명령으로 돌린다")
        self.assertTrue(d["split"], "예시가 옛 형식(걸린 트리거) — 반복 레인은 멈춤·표시 트리거를 나눠 쓴다")

    def test_autonomous_lane_procedure_exists(self):
        used = hits(r"자율 레인 승인", files=list((ROOT / "skills").rglob("SKILL.md")))
        if not used:
            return
        gate_c = (ROOT / "skills" / "gate-c" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(AUTONOMOUS_HEADING, gate_c.splitlines(),
                      "「자율 레인 승인」이 쓰이는데 gate-c 에 절차 절이 없음:\n" + "\n".join(used[:5]))

    def test_readme_hook_tables_match_hooks_json(self):
        cfg = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        wired = collections.defaultdict(set)
        for ev, groups in cfg.get("hooks", {}).items():
            for g in groups:
                for h in g.get("hooks", []):
                    wired[h.get("command", "").split("/")[-1].strip('"')].add(ev)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        bad = []
        for heading in ("### Hooks", "### 훅 목록"):
            section = readme.split(heading, 1)[1].split("\n#", 1)[0] if heading in readme else ""
            rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| `([\w.-]+\.py)` \| ([^|]+) \|", section, re.M)}
            for name, events in sorted(wired.items()):
                if name not in rows:
                    bad.append(f"{heading}: {name} 행 없음")
                    continue
                claimed = {e for e in HOOK_EVENTS if e in rows[name]}
                if claimed != events:
                    bad.append(f"{heading}: {name} 종류 칸 {sorted(claimed)} ≠ 배선 {sorted(events)}")
        self.assertEqual(bad, [], "README 훅 표가 hooks.json 배선과 다름:\n" + "\n".join(bad))

    def test_plugin_root_references_exist(self):
        missing = []
        for skill_md in (ROOT / "skills").rglob("*.md"):
            for i, line in enumerate(lines_of(skill_md), 1):
                for rel in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/((?:hooks/)?[\w.-]+\.(?:py|json))", line):
                    if not (ROOT / rel).is_file():
                        missing.append(f"{skill_md.relative_to(ROOT)}:{i}: {rel}")
        self.assertEqual(missing, [], "스킬이 부르는 하네스 파일이 없음:\n" + "\n".join(missing))

    def test_no_plugin_root_in_settings_snippets(self):
        # 값 안의 이스케이프된 따옴표(\\")를 건너뛴다 — 예시가 `python3 \\"${…}/hooks/x.py\\"` 꼴이다
        found = hits(r'"command":\s*"(?:[^"\\\n]|\\.)*\$\{CLAUDE_PLUGIN_ROOT\}', files=list((ROOT / "skills").rglob("*.md")))
        self.assertEqual(found, [], "settings.json 훅 예시에 ${CLAUDE_PLUGIN_ROOT} — Claude Code 가 실행을 거부한다:\n" + "\n".join(found))

    def test_gate_b_verdict_comes_from_the_script(self):
        gate_b = GATE_B.read_text(encoding="utf-8")
        for script in ("gate_areas.py", "gate_b_trigger.py", "fresh_review.py"):
            self.assertIn(script, gate_b, "gate-b 가 판정 스크립트를 부르지 않음: " + script)
        gate_a = (ROOT / "skills" / "gate-a" / "SKILL.md").read_text(encoding="utf-8")
        step2 = gate_a.find("2. Update the plan document")
        self.assertGreaterEqual(step2, 0, "gate-a Step 2 머리를 못 찾음 — 이 단언의 기준을 고친다")
        self.assertGreater(gate_a.find("invoke `/gate-b`", step2), step2,
                           "gate-a 가 계획을 문서에 쓴(Step 2) 뒤에 /gate-b 를 부르지 않음 — 판정기는 파일을 읽는다")
        found = hits(r"Large blast radius|General risk|general risk or large|AI self-explains|폭발반경 大→|Pass after retry\s*/",
                     files=list((ROOT / "skills").rglob("*.md")))
        self.assertEqual(found, [], "옛 위험 분류:\n" + "\n".join(found))

    def test_retired_hooks_stay_retired(self):
        install = (ROOT / "install.sh").read_text(encoding="utf-8")
        sync = (ROOT / "sync-from-source.sh").read_text(encoding="utf-8")
        wired = (ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8")
        update = (ROOT / "skills" / "harness-update" / "SKILL.md").read_text(encoding="utf-8")
        listed = re.search(r'^RETIRED_HOOKS="(.*?)"', install, re.M)
        self.assertTrue(listed, "install.sh 에 은퇴 목록이 없음")
        for name in RETIRED_HOOKS:
            self.assertFalse((ROOT / "hooks" / name).exists(), name)
            self.assertNotIn(name, wired, name)
            self.assertNotIn("{hooks_dir}/" + name, install, name)
            self.assertIn(name, listed.group(1).split(), name)
            self.assertIn(f'--exclude="{name}"', sync, name)
            self.assertIn(name, update, name)
        self.assertRegex(update, r"\| B \| \*\*Hook wiring.*retired hook", "Axis B 의 판정이 은퇴 훅을 보지 않으면 절차에 들어가지 않는다")

    def test_skills_do_not_talk_as_if_retired_mechanisms_run(self):
        skills = [f for f in (ROOT / "skills").rglob("*.md") if f.parent.name != "harness-update"]
        found = hits(r"comprehension-ledger-stale|comprehension-pending|comprehension-question guard|skill-usage-auto|SM-2|"
                     r"double the previous", files=skills)
        self.assertEqual(found, [], "은퇴한 장치를 말함:\n" + "\n".join(found))

    def test_skills_do_not_order_a_destructive_restore(self):
        found = hits(r"git restore \.", files=list((ROOT / "skills").rglob("*.md")))
        self.assertEqual(found, [], "커밋 전 구현을 지우는 지시:\n" + "\n".join(found))

    def test_build_test_table_is_project_owned(self):
        init = (ROOT / "skills" / "init" / "SKILL.md").read_text(encoding="utf-8")
        zone = re.search(r"<!-- HARNESS:START v<_engine_version> -->(.*?)<!-- HARNESS:END -->", init, re.S).group(1)
        self.assertNotIn("Build · Test", zone, "HARNESS 구역 안이면 /harness-update 가 덮어쓴다")
        update = (ROOT / "skills" / "harness-update" / "SKILL.md").read_text(encoding="utf-8")
        axis_a = re.search(r"^### Axis A.*?(?=^### Axis B)", update, re.S | re.M).group(0)
        self.assertIn("Build · Test", axis_a, "옛 구역의 표를 옮기는 단계가 없음")

    def test_harness_zone_placeholders_are_filled_by_update(self):
        init = (ROOT / "skills" / "init" / "SKILL.md").read_text(encoding="utf-8")
        zone = re.search(r"<!-- HARNESS:START v<_engine_version> -->(.*?)<!-- HARNESS:END -->", init, re.S).group(1)
        update = (ROOT / "skills" / "harness-update" / "SKILL.md").read_text(encoding="utf-8")
        axis_a = re.search(r"^### Axis A.*?(?=^### Axis B)", update, re.S | re.M).group(0)
        names = set(re.findall(r"<(?:answers\.)?([a-z_]+)>", zone))
        self.assertIn("project_repo", names, "틀에서 자리표시를 못 찾음 — 정규식을 본다")
        missing = sorted(n for n in names if f"`{n}`" not in axis_a)
        self.assertEqual(missing, [], "/harness-update Axis A 가 채우지 않는 자리표시 — CLAUDE.md 에 글자 그대로 박힌다")

    def test_public_scripts_carry_no_server_paths(self):
        found = hits(r"/(?:media|mnt|srv)/\w[\w.-]*/\w", files=[ROOT / "install.sh", ROOT / "sync-from-source.sh"])
        self.assertEqual(found, [], "작업 서버 경로:\n" + "\n".join(found))

    def test_gate_b_ends_on_the_gate_a_approval(self):
        step5 = re.search(r"^## Step 5\..*?(?=^---)", GATE_B.read_text(encoding="utf-8"), re.S | re.M).group(0)
        self.assertIn("STOP for the Gate A approval", step5, "gate-b 가 승인을 기다리지 않는다 — 계획이 검증 뒤 승인 없이 구현으로 간다")
        self.assertNotRegex(step5, r"invoke `/gate-c`", "gate-b 가 승인 없이 gate-c 로 이어 간다")

    def test_gate_outputs_without_a_reader_stay_out(self):
        gone = (r"OSS 카탈로그|0-OSS|External-dependency mapping|재사용 후보|refactor expectation|시스템 적합성 점검|"
                r"\| Effort \||Recommended-Model Computation|ReAct deliverable|session-dashboard\.html update")
        found = hits(gone, files=list((ROOT / "skills").rglob("*.md")))
        self.assertEqual(found, [], "읽는 곳 없는 산출물:\n" + "\n".join(found))

    def test_dashboard_top_inputs_stay_required(self):
        """사용자는 대시보드 맨 위로 판단한다 — 그 입력을 지시하는 문구가 사라지면 화면이 빈다."""
        gate_a = (ROOT / "skills" / "gate-a" / "SKILL.md").read_text(encoding="utf-8")
        for needle in ("**세션 주제**", "**작업 의도**", "### 이해 브리핑", "### 변경 파일", "### 실행 순서", "### 리스크 및 대응",
                       "### Gate A 범위 점검", "### Gate D 예상"):
            self.assertIn(needle, gate_a, needle)

    def test_gate_skills_stay_within_budget(self):
        total = sum((ROOT / "skills" / f"gate-{g}" / "SKILL.md").stat().st_size for g in "abcde")
        self.assertLessEqual(total, GATE_SKILLS_BUDGET, "Gate 스킬 본문이 예산을 넘었다 — 빼거나 SKILL_DETAIL 로 옮긴다")

    def test_skills_use_configured_doc_paths(self):
        found = hits(r"HARNESS_PLANS_DIR|plans/current_work/archive", files=list((ROOT / "skills").rglob("*.md")))
        self.assertEqual(found, [], "설정 대신 고정·미정의 경로:\n" + "\n".join(found))
        gate_e = (ROOT / "skills" / "gate-e" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("<archive_path>/ARCHIVE_", gate_e)
        self.assertIn("<worklog_path>/", gate_e)

    def test_gate_e_writes_the_status_line_others_read(self):
        readers = hits(r"\^final_status:|final_status: ✅", files=list((ROOT / "skills").rglob("*.md")))
        gate_e = (ROOT / "skills" / "gate-e" / "SKILL.md").read_text(encoding="utf-8")
        if readers:
            self.assertRegex(gate_e, r"first line[^\n]*`final_status: ✅E", "읽는 곳은 있는데 쓰는 지시가 없음")

    def test_skills_do_not_route_models(self):
        found = hits(r"권장 모델|모델 검증|모델 미달|/model \{|\bR-13\b|Advisor Escalation", files=list((ROOT / "skills").rglob("*.md")))
        self.assertEqual(found, [], "모델 배정·검사 문구가 돌아왔다 — 모델은 사용자가 세션 시작에 고른다:\n" + "\n".join(found))
        pins = {p.parent.name: m.group(1) for p in sorted((ROOT / "skills").glob("*/SKILL.md"))
                for m in [re.search(r"\A---\n(?:.*\n)*?(?:effort|model): *(\S+)\n(?:.*\n)*?---\n", p.read_text(encoding="utf-8"))] if m}
        self.assertEqual({k: v for k, v in pins.items() if v != "low"}, {}, "사용자가 고른 effort·모델을 덮는 스킬")
        self.assertFalse(set(pins) & {"gate-a", "gate-b", "gate-c", "gate-d"}, "계획·구현·검증은 세션의 effort 를 따른다")

    def test_sync_script_reads_names_from_the_local_list(self):
        sync = (ROOT / "sync-from-source.sh").read_text(encoding="utf-8")
        self.assertIn("sync-from-source.local", sync)
        self.assertNotRegex(sync, r"REVIEW_HITS=\$\(grep -rlE '[^$]", "이름이 스크립트에 다시 박혔다")
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("sync-from-source.local", ignored)

    def test_shipped_python_names_its_text_encoding(self):
        found = []
        for path in (p for p in shipped_files() if p.suffix == ".py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                kw = {k.arg: k.value for k in node.keywords}
                func = node.func
                name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
                piped = name in ("run", "check_output", "Popen") and ("text" in kw or "universal_newlines" in kw)
                mode = node.args[1] if len(node.args) > 1 else kw.get("mode")
                opened = (isinstance(func, ast.Name) and name == "open"
                          and not (isinstance(mode, ast.Constant) and "b" in str(mode.value)))
                if (piped or opened) and "encoding" not in kw:
                    found.append(f"{path.relative_to(ROOT)}:{node.lineno} {name}")
        self.assertEqual(found, [], "인코딩 없이 연 텍스트 — 한국어 윈도에서 cp949 로 읽힌다:\n" + "\n".join(found))

    def test_wired_hooks_read_and_answer_in_utf8(self):
        wired = sorted(set(re.findall(r"hooks/([\w-]+\.py)", (ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))))
        self.assertTrue(wired, "hooks.json 에서 훅을 못 찾음 — 이 단언의 기준을 고친다")
        found = []
        for name in wired:
            text = (ROOT / "hooks" / name).read_text(encoding="utf-8")
            tree = ast.parse(text)
            parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
            for node in ast.walk(tree):
                if (isinstance(node, ast.Attribute) and node.attr == "stdin" and getattr(node.value, "id", "") == "sys"
                        and getattr(parent[node], "attr", "") not in ("buffer", "isatty")):
                    found.append(f"{name}:{node.lineno} 표준 입력을 글자로 읽는다 — `sys.stdin.buffer`")
            blocks = re.search(r"exit\(2\)|return 2\b", text) and "file=sys.stderr" in text
            if blocks and "sys.stderr.reconfigure(encoding=\"utf-8\", errors=\"backslashreplace\")" not in text:
                found.append(f"{name} 차단 이유를 PC 기본 인코딩으로 쓰거나 strict 로 쓴다 — `sys.stderr.reconfigure(encoding=\"utf-8\", errors=\"backslashreplace\")`")
        self.assertEqual(found, [], "한국어 윈도(cp949)에서 가드가 꺼지거나 이유가 깨진다:\n" + "\n".join(found))

    def test_docs_do_not_claim_the_tooling_blocks_early_edits(self):
        docs = [d for d in (ROOT / "README.md", ROOT / "ARCHITECTURE.md", ROOT / "PROJECT_MAP.md") if d.is_file()]
        found = [h for pattern in ENFORCEMENT_CLAIMS for h in hits(pattern, files=docs)]
        self.assertEqual(found, [], "승인 전 편집을 도구가 막는다는 주장 — 절차이지 사전 차단이 아니다:\n" + "\n".join(found))

    def test_project_map_points_at_files_that_exist(self):
        names, paths = repo_names()
        missing, in_tree = [], False
        for i, line in enumerate(lines_of(ROOT / "PROJECT_MAP.md"), 1):
            if line.startswith("```"):
                in_tree = not in_tree
                continue
            if in_tree:                                  # 구조도: `├── 이름/   # 설명`
                m = re.search(r"[├└]──\s+([^\s#]+)", line)
                if m and m.group(1).rstrip("/") not in names:
                    missing.append(f"PROJECT_MAP.md:{i}: {m.group(1)}")
                continue
            for token in re.findall(r"`([^`\s]+)`", line):
                if re.search(r"[~$<>*{}]|://", token):
                    continue
                path = token.rstrip("/").split(":")[0]
                if "/" in path:
                    ok = path in paths
                elif re.search(r"\.(?:py|md|json|sh)$", path):
                    ok = path in names
                else:
                    continue
                if not ok:
                    missing.append(f"PROJECT_MAP.md:{i}: {token}")
        self.assertEqual(missing, [], "PROJECT_MAP 이 없는 경로를 가리킨다:\n" + "\n".join(missing))

    def test_audit_keeps_one_handoff_entry(self):
        text = (ROOT / "skills" / "audit" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("### Step 4-b. Keep one audit entry in §5", text, "audit 이 인수인계에 항목 하나만 둔다는 단계가 없음")
        step = text[text.index("### Step 4-b."):].split("\n---\n")[0]
        for needle in ("in place of all the old ones", "Unsure → carry it", "뺀 audit 조치", "(M회차부터)"):
            self.assertIn(needle, step, "옛 조치를 옮기거나 뺀 것을 알리는 말이 빠짐")
        item9 = next(ln for ln in text.splitlines() if ln.startswith("| 9 |"))
        self.assertIn("not the audit's own §5 entry", item9, "정리 후보가 audit 자신의 항목을 다시 짚음")
        for needle in ("`wc -m CLAUDE.md`", "40,000 characters", "`.claude/rules/<area>.md` with a `paths:` list"):
            self.assertIn(needle, item9, "CLAUDE.md 크기를 재고 옮길 곳을 말하는 문장이 빠짐")
        adds = [ln.strip()[:100] for ln in text.splitlines() if re.search(r"\badd 1 \S* ?line\b|add 1 recommended-action line", ln)]
        self.assertEqual(adds, [], "회차마다 한 줄을 더하라는 옛 말이 남음:\n" + "\n".join(adds))

    def test_audit_judges_the_whole_range_and_only_what_it_looked_at(self):
        text = (ROOT / "skills" / "audit" / "SKILL.md").read_text(encoding="utf-8")

        def step(n):
            m = re.search(rf"\n## Step {n}\..*?(?=\n## |\Z)", text, re.S)
            self.assertIsNotNone(m, f"Step {n} 이 없음")
            return m.group(0)

        for needle in ("everything since the previous audit", "`git diff <commit> -- <code paths>`", "Items 3, 4 and 10 are judged from this diff"):
            self.assertIn(needle, step(1), "앞 audit 뒤의 변경 전부를 본다는 말이 빠짐")
        item4 = next(ln for ln in text.splitlines() if ln.startswith("| 4 |"))
        self.assertNotIn("current session", item4, "금지 패턴을 이번 세션의 코드에서만 찾음")
        self.assertIn("change range", item4, "금지 패턴을 어디서 찾는지가 빠짐")
        for n in (2, 3):
            self.assertIn("➖ 확인 못 함", step(n), f"Step {n}: 보지 않은 항목을 적는 말이 없음")
        record = step(4)
        order = record.find("Only after the Step 3 block is written")
        self.assertTrue(0 <= order < record.index("sessions_since_audit: 0"), "결과를 적기 전에 횟수를 0으로 내릴 수 있음")

    def test_screen_checks_look_at_the_keyboard_and_ask_someone_who_did_not_build_it(self):
        rows = {ln.split("|")[1].strip(): ln for ln in (ROOT / "skills" / "gate-b" / "CHECKLIST.md").read_text(encoding="utf-8").splitlines()
                if re.match(r"\| W\d+ \|", ln)}
        self.assertIn("390×400", rows["W1"], "글을 쓰는 휴대폰 화면을 자판이 올라온 높이로 찍는다는 말이 빠짐")
        self.assertIn("W7", rows, "화면을 만들지 않은 검토자 항목이 없음")
        for needle in ("화면을 만들지 않은 Agent", "§Screen Task Check", "그 말과 캡처만"):
            self.assertIn(needle, rows["W7"], "누가 무엇만 보고 하는지가 빠짐")
        detail = (ROOT / "skills" / "SKILL_DETAIL.md").read_text(encoding="utf-8")
        self.assertIn("\n## §Screen Task Check", detail, "W7 이 가리키는 절이 없음")
        section = detail.split("\n## §Screen Task Check", 1)[1].split("\n## ", 1)[0]
        for needle in ("not the plan, your answers, or what you suspect", "right after sending", "**One round.**", "검증 못 함"):
            self.assertIn(needle, section, "검토자에게 줄 것 · 찍을 것 · 멈추는 때가 빠짐")

    def test_commit_up_stays_narrow_and_agrees_with_its_neighbours(self):
        text = (ROOT / "skills" / "commit-up" / "SKILL.md").read_text(encoding="utf-8")
        for needle in ("Never `git add -A`, `git add .` or `git commit -a`", "No `git push`", "through the Skill tool",
                       "stop and ask before any commit"):
            self.assertIn(needle, text, "마무리 스킬의 금지·호출 문장이 빠짐")
        wide = [ln.strip()[:100] for ln in text.splitlines()
                if re.search(r"git push|git add -A|git add \.(?!\w)|git commit -a", ln)
                and not re.search(r"\b(?:No|Never)\b", ln)]
        self.assertEqual(wide, [], "금지 문장 밖에서 넓은 담기·올리기를 말함:\n" + "\n".join(wide))

        def number(pattern, source, what):
            m = re.search(pattern, source)
            self.assertIsNotNone(m, f"{what} 을 찾지 못함")
            return m.group(1)

        gate_e = (ROOT / "skills" / "gate-e" / "SKILL.md").read_text(encoding="utf-8")
        cleanup = (ROOT / "skills" / "doc-cleanup" / "SKILL.md").read_text(encoding="utf-8")
        audit = r"`sessions_since_audit ≥ (\d+)`"
        self.assertEqual(number(audit, text, "commit-up 의 audit 문턱"), number(audit, gate_e, "gate-e 의 audit 문턱"),
                         "audit 문턱이 gate-e 와 다름")
        for var in ("CURRENT_SESSION_FILE", "SESSION_INDEX_FILE"):
            label = re.escape("`${" + var + "}`")
            self.assertEqual(number(label + r" over (\d+)", text, f"commit-up 의 {var} 임계값"),
                             number(label + r" \| (\d+) lines", cleanup, f"doc-cleanup 의 {var} 임계값"),
                             f"{var} 임계값이 doc-cleanup 과 다름")
        closing = gate_e[gate_e.index("## Final output"):]
        self.assertIn("/commit-up", closing, "Gate E 의 끝 안내가 마무리 스킬을 가리키지 않음")
        # 다음 작업은 새 대화에서 — 받은 자료(2026-11-12)의 하네스 대화 둘이 사흘·회차 11~17개를 이어 써 응답마다 42만~47만 토큰이 실렸다
        final = text[text.index("## Final output"):]
        self.assertIn("/clear", final, "마무리 블록이 새 대화를 권하지 않음")
        self.assertIn("/clear", closing, "Gate E 의 끝 안내가 새 대화를 권하지 않음")

    def test_next_action_writers_replace_instead_of_appending(self):
        for name in ("gate-e", "commit-up"):
            text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            line = next((ln for ln in text.splitlines() if "next_action" in ln and "Replace the whole value" in ln), None)
            self.assertIsNotNone(line, f"{name}: next_action 을 통째로 바꾸라는 지시가 없음")
            self.assertIn("drop finished items", line, f"{name}: 끝난 항목을 빼라는 지시가 없음")

    def test_install_heredocs_run_no_shell_inside(self):
        install = (ROOT / "install.sh").read_text(encoding="utf-8")
        found = []
        for m in re.finditer(r"<<(\w+)\n(.*?)\n\1\n", install, re.S):
            start = install.count("\n", 0, m.start()) + 2
            for i, line in enumerate(m.group(2).splitlines()):
                if "`" in line or "$(" in line:
                    found.append(f"install.sh:{start + i}: {line.strip()}")
        self.assertEqual(found, [], "따옴표 없는 heredoc 안의 셸 치환 — bash 가 실행한다:\n" + "\n".join(found))

    def test_init_skeleton_markers_match_doc_table(self):
        lines = lines_of(ROOT / "skills" / "init" / "SKILL.md")
        head = next((i for i, ln in enumerate(lines) if re.match(r"\|\s*Document\s*\|\s*Updated by\s*\|\s*Purpose\s*\|", ln)), None)
        self.assertIsNotNone(head, "init Step 9 의 `| Document | Updated by | Purpose |` 표를 못 찾음")
        allowed = {}
        for ln in lines[head + 2:]:
            m = re.match(r"\|\s*(\w+\.md)\s*\|\s*([^|]+)\|", ln)
            if not m:
                break
            span = re.search(r"Gate ([A-E])(?:\s*[–-]\s*([A-E]))?", m.group(2))
            allowed[m.group(1)] = (None if span is None else
                                   {chr(c) for c in range(ord(span.group(1)), ord(span.group(2) or span.group(1)) + 1)})
        self.assertIn("API_SPEC.md", allowed, "init Step 9 표에 API_SPEC.md 줄이 없음")
        bad, seen, doc = [], 0, None
        for i, ln in enumerate(lines, 1):
            m = re.match(r"\*\*(\w+\.md)\*\*", ln)
            if m:
                doc = m.group(1)
                continue
            marker = re.search(r"<!-- Gate ([A-E])에서 채워짐 -->", ln)
            if marker and allowed.get(doc):
                seen += 1
                if marker.group(1) not in allowed[doc]:
                    bad.append(f"skills/init/SKILL.md:{i}: {doc} 표지 Gate {marker.group(1)} — 표는 {''.join(sorted(allowed[doc]))}")
        self.assertGreater(seen, 0, "init 골격의 Gate 표지를 하나도 못 읽음 — 문서 머리(`**X.md**`) 꼴이 바뀌었는지 본다")
        self.assertEqual(bad, [], "Layer 2 골격의 Gate 표지가 Step 9 표와 다름:\n" + "\n".join(bad))

    def test_vault_ref_keys_added_later_reach_harness_update(self):
        init = (ROOT / "skills" / "init" / "SKILL.md").read_text(encoding="utf-8")
        block = re.search(r"^vault_ref:[^\n]*\n((?:[ \t]+[^\n]*\n)+)", init, re.M)
        self.assertTrue(block, "init Step 3 의 `vault_ref:` 틀을 못 찾음")
        keys = set(re.findall(r"^[ \t]+(?:#[ \t]*)?([a-z_]+):", block.group(1), re.M))
        first = {"enabled", "vault_paths", "hub", "sections", "daily_dir", "daily_head", "daily_tag"}  # v1.26.0
        self.assertLessEqual({"enabled", "vault_paths", "hub"}, keys, "틀의 키를 못 읽음 — 정규식을 본다")
        update = (ROOT / "skills" / "harness-update" / "SKILL.md").read_text(encoding="utf-8")
        axis_h = re.search(r"^### Axis H.*?(?=^---)", update, re.S | re.M).group(0)
        missing = sorted(k for k in keys - first if f"`{k}`" not in axis_h)
        self.assertEqual(missing, [], "/harness-update Axis H 가 건네지 않는 새 vault_ref 키 — 블록이 있는 프로젝트에 닿지 않는다")

    def test_test_files_end_with_their_only_run_line(self):
        files = sorted((ROOT / "hooks").glob("test_*.py"))
        self.assertGreater(len(files), 0, "hooks/test_*.py 를 하나도 못 찾음")
        found = []
        for path in files:
            body = ast.parse(path.read_text(encoding="utf-8")).body
            runs = [i for i, node in enumerate(body) if isinstance(node, ast.If)
                    and any(isinstance(n, ast.Name) and n.id == "__name__" for n in ast.walk(node.test))]
            rel = path.relative_to(ROOT).as_posix()
            if not runs:
                found.append(f"{rel}: 실행 줄이 없다 — 바로 돌리면 시험이 하나도 돌지 않는다")
            elif runs != [len(body) - 1]:
                after = body[runs[0] + 1]
                found.append(f"{rel}:{body[runs[0]].lineno}: 실행 줄 아래 {after.lineno}행부터"
                             f"({getattr(after, 'name', type(after).__name__)} …)는 바로 돌리면 돌지 않는다")
        self.assertEqual(found, [], "시험 파일의 실행 줄은 하나이고 맨 끝이어야 한다:\n" + "\n".join(found))

    def test_escalated_review_runs_at_the_end_of_gate_c(self):
        label = "코드 리뷰:"
        gate_c = (ROOT / "skills" / "gate-c" / "SKILL.md").read_text(encoding="utf-8")
        start, end = gate_c.find("1. **Based on the Gate A"), gate_c.find("2. After implementation")
        self.assertTrue(0 <= start < end, "gate-c Step 1·2 머리를 못 찾음 — 이 단언의 기준을 고친다")
        step1 = gate_c[start:end]
        self.assertIn("/code-review", step1, "gate-c Step 1 이 확대 리뷰를 부르지 않음 — 고친 것의 시험이 Gate D 에서 막힌다")
        self.assertIn(label, step1, "gate-c Step 1 이 리뷰 줄 이름을 정하지 않음")
        gate_d = (ROOT / "skills" / "gate-d" / "SKILL.md").read_text(encoding="utf-8")
        start, end = gate_d.find("## 3-B."), gate_d.find("**Gate B rows**")
        self.assertTrue(0 <= start < end, "gate-d 3-B 머리를 못 찾음 — 이 단언의 기준을 고친다")
        review = gate_d[start:end]
        self.assertIn("gate-c/SKILL.md", review, "gate-d 3-B 가 리뷰를 돌린 Gate C 를 가리키지 않음")
        self.assertIn(label, review, "gate-d 3-B 가 gate-c 와 다른 줄 이름을 찾는다 — 리뷰가 두 번 돈다")

    def test_release_policy_commit_examples_use_korean_titles(self):
        policy = [ROOT / "RELEASE_POLICY.md"]
        self.assertTrue(hits(r'git commit -m "', files=policy), "커밋 예시를 못 찾음 — 이 단언의 기준을 고친다")
        found = hits(r'git commit -m "[^"가-힣]*"', files=policy)
        self.assertEqual(found, [], "한글 없는 커밋 예시 — CLAUDE.md 는 「타입(범위): 한글 제목」이다:\n" + "\n".join(found))

    def test_new_decisions_set_a_dated_check_point(self):
        text = (ROOT / "DECISION_LOG.md").read_text(encoding="utf-8")
        entries = [m for m in (re.match(r"### \[(\d{4}-\d{2}-\d{2})\] (.+)", b) for b in re.split(r"\n(?=### \[)", text)) if m]
        self.assertGreater(len(entries), 0, "결정 항목을 못 나눔 — 이 단언의 기준을 고친다")
        found = []
        for m in entries:
            if m.group(1) < "2026-12-16":
                continue
            point = re.search(r"^- \*\*확인 시점\*\*:(.*)$", m.string, re.M)
            if not point or not re.search(r"\d{4}-\d{2}-\d{2}", point.group(1)):
                found.append(f"[{m.group(1)}] {m.group(2)[:60]} — 확인 시점:{point.group(1)[:60] if point else ' (줄 없음)'}")
        self.assertEqual(found, [], "확인 시점에 날짜가 없다 — 「사건 N회 또는 YYYY-MM-DD 중 먼저」로 쓴다:\n" + "\n".join(found))

    def test_every_decision_has_a_result_line(self):
        text = (ROOT / "DECISION_LOG.md").read_text(encoding="utf-8")
        entries = [m for m in (re.match(r"### \[(\d{4}-\d{2}-\d{2})\] (.+)", b) for b in re.split(r"\n(?=### \[)", text)) if m]
        self.assertGreater(len(entries), 0, "결정 항목을 못 나눔 — 이 단언의 기준을 고친다")
        found = [f"[{m.group(1)}] {m.group(2)[:60]}" for m in entries if not re.search(r"^- \*\*결과\*\*:", m.string, re.M)]
        self.assertEqual(found, [], "결과 줄이 없다 — 보고서는 `- **결과**:` 줄이 있고 빈 항목만 대기 예측으로 센다. 판정 전이면 빈 줄로 둔다:\n"
                         + "\n".join(found))

    def test_vault_names_are_single_quoted_in_commands(self):
        text = (ROOT / "skills" / "vault-ref" / "SKILL.md").read_text(encoding="utf-8")
        commands = re.findall(r"`(git [^`\n]*<[^`\n]*)`", text)
        self.assertTrue(commands, "vault-ref 의 git 명령 틀을 못 찾음 — 이 단언의 기준을 고친다")
        found = [f"{c} — {m}" for c in commands for m in re.findall(r"(?<!')<[^<>]+>(?!')", c)]
        self.assertEqual(found, [], "볼트에서 온 이름은 작은따옴표로 감싼다 — 큰따옴표 안의 `$(…)`·백틱은 셸이 실행한다:\n"
                         + "\n".join(found))

    def test_gate_a_picks_the_task_and_shows_the_others_at_approval(self):
        read = lambda name: (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        gate_a = read("gate-a")
        start, end = gate_a.find("#### 0-Task"), gate_a.find("#### 0-Direction")
        self.assertTrue(0 <= start < end, "gate-a 에 방향을 묻기보다 앞선 `0-Task` 단계가 없음")
        step = gate_a[start:end]
        needed = ("do not ask", "`next_action`", "can start now", "`- **고른 작업**:", "`- **다른 후보**:", "Ask only when")
        self.assertEqual([n for n in needed if n not in step], [], "`0-Task` 에 빠진 것")
        final = read("gate-b").split("## Final output", 1)[1]
        self.assertTrue("**고른 작업**" in final and "**다른 후보**" in final, "gate-b 의 승인 요청이 다른 후보를 보이지 않는다")
        for name in ("gate-e", "commit-up"):
            line = next((l for l in read(name).splitlines() if "`next_action`" in l and "Replace the whole value" in l), "")
            self.assertIn("a task that can start now", line, f"{name} 가 `next_action` 에 시작할 수 있는 작업을 남기게 하지 않는다")

    def test_gate_a_asks_direction_before_the_plan(self):
        gate_a = (ROOT / "skills" / "gate-a" / "SKILL.md").read_text(encoding="utf-8")
        start, plan = gate_a.find("#### 0-Direction"), gate_a.find("\n1. **After reading all related files**")
        self.assertGreater(plan, 0, "gate-a 의 계획 쓰기 단계를 못 찾음 — 이 단언의 기준을 고친다")
        self.assertTrue(0 <= start < plan, "gate-a 에 계획 쓰기보다 앞선 `0-Direction` 단계가 없음")
        step = gate_a[start:gate_a.index("\n#### ", start + 1)]
        needed = {"묻는 조건": "**Two or more", "질문 도구": "`AskUserQuestion`",
                  "묻지 않는 조건": "**One way, or already settled** → do not ask.",
                  "자율 레인 예외": "**After 「자율 레인 승인」** (`§Lane Loop` included) → do not ask",
                  "답은 승인이 아님": "not Gate A approval", "기록": "`### 방향`"}
        missing = [name for name, text in needed.items() if text not in step]
        self.assertEqual(missing, [], "`0-Direction` 에 빠진 것")
        detail = (ROOT / "skills" / "SKILL_DETAIL.md").read_text(encoding="utf-8")
        loop = re.search(r"^## §Lane Loop.*?(?=^## |\Z)", detail, re.S | re.M)
        self.assertTrue(loop, "SKILL_DETAIL 의 `§Lane Loop` 절을 못 찾음")
        self.assertIn("**Choices the plan leaves open**", loop.group(0), "자율 레인 예외가 가리키는 선택 규칙이 `§Lane Loop` 에 없음")

    def test_gate_c_goes_on_to_gate_d_and_gate_d_stops(self):
        gate_c = (ROOT / "skills" / "gate-c" / "SKILL.md").read_text(encoding="utf-8")
        start = gate_c.find("\n4. **Go on to Gate D in the same response**")
        self.assertGreater(start, 0, "gate-c Step 4 가 Gate D 로 이어 가지 않음")
        step4 = gate_c[start:gate_c.index("\n> ", start)]
        needed = {"계획 밖": "the plan does not list", "시험 충돌": "「명세·시험 충돌」", "사람만 할 일": "only the user can do",
                  "되돌리기": "발동", "구현만": "「구현까지만」"}
        self.assertEqual([k for k, v in needed.items() if v not in step4], [], "gate-c Step 4 에서 빠진 멈춤 조건")
        self.assertRegex((ROOT / "skills" / "gate-d" / "SKILL.md").read_text(encoding="utf-8"), r"\n7\. STOP", "gate-d 가 끝에서 멈추지 않음")
        old = hits(r"Gate C 확인 후|/gate-c \| Code implementation \| Await user confirmation|after the user confirms Gate C",
                   files=shipped_files() + [ROOT / "README.md"])
        old = [h for h in old if "test_engine_lint.py" not in h]
        self.assertEqual(old, [], "옛 「Gate C 뒤 확인 대기」 문장:\n" + "\n".join(old))

    def test_gate_e_goes_on_to_the_local_commit_and_names_when_not_to(self):
        skill = {n: (ROOT / "skills" / n / "SKILL.md").read_text(encoding="utf-8")
                 for n in ("gate-c", "gate-d", "gate-e", "commit-up", "doc-cleanup")}
        gate_e = skill["gate-e"]
        start = gate_e.find("\n6. **Commit**")
        self.assertGreater(start, 0, "gate-e 에 커밋 단계(Step 6)가 없음")
        step6 = gate_e[start:gate_e.index("\n---\n", start)]
        needed = {"commit-up 호출": "call the `commit-up` skill", "push 안 함": "Never a push", "일괄 실행": "C~E·D~E batch",
                  "카드 지적": "「지적: …」", "Gate D 기록 없음": "「Gate D 표지 없음」 (record it, then wait", "Gate E 만": "「Gate E 만」",
                  "커밋 금지": "「커밋은 하지 마라」", "프로젝트 규칙": "`CLAUDE.md` makes commits wait", "목표 Phase": "target-Phase loop",
                  "연속 작업": "`[연속]`"}
        self.assertEqual([k for k, v in needed.items() if v not in step6], [], "gate-e Step 6 에서 빠진 것")
        closing = skill["gate-d"][skill["gate-d"].index("## Final output"):]
        self.assertEqual([w for w in ("로컬 커밋까지", "push 는 하지 않음", "「Gate E 만」", "「Gate E 진행하고 올려라」")
                          if w not in closing], [], "gate-d 의 끝 안내가 「Gate E 진행」이 커밋까지라는 것과 올리기까지 시키는 말을 미리 알리지 않음")
        batch = skill["gate-c"][skill["gate-c"].index("## Batch runs"):skill["gate-c"].index("## Autonomous lane")]
        self.assertIn("**Ends before the commit**", batch, "gate-c 의 일괄 실행 절이 커밋 앞에서 끝난다고 적지 않음")
        lane = skill["gate-c"][skill["gate-c"].index("## Autonomous lane"):]
        self.assertIn("「카드 승인」 lets Gate E go on to the commit", lane, "레인은 일괄 실행처럼 돈다고 했으니 커밋이 다르다고 적어야 한다")
        self.assertIn("「남은 실패도 그대로 커밋됩니다」", closing, "실패가 남은 Gate D 가 커밋된다는 것을 알리지 않음")
        self.assertIn("「커밋하지 않음 — {까닭}」", gate_e[gate_e.index("**④"):], "커밋 앞에서 멈춘 까닭을 말하지 않음")
        self.assertIn("ends in a FAIL → stop before Step 3", skill["commit-up"], "방향 점검이 FAIL 인데 커밋까지 간다")
        cleanup = skill["doc-cleanup"][skill["doc-cleanup"].index("## Final output"):]
        self.assertRegex(cleanup, r"Called by `/commit-up` → print neither", "doc-cleanup 이 불렸을 때도 끝 블록을 냄")
        records = skill["commit-up"][skill["commit-up"].index("## Step 5"):skill["commit-up"].index("## Never")]
        self.assertIn("Only after the work commit went in", records, "작업 커밋이 막혔는데 기록만 커밋할 수 있음")
        self.assertEqual(hits(r"\(Gate E WORKLOG·아카이브\)가 시작|블록\) 보존됨",
                              files=sorted((ROOT / "skills").rglob("*.md")) + [ROOT / "README.md"]), [], "옛 끝 안내가 남음")

    def test_gate_c_runs_only_new_tests_and_stops_before_changing_an_expectation(self):
        """GATE-C-NEWTEST-1 (2026-12-19) — Gate C 는 이번에 쓰거나 바꾼 시험만 돌린다. 사람 없이 시험을 코드에 맞춰 고치는 길을
        막는 문장(기대값 변경은 멈춤 · 자율 레인은 막힘)이 다듬다가 빠지지 않게, 옛 「Gate C 는 시험을 돌리지 않는다」가 남지 않게."""
        gate_c = (ROOT / "skills" / "gate-c" / "SKILL.md").read_text(encoding="utf-8")
        needed = {"범위": "runs only the tests it wrote or changed", "시험 코드 오류": "An error inside the test code itself",
                  "기대값은 멈춤": "Changing what a test expects is not settled here", "충돌 이름": "「명세·시험 충돌」",
                  "멈춤": "and STOP — the user decides which side is wrong", "Gate D 에 남는 것": "stay in Gate D",
                  "자율 레인": "a plan-settled code fix does not clear is a 막힘", "기록 줄": "새 시험 확인:"}
        missing = [name for name, text in needed.items() if text not in gate_c]
        self.assertEqual(missing, [], "gate-c 의 새 시험 실행 규칙에서 빠진 것")
        found = hits(r"Tests and builds run only in Gate D|Gate C still runs no tests|never inside Gate C",
                     files=shipped_files() + [ROOT / "README.md"])
        self.assertEqual(found, [], "옛 「Gate C 는 시험을 돌리지 않는다」 문장:\n" + "\n".join(found))

    def test_gate_c_breaks_the_code_on_purpose_while_tests_can_still_be_written(self):
        read = lambda *p: (ROOT / "skills").joinpath(*p).read_text(encoding="utf-8")
        gate_c = read("gate-c", "SKILL.md")
        rule = next((l for l in gate_c.splitlines() if "runs only the tests it wrote or changed" in l), "")
        for needle in ("§Breaking the Code on Purpose", "in a copy", "gets a new case now"):
            self.assertIn(needle, rule, "gate-c 의 새 시험 실행 규칙")
        self.assertIn("`일부러 망가뜨리기: 잡음 N/M", gate_c, "Gate C 블록의 기록 줄")
        self.assertNotRegex(gate_c, r"(?i)mutations?[^.\n]*stay in Gate D", "Gate D 에 없는 일을 맡긴다고 적음")
        section = re.search(r"^## §Breaking the Code on Purpose[^\n]*\n(.*?)^## ", read("SKILL_DETAIL.md"), re.M | re.S)
        self.assertTrue(section, "SKILL_DETAIL 의 `§Breaking the Code on Purpose` 절을 못 찾음")
        for needle in ("Never break the working tree", "unbroken first", "Do not change\n   an existing expectation", "Delete the copy"):
            self.assertIn(needle, section[1])
        # 파이썬은 원본의 수정 시각(초)과 크기만 보고 앞의 컴파일 결과를 다시 쓴다(STALE-PYC-1) — 적힌 설정이 정말 막는지 본다
        setting = re.search(r"`export (PYTHONDONTWRITEBYTECODE)=(1)`", section[1])
        self.assertTrue(setting, "사본에서 파이썬 컴파일 결과를 끄라는 줄이 없음")
        self.assertLess(setting.start(), section[1].index("unbroken first"), "첫 실행부터 꺼야 앞의 결과가 남지 않는다")
        for env, seen in (({}, "1"), ({setting[1]: setting[2]}, "2")):
            with tempfile.TemporaryDirectory() as tmp:
                code, base = pathlib.Path(tmp, "broken_copy.py"), {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
                for value in "12":          # 같은 초에 같은 크기로 바꾼 것
                    code.write_text(f"print({value})\n", encoding="utf-8")
                    os.utime(code, (1_700_000_000, 1_700_000_000))
                    out = subprocess.run([sys.executable, "-c", "import broken_copy"], cwd=tmp, env={**base, **env},
                                         capture_output=True, text=True, timeout=60).stdout.strip()
                self.assertEqual(out, seen, "컴파일 결과를 끈 설정" if env else "이 파이썬은 옛 결과를 다시 쓰지 않는다 — 규칙이 아직 필요한지 본다")
        # 시각에 기대는 시험은 하나씩 돌리면 통과한다(RUN-AT-ONCE-1). 적힌 명령을 그대로 돌려 실패한 시험의 기록이 남는지 본다
        self.assertIn("동시 실패 F/N", gate_c)
        command = re.search(r"`(for r in 1 2; do for i in \$\(seq 16\); do .*?; done)`", section[1])
        self.assertTrue(command, "동시에 돌리는 명령을 못 찾음")
        if shutil.which("bash"):
            with tempfile.TemporaryDirectory() as tmp:
                # 첫 묶음의 한 번만 실패하는 시험 — 폴더 만들기는 한 번만 성공한다
                once = """bash -c 'if mkdir "$T/first" 2>/dev/null; then echo FAILED-HERE; exit 1; fi'"""
                out = subprocess.run(["bash", "-c", command[1].replace("<test command>", once)], env={**os.environ, "T": tmp},
                                     stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=60).stdout
                self.assertRegex(out, r"^실패 1\.\d+\n$")
                logs = sorted(pathlib.Path(tmp).glob("*.log"))
                self.assertEqual(len(logs), 32, "뒤 묶음이 앞 묶음의 기록을 덮어씀")
                self.assertEqual(sum("FAILED-HERE" in p.read_text(encoding="utf-8") for p in logs), 1)

    def test_another_windows_session_is_not_overwritten_or_committed(self):
        read = lambda *p: (ROOT / "skills").joinpath(*p).read_text(encoding="utf-8")
        gate_a = read("gate-a", "SKILL.md")
        step2 = gate_a[gate_a.index("2. Update the plan document"):]
        check, first_write = step2.find('`head -6 "${CURRENT_SESSION_FILE}"`'), step2.find("- Plan document(s)")
        self.assertTrue(0 < check < first_write, "gate-a 가 문서를 쓰기 전에 세션 문서를 다시 읽지 않음")
        self.assertIn("§Another Window's Session", step2[check:first_write])
        section = re.search(r"^## §Another Window's Session\n(.*?)^## ", read("SKILL_DETAIL.md"), re.M | re.S)
        self.assertTrue(section, "SKILL_DETAIL 의 `§Another Window's Session` 절을 못 찾음")
        for needle in ("<archive_path>/HOLD_", "Do not start Gate C while the other session is open", "막힘"):
            self.assertIn(needle, section[1])
        commit_up = read("commit-up", "SKILL.md")
        stage = commit_up[commit_up.index("## Step 3"):commit_up.index("## Step 4")]
        self.assertRegex(stage, r"another window|Another window")
        self.assertIn("unedited and unstaged", stage)

    def test_minimalism_ladder_stays_retired(self):
        found = hits(r"(?i)ponytail|미니멀리즘 래더|0-Ladder|R-4-6", files=skills_and_readme() + [ROOT / "skills" / "SKILL_DETAIL.md"])
        self.assertEqual(found, [], "은퇴한 래더 낱말:\n" + "\n".join(found))

    def test_checklist_sections_match_the_area_script(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import gate_areas
        text = (ROOT / "skills" / "gate-b" / "CHECKLIST.md").read_text(encoding="utf-8")
        sections = re.findall(r"^## ([a-z]+) —", text, re.M)
        self.assertEqual(sorted(sections), sorted({"common", *gate_areas.AREAS}),
                         "점검표 절과 영역 스크립트의 영역이 다름 — 켠 영역의 검증이 빠지거나 아무도 켜지 않는 절이 생긴다")
        ids = re.findall(r"^\| ([A-Z]+\d+) \|", text, re.M)
        self.assertGreater(len(ids), 40, "항목 ID 를 못 읽음 — 이 단언의 기준을 고친다")
        dup = sorted(i for i, n in collections.Counter(ids).items() if n > 1)
        self.assertEqual(dup, [], "같은 ID 가 두 번 — Gate D 결과가 어느 행인지 갈리지 않는다")

    def test_references_open_from_the_skill_folder_and_the_checklist_is_printed_by_area(self):
        detail = (ROOT / "skills" / "SKILL_DETAIL.md").read_text(encoding="utf-8")
        titles = [ln[3:].strip() for ln in detail.splitlines() if ln.startswith("## §")]
        wrong, count = [], 0
        for path in sorted((ROOT / "skills").glob("*/SKILL.md")):
            for i, line in enumerate(lines_of(path), 1):
                if line.startswith("# "):       # 프로젝트 설정 파일에 넣는 주석 — 스킬 폴더에서 여는 글이 아니다
                    continue
                for before, section in re.findall(r"(\S*?)SKILL_DETAIL\.md(?:`? (§[^`)·.;,]+))?", line):
                    count += 1
                    if not before.endswith("../") or (section and not any(t.startswith(section.strip()) for t in titles)):
                        wrong.append(f"{path.relative_to(ROOT)}:{i}: {before}SKILL_DETAIL.md {section}")
        self.assertGreater(count, 20, "참조를 못 읽음 — 이 단언의 기준을 고친다")
        self.assertEqual(wrong, [], "스킬 폴더에서 열리지 않는 자리이거나 없는 절:\n" + "\n".join(wrong))
        step1 = GATE_B.read_text(encoding="utf-8")
        step1 = step1[step1.index("## Step 1."):step1.index("## Step 2.")]
        self.assertIn('gate_areas.py" --checks "${CLAUDE_SKILL_DIR}/CHECKLIST.md" common', step1)
        self.assertIn("No table printed → `Read` the file", step1)
        # 「not the whole file」라고만 적었을 때 비교 대화 3개 중 2개가 계획을 쓰기 전에 통째로 열었다
        self.assertIn("Do not open `CHECKLIST.md`, also not while planning", step1)

    def test_git_diff_instructions_say_how_new_files_are_seen(self):
        """규칙 62. `git diff` 는 추적 안 된 새 파일을 빼놓는다 — 비밀값 검사 · 되돌리기 확인 · 검토 카드가 같은 까닭으로 새 파일을 못 봤다."""
        silent, count = [], 0
        for path in sorted((ROOT / "skills").rglob("*.md")):
            for i, line in enumerate(lines_of(path), 1):
                # 명령 없이 「diff 에서 … grep」이라고만 적어도 `git diff | grep` 으로 돌린다(점검표 W4)
                if re.search(r"`[^`]*\bgit diff\b[^`]*`", line) or re.search(r"\bdiff 에서.*\bgrep\b", line):
                    count += 1
                    if not re.search(r"새 파일|new file|ls-files", line):
                        silent.append(f"{path.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
        self.assertGreater(count, 1, "`git diff` 를 적은 줄을 못 읽음 — 이 단언의 기준을 고친다")
        self.assertEqual(silent, [], "새 파일을 어떻게 보는지 말하지 않은 `git diff`:\n" + "\n".join(silent))
        # 아직 만들지 않은 파일이 하나라도 끼면 `git stash push -- <파일들>` 은 오류로 끝나고 아무것도 치우지 않는다
        for name in ("gate-c", "gate-d"):
            text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertRegex(text, r"git stash push -u -m \"" + name + r" rollback\" -- <plan files git status lists>", name)

    def test_companion_skills_reach_the_gate_that_calls_them(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import companion_skills
        import gate_areas
        gate = ROOT / "skills"
        known = {(name, area) for names, area, _ in companion_skills.KNOWN for name in names}
        table = (gate / "gate-b" / "COMPANIONS.md").read_text(encoding="utf-8").split("## 설치", 1)[0]
        shown = {(name, area) for area, name in re.findall(r"^\| ([a-z]+) \| `([a-z0-9-]+)`", table, re.M)}
        self.assertEqual(shown - known, set(), "표에는 있는데 스크립트가 모르는 스킬 — 설치해도 불리지 않는다")
        self.assertEqual(known - shown, {("vercel-react-best-practices", "web")}, "스크립트는 아는데 표에 없는 스킬(별명 하나는 예외)")
        self.assertEqual({a for _, a in known} - {"common", *gate_areas.AREAS}, set(), "없는 영역")
        checklist = (gate / "gate-b" / "CHECKLIST.md").read_text(encoding="utf-8")
        rows = {area: set(re.findall(r"^\| ([A-Z]+\d+) \|", body, re.M))
                for area, body in re.findall(r"^## ([a-z]+) —[^\n]*\n(.*?)(?=^## |\Z)", checklist, re.M | re.S)}
        prefixes = {(re.match(r"[A-Z]+", i).group(), area) for area, ids in rows.items() if area != "common" for i in ids}
        self.assertEqual(prefixes, set(gate_areas.ROW_AREAS.items()), "점검표의 항목 ID 머리글자와 gate_areas.ROW_AREAS 가 다르다")
        for names, area, when in companion_skills.KNOWN:
            self.assertRegex(when, r"^Gate [CD]\b", names)
            self.assertLessEqual(set(re.findall(r"\b[A-Z]+\d+\b", when)), rows[area], f"{names}: 점검표의 {area} 절에 없는 행")
        self.assertEqual([n for n, _ in known if n in checklist], [], "점검표는 Gate D 가 읽지 않는다 — 스킬 이름은 스크립트가 찍는다")
        for g in "bcd":
            self.assertIn("「보조 스킬 —」", (gate / f"gate-{g}" / "SKILL.md").read_text(encoding="utf-8"), f"gate-{g}")

    def test_state_dir_copies_stay_identical(self):
        copies = {}
        for path in (p for p in shipped_files() if p.suffix == ".py"):
            text = path.read_text(encoding="utf-8")
            for node in ast.parse(text).body:
                if isinstance(node, ast.FunctionDef) and node.name == "state_dir":
                    copies[path.relative_to(ROOT).as_posix()] = ast.get_source_segment(text, node)
        self.assertEqual(tuple(sorted(copies)), STATE_DIR_HOOKS,
                         "state_dir() 를 가진 훅이 목록과 다르다 — 새 훅이 사본을 가지면 STATE_DIR_HOOKS 에 더한다")
        first = copies[STATE_DIR_HOOKS[0]].splitlines()
        diffs = []
        for name in STATE_DIR_HOOKS[1:]:
            lines = copies[name].splitlines()
            at = next((i for i, (a, b) in enumerate(zip(first, lines)) if a != b), None)
            if at is None and len(first) != len(lines):
                at = min(len(first), len(lines))
            if at is not None:
                got = lines[at].strip() if at < len(lines) else "(끝)"
                diffs.append(f"{name}: 함수 {at + 1}째 줄 「{got}」 — {STATE_DIR_HOOKS[0]} 와 다르다")
        self.assertEqual(diffs, [], "state_dir() 사본 다섯이 어긋났다 — 다섯 곳을 함께 고친다:\n" + "\n".join(diffs))

    def test_hooks_keep_state_out_of_the_shared_temp_dir(self):
        found = []
        for path in (p for p in shipped_files() if p.suffix == ".py"):
            rel = path.relative_to(ROOT).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
            docs = {id(n.body[0].value) for n in ast.walk(tree)
                    if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                    and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute):
                    what = node.attr if node.attr in ("gettempdir", "tempdir") and getattr(node.value, "id", "") == "tempfile" else ""
                elif isinstance(node, ast.Name):
                    what = node.id if node.id == "gettempdir" else ""
                elif isinstance(node, ast.alias):
                    what = node.name if node.name in ("gettempdir", "tempdir") else ""
                elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                    what = (repr(node.value) if node.value in ("TMPDIR", "TEMP", "TMP") or node.value.startswith("/tmp")
                            else "")
                else:
                    what = ""
                if not what:
                    continue
                func = parent.get(node)
                while func is not None and not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    func = parent.get(func)
                name = func.name if func is not None else "<모듈>"
                if name != "state_dir" and (rel, name) not in TEMP_DIR_EXCEPTIONS:
                    found.append(f"{rel}:{getattr(node, 'lineno', '?')} {name}() 에서 {what}")
        self.assertEqual(found, [], "공유 임시 폴더를 state_dir() 밖에서 쓴다 — 상태 파일은 state_dir() 로, 꼭 필요하면 "
                         "TEMP_DIR_EXCEPTIONS 에 이유와 함께:\n" + "\n".join(found))

    def test_session_id_header_is_read_one_way(self):
        head = r"\*\*세션 ID\*\*:\s*"
        reads = {}
        for path in (p for p in shipped_files() if p.suffix == ".py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and head + "(" in node.value:
                    group = node.value.split(head, 1)[1]
                    reads.setdefault(path.relative_to(ROOT).as_posix(), []).append(group[:group.index(")") + 1])
        self.assertGreaterEqual(len(reads), 5, f"머리 줄을 읽는 식을 찾지 못했다 — 이 검사가 헛돈다: {reads}")
        wrong = {f: g for f, g in reads.items() if set(g) != {SESSION_ID_CHARS}}
        self.assertEqual(wrong, {}, f"세션 ID 를 다른 글자 집합으로 읽는다 — {SESSION_ID_CHARS} 로 맞춘다")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    unittest.main(verbosity=2)
