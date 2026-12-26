"""vault-context.py 시험 — 임시 폴더에 가짜 볼트·가짜 프로젝트(harness-answers.yml)를 만들어 하위 프로세스로 실행한다.

원본(한 제품 프로젝트의 HARNESS-VAULT-REF-1 시험 13건)을 설정 방식으로 옮기고, 하네스판에서 더한 것 — 꺼짐은 출력 0,
볼트 경로 후보·환경변수, 마지막 커밋 시각, 인용 블록 절, 태그 데일리, 개인 영역(90 Private) — 을 더했다.
하위 프로세스는 PYTHONIOENCODING 없이 돌린다(원본 세션의 교훈 — 훅이 스스로 UTF-8 로 낸다).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

HOOK = Path(__file__).with_name("vault-context.py")
MARK = "[볼트 발췌 — vault-context]"
CUT = "…(잘림 — 전문은 볼트 노트)"
HUB = "업무 허브"
SUMMARY_REL = "20 Notes/작업 총정리.md"
TODAY = date.today()

SUMMARY = """---
type: reference
---

# 작업 총정리

## 1. 한눈에 보기

| 사이트 | 상태 |
|---|---|
| 메인 | 운영 중 SUMMARY1 |

## 2. 진행 연표

연표 본문 NOT_IN_OUTPUT

## 6. 어디를 보면 되나

| 알고 싶은 것 | 정본 |
|---|---|
| 세션 진행 | SESSION_INDEX.md SUMMARY6 |
"""

#: 원본과 같은 노트·절을 설정으로 — 받은 원본의 출력과 같은 절·같은 순서가 나와야 한다
ORIGINAL_SHAPE = """vault_ref:
  enabled: true
  vault_paths:
    - "{vault}"
  hub: "20 Notes/{hub}.md"
  sections:
    - "{summary} :: ## 1. 한눈에 보기"
    - "{summary} :: ## 6. 어디를 보면 되나"
  daily_head: "### 프로젝트 A"
