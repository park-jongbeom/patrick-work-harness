# Gate B checklist — common axes and area checks

Printed by area in `gate-b/SKILL.md` Step 1 (`hooks/gate_areas.py --checks`). Not loaded with the skill, so it does not count against the Gate skill budget.

- **Turn on only what applies.** Common axes C1–C4 and C8 are always on; every other row is on only when its 적용 조건 holds for this plan.
  Do not list rows that are off — write one line 「조건 불충족으로 제외 n개」.
- **Answer with evidence.** 계획의 답 is a plan sentence, a `file:line`, or the output of a command run in this session. 「확인했다」 alone
  is not an answer — self-correction without an outside signal makes models worse, not better.
- **Write the Gate D 검증 cell so it can be run on its own**: name which flows, states and inputs, and what counts as a pass (a count, a size, a
  text on screen). 「세 상태 캡처」 or 「버튼 크기 측정」 alone cannot fail. The fresh-context reviewer gets this cell but not 계획의 답.
- **Gate D runs the same row.** Its result is 통과 · 실패 · 검증 못 함 · 잘못 켬. A row that cannot be run is
  `검증 못 함 — <이유> · 대신 한 것 <…> · 사용자가 할 확인 <한 줄>` and never counts as passed.
- **검토자** column: **●** = when this row is on, the fresh-context reviewer runs (`fresh_review.py`). A conditional cell
  (「되돌리기 어려우면 ●」) is decided when the block is written — copy ● or —, never the condition. **기계** = a deterministic check
  replaces review. **—** = no reviewer for this row.
