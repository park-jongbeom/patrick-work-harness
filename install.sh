#!/usr/bin/env bash
# install.sh — patrick-work-harness installer
#
# Usage:
#   # 최신 릴리즈 설치 (현재 디렉터리 기준)
#   curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash
#
#   # 특정 버전 설치
#   curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --version v1.0.0
#
#   # 특정 프로젝트 경로에 설치
#   curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --target /path/to/your/project
#
#   # 변경 없이 미리보기만 (파일 미설치)
#   curl -fsSL https://raw.githubusercontent.com/park-jongbeom/patrick-work-harness/main/install.sh | bash -s -- --dry-run
#
#   # 로컬 스크립트 직접 실행
#   ./install.sh --target /path/to/your-project
#
#   # 내려받지 않고 로컬 원본(이 저장소 체크아웃)에서 설치 — 오프라인·시험용
#   ./install.sh --source /path/to/patrick-work-harness --target /path/to/your-project
#
#   # 훅을 프로젝트마다 등록해 둔 PC 를 전역 등록으로 바꾸기 — 프로젝트 설정의 등록을 먼저 지운다(남기면 두 번 돈다)
#   ./install.sh --wire-global --target /path/to/your-project

set -euo pipefail
# 설치 안의 python 이 한글을 찍다가 화면 인코딩(cp949·cp1252) 때문에 죽지 않게 한다 (2026-12-22).
export PYTHONIOENCODING=utf-8

REPO="park-jongbeom/patrick-work-harness"
BASE_URL="https://github.com/${REPO}"

# ── 기본값 ──────────────────────────────────────────────
VERSION="latest"
TARGET_DIR="$(pwd)"
INSTALL_HOOKS=true
INSTALL_SKILLS=true
DRY_RUN=false
WIRE_GLOBAL=false
SOURCE_DIR=""

# ── 인수 파싱 ───────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    --version)   VERSION="$2";    shift 2 ;;
    --target)    TARGET_DIR="$2"; shift 2 ;;
    --no-hooks)  INSTALL_HOOKS=false; shift ;;
    --no-skills) INSTALL_SKILLS=false; shift ;;
    --dry-run)   DRY_RUN=true; shift ;;
    --wire-global) WIRE_GLOBAL=true; shift ;;
    --source)    SOURCE_DIR="$2"; shift 2 ;;
    -h|--help)
      sed -n '/^# Usage/,/^[^#]/p' "$0" | grep '^#' | sed 's/^# \?//'
      exit 0 ;;
    *) echo "[ERROR] 알 수 없는 옵션: $1"; exit 1 ;;
  esac
done

if [[ "$DRY_RUN" == true ]]; then
  echo "[DRY-RUN] 설치 미리보기 모드 — 파일을 변경하지 않습니다."
fi

# ── 버전 결정 ────────────────────────────────────────────
if [[ -n "$SOURCE_DIR" ]]; then
  # 로컬 원본: 내려받지 않는다. 버전은 원본의 plugin.json 에서 읽는다.
  if [[ ! -f "${SOURCE_DIR}/plugin.json" || ! -d "${SOURCE_DIR}/skills" ]]; then
    echo "[ERROR] 로컬 원본이 아니다(plugin.json·skills/ 없음): ${SOURCE_DIR}"
    exit 1
  fi
  VERSION="v$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["version"])' "${SOURCE_DIR}/plugin.json")"
elif [[ "$VERSION" == "latest" ]]; then
  echo "[1/5] 최신 릴리즈 버전 조회 중..."
  # 🔴 `set -euo pipefail` 아래에서 `curl -f` 를 **대입문에 직접 쓰면 안 된다**
  #    (2026-09-25 실측). 403 이면 curl 이 rc=22 로 끝나고, 대입 실패가 곧
  #    스크립트 종료라 **아래 [ERROR] 안내가 한 번도 출력되지 않았다**.
  #    사용자 화면에는 `curl: (22) ... 403` 한 줄만 남아 무엇을 해야 할지
  #    알 수 없었다 — 안내를 적어두고도 도달하지 못하던 자리다.
  #
  #    그래서 ① rc 를 직접 받고 ② HTTP 코드를 따로 받아 **원인을 구분**한다.
  #
  #    답은 새 이름의 임시 파일에 받는다 — 공용 임시 폴더의 정해진 이름은 남이 먼저 만들어 둘 수 있다(SEC-FIX-1).
  LATEST_JSON=$(mktemp)
  HTTP_CODE=$(curl -sS -o "$LATEST_JSON" -w '%{http_code}' \
    "https://api.github.com/repos/${REPO}/releases/latest" 2>/dev/null) || HTTP_CODE="000"

  if [[ "$HTTP_CODE" == "200" ]]; then
    VERSION=$(grep '"tag_name"' "$LATEST_JSON" \
      | head -1 | sed 's/.*"tag_name": *"\(.*\)".*/\1/') || VERSION=""
  else
    VERSION=""
  fi
  rm -f "$LATEST_JSON"

  if [[ -z "$VERSION" ]]; then
    echo ""
    case "$HTTP_CODE" in
      403|429)
        echo "[ERROR] GitHub API 요청 한도를 초과했습니다 (HTTP ${HTTP_CODE})."
        echo ""
        echo "  버전 조회는 비인증 호출이라 IP 당 시간당 60회로 제한됩니다."
        echo "  공용 IP·CI·잦은 재설치 환경에서 걸릴 수 있으며, 보통 1시간 안에 풀립니다."
        echo ""
        echo "  ⏩ 지금 바로 설치하려면 버전을 직접 지정하세요 (조회를 건너뜁니다):"
        echo ""
        echo "       install.sh --version <태그>"
        echo ""
        echo "     최신 태그는 아래에서 확인할 수 있습니다:"
        echo "       https://github.com/${REPO}/releases/latest"
        ;;
      000)
        echo "[ERROR] GitHub API 에 연결하지 못했습니다 (네트워크·DNS·프록시)."
        echo ""
        echo "  연결을 확인한 뒤 다시 실행하거나, 버전을 직접 지정하세요:"
        echo "       install.sh --version <태그>"
        ;;
      *)
        echo "[ERROR] 최신 버전을 가져오지 못했습니다 (HTTP ${HTTP_CODE})."
        echo ""
        echo "  버전을 직접 지정해 설치할 수 있습니다:"
        echo "       install.sh --version <태그>"
        ;;
    esac
    echo ""
    exit 1
  fi