"""


def daily(body_marker: str, with_section: bool = True) -> str:
    sec = f"### 프로젝트 A\n- [ ] 할 일 {body_marker}\n\n" if with_section else ""
    return f"# 데일리\n\n## ✅ 할 일\n\n{sec}### 다른 절\n- 다른 일 OTHER_SECTION\n"


class VaultContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.vault = self.root / "vault"
        self.project = self.root / "proj"
        (self.project / ".claude").mkdir(parents=True)
        self.note(SUMMARY_REL, SUMMARY)
        self.note(f"20 Notes/{HUB}.md", f"허브 자신 [[{HUB}]]")
        self.configure(ORIGINAL_SHAPE.format(vault=self.vault.as_posix(), hub=HUB, summary=SUMMARY_REL))

    def tearDown(self):
        self.tmp.cleanup()

    def configure(self, block: str):
        (self.project / ".claude" / "harness-answers.yml").write_text(
            '_engine_version: "1.26.0"\nproject_repo: "x"\n' + block + "archive_path: \"docs/archive\"\n", encoding="utf-8")

    def write_daily(self, d: date, text: str, folder: str = "10 Journal"):
        self.note(f"{folder}/{d.year}/{d.isoformat()}.md", text)

    def note(self, rel: str, text: str):
        p = self.vault / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def run_hook(self, extra_env=None, raw=False):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "VAULT_REF_PATH")}
        env["CLAUDE_PROJECT_DIR"] = str(self.project)
        env.update(extra_env or {})
        r = subprocess.run([sys.executable, str(HOOK)], env=env, input=b"{}", capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout if raw else r.stdout.decode("utf-8")


class Normal(VaultContextTest):
    def test_all_sections_with_path_and_date_in_order(self):
        self.write_daily(TODAY - timedelta(days=1), daily("DAILY_PAST"))
        self.note("20 Notes/관련 노트.md", f"본문 [[{HUB}]] 링크")
        out = self.run_hook()
        self.assertTrue(out.startswith(MARK), out[:80])
        marks = ["SUMMARY1", "SUMMARY6", "DAILY_PAST", "20 Notes/관련 노트.md"]
        for s in marks:
            self.assertIn(s, out)
        self.assertEqual([out.index(s) for s in marks], sorted(out.index(s) for s in marks))   # 머리 → 절 → 데일리 → 백링크
        self.assertNotIn("NOT_IN_OUTPUT", out)  # §2 는 넣지 않음
        self.assertNotIn("OTHER_SECTION", out)  # 데일리 다른 절은 넣지 않음
        self.assertIn(f"(수정 {TODAY.isoformat()})", out)
        self.assertIn("harness-answers.yml 의 vault_ref", out)
        self.assertLessEqual(len(out), 8000)

    def test_future_daily_is_ignored(self):
        self.write_daily(TODAY + timedelta(days=1), daily("DAILY_FUTURE"))
        self.write_daily(TODAY - timedelta(days=1), daily("DAILY_PAST"))
        out = self.run_hook()
        self.assertIn("DAILY_PAST", out)
        self.assertNotIn("DAILY_FUTURE", out)

    def test_walks_back_when_latest_daily_lacks_section(self):
        self.write_daily(TODAY, daily("NONE", with_section=False))
        older = TODAY - timedelta(days=2)
        self.write_daily(older, daily("DAILY_OLDER"))
        out = self.run_hook()
        self.assertIn("DAILY_OLDER", out)
        self.assertIn(f"{older.isoformat()}.md", out)

    def test_previous_year_folder(self):
        self.write_daily(date(TODAY.year - 1, 12, 31), daily("DAILY_LAST_YEAR"))
        self.assertIn("DAILY_LAST_YEAR", self.run_hook())

    def test_no_daily_section_says_none(self):
        self.write_daily(TODAY, daily("NONE", with_section=False))
        self.assertIn("(없음 — 최근 7개 데일리에", self.run_hook())


class Links(VaultContextTest):
    def test_alias_and_heading_links_count_but_not_plain_text_excluded_or_private(self):
        self.note("20 Notes/별칭.md", f"[[{HUB}|허브]]")
        self.note("20 Notes/절링크.md", f"[[{HUB}#다음 액션]]")
        self.note("20 Notes/글자만.md", f"{HUB} 이야기만 한다")
        self.note("50 Scrum/2026/카드.md", f"[[{HUB}]]")
        self.note("10 Journal/2026/2026-01-01.md", f"[[{HUB}]]")
        self.note("90 Private/개인 메모.md", f"[[{HUB}]]")     # 2026-11-20 실제 실행에서 이 꼴의 이름이 섞였다
        out = self.run_hook()
        self.assertIn("20 Notes/별칭.md", out)
        self.assertIn("20 Notes/절링크.md", out)
        self.assertNotIn("글자만.md", out)
        self.assertNotIn("카드.md", out)
        self.assertNotIn("90 Private", out)
        self.assertNotIn(f"20 Notes/{HUB}.md (수정", out)  # 허브 자신
        self.assertIn("2개 중", out)


class Size(VaultContextTest):
    def test_each_section_clipped_and_others_survive(self):
        huge_rows = "\n".join(f"| 행 {i} | " + "가" * 50 + " |" for i in range(400))
        self.note(SUMMARY_REL, SUMMARY.replace("| 메인 | 운영 중 SUMMARY1 |", huge_rows + "\n" + "나" * 2000))
        self.write_daily(TODAY, daily("DAILY_PAST " + "다" * 3000))
        out = self.run_hook()
        self.assertIn(CUT, out)
        self.assertIn("SUMMARY6", out)  # 앞 절이 넘쳐도 뒤 절은 남음
        self.assertIn("DAILY_PAST", out)
        self.assertLessEqual(len(out), 8000)
        self.assertLessEqual(max(len(l) for l in out.split("\n")), 400)


class Off(VaultContextTest):
    """꺼진 프로젝트는 맥락에 한 글자도 넣지 않는다 — 플러그인·install.sh 는 모든 프로젝트에 이 훅을 건다."""

    def test_disabled_block_prints_nothing(self):
        self.configure(ORIGINAL_SHAPE.format(vault=self.vault.as_posix(), hub=HUB, summary=SUMMARY_REL)
                       .replace("enabled: true", "enabled: false"))
        self.assertEqual(self.run_hook(raw=True), b"")

    def test_no_block_or_no_answers_file_prints_nothing(self):
        self.configure("")
        self.assertEqual(self.run_hook(raw=True), b"")
        (self.project / ".claude" / "harness-answers.yml").unlink()
        self.assertEqual(self.run_hook(raw=True), b"")


class VaultChoice(VaultContextTest):
    def block(self, *paths):
        return "vault_ref:\n  enabled: true\n  vault_paths:\n" + "".join(f'    - "{p}"\n' for p in paths) + \
               f'  sections:\n    - "{SUMMARY_REL} :: ## 1. 한눈에 보기"\n'

    def test_first_existing_candidate_is_used(self):
        self.configure(self.block((self.root / "dead-copy").as_posix(), self.vault.as_posix()))
        out = self.run_hook()
        self.assertIn(f"볼트: {self.vault.as_posix()}", out)
        self.assertIn("SUMMARY1", out)

    def test_environment_variable_comes_first(self):
        other = self.root / "other"
        (other / "20 Notes").mkdir(parents=True)
        (other / SUMMARY_REL).write_text(SUMMARY.replace("SUMMARY1", "FROM_ENV"), encoding="utf-8")
        out = self.run_hook({"VAULT_REF_PATH": str(other)})
        self.assertIn("FROM_ENV", out)
        self.assertNotIn("SUMMARY1", out)

    def test_home_shorthand_is_expanded(self):
        self.configure(self.block("~/vault"))
        out = self.run_hook({"HOME": str(self.root), "USERPROFILE": str(self.root)})
        self.assertIn("SUMMARY1", out)

    def test_no_vault_gives_one_line(self):
        self.configure(self.block((self.root / "gone").as_posix()))
        out = self.run_hook()
        self.assertTrue(out.startswith(MARK))
        self.assertIn("볼트 폴더 없음", out)
        self.assertEqual(out.strip().count("\n"), 0)

    def test_header_shows_no_git_when_vault_is_not_a_repository(self):
        self.assertIn("마지막 커밋 확인 불가(git 저장소 아님)", self.run_hook())

    @unittest.skipUnless(shutil.which("git"), "git 이 없다")
    def test_header_shows_last_commit_and_age(self):
        old = (TODAY - timedelta(days=30)).isoformat() + "T12:00:00"
        env = dict(os.environ, GIT_AUTHOR_DATE=old, GIT_COMMITTER_DATE=old, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
            subprocess.run(["git", "-C", str(self.vault), *args], env=env, check=True, capture_output=True)
        out = self.run_hook()
        self.assertIn(f"마지막 커밋 {old[:10]}", out)
        self.assertIn("(30일 전)", out)


class Shapes(VaultContextTest):
    """첫 대상 프로젝트의 꼴 — 허브의 「📍 지금 상태」는 인용 블록이고, 데일리는 태그가 든 줄이다(이 서버의 볼트 사본)."""

    HUB_NOTE = ("# 허브\n\n## ✅ 현재 상태\n\n> 📍 **지금 상태 (2026-10-21 아침 기준)**\n> - 코어 QUOTE1\n> - 디자인 QUOTE2\n>\n"
                "> 📍 **이전 「지금 상태」**\n> 옛 줄\n\n본문 AFTER_QUOTE\n")

    def setUp(self):
        super().setUp()
        self.note("20 Notes/허브.md", self.HUB_NOTE)

    def test_quote_block_section_and_tag_daily(self):
        self.configure("vault_ref:\n  enabled: true  # 켬\n  vault_paths: [\"%s\"]\n  hub: \"20 Notes/허브.md\"\n"
                       "  sections:\n    - \"20 Notes/허브.md :: > 📍 **지금 상태\"\n  daily_tag: \"#proj-a\"\n"
                       % self.vault.as_posix())
        self.write_daily(TODAY, "# 데일리\n- [ ] 할 일 TAGGED #proj-a\n- [ ] 다른 일 UNTAGGED #other\n"
                                "- [ ] 비슷한 태그 PREFIX #proj-a-site\n")
        out = self.run_hook()
        self.assertIn("QUOTE1", out)
        self.assertIn("QUOTE2", out)
        self.assertIn("이전 「지금 상태」", out)      # 빈 > 줄까지 한 인용 블록이다
        self.assertNotIn("AFTER_QUOTE", out)
        self.assertIn("TAGGED", out)
        self.assertNotIn("UNTAGGED", out)
        self.assertNotIn("PREFIX", out)               # 다른 태그의 앞부분은 같은 태그가 아니다

    def test_private_note_in_sections_is_not_read(self):
        self.note("90 Private/비밀.md", "## 비밀\nSECRET_BODY\n")
        self.configure("vault_ref:\n  enabled: true\n  vault_paths:\n    - \"%s\"\n  sections:\n"
                       "    - \"90 Private/비밀.md :: ## 비밀\"\n" % self.vault.as_posix())
        out = self.run_hook()
        self.assertNotIn("SECRET_BODY", out)
        self.assertIn("읽지 않음 — 개인 영역 90 Private", out)

    def test_key_combinations(self):
        base = "vault_ref:\n  enabled: true\n  vault_paths:\n    - \"%s\"\n" % self.vault.as_posix()
        self.write_daily(TODAY, daily("HEAD_WINS") + "- 태그 줄 TAG_LOSES #proj-a\n", folder="Daily")
        self.configure(base + "  daily_dir: \"Daily\"\n  daily_head: \"### 프로젝트 A\"\n  daily_tag: \"#proj-a\"\n")
        out = self.run_hook()
        self.assertIn("HEAD_WINS", out)               # 둘 다 있으면 소절
        self.assertNotIn("TAG_LOSES", out)
        self.assertIn("Daily/", out)
        self.write_daily(TODAY, daily("X", with_section=False) + "- 태그 줄 TAG_TAKES_OVER #proj-a\n", folder="Daily")
        self.write_daily(TODAY - timedelta(days=1), daily("OLD_HEAD"), folder="Daily")
        out = self.run_hook()                         # 가장 최근 데일리에 소절이 없으면 그 데일리의 태그 줄
        self.assertIn("## 최근 데일리 태그 #proj-a 줄", out)
        self.assertIn("TAG_TAKES_OVER", out)
        self.assertNotIn("OLD_HEAD", out)
        self.write_daily(TODAY, daily("X", with_section=False) + "### 프로젝트 A\n\n### 그 밖\n- 태그 줄 UNDER_EMPTY_HEAD #proj-a\n", folder="Daily")
        self.assertIn("UNDER_EMPTY_HEAD", self.run_hook())   # 내용 없는 소절은 태그 줄을 가리지 않는다
        self.configure(base)                          # 허브·절·데일리 모두 없음 → 머리만
        out = self.run_hook()
        self.assertTrue(out.startswith(MARK))
        self.assertNotIn("## ", out)


class LastSeen(VaultContextTest):
    """최근 데일리에 없으면 마지막으로 나온 날을 말한다 — 그냥 「없음」이면 설정이 낡은 것과 할 일이 없는 것이 같아 보인다."""

    def fill(self, days):
        for i in range(days):
            self.write_daily(TODAY - timedelta(days=i), daily("X", with_section=False))

    def test_says_when_it_was_last_seen_and_how_to_fix(self):
        self.fill(9)
        old, older = TODAY - timedelta(days=9), TODAY - timedelta(days=20)
        self.write_daily(old, daily("OLD_BODY"))
        self.write_daily(older, daily("OLDER_BODY"))
        out = self.run_hook()
        self.assertIn(f"마지막으로 나온 데일리 {old.isoformat()}", out)
        self.assertIn("daily_tag 를 더한다", out)
        self.assertNotIn("OLD_BODY", out)             # 날짜만 — 오래된 내용은 싣지 않는다

    def test_never_seen_and_tag_already_set(self):
        self.fill(9)
        self.configure(ORIGINAL_SHAPE.format(vault=self.vault.as_posix(), hub=HUB, summary=SUMMARY_REL) + '  daily_tag: "#proj-a"\n')
        out = self.run_hook()
        self.assertIn("「프로젝트 A」 절 · 태그 #proj-a 줄 없음, 그 앞 2개에도 없음)", out)
        self.assertNotIn("daily_tag 를 더한다", out)

    def test_unreadable_old_daily_keeps_the_excerpt(self):
        self.fill(7)
        bad, old = TODAY - timedelta(days=8), TODAY - timedelta(days=9)
        (self.vault / f"10 Journal/{bad.year}/{bad.isoformat()}.md").mkdir(parents=True)
        self.write_daily(old, daily("OLD_BODY"))
        out = self.run_hook()
        self.assertIn(f"마지막으로 나온 데일리 {old.isoformat()}", out)
        self.assertIn("SUMMARY1", out)

    def test_search_stops_after_the_limit(self):
        self.fill(37)
        self.write_daily(TODAY - timedelta(days=37), daily("TOO_OLD"))
        self.assertIn("그 앞 30개에도 없음", self.run_hook())


class Failures(VaultContextTest):
    def test_summary_note_missing_keeps_other_sections(self):
        (self.vault / SUMMARY_REL).unlink()
        self.write_daily(TODAY, daily("DAILY_PAST"))
        out = self.run_hook()
        self.assertIn("(없음 — 노트 없음)", out)
        self.assertIn("DAILY_PAST", out)

    def test_missing_heading_says_none(self):
        self.note(SUMMARY_REL, "# 총정리\n\n본문만\n")
        self.assertIn("(없음 — 절 없음)", self.run_hook())

    def test_output_is_utf8_even_when_the_console_is_cp949(self):
        """Windows 기본 출력 인코딩(cp949)으로 강제해도 한글·「—」가 UTF-8 로 나온다 — 배선에는 PYTHONIOENCODING 이 없다."""
        out = self.run_hook({"PYTHONIOENCODING": "cp949"}, raw=True)
        self.assertTrue(out.decode("utf-8").startswith(MARK))


ARCHIVE_REL = "20 Notes/보관.md"
ARCHIVE = """# 보관