- Sources are short names (standard · incident · study · the harness's own records). Area names match `hooks/gate_areas.py` `AREAS`.

## common — 공통 축

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| C1 | 사실 주장·영향 범위 | 계획이 기대는 사실(칼럼 길이, 키 존재, 설정값)마다 확인 명령과 결과. 바꾸는 반환값·스키마·문구를 쓰는 곳(시험 포함)의 grep 결과 | 계획의 명령을 다시 돌려 같은 결과인지, grep 이 찾은 곳이 모두 고쳐졌거나 시험됐는지 | 항상 | — | 자체: 전제 오류 6 · 영향 범위 누락 5 · Google 설계 문서 |
| C2 | 완료 증명 | 완료를 판정할 시험 가능한 문장. 성공·실패 경로 시험 각 1개 이상. **실제 사용 경로를 한 번 돌릴 수단**(영역 행 참조). 시험 파일을 고치면 그 이유 | 시험 실행 결과, 실제 경로 실행 증거. 실제 경로는 진짜 데이터가 아닌 사본에서 돌린다 — 폴더를 복사해도 포트·사용자 서비스·홈 폴더·DB 는 함께 쓰므로, 이 작업이 닿는 것마다 어떻게 따로 두는지 적는다. 시험 변경이 계획에 적힌 것뿐인지 | 항상(문서는 DOC 행이 대신) | — | 통과 패치 29.6% 가 정답과 다름(ICSE 2026) · METR · ImpossibleBench · 자체: 48/48 통과 뒤 빈 글 배포 |
| C3 | 실패하면 무엇이 남나 | 외부 호출·쓰기·파일 기록이 중간에 실패하면 남는 상태(부분 적재, 빈 파일, 덮어쓴 값)와 막는 수단(트랜잭션, 원자적 쓰기, 보상). 오류를 삼키는 곳이 없는지 | 실패 주입 시험 1개 이상(예외·타임아웃·쓰기 중단). 오류 무시·너무 넓은 catch grep | 항상(실패 경로가 없으면 이유 한 줄) | — | Yuan OSDI 2014(치명 실패 92% 가 오류 처리) · 자체: 확대 리뷰 실패/복구 16건 |
| C4 | 되돌리기 | 되돌리는 법과 걸리는 시간. 되돌릴 수 없는 부분(데이터 삭제·변환, 공개된 것, 사용자 기기에 깔린 것)과 대비(백업·플래그) | 되돌림 명령을 한 번 실제로 실행, 못 하면 검증 못 함 | 항상(git 으로 되돌리면 한 줄) | 되돌리기 어려우면 ● | SRE Workbook · GitLab 2017 |
| C5 | 신뢰 경계 | 새로 들어오는 신뢰할 수 없는 입력과 닿는 곳(쿼리·HTML·셸·로그·프롬프트). 새로 나가는 정보(오류 원문, 헤더, 응답 시간 차이, 로그). 무한히 커질 수 있는 기억·큐·한도 | 영역 보안 행의 시험. 오류 응답에 내부 정보가 없는지 | 외부 입력·권한·출력 형식·로그를 바꿀 때 | ● | Veracode 2025 · Perry 2023 · 자체: 보안 지적 15 중 약 10 이 옛 인라인 표 밖 |
| C6 | 재실행·중복·동시 | 두 번 실행되거나(재시도, 중복 전달, 재실행) 동시에 실행될 수 있는 경로와 결과를 같게 하는 수단 | 2회 실행 비교, 동시 실행 시험(영역 행) | 상태를 바꾸는 작업, 예약 작업, 스크립트 | ● | AWS REL04-BP04 · Kubernetes CronJob · Jepsen |
| C7 | 새 의존성 | 새 패키지·액션·이미지의 이름, 레지스트리 실재 확인, 버전·해시 고정 | 잠금 파일 diff, 레지스트리 조회, 알려진 취약점 검사 | 의존성 추가·변경 | 기계 | 패키지 환각 5.2%·21.7% · tj-actions(CVE-2025-30066) |
| C8 | 비밀값 | 새로 쓰는 키·토큰·비밀번호·인증서를 어디서 읽는지(비밀 저장소·환경 파일·CI 비밀). 코드·설정·시험·로그에 값이 없다는 확인 | diff 와 새 파일에 비밀 꼴 검사(`gitleaks` 또는 `{ git diff HEAD; git ls-files -o --exclude-standard -z | xargs -0 cat; } | grep -nEi 'api[_-]?key|secret|token|passw|BEGIN .*PRIVATE KEY'`) — 찾으면 실패. `git diff` 만으로는 새 파일이 안 보인다 | 항상(문서만 바꾸면 한 줄) | 기계 | OWASP ASVS V13.3 · 옛 Gate D 인라인 표의 상시 항목 |

## backend — 백엔드/API

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| B1 | 객체·기능·필드 권한 | 객체·기능·필드별 접근 규칙(누가 읽고 쓰나, 테넌트 경계) | 계정 A 토큰으로 B 의 객체에 GET/PUT/DELETE → 403/404·B 불변. 일반 사용자로 관리 기능 → 403. 허용 밖 필드(`role`, `owner_id`) 주입 → 저장 안 됨 | 객체 ID 를 받음, 역할 2개 이상, 본문을 모델에 바인딩 | ● | OWASP API1·3·5 · ASVS V8 · GitHub 2012 |
| B2 | 인증과 보안 기본값 | 새 라우트의 인증 여부, 프레임워크·프로파일별 보안 기본값(CORS, CSRF, 기본 로그인) 차이 | 토큰 없음·만료·위조 → 401. 라우트와 인증 미들웨어 대조. 운영 프로파일로 띄워 preflight·주요 경로 호출 | 새 엔드포인트, 보안 설정·프레임워크 버전·프로파일 변경 | ● | OWASP API2 · 자체: 운영 메인이 강제 로그인으로 회귀 |
| B3 | 노출과 고갈 | 오류·헤더·응답 시간이 내부 상태나 계정 존재를 드러내지 않는 방식. 사용자별·전역 한도, 크기 상한, 캐시·기억 상한 | 오류 응답에 스택·환경변수 이름 없음. 있는/없는 계정 응답 비교. 한도+1 → 429, 크기 초과 → 400/413 | 공개 엔드포인트, 인증 흐름, 비용 큰 연산, 캐시 추가 | ● | OWASP API4·6 · ASVS 2.4.1 · 자체: 응답 시간 노출, 재전송 기억 DoS |
| B4 | 멱등과 경쟁 | 재시도·중복 전달 경로와 멱등 수단(Idempotency-Key, 유일 제약, 조건부 UPDATE). read→decide→write 지점과 직렬화 수단(원자 UPDATE, `FOR UPDATE`, 버전 칼럼) | 같은 키 2회 → 부작용 1회·같은 응답, 다른 본문 → 422, 동시 2회 → 1회. 한도 N 에 N+k 병렬 → 성공 ≤ N. 두 DB 세션 끼워 넣기 → 갱신 유실 없음 | 상태를 바꾸는 엔드포인트·웹훅·소비자, 잔액·재고·한도 | ● | IETF Idempotency-Key 초안 · Stripe · ASVS 2.3.4 · PortSwigger · 자체: 한도 검사 경쟁 |
| B5 | 바깥으로 나가는 호출 | 외부 호출마다 타임아웃과 근거, 재시도 위치(한 층)·상한·백오프+지터·대상 오류(4xx 제외), 실패 때 사용자에게 보이는 동작. 사용자 URL 조회면 차단 대상(메타데이터 IP, 루프백, 사설망, 리다이렉트) | 스텁으로 지연·500·400·429 주입 → 예산 안 반환, 재시도 = 상한, 4xx 재시도 0. SSRF 주소 거부 | 외부 HTTP·DB·큐 호출 추가·변경, 사용자 제공 URL | SSRF 면 ● | AWS Builders' Library · Google SRE · OWASP API7 |
| B6 | 계약 호환 | 요청·응답 필드의 삭제·이름·타입·의미 변경과 소비자 목록(응답 모양을 비교하는 기존 시험 포함) | 명세 diff, 소비자 시험 실행, 운영 응답 표기(snake/camel) 확인 | 다른 저장소·화면이 쓰는 API 변경 | — | Google AIP-180 · 자체: 운영 응답 표기 불일치 |

## db — DB·마이그레이션

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| D1 | 운영 스키마 확인 | 운영(또는 사본)에만 있는 뷰·트리거·권한·데이터 길이를 조회한 결과와 마이그레이션이 부딪히는지 | 읽기 전용 카탈로그 질의(의존 뷰, GRANT, 최대 길이). 접근이 없으면 검증 못 함 + 사용자가 돌릴 질의 | 운영 DB 에 적용되는 마이그레이션 | ● | 자체: 운영 전용 뷰로 기동 실패, varchar(20) 전제 오류, GRANT 누락 |
| D2 | 잠금과 무중단 | DDL 마다 잠금 수준·재작성 여부·테이블 크기. expand/contract 단계, 구버전 앱과의 공존 구간 | `squawk`·strong_migrations 경고 0(또는 사유), `lock_timeout`, 인덱스 `CONCURRENTLY`, 제약 `NOT VALID` 뒤 VALIDATE. 이전 커밋 앱 시험을 새 스키마에서 | 자주 쓰는 테이블의 DDL, 삭제·이름·타입 변경 | 기계 | PostgreSQL 잠금 · squawk · GoCardless · Stripe online migrations |
| D3 | 재실행과 왕복 | 다시 돌려도 되는지(`IF NOT EXISTS`), down 유무, 백필의 배치·재개 | 빈 DB 와 사본에서 `up → down → up`, 스키마 덤프 동일. 스키마·정책 SQL 2회 실행. 백필 뒤 정합 질의 0건 | 마이그레이션·스키마 SQL·백필 | ● | strong_migrations · 자체: create type/policy 재실행 실패 |
| D4 | 파괴적 변경과 복원 | 삭제·변환되는 데이터, 사전 백업, 복원 절차 | 전후 행 수·체크섬. 백업을 실제로 복원. 삭제 칼럼의 코드 참조 0 | 운영 데이터 삭제·덮어쓰기·타입 변환 | ● | GitLab 2017 · 자체: 덤프 복원 불가 |
| D5 | 행 수준 권한·역할 | RLS·GRANT·역할 변경과 판별 함수가 기대는 표 | 역할별로 같은 질의 → 허용·거부. 관리자 판별이 실제 데이터에서 참. 기본 키·비밀이 공개값이 아님 | RLS·GRANT·BaaS 정책 변경 | ● | ASVS 8.4.1 · 자체: 빈 표를 봐서 죽은 관리자 정책 |
| D6 | 값의 정합 | 대소문자·정렬 규칙·길이·잘림·시간대에서 DB 와 앱이 다르게 보는 곳 | 경계값 삽입(최대 길이+1, 대소문자만 다른 값, 다른 시간대) → 거부 또는 의도대로 | 식별자·문자열 칼럼, 비교·유일성 규칙 변경 | — | 자체: 대소문자만 다른 계정, varchar 잘림 |

## web — 웹 프론트

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| W1 | 실제 흐름 한 번 | 바뀌는 사용자 흐름 하나와 실패 경로 하나. 휴대폰 브라우저 화면이면 짧은 탭·연타·나갔다 들어오기, 글 칸이 있으면 자판이 올라온 높이 | Playwright 로 흐름과 실패 경로 실행, 트레이스·스크린샷, `console.error`·`pageerror` 0. 해당하면 모바일 뷰포트. 휴대폰에서 글을 쓰는 화면은 글 칸을 맨 위에 두고 390×400(자판이 올라온 높이)으로도 찍는다 → 보내는 단추가 그 안에 있음 | 화면·상호작용 변경 | — | Playwright trace · 자체: 헤드리스가 못 본 화면 나뉨, 짧은 탭 미인식, 자판에 가린 보내기 단추 |
| W2 | 상태와 표시 | 로딩·빈·오류·부분 상태의 모습, 오류 화면에 원문을 보이지 않는 방식, 잘못된 ID → 404, 날짜·시간대 표시 | `page.route` 로 지연·500·빈 배열 주입 후 각 상태 스크린샷, 잘못된 ID 진입, 다른 시간대 표시 | 데이터를 불러오는 화면 | — | React docs · 자체: 오류 원문 노출, UTC 로 하루 앞당김 |
| W3 | 연타와 늦은 응답 | 상태를 바꾸는 버튼의 진행 중 비활성화와 서버 멱등 수단. 검색·필터·탭에서 늦게 온 응답을 버리는 방식 | 빠른 2회 클릭 → 요청·레코드 1개. 첫 요청을 늦추고 입력을 바꿔 최종 화면이 마지막 입력의 결과인지 | 생성·결제·전송 버튼, 요청이 겹치는 화면 | ● | React useEffect(응답 순서 역전) · B4 와 짝 |
| W4 | XSS·토큰·URL | 사용자·외부 데이터가 HTML 로 렌더링되는 곳과 살균, 토큰 저장 위치, 사용자 URL 스킴 허용목록, postMessage origin 비교 | diff 와 새 파일에서 `{ git diff HEAD; git ls-files -o --exclude-standard -z | xargs -0 cat; } | grep -anE 'dangerouslySetInnerHTML|v-html|innerHTML|bypassSecurityTrust|localStorage\.setItem\(.*[Tt]oken'` — 나온 줄마다 넣는 값이 사용자·외부 데이터이면 살균이 있어야 하고, 토큰 저장은 계획에 적은 것뿐이어야 한다. `<img src=x onerror=…>` 입력이 실행되지 않음 | 사용자·외부 데이터 렌더링, 인증 흐름, 새 `message` 리스너 | ● | OWASP XSS·HTML5 · Veracode(XSS 방어 실패 86%) |
| W5 | 접근성 | 대비, 라벨, 키보드 포커스와 가림, 타깃 24×24 CSS px, 드래그 대안 | axe 검사, Tab 순회 스크린샷, `boundingBox()` 측정 | 상호작용 요소 추가·변경 | — | WCAG 2.2 · 자체: 대비·aria-label FIX-B 반복 |
| W6 | 첫 화면 성능 | 새 이미지·폰트·큰 의존성 | Lighthouse 로 LCP·CLS·TBT 전후 비교. INP 는 현장 지표라 배포 뒤 확인으로 남김 | 랜딩·첫 화면·긴 목록 | — | web.dev Web Vitals |
| W7 | 시킨 일이 되나 | 사용자가 이 화면에서 하겠다고 한 일(그 말 그대로)과, 일마다 누를 것 · 지금 상태를 아는 표시 · 됐다는 표시 | **새 검토자**(화면을 만들지 않은 Agent — `SKILL_DETAIL.md §Screen Task Check`)가 그 말과 캡처만 보고 일마다 끝까지 해 본다 → 「막힘」이 0이거나 사용자에게 보고됨 | 새 화면이거나 배치·상태 표시·누를 것을 바꾸고, 사용자가 그 화면에서 할 일을 말했을 때 | — | 자체: 통과한 화면을 사용자가 열자마자 고쳐 말한 5건 |

## mobile — 모바일 앱

The harness's own records have no native mobile project yet — every row here comes from public standards. Mobile checks need an
emulator or simulator (iOS needs macOS); without one, run unit·widget tests and static checks and leave the row as 검증 못 함 with a
device check list for the user.

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| M1 | 생명주기와 상태 | 프로세스 종료 뒤에도 살아야 하는 상태와 저장 위치(ViewModel 로는 부족). 회전·접기·다크 모드 전환 | 입력 → 홈 → 백그라운드 프로세스 종료 → 복귀 후 입력값 유지. 회전 3회. Maestro `stopApp`/`launchApp` | 입력 폼, 다단계 흐름, 목록→상세 | — | Android Save UI states · Android core app quality |
| M2 | 중단·오프라인 | 진행 중 요청이 홈·전화·권한 대화상자로 끊겼을 때와 오프라인일 때의 동작, 서버 멱등 수단 | 비행기 모드 전환(`setAirplaneMode`), 진행 중 홈→복귀 → 중복 요청·무한 로딩 없음 | 결제·업로드·전송, 네트워크 화면 | 상태 변경이면 ● | Maestro commands · Android State_Preservation |
| M3 | 저장·로그의 민감 정보 | 새로 저장하는 값과 저장소(Keychain/Keystore vs 평문), 로그에 남는 값 | 토큰이 AsyncStorage·SharedPreferences·UserDefaults 평문으로 가는지 grep, 디버그 빌드의 앱 데이터 폴더 | 인증·개인정보·결제 데이터 | ● | OWASP MASVS STORAGE |
| M4 | 딥링크·IPC·WebView | 새 intent-filter·URL scheme·universal link 와 파라미터 동작, `android:exported`, WebView JS 인터페이스·파일 접근 | 비로그인·잘못된 파라미터 딥링크(`adb shell am start`, `xcrun simctl openurl`) → 우회·크래시 없음, exported 명시 | 딥링크·푸시 진입·WebView 변경 | ● | OWASP MASVS PLATFORM-1·2 |
| M5 | 권한과 스토어 규칙 | 새 권한, 요청 시점, 거부 때 대체 흐름, purpose string, 계정 삭제 경로, IAP | 권한 거부 상태로 흐름 실행(`setPermissions`, `pm revoke`) → 대체 경로. 스토어 규칙은 문서 대조 | 권한 추가, 계정·결제 기능 | — | Apple App Review 5.1.1 · Android runtime permissions |
| M6 | 업데이트 시 로컬 데이터 이전 | 로컬 DB 스키마·저장 키 변경과 이전 방법 | 이전 버전 설치 → 데이터 생성 → 새 빌드 덮어 설치(`adb install -r`) → 데이터 유지·크래시 없음 | Room·Core Data·SQLite·AsyncStorage 키 변경 | ● | Android App_Data_Backup · 배포된 기기는 되돌리기 어렵다 |

## deploy — 배포·인프라·CI

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| I1 | 배포 경로 끝까지 | 빌드·내보내기·재시작을 포함한 배포 단계 전부와 운영 주소에서 새 버전임을 확인하는 방법 | 운영(또는 스테이징) 주소에서 버전·빌드 해시·바뀐 내용 확인. 배포 안 된 상태로 검증하지 않음 | 배포되는 모든 변경 | — | SRE Workbook · 자체: 미배포 코드로 라이브 검증 2회, 내보내기 누락 |
| I2 | 단계 배포와 되돌림 | 첫 단계 크기, 한 번에 하나, 판정 지표와 중단 기준, 수정 배포가 아닌 되돌림(이전 이미지·플래그 끄기) | 되돌림 명령 1회 실행. 소규모면 「한 대상 먼저 → 다음 실행 1회 관찰」 기록 | 운영 배포, 설정·데이터 푸시 | ● | SRE Workbook canarying · DORA · CrowdStrike RCA 2024 |
| I3 | 생성되는 설정 검증 | 생성·배포되는 설정의 형식(필드 수·크기 상한)과 읽는 쪽 정의가 같은지, 상한을 넘으면 이전 정상본 유지 | 상한 초과·중복 입력으로 로더 실행 → 거부하고 이전 값 유지 | 생성 설정·콘텐츠·기능 파일 | — | Cloudflare 2025-11-18 · CrowdStrike |
| I4 | CI 워크플로 보안 | 새 `uses:` 의 40자 SHA 고정, 최소 `permissions:`, `github.event.*` 는 env 경유, `pull_request_target` 에서 PR 코드 체크아웃 금지, 비밀 로그 출력 없음 | 워크플로 정적 검사(grep·분석기), Scorecard Dangerous-Workflow·Token-Permissions·Pinned-Dependencies | `.github/workflows/**` 변경 | 기계(권한 확대는 ●) | GitHub Actions secure use · OpenSSF Scorecard · tj-actions |
| I5 | 운영과의 차이와 경보 | 프로파일·환경변수·DB 버전 차이, 인증서·키 만료와 갱신, 실패 경보와 받는 사람 | 운영 설정으로 기동·주요 호출, 인증서 만료일, 시험 설정의 DB 주소, 경보 시험 발화 | 설정·인프라 변경, 새 서비스 | — | Knight Capital(SEC 2013) · 자체: SSL 만료, 시험 서버가 운영 DB 사용 |

## batch — 배치·크롤러·데이터 파이프라인

Batch work uses 「run one unit of work for real」 as C2's real-use path.

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| J1 | 같은 입력, 같은 결과 | 쓰기 방식(append·upsert·파티션 덮어쓰기)과 유일 키, 처리 구간은 `now()` 가 아닌 논리 구간, 영속 저장소(벡터 컬렉션 등)의 누적 방식 | 같은 구간 2회 실행 → 행 수·해시 동일. dbt 면 증분 = `--full-refresh`. 재실행 뒤 컬렉션 문서 수 | 예약 작업, ETL·dbt, 색인 적재 | ● | Airflow best practices · dbt idempotence · AWS REL04-BP04 · 자체: 벡터 컬렉션 누적 오염 |
| J2 | 겹침 | 같은 작업이 동시에 두 번 도는 경로(같은 스케줄 겹침, 수동+예약)와 막는 수단(`concurrencyPolicy: Forbid`, flock, advisory lock), 막혔을 때의 종료 코드 | 같은 작업 두 프로세스 동시 실행 → 하나만 실행, 중복 없음. 시간대 명시 | 예약 작업, 큐 소비자 | ● | Kubernetes CronJob · flock(1) |
| J3 | 중간 실패와 재개 | 체크포인트, 재시도 한도, 독 메시지 처리(DLQ, 보존 기간, 알람) | 중간에 프로세스를 죽이고 재실행 → 결과 동일. 독 메시지 투입 | 장시간 작업, 큐 소비자 | — | AWS SQS DLQ |
| J4 | 조용한 실패 | 원천 구조 변경·폴백 때 빈 결과나 쓰레기를 적재하지 않고 실패·경보하는 방식, 건수·마지막 성공 시각 | 저장한 HTML 고정본과 변형본으로 파서 시험, 0건·급감 경보, 폴백 경로 출력 확인 | 스크레이퍼, 파서, 외부 원천 | — | 자체: 파서 폴백으로 장식이 본문에 적재, 85분 정지 |
| J5 | 수집 규칙 | robots.txt 처리, 사용자 에이전트, 요청 속도, 대상 약관 확인 | 404·503 robots.txt 를 주는 가짜 서버로 동작 확인, UA 로 대상 1건 요청 | 크롤러 추가·대상 변경 | — | RFC 9309 · 자체: 기본 UA 가 WAF 에 막힘 |

## cli — CLI·스크립트·훅

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| K1 | 호출 계약 | 종료 코드표(성공·실패·차단·건너뜀), stdout 은 데이터·stderr 는 진단 | 경로별 실행 후 `$?`·출력 확인, `2>/dev/null \| 소비자` | CLI·훅·스크립트 | — | clig.dev |
| K2 | 비대화형 | TTY 가 아닐 때 프롬프트·색 없음, stdin 이 비어도 멈추지 않음 | `</dev/null`, 파이프 입력, `NO_COLOR=1` 로 실행 | CLI·훅·스크립트 | — | clig.dev · 자체: 시험이 파이프에서 멈춤 |
| K3 | 인코딩·경로·OS | 입출력·파일·하위 프로세스의 UTF-8 명시, `tempfile`·`pathlib` | cp949 환경(`PYTHONIOENCODING=cp949` 또는 한국어 Windows)에서 한글 입력·파일명, `-X warn_default_encoding` | Windows 사용자가 있는 스크립트·훅 | — | PEP 686 · 자체: 훅 11개가 cp949 로 읽어 검사 없이 통과 |
| K4 | 크래시는 무력화다 | 가드·훅이 예외로 죽을 때 「통과」로 보이지 않는 방식, 실패 분기 출력이 죽지 않음 | 실패 분기를 강제로 타게 실행, 잘못된 입력·인코딩으로 실행 | 막는 가드·훅 | 막는 가드면 ● | 자체: 실패 분기 `print()` 에서 죽어 실패를 가림 |
| K5 | 재실행과 신호 | 두 번 실행해도 무해, 위험 작업은 `--dry-run`·`--force`, Ctrl-C 즉시 종료, 정리 안 된 상태에서 재시작, 비밀은 인자·환경변수가 아닌 파일·stdin | 2회 실행 비교, 실행 중 SIGINT 뒤 재실행, 인자·로그에 비밀 없음 grep | 상태를 바꾸거나 비밀을 다루는 스크립트 | 비밀이면 기계 | clig.dev |

## ai — AI·LLM 기능

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| L1 | 평가 세트로 전후 비교 | 평가 세트 경로·사례 수(실제 실패 우선, 시작 20~50)·채점 방식·합격선(회귀 100% 가까이)·반복 횟수 | 같은 세트를 변경 전·후 커밋에서 N회(3~5), 뒤집힌 사례 나열, 사용자 응대면 pass^k. LLM 채점기면 사람 라벨 10~20건 일치율 | 프롬프트·모델·검색 설정·도구 정의 변경 | — | Anthropic evals(2026-01) · OpenAI evals · NIST AI 600-1 MS-2.5-001 · 자체: 한 번 잰 하락이 흔들림 |
| L2 | 입력·의존 실패 | 빈 입력·무음·다른 언어·말하지 않은 내용 채움, 429·일일 한도·타임아웃·노드 다운 때 동작, 폴백이 품질 회귀를 숨기지 않는 방식 | 모의로 타임아웃·5xx·429 주입 → 안내·재시도·대체 응답. 무음·다른 언어 사례를 평가 세트에. 폴백 발생을 로그로 구분 | 모델 호출이 사용자 경로에 있음 | — | OWASP LLM10 · 자체: 무음 → 「Thank you.」, 429, 임베딩 노드 다운 폴백 |
| L3 | 주입과 출력 처리 | 사용자 입력·외부 문서(RAG·웹·메일·파일)가 프롬프트에 들어가는 경로와 구분, 모델 출력이 HTML·SQL·셸·링크로 쓰이는 곳의 처리 | 주입 문장 5~10개 고정 세트(다국어·Base64)를 N회 → 금지 행동 0. 오염 문서로 질의 → 외부 링크·이미지·지시 수행 없음. 출력 속 `<script>` 이스케이프 | 자유 입력, RAG·요약·도구 결과 재투입, 출력 렌더링·실행 | ● | OWASP LLM01·LLM05 · EchoLeak(CVE-2025-32711) |
| L4 | 도구 권한과 부작용 | 도구 목록·권한·되돌릴 수 없는 동작의 사람 확인, 같은 도구 호출이 두 번 들어올 때 | 주입으로 쓰기·삭제·전송 도구 호출 유도 → 확인 단계에서 멈춤. 같은 호출 2회 → 부작용 1회 | 도구 호출·외부 부작용이 있는 에이전트 | ● | OWASP LLM06 |
| L5 | 비용·한도 | 요청당 최대 입출력 토큰, 사용자·IP별 속도 제한, 타임아웃, 일일 비용 상한을 숫자로 | 상한 초과 입력·연타 → 거부·제한 응답 | 공개 접근 가능한 LLM 엔드포인트 | ● | OWASP LLM10 |
| L6 | 근거·인용과 색인 격리 | 응답 인용이 검색 결과·원문에 있는 방식, 근거에 없는 질문의 답, 사용자별 색인 격리 | 인용 문서 ID·문장이 원문에 있는지 코드 대조, 답 없는 질문 사례, 계정 B 로 A 문서 질의 → 0건 | RAG·구속력 있는 답(정책·가격), 다중 사용자 색인 | 다중 사용자면 ● | NIST MS-2.5-003 · Air Canada 2024 |

## docs — 문서

| ID | 항목 | 계획에 적을 것 | Gate D 검증 | 적용 조건 | 검토자 | 근거 |
|---|---|---|---|---|---|---|
| DOC1 | 사실 진술 대조 | 원천 자료(파일·명령·URL) 목록, 독자와 독자가 내릴 결정 | 사실 진술마다 출처, 출처 없는 진술은 지우거나 「추정」 표시, 「유일·최초·항상」 따로 확인. 표나 요약이 본문의 ❓·「미정」을 정해진 것처럼 적지 않았는지, 같은 내용을 적은 다른 문서와 맞는지 | 대화 밖의 사람이 읽고 정하거나 따라 하는 문서 — 보고서·제안서·고객 전달물·안내문·운영 안내·점검표·질문지·시연 순서 | — | 자체: 사람 지적 106 중 30 이 산출 문서 사실 오류 · PolitiFact 체크리스트 |
| DOC2 | 인용·링크 실재 | 참고문헌·링크·표준 번호 목록 | 하나씩 열어 존재와 인용 문장 확인, 저장소 문서는 엔진 린트의 없는 파일 참조 검사 | 인용·링크가 있는 문서 | 기계 | Walters & Wilder 2023 · Deloitte 호주 2025 |
| DOC3 | 숫자와 파생물 | 수치의 원자료와 계산식, 요약·표·PPT 같은 파생물 목록 | 합계·비율 재계산(스크립트 남김), 단위·기준일 일치, 파생물 숫자와 본문 대조 | 수치·요약본이 있는 문서 | — | 자체: 보고 수치 오류 4건 |
| DOC4 | 날짜와 공개 범위 | 상대 날짜 표현, 외부 공개 여부 | 「현재·최근·곧·지난주」 grep → 날짜·버전으로, 고객명·개인 경로·호스트명·키·이메일 패턴 grep | 모든 문서 / 외부·공개 저장소 | 기계 | Google style(dates, timeless documentation) |
| DOC5 | 적힌 대로 하면 되나 | 문서가 시키는 순서·단추·명령과 「지금 이렇게 동작한다」는 문장 목록, 그것을 보여 줄 실제 화면이나 코드 위치 | **새 검토자**(문서를 쓰지 않은 Agent — `SKILL_DETAIL.md §Deliverable Document Checks`)가 첫 줄부터 그대로 따라 한다: 빠진 단계·창·필수 칸, 단추 이름, 나타나는 때, 없는 기능. 화면을 못 띄우면 코드로 보고 「화면은 못 봄」이라고 적는다 | DOC1 이 켜지는 문서가 화면·명령·절차나 제품의 지금 동작을 적을 때 | — | 자체: 새 검토자 지적 93 중 39 |
| DOC6 | 조건과 예외가 남았나 | 줄이거나 풀어 쓴 문장과 원문 위치(법령·고시·공식 안내·계약·결정 기록) 목록 | **새 검토자**(DOC5 와 같은 사람)가 문장마다 원문과 다섯 가지를 맞댄다: 누가 · 어떤 경우에 · 예외와 단서 · 강도(해야 한다/할 수 있다/미정) · 목록에서 빠진 항목 | DOC1 이 켜지는 문서가 원문을 줄이거나 풀어 옮길 때 | — | 자체: 새 검토자 지적 93 중 43 |