fi
# 버전은 아래에서 내려받는 주소와 sed 식에 들어간다 — 모양이 다르면 아무것도 받기 전에 멈춘다(SEC-FIX-1).
if [[ ! "$VERSION" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "[ERROR] 버전 형식이 v숫자.숫자.숫자 가 아닙니다: $(printf '%q' "$VERSION")"
  echo "       install.sh --version <태그>   (예: v1.38.2 — 목록: https://github.com/${REPO}/releases)"
  exit 1
fi
echo "[1/5] 설치 버전: ${VERSION}"

# ── 대상 경로 확인 ───────────────────────────────────────
TARGET_DIR="$(realpath "$TARGET_DIR")"
if [[ ! -d "$TARGET_DIR" ]]; then
  echo "[ERROR] 대상 디렉터리가 없습니다: ${TARGET_DIR}"
  exit 1
fi
echo "[2/5] 설치 대상: ${TARGET_DIR}"

# ── tarball 다운로드 + SHA256 검증 (로컬 원본이면 건너뜀) ───
if [[ -n "$SOURCE_DIR" ]]; then
  SRC="$(realpath "$SOURCE_DIR")"
  echo "[3/5] 로컬 원본 사용: ${SRC}"
else
TMP_DIR=$(mktemp -d)
trap 'rm -rf "$TMP_DIR"' EXIT
TARBALL="${TMP_DIR}/harness.tar.gz"

# 🔴 릴리스 자산(release-assets.sh 가 만든 압축 파일)을 먼저 받는다 (2026-11-10). GitHub 이 만드는 소스 압축본의
#    바이트는 보장되지 않아 체크섬을 걸 수 없다. 자산이 없는 옛 릴리스만 소스 압축본으로 내려간다.
ASSET_URL="${BASE_URL}/releases/download/${VERSION}/patrick-work-harness-${VERSION}.tar.gz"
if curl -fsSL "$ASSET_URL" -o "$TARBALL" 2>/dev/null; then
  echo "[3/5] 다운로드: ${ASSET_URL}"
else
  TARBALL_URL="${BASE_URL}/archive/refs/tags/${VERSION}.tar.gz"
  echo "[3/5] 다운로드 중: ${TARBALL_URL} (이 릴리스에 자산 압축 파일이 없다)"
  curl -fsSL "$TARBALL_URL" -o "$TARBALL"
fi

# SHA256 체크섬 검증 (릴리스에 .sha256 파일이 있을 때만 수행 — v1.19.0 부터 릴리스마다 올린다)
# 이름이 `<압축 파일>.sha256` 인 까닭: 옛 install.sh 는 `patrick-work-harness-<태그>.sha256` 을 소스 압축본과 비교한다 —
# 같은 이름으로 자산의 체크섬을 올리면 옛 스크립트가 불일치로 멈춘다.
SHA256_URL="${BASE_URL}/releases/download/${VERSION}/patrick-work-harness-${VERSION}.tar.gz.sha256"
if curl -fsSL --head "$SHA256_URL" 2>/dev/null | grep -q "^HTTP.*200"; then
  EXPECTED=$(curl -fsSL "$SHA256_URL" | awk '{print $1}')
  ACTUAL=$(sha256sum "$TARBALL" | awk '{print $1}')
  if [[ "$EXPECTED" != "$ACTUAL" ]]; then
    echo "[ERROR] SHA256 체크섬 불일치 — 다운로드 손상 또는 변조 가능성"
    echo "  예상: ${EXPECTED}"
    echo "  실제: ${ACTUAL}"
    exit 1
  fi
  echo "      SHA256 검증 완료 ✔"
else
  echo "      체크섬 파일 없음 — 검증 건너뜀 (이 릴리스에 .sha256 미발행)"
fi

tar -xzf "$TARBALL" -C "$TMP_DIR"

# tarball 압축 해제 후 생성되는 폴더명 (예: patrick-work-harness-1.0.0)
EXTRACTED=$(ls "$TMP_DIR" | grep -v 'harness\.tar\.gz')
SRC="${TMP_DIR}/${EXTRACTED}"
fi

# ── 폴더 복사 (rsync 가 없으면 python3) ─────────────────
# 🔴 rsync 가 없는 환경(Windows Git Bash, 최소 컨테이너)에서는 설치 자체가 멈췄다 (2026-10-22).
#    같은 규칙 — 제외 패턴, `--delete`(제외된 이름은 대상에서 지우지 않음) — 을 python3 으로 따른다.
#    HARNESS_INSTALL_NO_RSYNC=1 이면 rsync 가 있어도 대체 경로를 쓴다(시험용).
#    사용: copy_tree <원본> <대상> <delete:0|1> <제외 패턴>...   (패턴이 / 로 끝나면 폴더 이름)
copy_tree() {
  local src="$1" dst="$2" delete="$3"; shift 3
  if command -v rsync >/dev/null 2>&1 && [[ -z "${HARNESS_INSTALL_NO_RSYNC:-}" ]]; then
    local args=(-a)
    [[ "$delete" == 1 ]] && args+=(--delete)
    for pat in "$@"; do args+=("--exclude=$pat"); done
    rsync "${args[@]}" "${src}/" "${dst}/"
  else
    python3 - "$src" "$dst" "$delete" "$@" <<'PYEOF'
import fnmatch, os, shutil, sys
src, dst, delete, pats = sys.argv[1], sys.argv[2], sys.argv[3] == "1", sys.argv[4:]
def excluded(name, is_dir):
    return any(fnmatch.fnmatch(name, p.rstrip("/")) for p in pats if p.endswith("/") == is_dir)
kept = set()
for base, dirs, files in os.walk(src):
    dirs[:] = [d for d in dirs if not excluded(d, True)]
    rel = os.path.relpath(base, src)
    os.makedirs(os.path.join(dst, rel), exist_ok=True)
    kept.add(os.path.normpath(rel))
    for name in files:
        if excluded(name, False):
            continue
        shutil.copy2(os.path.join(base, name), os.path.join(dst, rel, name))
        kept.add(os.path.normpath(os.path.join(rel, name)))
if delete:
    for base, dirs, files in os.walk(dst, topdown=False):
        rel = os.path.relpath(base, dst)
        for name in files:
            r = os.path.normpath(os.path.join(rel, name))
            if r not in kept and not excluded(name, False):
                os.remove(os.path.join(base, name))
        for name in dirs:
            r = os.path.normpath(os.path.join(rel, name))
            if r not in kept and not excluded(name, True):
                shutil.rmtree(os.path.join(base, name), ignore_errors=True)
PYEOF
  fi
}
if ! command -v rsync >/dev/null 2>&1 || [[ -n "${HARNESS_INSTALL_NO_RSYNC:-}" ]]; then
  echo "      rsync 없이 python3 으로 복사한다"
fi

# ── 스킬 설치 ────────────────────────────────────────────
CLAUDE_DIR="${TARGET_DIR}/.claude"
# 훅 설치 폴더 — 스킬 안의 스크립트 경로를 이 폴더로 바꿔 쓰므로 스킬 설치 전에 정한다.
GLOBAL_HOOKS_DIR="${HOME}/.claude/hooks/patrick-work-harness"

if [[ "$INSTALL_SKILLS" == true && -d "${SRC}/skills" ]]; then
  if [[ "$DRY_RUN" == true ]]; then
    SKILL_COUNT=$(ls "${SRC}/skills/" | wc -l | tr -d ' ')
    echo "[4/5] [DRY-RUN] 스킬 ${SKILL_COUNT}종 설치 예정 → ${CLAUDE_DIR}/skills/ (미적용)"
    echo "      [DRY-RUN] 스킬 안 \${CLAUDE_PLUGIN_ROOT}/hooks/ 경로를 ${GLOBAL_HOOKS_DIR}/ 로 바꿀 예정 (미적용)"
  else
    echo "[4/5] 스킬 설치 중..."
    mkdir -p "${CLAUDE_DIR}/skills"
    # 🔴 --delete 를 쓰지 않는다 (2026-09-23, HARNESS-CROSSCHECK-FIX-1-a-6).
    #    이 경로는 대상 프로젝트의 `.claude/skills/` 이고 사용자가 직접 만든 스킬이
    #    함께 산다. --delete 는 그것들을 통째로 지웠다. 하네스 스킬만 덮어쓰고
    #    나머지는 건드리지 않는다. 구버전 하네스 스킬이 남는 문제는 아래에서 알린다.
    # 🔴 LC_ALL=C 로 정렬 기준을 고정한다 (2026-09-24, HARNESS-INSTALL-COMM-1).
    #    en_US.UTF-8 등에서 `sort` 는 대소문자를 무시해 "SKILL_DETAIL.md" 를 소문자
    #    항목 뒤에 놓는데, `comm` 은 바이트 순서('S' < 'a')를 기대한다. 두 도구의
    #    기준이 달라 "input is not in sorted order" 로 죽었다.
    #    ＊`sort` 에만 붙이면 안 된다 — 비교 기준을 실제로 쓰는 쪽은 `comm` 이라
    #      `comm` 자신에게도 같은 로케일을 줘야 한다(실측 2026-09-24).
    BEFORE_LIST=$(ls -1 "${CLAUDE_DIR}/skills/" 2>/dev/null | LC_ALL=C sort)
    copy_tree "${SRC}/skills" "${CLAUDE_DIR}/skills" 0 "__pycache__/" "*.pyc"
    SKILL_COUNT=$(ls -1 "${SRC}/skills/" | wc -l | tr -d ' ')
    echo "      하네스 스킬 ${SKILL_COUNT}종 설치 완료 → ${CLAUDE_DIR}/skills/"

    # 🔴 스킬 안의 `${CLAUDE_PLUGIN_ROOT}/hooks/…` 를 훅 설치 폴더로 바꿔 쓴다 (2026-10-22, A1).
    #    플러그인 스킬에서는 Claude Code 가 이 변수를 실제 경로로 바꾸지만, 프로젝트에 복사한 스킬에서는
    #    **빈 문자열**이다(2.1.307 실측: `ROOT=[]`). 그대로 두면 Gate E 검토 카드·세션 원장, Gate D 사실
    #    블록 명령이 `python3 "/hooks/…"` 로 실패한다. 이 배포본에 든 스킬 파일만 바꾸고 사용자 스킬은
    #    건드리지 않는다. sed -i 는 macOS·GNU 가 달라 python3 으로 바꾼다.
    REWRITTEN=$(python3 - "${SRC}/skills" "${CLAUDE_DIR}/skills" "$GLOBAL_HOOKS_DIR" <<'PYEOF'
import os, sys
src, dst, hooks = sys.argv[1:4]
changed = 0
for base, _, files in os.walk(src):
    for name in files:
        if not name.endswith(".md"):
            continue
        target = os.path.join(dst, os.path.relpath(os.path.join(base, name), src))
        try:
            with open(target, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        new = (text.replace("${CLAUDE_PLUGIN_ROOT}/hooks/", hooks + "/")
                   .replace("${CLAUDE_PLUGIN_ROOT}/plugin.json", hooks + "/plugin.json"))
        if new != text:
            with open(target, "w", encoding="utf-8") as f:
                f.write(new)
            changed += 1
print(changed)
PYEOF
)
    echo "      스킬 ${REWRITTEN}개 파일의 하네스 스크립트 경로 → ${GLOBAL_HOOKS_DIR}/"
    if [[ "$INSTALL_HOOKS" != true ]]; then
      echo "      ⚠️  --no-hooks: 스크립트를 설치하지 않으므로 Gate D 사실 블록·Gate E 검토 카드·세션 원장 명령은"
      echo "         ${GLOBAL_HOOKS_DIR}/ 에 스크립트가 있을 때만 동작한다."
    fi

    # 이 배포본에 없는데 대상에 남아 있는 스킬을 보고한다(지우지는 않는다).
    #
    # 🔴 이 블록은 **보고 전용**이므로 실패해도 설치를 멈추지 않는다.
    #    실제로 2026-09-24 에 위 정렬 문제로 `comm` 이 죽으면서 **훅 설치(5/5)까지
    #    통째로 건너뛰었다** — 부가 기능이 본체를 막았고, 스킬만 깔린 반쪽 상태가
    #    「설치 완료」로 보였다.
    SHIPPED_LIST=$(ls -1 "${SRC}/skills/" | LC_ALL=C sort)
    STALE=$(LC_ALL=C comm -23 <(echo "$BEFORE_LIST") <(echo "$SHIPPED_LIST") 2>/dev/null | tr '\n' ' ') || STALE=""
    if [[ -n "${STALE// /}" ]]; then
      echo "      ℹ️  이 배포본에 없는 스킬이 남아 있다: ${STALE}"
      echo "         사용자 스킬이거나 구버전 하네스 스킬이다. 판단해서 직접 정리한다."
    fi
  fi
else
  echo "[4/5] 스킬 설치 건너뜀"
fi

# ── 훅 설치 (전역 settings.json) ─────────────────────────
GLOBAL_SETTINGS="${HOME}/.claude/settings.json"
# 은퇴한 훅 — 전역 배선 제거, 빈 스크립트, 프로젝트 등록 제거가 모두 이 목록을 쓴다.
RETIRED_HOOKS="claude-gate-guard.py comprehension-ledger-stale-guard.py comprehension-pending-guard.py skill-usage-auto.py"

# 🔴 대상 프로젝트의 설정에 남은 은퇴한 훅의 등록을 지운다 (INSTALL-RETIRED-WIRING-1, 2026-12-22).
#    훅을 전역이 아니라 프로젝트마다 등록해 둔 PC 가 있다. 아래 전역 배선 제거는 그 등록을 보지 않는다.
#    이 설치 폴더를 가리키는 것만 지운다 — 경로는 윈도 꼴·$HOME 꼴로도 적혀 있어 폴더 이름으로 알아본다. 프로젝트 자기 사본을
#    가리키는 등록은 그 파일이 살아 있으므로 `/harness-update` 에 맡긴다. 저장소에 커밋된 파일이라 들여쓰기·줄바꿈을 지킨다.
#    못 읽는 설정은 알리고 넘어간다. 사용: clean_project_settings <apply|dry>
clean_project_settings() {
  local files=() f
  for f in "${CLAUDE_DIR}/settings.json" "${CLAUDE_DIR}/settings.local.json"; do
    if [[ -f "$f" && ! "$f" -ef "$GLOBAL_SETTINGS" ]]; then files+=("$f"); fi
  done
  if [[ ${#files[@]} -eq 0 ]]; then return 0; fi
  python3 - "$1" "$RETIRED_HOOKS" "${files[@]}" <<'PYEOF' || echo "      프로젝트 설정의 은퇴한 훅 등록을 확인하지 못했다 — /harness-update 로 확인한다"
import json, re, shutil, sys, time
mode, names, files = sys.argv[1], sys.argv[2].split(), sys.argv[3:]
ours = re.compile(r"\.claude/hooks/patrick-work-harness/(?:%s)(?![\w.-])" % "|".join(map(re.escape, names)))
def retired(hook):
    return bool(ours.search(str(hook.get("command", "")).replace("\\", "/")))
for path in files:
    try:
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
        cfg = json.loads(text.lstrip("\ufeff"))
        count, hooks = 0, cfg.get("hooks") or {}
        for event in list(hooks):
            kept = []
            for entry in hooks[event]:
                old = entry.get("hooks", [])
                left = [h for h in old if not retired(h)]
                count += len(old) - len(left)
                if left or not old:
                    kept.append(dict(entry, hooks=left) if len(left) != len(old) else entry)
            if kept:
                hooks[event] = kept
            else:
                del hooks[event]
    except (OSError, ValueError, AttributeError, TypeError) as e:
        print(f"      읽지 못해 그대로 둔다: {path} ({type(e).__name__})")
        continue
    if not count:
        continue
    if mode == "dry":
        print(f"      [DRY-RUN] 프로젝트에 남은 은퇴한 훅 등록 {count}건 지울 예정: {path} (미적용)")
        continue
    indent = re.search(r'\n([ \t]+)"', text)
    new = json.dumps(cfg, ensure_ascii=False, indent=indent.group(1) if indent else None)
    new = text[:len(text) - len(text.lstrip("\ufeff"))] + new + text[len(text.rstrip()):].replace("\r\n", "\n")
    backup = f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
    shutil.copy2(path, backup)
    with open(path, "w", encoding="utf-8", newline="\r\n" if "\r\n" in text else "\n") as f:
        f.write(new)
    print(f"      프로젝트에 남은 은퇴한 훅 등록 {count}건 지움: {path}")
    print(f"        백업: {backup}")
PYEOF
}

# 표식 — 이 폴더를 하네스가 만들었다는 표시와 깔린 판. 사용: write_owner_mark [pending]
OWNER_MARK="${GLOBAL_HOOKS_DIR}/.harness-owned"
write_owner_mark() {
  {
    printf 'patrick-work-harness install marker. Safe to delete this folder.\n'
    printf 'version: %s\n' "${VERSION#v}"
    printf 'installed_at: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    if [[ "${1:-}" == pending ]]; then printf 'wiring: pending\n'; fi
  } > "$OWNER_MARK"
}

if [[ "$INSTALL_HOOKS" == true && -d "${SRC}/hooks" ]]; then
  # 🔴 훅을 프로젝트마다 등록한 PC 의 배치를 지킨다 (INSTALL-WIRING-KEEP-1, 2026-12-22).
  #    그런 PC 에 전역 등록을 더하면, 다른 꼴로 적힌 같은 훅이 두 번 돈다. 이미 깔려 있으면(표식) 전역 등록이 하나도 없을 때
  #    아래 등록 단계가 건너뛴다. 표식에 `wiring: pending` 이 있으면 첫 등록이 끝나지 않은 PC 라 건너뛰지 않는다 — 훅이 어디에도
  #    없는데 설치는 성공으로 보이게 된다.
  KEEP_WIRING=false
  if [[ "$WIRE_GLOBAL" == false && -f "$OWNER_MARK" ]] && ! grep -q '^wiring: pending' "$OWNER_MARK"; then
    KEEP_WIRING=true
  fi
  # 훅 배선에 쓸 Python 인터프리터 결정 (HARNESS-SYNC-RECONCILE-2-a, 2026-08-07)
  #   Windows: `py` (Python Launcher) — Claude Code 훅은 로그인 셸을 거치지 않아
  #            Git Bash 의 `python3` shim 을 신뢰할 수 없다.
  #   그 외:   `python3` (POSIX 표준)
  # 배선 문자열에만 적용 — 아래 헤레독 자체는 설치 셸(Git Bash/POSIX)에서 실행되므로 python3 유지.
  case "${OSTYPE:-}" in
    msys*|cygwin*|win32*) HOOK_PY="py" ;;
    *)                    HOOK_PY="python3" ;;
  esac
  if [[ "$DRY_RUN" == true ]]; then
    MODE=dry
    HOOK_COUNT=$(ls "${SRC}/hooks/" | grep '\.py$' | grep -v '^test_' | wc -l | tr -d ' ')
    echo "[5/5] [DRY-RUN] 훅 ${HOOK_COUNT}종 설치 예정 → ${GLOBAL_HOOKS_DIR}/ (미적용)"
  else
    MODE=apply
    echo "[5/5] 훅 설치 중..."

    # 훅 파일을 ~/.claude/hooks/patrick-work-harness/ 에 복사.
    # 이 폴더는 하네스 전용이라 --delete 로 구버전 훅을 정리하는 것이 맞다.
    # 다만 사용자가 같은 이름의 폴더를 다른 용도로 쓰고 있을 수 있으므로,
    # 하네스가 만든 폴더인지 표식으로 확인한 뒤에만 지운다 (2026-09-23).
    if [[ -d "$GLOBAL_HOOKS_DIR" && ! -f "$OWNER_MARK" ]]; then
      if [[ -n "$(ls -A "$GLOBAL_HOOKS_DIR" 2>/dev/null)" ]]; then
        echo "      ⚠️  ${GLOBAL_HOOKS_DIR} 가 하네스가 만든 폴더가 아니다(표식 없음)."
        echo "         내용을 지우지 않고 덮어쓰기만 한다. 구버전 훅이 남을 수 있다."
        DELETE_OPT=""
      else
        DELETE_OPT="--delete"
      fi
    else
      DELETE_OPT="--delete"
    fi
    mkdir -p "$GLOBAL_HOOKS_DIR"
    copy_tree "${SRC}/hooks" "$GLOBAL_HOOKS_DIR" "$([[ -n "$DELETE_OPT" ]] && echo 1 || echo 0)" \
      "__pycache__/" "*.pyc" "test_*.py" ".harness-owned"
    # 🔴 옛 시험 파일을 지운다 (2026-12-16, INSTALL-OLD-TESTS-1). 시험 파일은 복사하지 않는데, 제외된 이름은 rsync --delete
    #    와 대체 경로 모두 대상에서도 지우지 않아 한 번 들어간 test_*.py 가 다시 설치해도 남았다(2026-12-08 이 서버 11개).
    #    위 --delete 와 같은 조건(하네스 폴더)일 때만. 윈도에서 멈추지 않게 python3 으로, 못 지운 파일은 건너뛴다.
    if [[ -n "$DELETE_OPT" ]]; then
      OLD_TESTS=$(python3 - "$GLOBAL_HOOKS_DIR" <<'PYEOF'
import fnmatch, os, sys
n = 0
for base, _, files in os.walk(sys.argv[1]):
    for name in fnmatch.filter(files, "test_*.py"):
        try:
            os.remove(os.path.join(base, name))
            n += 1
        except OSError:
            pass
print(n)
PYEOF
)
      if [[ "$OLD_TESTS" != 0 ]]; then
        echo "      옛 시험 파일 ${OLD_TESTS}개 지움 (설치하지 않는 test_*.py 가 남아 있었다)"
      fi
    fi
    # 🔴 은퇴한 훅의 이름마다 빈 스크립트를 둔다 (INSTALL-RETIRED-WIRING-1, 2026-12-22). 등록이 남은 프로젝트가 이 PC 에 몇 곳인지
    #    설치는 알 수 없다. 파일이 없으면 python 이 2 로 끝나고, PreToolUse·UserPromptExpansion 에서 2 는 차단이라 스킬 호출이
    #    `/harness-update` 까지 막힌다. 빈 스크립트는 0 으로 끝나 아무것도 막지 않는다. 위 삭제 단계 뒤에 두어야 남는다.
    for name in $RETIRED_HOOKS; do
      printf '%s\n' "# 은퇴한 하네스 훅의 빈 자리 — install.sh 가 둔다. 설정에 남은 등록이 이 파일을 불러도 아무 일도 하지 않는다." \
        "# 등록은 /harness-update 나 install.sh --target <프로젝트> 가 지운다." > "${GLOBAL_HOOKS_DIR}/${name}"
    done
    # 스킬이 버전을 읽는 매니페스트(`/harness-update` 의 엔진 버전). rsync --delete 뒤에 두어야 남는다.
    [[ -f "${SRC}/plugin.json" ]] && cp "${SRC}/plugin.json" "${GLOBAL_HOOKS_DIR}/plugin.json"
    # 🔴 표식에 설치 버전을 기록한다 (HARNESS-INSTALL-PROVENANCE-2, 2026-09-24).
    #    이전에는 문구 한 줄뿐이라 **설치된 것이 어느 판인지 알 방법이 없었다**.
    #    `/harness-update` 는 harness-answers.yml 의 `_engine_version` 만 보고 판정하는데,
    #    그 필드가 틀리면 교차 확인할 근거가 없다. 기계가 읽는 `version:` 줄을 둔다.
    #    등록보다 먼저 쓴다 — 등록이 죽어도 디스크의 판은 새것이다. 등록이 끝나면 pending 없이 다시 쓴다.
    if [[ "$KEEP_WIRING" == true ]]; then write_owner_mark; else write_owner_mark pending; fi
    echo "      훅 파일 → ${GLOBAL_HOOKS_DIR}/"

    echo "  훅 인터프리터: ${HOOK_PY} (OSTYPE=${OSTYPE:-unknown})"
  fi

  # settings.json 에 훅 등록 — dry 는 등록할지 건너뛸지만 말한다.
  # 🔴 경로는 인수로 넘긴다. 윈도 python 은 Git Bash 가 바꿔 준 인수의 경로만 알아보고, 본문에 글자로 든 `/c/Users/…` 는 찾지 못한다.
  python3 - "$MODE" "$GLOBAL_SETTINGS" "$GLOBAL_HOOKS_DIR" "$HOOK_PY" "$RETIRED_HOOKS" "$KEEP_WIRING" "$CLAUDE_DIR" <<'PYEOF'
import json, os, re, sys

mode, settings_path, hooks_dir, hook_py, retired_names, keep_wiring, project = sys.argv[1:]
tag = "[DRY-RUN] " if mode == "dry" else ""

HOME = os.path.dirname(os.path.dirname(settings_path)).replace("\\", "/")
WINDOWS = re.match(r"[A-Za-z]:", HOME)

def plain(text):
    # 같은 경로의 여러 꼴($HOME · ~ · 역슬래시 · 윈도의 /c/…)을 하나로
    text = str(text).replace("\\", "/")
    text = re.sub(r"\$\{HOME\}|\$HOME\b|(?<![\w/.])~(?=/)", lambda _: HOME, text)
    return re.sub(r"(?<![\w/.:])/([A-Za-z])/", r"\1:/", text).casefold() if WINDOWS else text

HERE = re.compile(re.escape(plain(hooks_dir)) + r"/([\w-]+\.py)(?![\w.-])")

def our_script(cmd):
    # 이 설치 폴더의 훅을 부르는 명령이면 그 스크립트 이름. 다른 PC 의 홈을 가리키는 등록은 여기서 돌지 않으므로 아니다.
    found = HERE.search(plain(cmd))
    return found.group(1) if found else None

def load(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8-sig") as f:   # 기본 인코딩은 윈도에서 cp949 다
        return json.load(f)

def live_scripts(cfg, script=our_script):
    # 은퇴한 훅은 세지 않는다 — 빈 스크립트라 돌아도 아무 일도 하지 않는다
    names = {script(h.get("command")) for entries in (cfg.get("hooks") or {}).values()
             for entry in entries for h in entry.get("hooks", [])}
    return names - {None} - set(retired_names.split())

def any_home(cmd):
    # 전역 배치인지 볼 때는 홈이 달라도 센다 — 다른 PC 에서 옮겨 온 설정이면 돌 등록을 새로 더해야 한다
    found = re.search(r"\.claude/hooks/patrick-work-harness/([\w-]+\.py)(?![\w.-])", str(cmd).replace("\\", "/"))
    return found.group(1) if found else None

UNREADABLE = (OSError, ValueError, AttributeError, TypeError)

# 기존 settings.json 로드 (없으면 빈 dict)
try:
    cfg = load(settings_path)
    wired = bool(live_scripts(cfg, any_home))
except UNREADABLE as e:
    if mode != "dry":
        raise
    print(f"      [DRY-RUN] 전역 설정을 읽지 못해 등록할지 판정하지 못했다: {settings_path} ({type(e).__name__}) — 실제 설치는 여기서 멈춘다")
    sys.exit(0)

if keep_wiring == "true" and not wired:
    print(f"      {tag}전역 등록 건너뜀: 하네스가 이미 깔려 있는데 전역 설정에 하네스 훅이 없다 — 훅을 프로젝트마다 등록한 PC 로 본다")
    if os.path.isdir(project) and os.path.samefile(project, os.path.dirname(settings_path)):
        print("        대상이 홈 폴더라 프로젝트에 훅을 등록했는지는 여기서 알 수 없다")
    else:
        here = False
        for name in ("settings.json", "settings.local.json"):
            try:
                here = here or bool(live_scripts(load(os.path.join(project, name))))
            except UNREADABLE:
                print(f"        읽지 못했다: {os.path.join(project, name)}")
        if here:
            print("        이 프로젝트 설정에 등록된 훅을 그대로 쓴다")
        else:
            print("        ⚠️  전역에도 이 프로젝트에도 등록이 없다 — 이 프로젝트에서는 훅이 돌지 않는다")
    print(f"        프로젝트에 등록할 훅(새로 생긴 훅도)은 {hooks_dir}/hooks.json 의 항목을 옮겨 적는다 —")
    python_too = f", python3 는 {hook_py} 로" if hook_py != "python3" else ""
    print(f"        ${{CLAUDE_PLUGIN_ROOT}}/hooks 는 {hooks_dir} 로{python_too} 바꿔 적는다(그 변수는 프로젝트 설정에서 비어 있다).")
    print("        전역 등록으로 바꾸려면 프로젝트마다 있는 등록을 먼저 지우고 --wire-global 로 다시 설치한다.")
    print("        지우지 않으면 훅이 두 번 돌고, 한 번 바꾸면 다음 설치부터도 전역에 등록된다.")
    sys.exit(0)
if mode == "dry":
    print(f"      [DRY-RUN] settings.json 훅 등록 예정: {settings_path} (미적용)")
    sys.exit(0)

hooks = cfg.setdefault("hooks", {})

# 등록할 훅 정의
NEW_HOOKS = {
    # 옵시디언 볼트 발췌 — harness-answers.yml 의 vault_ref 를 켠 프로젝트에서만 출력한다(꺼진 프로젝트는 0바이트, 2026-11-20).
    # 시간 상한을 두는 첫 항목이다 — 볼트가 커도 세션 시작을 10초 넘게 잡지 않게.
    "SessionStart": [
        {
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/vault-context.py", "timeout": 10}]
        },
        # 시각을 정해 맡은 대화가 압축되면 연속 작업 규칙을 다시 건넨다 (2026-12-24)
        {
            "matcher": "compact",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/fresh-cycle-notice.py"}]
        },
    ],
    # 「내일 오전 10시까지 계속 진행해라」가 들어온 순간 연속 작업 규칙을 건넨다 (2026-12-24)
    # 🔴 이 이벤트에는 옛 판에도 있는 훅만 건다. 등록된 파일이 없으면 python 이 2 로 끝나고, 여기서 2 는 모든 입력을 막는다.
    #    옛 판에 딸린 install.sh 로 되돌리면 새 파일은 지워지고 등록은 남는다(이 파일로 되돌리면 아래 lost_script 가 지운다).
    "UserPromptSubmit": [
        {
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/fresh-cycle-notice.py"}]
        },
    ],
    # claude-gate-guard 는 2026-09-23 에 기본 구성에서 뺐다(HARNESS-CROSSCHECK-FIX-1-a-4).
    # 자기 자신(.claude/·모든 .md)을 면제하고 PowerShell 호출을 판정 없이 통과시켜
    # 「걸리는 척」만 했다. 07-27 에 오탐 22·정탐 0 으로 가드를 뺀 선례와 같은 기준이다.
    "PreToolUse": [
        {
            "matcher": "Bash",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/docker-command-guard.py"}]
        },
        # 윈도에서는 PowerShell 도구로도 커밋한다 — 공식 hooks 문서: 셸 명령을 보는 훅은 Bash|PowerShell 에 건다 (2026-11-06)
        {
            "matcher": "Bash|PowerShell",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/commit-msg-guard.py"}]
        },
        # Gate D(검증) 중 시험 파일 쓰기는 사용자 확인(ask) — 통과를 위한 시험 수정 방지
        {
            "matcher": "Edit|Write|MultiEdit|NotebookEdit",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/test-write-guard.py"}]
        },
        # 자율 레인 범위 가드 — 「자율 레인 승인」 세션에서만 동작한다(검토 레인은 그대로 통과).
        # 보호 경로는 쓰기 전에 묻고, Gate E 진입 때 실제 diff 를 계획과 대조해 벗어나면 세션을 멈춘다.
        {
            "matcher": "Edit|Write|MultiEdit|NotebookEdit",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/lane-scope-guard.py"}]
        },
        {
            "matcher": "Skill",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/lane-scope-guard.py"}]
        },
    ],
    # 사용자가 /gate-e 등을 직접 입력하면 PreToolUse 를 거치지 않는다 — 레인 가드의 같은 검사를 이 경로에도 건다
    "UserPromptExpansion": [
        {
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/lane-scope-guard.py"}]
        },
    ],
    "PostToolUse": [
        {
            "matcher": "Edit|Write",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/session-dashboard-sync.py"}]
        },
    ],
    "Stop": [
        {
            "matcher": ".*",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/master-plan-stale-guard.py"}]
        },
        {
            "matcher": ".*",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/gate-a-sync-guard.py"}]
        },
        {
            "matcher": ".*",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/gate-e-sync-guard.py"}]
        },
        {
            "matcher": ".*",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/error-topics-guard.py"}]
        },
        {
            "matcher": ".*",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/test-tampering-guard.py"}]
        },
        # 작업 PC 의 사용 기록 요약을 받는 서버로 — 주소를 설정하기 전에는 아무것도 하지 않는다 (2026-11-10)
        {
            "matcher": ".*",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/harness-feedback-sync.py"}]
        },
        # 셸 명령으로 고친 세션 문서는 위 PostToolUse 를 거치지 않는다 — 응답이 끝날 때 화면을 맞춘다 (2026-12-24)
        {
            "matcher": ".*",
            "hooks": [{"type": "command", "command": f"{hook_py} {hooks_dir}/session-dashboard-sync.py"}]
        },
    ],
}

def scope(matcher):
    # 없음·""·"*" 는 「전부」다. ".*" 도 모든 이름에 맞고, Stop 은 matcher 를 아예 보지 않는다(공식 hooks 문서).
    return "" if matcher in (None, "", "*", ".*") else matcher

def same_hook(a, b):
    # 이 설치 폴더의 훅이면 따옴표·인터프리터·경로 꼴이 달라도 같은 훅이다 (2026-12-22)
    return a == b or (our_script(a) is not None and our_script(a) == our_script(b))

def cmd_exists(hook_list, cmd, matcher=None):
    # matcher 까지 같아야 중복이다 (2026-10-22). 명령만 보면 같은 훅을 다른 matcher 에 거는 배선
    # (lane-scope-guard: Edit 계열 + Skill)의 두 번째가 「이미 있음」으로 빠진다.
    for entry in hook_list:
        if scope(entry.get("matcher")) != scope(matcher):
            continue
        for h in entry.get("hooks", []):
            if same_hook(h.get("command"), cmd):
                return True
    return False

# 🔴 설치된 훅 파일이 실제로 있는 것만 등록한다 (2026-10-15).
#    PreToolUse 훅의 스크립트가 없으면 python3 없는파일.py 가 exit 2 로 끝나고, PreToolUse 에서
#    exit 2 는 「차단」이다(공식 hooks 문서 — 파일 없음 예외는 Stop 등 일부 이벤트만). 등록만 되고
#    파일이 없으면 모든 Edit·Write·Skill 호출이 막힐 수 있다(예: main 의 install.sh 로 이전 릴리스를 설치).
registered = 0

# 은퇴한 훅의 배선을 지운다 (2026-11-05). 훅 파일은 위 복사의 삭제 단계로 사라지는데 배선이 남으면, Stop 에서는 응답마다
# 훅 오류가 남고 PreToolUse 에서는 막힌다. 이 설치 폴더를 가리키는 배선만 지운다 — 다른 사본을 가리키는 배선과 같은 항목의
# 사용자 훅은 사용자 것이다.
retired_scripts = {f"{hooks_dir}/{name}" for name in retired_names.split()}

# 훅은 남고 자리만 빠진 등록 (2026-12-25, FRESH-CYCLE-3). 남아도 훅이 조용히 끝나지만 스킬 호출마다 python 이 한 번 헛돈다.
# 「인터프리터 + 이 스크립트」뿐인 명령만 지운다 — 사용자가 뒤에 자기 명령을 이어 붙였으면 그대로 둔다.
UNWIRED = {("PreToolUse", "fresh-cycle-notice.py"), ("UserPromptExpansion", "fresh-cycle-notice.py")}
ALONE = re.compile(r"""(?:[\w./:-]+\s+){1,2}["']?""" + re.escape(plain(hooks_dir)) + r"""/[\w-]+\.py["']?\s*""")

def is_retired(event, hook):
    command = hook.get("command")
    if (event, our_script(command)) in UNWIRED and ALONE.fullmatch(plain(command)):
        return True
    parts = str(hook.get("command", "")).split()
    return bool(parts) and parts[-1].strip('"') in retired_scripts

def lost_script(hook):
    # 옛 판을 다시 깔면 그 판에 없는 훅 파일은 위 복사가 지우는데 등록은 남았다 (INSTALL-LOST-FILE-1, 2026-12-29). 없는 파일을 부른
    # python 은 2 로 끝나고 UserPromptSubmit 에서 2 는 모든 입력을 막는다. 새로 생긴 훅의 이름은 옛 판이 모르므로 파일로 가린다.
    command = hook.get("command")
    script = our_script(command)
    gone = script and ALONE.fullmatch(plain(command)) and not os.path.exists(f"{hooks_dir}/{script}")
    return script if gone else None

# matcher 를 넓힌 훅의 옛 항목 (2026-11-06). cmd_exists 는 matcher 까지 같아야 중복으로 보므로, 옛 항목이 남으면
# 새 항목이 더해져 Bash 커밋을 두 번 검사한다. 이 설치 폴더를 가리키는 것만 지운다.
REMATCHED = {"commit-msg-guard.py": "Bash"}

def is_rematched(entry, hook):
    script = our_script(hook.get("command"))
    return script in REMATCHED and REMATCHED[script] == entry.get("matcher")

changed = False
for event in list(hooks):
    kept = []
    for entry in hooks[event]:
        left = [h for h in entry.get("hooks", []) if not is_retired(event, h)]
        removed = len(entry.get("hooks", [])) - len(left)
        if removed:
            changed = True
            print(f"      은퇴한 훅 배선 제거: {event} {removed}건")
        lost = [h for h in left if lost_script(h)]
        if lost:
            changed = True
            print(f"      파일 없는 훅 배선 제거: {event} {', '.join(map(lost_script, lost))}")
            left = [h for h in left if h not in lost]
            removed += len(lost)
        moved = [h for h in left if is_rematched(entry, h)]
        if moved:
            changed = True
            print(f"      옛 matcher 배선 교체: {event} {entry.get('matcher')} {len(moved)}건")
            left = [h for h in left if h not in moved]
            removed += len(moved)
        if removed:
            entry = dict(entry, hooks=left)
        if left or not removed:
            kept.append(entry)
    if kept:
        hooks[event] = kept
    else:
        del hooks[event]

for event, entries in NEW_HOOKS.items():
    existing = hooks.setdefault(event, [])
    for entry in entries:
        for h in entry["hooks"]:
            script = h["command"][len(hook_py) + 1:]
            if not os.path.isfile(script):
                print(f"      건너뜀(파일 없음): {event} {os.path.basename(script)}")
                break
            registered += 1
            if " " in script:                     # 홈 경로에 공백이 있으면 따옴표가 있어야 셸이 한 경로로 읽는다
                h["command"] = f'{hook_py} "{script}"'
            if not cmd_exists(existing, h["command"], entry.get("matcher")):
                existing.append(entry)
                changed = True
                break

if not registered:
    # 끝난 것으로 치면 표식이 다음 설치를 「프로젝트마다 등록한 PC」로 보게 해 훅이 계속 돌지 않는다
    sys.exit(f"[ERROR] 등록할 훅 파일을 하나도 찾지 못했다: {hooks_dir}")

if changed:
    # 바이트로 바꾸는 것까지 끝낸 뒤에 파일을 연다 — 쓰다가 못 바꾸는 글자를 만나면 사용자 설정이 잘린 채 남는다 (2026-12-22).
    data = json.dumps(cfg, indent=2, ensure_ascii=False).encode("utf-8")
    os.makedirs(os.path.dirname(settings_path), exist_ok=True)
    # 🔴 사용자의 전역 설정을 고치기 전에 백업한다 (2026-09-23).
    #    이 파일에는 하네스와 무관한 사용자 설정이 함께 산다. 이전에는 백업 없이
    #    덮어써서, 병합이 잘못되면 되돌릴 방법이 없었다.
    if os.path.exists(settings_path):
        import shutil, time
        backup = f"{settings_path}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copy2(settings_path, backup)
        print(f"      기존 설정 백업: {backup}")
    with open(settings_path, "wb") as f:
        f.write(data)
    print(f"      settings.json 훅 등록 완료: {settings_path}")
else:
    print("      훅이 이미 등록되어 있습니다 (중복 건너뜀)")
PYEOF
  if [[ "$MODE" == apply ]]; then write_owner_mark; fi
  clean_project_settings "$MODE"
  # 대상 프로젝트에 겹친 훅이나 빠진 훅이 있으면 알린다 — 설정은 고치지 않는다 (HOOK-WIRING-NOTICE-1, 2026-12-23).
  # 등록이 끝난 뒤에 두 곳을 함께 본다. 홈이 대상이면 어느 프로젝트인지 모르므로 부르지 않는다. 실패해도 설치는 끝까지 간다.
  WIRING_CHECK="${GLOBAL_HOOKS_DIR}/hook_wiring.py"
  if [[ "$MODE" == apply && -f "$WIRING_CHECK" && ! "$CLAUDE_DIR" -ef "${HOME}/.claude" ]]; then
    python3 "$WIRING_CHECK" --project "$TARGET_DIR" --global "$GLOBAL_SETTINGS" --quiet | sed 's/^/      /' \
      || echo "      훅 등록을 점검하지 못했다 — 설치에는 영향이 없다"
  fi
else
  echo "[5/5] 훅 설치 건너뜀"
fi

# ── provenance 갱신 (HARNESS-INSTALL-PROVENANCE-1, 2026-09-24) ──
#
# 🔴 install.sh 는 지금까지 harness-answers.yml 을 건드리지 않았고, 그래서
#    설치본은 새 버전인데 `_engine_version` 은 옛 값으로 남았다. `/harness-update`
#    는 그 필드만 보고 판정하므로 **이미 설치된 것을 다시 설치하라**고 안내한다
#    (2026-09-24 실측: 필드 1.3.4 / 실제 훅 12개·claude-gate-guard 0 = v1.4.1).
#
#    이 파일은 사용자 응답이 담긴 설정이므로 `_engine_version` 한 줄만 바꾸고
#    나머지는 건드리지 않는다. 수정 전 타임스탬프 백업을 남긴다.
ANSWERS="${CLAUDE_DIR}/harness-answers.yml"
if [[ "$DRY_RUN" == false && -f "$ANSWERS" ]]; then
  BARE_VERSION="${VERSION#v}"
  # 🔴 `|| true` 가 없으면 설치가 여기서 죽는다 (2026-09-25 실측).
  #    `set -euo pipefail` 아래에서 `grep` 은 **매치 실패 시 rc=1** 이고,
  #    `_engine_version` 이 없는 답변 파일(= `init` 스킬이 막 만든 신규
  #    프로젝트)에서 바로 그 일이 일어난다. 스크립트가 rc=1 로 끝나면서
  #    provenance 갱신·디렉터리 생성·완료 메시지가 **전부 실행되지 않고**,
  #    출력이 `[5/5]` 에서 끊긴 채 조용히 종료된다.
  #    필드 부재는 오류가 아니라 **처음 기록하는 경우**다.
  CURRENT_PROV=$(grep -E '^_engine_version:' "$ANSWERS" | head -1 | sed -E 's/.*"(.*)".*/\1/' || true)
  if [[ "$CURRENT_PROV" != "$BARE_VERSION" ]]; then
    cp "$ANSWERS" "${ANSWERS}.bak-$(date +%Y%m%d-%H%M%S)"
    if grep -qE '^_engine_version:' "$ANSWERS"; then
      sed -i.tmp -E "s|^_engine_version:.*|_engine_version: \"${BARE_VERSION}\"|" "$ANSWERS"
      rm -f "${ANSWERS}.tmp"
    else
      # 🔴 `sed` 는 **있는 줄만** 바꾼다. 필드가 없으면 아무 일도 안 하는데
      #    아래 메시지는 「갱신」이라고 말한다 — 2026-09-25 실측으로
      #    「미기재 → 1.5.0」 을 출력하고도 파일은 그대로였다.
      #    없으면 **추가**한다. 그래야 `/harness-update` 가 판정할 수 있다.
      printf '_engine_version: "%s"\n' "$BARE_VERSION" >> "$ANSWERS"
    fi
    echo "      provenance 갱신: _engine_version ${CURRENT_PROV:-미기재} → ${BARE_VERSION}"
  fi
fi

# ── 완료 ─────────────────────────────────────────────────
echo ""
if [[ "$DRY_RUN" == true ]]; then
  echo "✔ --dry-run 완료 (변경 없음) — 실제 설치하려면 --dry-run 없이 재실행하세요."
else
  echo "✔ patrick-work-harness ${VERSION} 설치 완료"
  echo ""
  echo "  스킬 경로: ${CLAUDE_DIR}/skills/"
  echo "  훅  경로:  ${HOME}/.claude/hooks/patrick-work-harness/"
  echo ""
  echo "  사용 가능한 슬래시 커맨드:"
  echo "    /gate-a  /gate-b  /gate-c  /gate-d  /gate-e"
  echo "    /audit   /doc-cleanup   /commit-up"
  echo ""
  echo "  Claude Code를 재시작하면 스킬이 활성화됩니다."
fi