## 11/2 보관 — [[2026-11-01]] 에서 1줄

### 프로젝트 A
- [ ] 옛 보관 OLD_ARCHIVE #proj-a

## 12/11 보관 — [[2026-12-10]] 에서 2줄

> 이월 30일을 넘긴 줄

### 프로젝트 A
- [>] 새 보관 NEW_ARCHIVE #proj-a
- [ ] 또 하나 NEW_ARCHIVE2

### 다른 절
- 다른 보관 OTHER_ARCHIVE

## 🔗 관련
- [[Home]]
"""


class Archive(VaultContextTest):
    """보관 노트 — 데일리에서 옮긴 오래 열린 일 (2026-12-10)."""

    def use_archive(self, rel=ARCHIVE_REL, extra=""):
        self.configure(ORIGINAL_SHAPE.format(vault=self.vault.as_posix(), hub=HUB, summary=SUMMARY_REL)
                       + f'  archive_note: "{rel}"\n' + extra)

    def test_no_setting_means_no_archive_part(self):
        self.note(ARCHIVE_REL, ARCHIVE)
        self.write_daily(TODAY, daily("DAILY_PAST"))
        out = self.run_hook()
        self.assertNotIn("보관 노트", out)
        self.assertNotIn("NEW_ARCHIVE", out)

    def test_latest_archive_section_after_the_daily(self):
        self.note(ARCHIVE_REL, ARCHIVE)
        self.write_daily(TODAY, daily("DAILY_PAST"))
        self.use_archive()
        out = self.run_hook()
        self.assertIn("가장 최근 보관 「12/11 보관 — [[2026-12-10]] 에서 2줄」", out)
        self.assertIn("NEW_ARCHIVE", out)
        self.assertIn("NEW_ARCHIVE2", out)
        self.assertNotIn("OLD_ARCHIVE", out)         # 앞 보관 절은 뒤 절이 있으면 안 실음
        self.assertNotIn("OTHER_ARCHIVE", out)       # 다른 소절
        self.assertLess(out.index("DAILY_PAST"), out.index("NEW_ARCHIVE"))
        self.assertLess(out.index("NEW_ARCHIVE"), out.index("를 링크하는 노트"))

    def test_archive_shown_even_when_daily_has_no_section(self):
        self.note(ARCHIVE_REL, ARCHIVE)
        self.write_daily(TODAY, daily("X", with_section=False))
        self.use_archive()
        out = self.run_hook()
        self.assertIn("(없음 — 최근 7개 데일리에", out)
        self.assertIn("NEW_ARCHIVE", out)

    def test_heading_missing_in_archive_says_none(self):
        self.note(ARCHIVE_REL, "# 보관\n\n## 12/11 보관 — [[2026-12-10]] 에서 1줄\n\n### 다른 절\n- 줄\n\n## 🔗 관련\n- [[Home]]\n")
        self.use_archive()
        self.assertIn("(없음 — 보관 절에 「프로젝트 A」 절 없음)", self.run_hook())

    def test_missing_note_says_none(self):
        self.use_archive()
        self.assertIn("(없음 — 노트 없음)", self.run_hook())

    def test_private_archive_is_not_read(self):
        self.note("90 Private/보관.md", ARCHIVE)
        self.use_archive("90 Private/보관.md")
        out = self.run_hook()
        self.assertIn("읽지 않음 — 개인 영역 90 Private", out)
        self.assertNotIn("NEW_ARCHIVE", out)

    def test_tag_mode_takes_tagged_lines_of_the_latest_section(self):
        self.note(ARCHIVE_REL, ARCHIVE)
        self.configure("vault_ref:\n  enabled: true\n  vault_paths:\n    - \"%s\"\n  daily_tag: \"#proj-a\"\n"
                       "  archive_note: \"%s\"\n" % (self.vault.as_posix(), ARCHIVE_REL))
        out = self.run_hook()
        self.assertIn("NEW_ARCHIVE #proj-a", out)
        self.assertNotIn("NEW_ARCHIVE2", out)        # 태그 없는 줄
        self.assertNotIn("OLD_ARCHIVE", out)

    def test_newest_archive_section_wins_when_only_it_has_the_tag(self):
        """볼트가 프로젝트별 소절을 쓰지 않게 된 뒤 옮긴 줄은 태그로만 찾는다 — 소절이 든 옛 보관 절에 묶이지 않는다."""
        self.note(ARCHIVE_REL, ARCHIVE.replace("## 🔗 관련", "## 12/24 보관 — [[2026-12-23]] 에서 1줄\n\n### 정하실 것\n"
                                                             "- [ ] 새로 옮긴 줄 TAGGED_ARCHIVE #proj-a\n\n## 🔗 관련"))
        self.use_archive(extra='  daily_tag: "#proj-a"\n')
        out = self.run_hook()
        self.assertIn("보관 노트 태그 #proj-a 줄", out)
        self.assertIn("TAGGED_ARCHIVE", out)
        self.assertNotIn("NEW_ARCHIVE", out)

    def test_big_archive_is_clipped_and_links_survive(self):
        self.note(ARCHIVE_REL, ARCHIVE.replace("- [ ] 또 하나 NEW_ARCHIVE2", "\n".join(f"- [ ] 긴 줄 {i} " + "라" * 80 for i in range(60))))
        self.note("20 Notes/링크.md", f"[[{HUB}]]")
        self.write_daily(TODAY, daily("DAILY_PAST"))
        self.use_archive()
        out = self.run_hook()
        part = out[out.index("## 보관 노트"):out.index("를 링크하는 노트")]
        self.assertIn(CUT, part)
        self.assertLessEqual(len(part), 1000 + 200)  # 한도 1,000 + 제목 줄
        self.assertIn("20 Notes/링크.md", out)
        self.assertLessEqual(len(out), 8000)


if __name__ == "__main__":
    unittest.main()
