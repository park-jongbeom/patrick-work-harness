"""gate_areas.py 시험 — 계획의 변경 파일을 프로젝트가 선언한 영역 경로로 고른다 (GATE-B-VERIFY-1)."""

import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gate_areas as g  # noqa: E402


def plan(files=(), table=False):
    if table:
        listed = "| 파일 | 변경 |\n|---|---|\n" + "\n".join(f"| `{p}` | 수정 |" for p in files)
    else:
        listed = "\n".join(f"{i}. `{p}` (수정) — 설명에 `deploy/` 를 적어도 파일이 아니다" for i, p in enumerate(files, 1))
    return f"## Gate A — 계획\n\n### 이해 브리핑\n- **왜 바꾸나**: 왜\n\n### 변경 파일\n{listed}\n\n### 실행 순서\n1. 한다\n"


class ProjectCase(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        # 이 PC 에 설치된 스킬이 「보조 스킬 —」 줄로 섞이지 않게 빈 설정 폴더를 쓴다(COMPANION-SKILL-1)
        empty = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(self.dir, "빈 설정")})
        empty.start()
        self.addCleanup(empty.stop)

    def answers(self, text):
        os.makedirs(os.path.join(self.dir, ".claude"), exist_ok=True)
        with open(os.path.join(self.dir, ".claude", "harness-answers.yml"), "w", encoding="utf-8") as f:
            f.write(text)

    def lines(self, content):
        return g.report(content, self.dir)


class TestDeclared(ProjectCase):

    DECL = ('archive_path: "x"\nverify_areas:\n  mobile: ["app/**", "android/**"]\n  backend:\n    - "server/**"\n'
            '  db: ["**/*.sql"]\n  docs: ["*.md"]\n# 끝\nother: 1\n')

    def test_files_go_to_declared_areas_and_a_file_can_hit_two(self):
        self.answers(self.DECL.replace("  docs:", '  web: ["server/static/**"]\n  docs:'))
        out = self.lines(plan(["app/screens/Login.tsx", "server/api/users.py", "server/static/app.js", "schema.sql"]))
        self.assertEqual(out[0], "영역 — backend: server/api/users.py, server/static/app.js · web: server/static/app.js"
                                 " · mobile: app/screens/Login.tsx · db: schema.sql (선언)")
        self.assertEqual(len(out), 1, out)

    def test_react_native_tsx_is_mobile_not_web_when_declared(self):
        self.answers(self.DECL)
        out = self.lines(plan(["app/components/Button.tsx"]))
        self.assertIn("mobile: app/components/Button.tsx", out[0])
        self.assertNotIn("web", out[0])

    def test_double_star_prefix_also_matches_top_level_files(self):
        self.answers(self.DECL)
        self.assertIn("db: init.sql", self.lines(plan(["init.sql"]))[0])

    def test_unmatched_files_are_listed_and_keep_only_common_axes(self):
        self.answers(self.DECL)
        out = self.lines(plan(["server/a.py", "scripts/run.sh", "tools/x.py"]))
        self.assertEqual(out[1], "미분류 — scripts/run.sh, tools/x.py — 공통 축만 켠다. 영역을 더하면 이유 한 줄")
        self.assertFalse(any(ln.startswith("선언 없음") for ln in out), out)

    def test_unknown_area_names_are_warned_not_used(self):
        self.answers('verify_areas:\n  frontend: ["web/**"]\n  docs: ["*.md"]\n')
        out = self.lines(plan(["web/a.ts", "README.md"]))
        self.assertEqual(out[0], "영역 — docs: README.md (선언)")
        self.assertTrue(out[-1].startswith("모르는 영역 이름 — frontend (쓸 수 있는 이름: backend, web,"), out)

    def test_flow_list_with_a_trailing_comment_keeps_the_last_glob(self):
        """`[web/**, app/**]  # 앞단` 의 뒤 주석까지 함께 자르면 마지막 패턴이 `app/**]` 가 되어 아무것에도 맞지 않는다(코드 리뷰)."""
        self.answers('verify_areas:\n  web: [web/**, app/**]  # 앞단 [옛 경로]\n  backend: ["api/**", \'srv/a,b/**\'] # 서버\n')
        self.assertEqual(g.declared(self.dir)[0], {"web": ("web/**", "app/**"), "backend": ("api/**", "srv/a,b/**")})
        self.assertEqual(self.lines(plan(["app/page.tsx"]))[0], "영역 — web: app/page.tsx (선언)")

    def test_areas_left_out_of_the_declaration_fall_back_to_default_paths(self):
        """웹만 선언해도 나중에 생긴 마이그레이션은 db 로 — 선언이 기본 경로를 모두 끄면 db 행이 켜지지 않는다(코드 리뷰)."""
        self.answers('verify_areas:\n  web: ["src/**"]\n')
        out = self.lines(plan(["src/a.ts", "migrations/0002_add_col.sql"]))
        self.assertEqual(out[0], "영역 — web: src/a.ts · db: migrations/0002_add_col.sql (선언 · 기본 경로: db)")
        self.answers('verify_areas:\n  web: ["src/**"]\n  db: ["schema/**"]\n')
        out = self.lines(plan(["src/a.ts", "migrations/0002_add_col.sql"]))
        self.assertEqual(out[0], "영역 — web: src/a.ts (선언)")        # 선언한 영역은 기본 경로를 쓰지 않는다
        self.assertTrue(out[1].startswith("미분류 — migrations/0002_add_col.sql"), out)

    def test_table_shaped_file_section(self):
        self.answers(self.DECL)
        self.assertIn("backend: server/x.py", self.lines(plan(["server/x.py"], table=True))[0])

    def test_description_code_spans_are_not_files(self):
        self.answers('verify_areas:\n  deploy: ["deploy/**"]\n  backend: ["server/**"]\n')
        out = self.lines(plan(["server/x.py"]))
        self.assertEqual(out[0], "영역 — backend: server/x.py (선언)")


class TestNotDeclared(ProjectCase):

    def test_defaults_cover_only_unambiguous_areas(self):
        out = self.lines(plan(["README.md", "db/migrations/001.sql", "Dockerfile", ".github/workflows/ci.yml",
                               "android/app/build.gradle", "src/App.tsx", "server/main.py"]))
        self.assertTrue(out[0].startswith("영역 — mobile: android/app/build.gradle · db: db/migrations/001.sql · "
                                          "deploy: Dockerfile, .github/workflows/ci.yml · docs: README.md (기본 경로)"), out)
        self.assertEqual(out[1], "미분류 — src/App.tsx, server/main.py — 공통 축만 켠다. 영역을 더하면 이유 한 줄")
        self.assertTrue(out[2].startswith("선언 없음 — /harness-update"), out)

    def test_answers_file_without_the_block_reads_as_not_declared(self):
        self.answers('archive_path: "x"\nvault_ref:\n  enabled: false\n')
        out = self.lines(plan(["src/App.tsx"]))
        self.assertEqual(out[0], "영역 — 없음 (기본 경로)")
        self.assertTrue(out[-1].startswith("선언 없음"), out)


class TestChecksPrint(unittest.TestCase):
    """점검표에서 켜진 영역만 찍는다 (CHECKS-PRINT-1)."""

    TEXT = ("# 점검표\n\n- 쓰는 법\n\n## common — 공통\n\n| ID | 항목 | 근거 |\n|---|---|---|\n| C1 | 사실 | 가 |\n\n"
            "## web — 웹\n\n웹 안내\n\n| ID | 항목 | 근거 |\n|---|---|---|\n| W1 | 실제 화면 | 나 |\n| W2 | 접근성 | 다 |\n\n"
            "## cli — 명령줄\n\n| ID | 항목 | 근거 |\n|---|---|---|\n| K1 | 호출 계약 | 라 |\n")

    def printed(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(g.main(["--checks", *argv]), 0)
        return out.getvalue()

    def test_only_named_areas_are_printed_whole_and_the_rest_by_title(self):
        out = g.checks(self.TEXT, ["common", "cli"])
        for kept in ("- 쓰는 법", "| C1 | 사실 | 가 |", "| K1 | 호출 계약 | 라 |", "- web: W1 실제 화면 · W2 접근성"):
            self.assertIn(kept, out)
        self.assertNotIn("웹 안내", out)
        self.assertNotIn("| W1 |", out)
        self.assertNotIn("- cli:", out)

    def test_an_area_added_later_comes_alone(self):
        self.assertEqual(g.checks(self.TEXT, ["web"]), self.TEXT[self.TEXT.index("## web"):self.TEXT.index("## cli")].strip())

    def test_unknown_area_is_named_with_the_ones_that_exist(self):
        self.assertIn("모르는 영역 이름 — 웹 (쓸 수 있는 이름: common, web, cli)", g.checks(self.TEXT, ["common", "웹"]))

    def test_main_takes_names_with_spaces_or_commas_and_defaults_to_common(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "점검 표.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.TEXT)
            self.assertEqual(self.printed(path, "common", "web"), self.printed(path, "common,web"))
            self.assertIn("| W1 |", self.printed(path, "common,web"))
            self.assertEqual(self.printed(path), self.printed(path, "common"))
            with open(path, "w", encoding="utf-8") as f:
                f.write("# 절이 없는 글\n")
            self.assertIn("점검표를 찍지 못함 — ValueError", self.printed(path, "common"))

    def test_a_missing_file_says_to_read_it_directly(self):
        self.assertRegex(self.printed("/없는/자리.md", "common"), r"점검표를 찍지 못함 — FileNotFoundError.*파일을 직접 읽는다")
        self.assertIn("점검표를 찍지 못함", self.printed())


class TestSessionIdLine(ProjectCase):
    """세션 ID 줄이 없으면 맨 먼저 알린다 (SESSION-ID-LINE-1) — 가드들은 그 줄이 없으면 조용히 지나간다."""

    def out(self, head):
        path = os.path.join(self.dir, "CURRENT_SESSION.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(head + "\n" + plan(["docs/a.md"]))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}):
            self.assertEqual(g.main([path]), 0)
        return printed.getvalue().splitlines()

    def test_an_id_in_a_table_cell_is_said_first(self):
        for head in ("| **세션 ID** | A-B-1 |", "| 세션 | S-261231-01 |", "> **세션 ID**: (미정 — /gate-a로 시작)", ""):
            with self.subTest(head):
                lines = self.out("# 현재 세션\n\n> **현재 상태**: A (승인 대기)\n" + head)
                self.assertTrue(lines[0].startswith("먼저 고칠 것 — "), lines)
                self.assertIn("`> **세션 ID**:", lines[0])
                self.assertTrue(lines[1].startswith("영역 — docs"), lines)

    def test_the_header_line_is_enough(self):
        for head in ("> **세션 ID**: A-B-1", "> **세션 ID**: 2026-12-31_ROLE-1 (주제)"):
            with self.subTest(head):
                self.assertTrue(self.out(head)[0].startswith("영역 — docs"))


class TestUnreadable(ProjectCase):

    def test_missing_file_section_says_write_the_plan_first(self):
        self.assertEqual(self.lines("## Gate A — 계획\n\n### 이해 브리핑\n- 왜\n"),
                         ["판정 불가 — 세션 문서의 Gate A 블록에 변경 파일 절이 없음(계획을 문서에 쓴 뒤 다시 돌린다)"])

    def test_main_always_exits_zero_and_reads_the_doc_folder_as_project(self):
        doc = os.path.join(self.dir, "CURRENT_SESSION.md")
        with open(doc, "w", encoding="utf-8") as f:
            f.write(plan(["server/a.py"]))
        self.answers('verify_areas:\n  backend: ["server/**"]\n')
        out = io.StringIO()
        env = os.environ.pop("CLAUDE_PROJECT_DIR", None)
        try:
            with contextlib.redirect_stdout(out):
                self.assertEqual(g.main([doc]), 0)
                self.assertEqual(g.main([os.path.join(self.dir, "없음.md")]), 0)
        finally:
            if env is not None:
                os.environ["CLAUDE_PROJECT_DIR"] = env
        self.assertIn("영역 — backend: server/a.py (선언)", out.getvalue())
        self.assertIn("판정 불가 — 읽지 못함", out.getvalue())


class TestFillCompanions(ProjectCase):
    """블록에서 빠진 「보조 스킬 —」 줄을 문서에 넣는다 — 한 제품 프로젝트의 계획 검증 41회차 중 37회차에서 빠졌다(COMPANION-LINE-1)."""

    SKILLS = ("systematic-debugging", "web-design-guidelines", "webapp-testing", "our-doc-check")
    COMMON = "systematic-debugging(Gate D 2-B 진전 없음)"
    WEB = "web-design-guidelines(Gate D W5), webapp-testing(Gate D W1·W2)"
    DOCS = "our-doc-check(Gate D docs)"

    def setUp(self):
        super().setUp()
        for name in self.SKILLS:
            folder = os.path.join(self.dir, "빈 설정", "skills", name)
            os.makedirs(folder)
            with open(os.path.join(folder, "SKILL.md"), "w", encoding="utf-8") as f:
                f.write(f"---\nname: {name}\n---\n")
        self.path = os.path.join(self.dir, "CURRENT_SESSION.md")

    def doc(self, areas="- 영역 — 없음 (기본 경로)\n", ids=("C1", "W5"), files=("src/a.py",), section="### 검증 영역\n"):
        rows = "".join(f"| {i} | 항목 | 답 | 확인 | — |\n" for i in ids)
        return ("# 세션\n\n" + plan(files) + f"\n## Gate B — 계획 검증 (2026-12-24)\n\n{section}{areas}\n### 켠 관점\n- 켠 관점: 사실\n\n"
                f"### 검증 항목\n| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |\n|---|---|---|---|---|\n{rows}\n"
                "### 되돌리기 판정\n\n## 직전 완료 세션\n- 옛 세션 — 끝\n")

    def fill(self, text, path=None):
        """→ (돌려준 줄, 고친 뒤 바이트). 글은 바이트로 주거나 글자로 준다."""
        raw = text if isinstance(text, bytes) else text.encode("utf-8")
        path = path or self.path
        with open(path, "wb") as f:
            f.write(raw)
        got = g.fill_companions(path, self.dir)
        with open(path, "rb") as f:
            return got, f.read()

    def assertUntouched(self, text, path=None):
        got, after = self.fill(text, path)
        self.assertEqual(got, [])
        self.assertEqual(after, text if isinstance(text, bytes) else text.encode("utf-8"))

    def test_missing_line_goes_to_the_end_of_the_area_section_once(self):
        text = self.doc()
        got, after = self.fill(text)
        line = f"보조 스킬 — {self.COMMON}, {self.WEB}"
        self.assertEqual(got, [line])
        self.assertEqual(after.decode(), text.replace("- 영역 — 없음 (기본 경로)\n", f"- 영역 — 없음 (기본 경로)\n- {line}\n"))
        self.assertUntouched(after)

    def test_a_line_already_there_is_left_alone(self):
        for own in ("- 보조 스킬 — web-design-guidelines(Gate D W5)", "- **보조 스킬**: 없음 — 화면이 없다", "* 보조 스킬 — 아무거나", "보조 스킬 — x",
                    "- **보조 스킬:** x", "- 보조 스킬 없음 — 화면이 없다", "+ 보조 스킬(설치됨) — x"):
            with self.subTest(own):
                self.assertUntouched(self.doc(f"- 영역 — 없음\n{own}\n"))

    def test_a_copied_error_or_a_remark_is_not_the_line(self):
        """스킬을 찾다 난 오류 줄을 옮겨 적은 블록이 「줄이 있다」로 읽히면, 다시 돌려도 채워지지 않는다(코드 리뷰)."""
        for own in ("- 보조 스킬 확인 못 함 — OSError: x", "- 보조 스킬 줄은 Step 3 에서 채운다"):
            with self.subTest(own):
                self.assertEqual(self.fill(self.doc(f"- 영역 — 없음\n{own}\n"))[0], [f"보조 스킬 — {self.COMMON}, {self.WEB}"])

    def test_the_word_inside_a_table_is_not_the_line(self):
        text = self.doc().replace("| C1 | 항목 | 답 |", "| C1 | 항목 | 보조 스킬 — 줄을 넣는다. 뺀 보조 스킬: webapp-testing · 뺀 영역: web |")
        self.assertEqual(self.fill(text)[0], [f"보조 스킬 — {self.COMMON}, {self.WEB}"])

    def test_only_the_skill_taken_out_with_a_reason_is_left_out(self):
        for own in ("- 뺀 보조 스킬: web-design-guidelines — webapp-testing 으로 본다", "- **뺀 보조 스킬**: `web-design-guidelines` — 이유",
                    "- 뺀 보조 스킬 — web-design-guidelines(Gate D W5): 이유"):
            with self.subTest(own):
                self.assertEqual(self.fill(self.doc(f"- 영역 — 없음\n{own}\n"))[0],
                                 [f"보조 스킬 — {self.COMMON}, webapp-testing(Gate D W1·W2)"])

    def test_nothing_is_written_when_every_skill_was_taken_out(self):
        for own in ("- 뺀 보조 스킬: systematic-debugging, web-design-guidelines, webapp-testing — 이유\n",
                    "- 뺀 보조 스킬: systematic-debugging(이유), web-design-guidelines(이유) · webapp-testing\n",
                    "- 뺀 보조 스킬: systematic-debugging, webapp-testing — 이유 / 뺀 보조 스킬: web-design-guidelines — 이유\n",
                    "- 뺀 보조 스킬: systematic-debugging — 이유 · web-design-guidelines(W5) — `a/b`, 이유, webapp-testing — 이유\n"):
            with self.subTest(own):
                self.assertUntouched(self.doc("- 영역 — 없음\n" + own))

    def test_a_name_inside_a_sentence_or_a_reason_is_not_taken_out(self):
        """「없음. web 은 더하지 않음 — …」처럼 뺀 것이 없다는 글이 실제 세션 문서에 있다(코드 리뷰)."""
        self.answers('companion_skills:\n  docs: ["our-doc-check"]\n')
        full = f"보조 스킬 — {self.COMMON}, {self.DOCS}"
        for own in ("- 뺀 영역: 없음. docs 는 그대로 둔다 — 이유", "- 뺀 영역: web — 화면이 없다, docs", "- 뺀 보조 스킬: 없음 — our-doc-check 은 쓴다",
                    "- 뺀 보조 스킬: webapp-testing, our-doc-check 은 남긴다"):
            with self.subTest(own):
                self.assertEqual(self.fill(self.doc(f"- 영역 — docs: README.md\n{own}\n", ("C1",), ("README.md",)))[0], [full])

    def test_several_areas_each_with_its_own_reason_on_one_line(self):
        line = "- 더한 영역: cli — `a.py` 는 명령줄 도구 · web — 화면(W1만) / 뺀 영역: docs — 화면 파일 `x/docs, y` 뿐 · db — 이유\n"
        for name in ("supabase-postgres-best-practices",):
            os.makedirs(os.path.join(self.dir, "빈 설정", "skills", name))
            with open(os.path.join(self.dir, "빈 설정", "skills", name, "SKILL.md"), "w", encoding="utf-8") as f:
                f.write("---\nname: x\n---\n")
        got, _ = self.fill(self.doc(line, ("C1",), ("README.md", "a.sql")))
        self.assertEqual(got, [f"보조 스킬 — {self.COMMON}, {self.WEB}"])      # 더한 web 은 켠 항목이 없어도, 뺀 docs·db 는 둘 다

    def test_areas_come_from_paths_and_from_the_rows_that_are_on(self):
        self.answers('companion_skills:\n  docs: ["our-doc-check"]\n')
        docs, both = f"보조 스킬 — {self.COMMON}, {self.DOCS}", f"보조 스킬 — {self.COMMON}, {self.WEB}, {self.DOCS}"
        for name, ids, areas, want in (
                ("경로로 맞은 영역은 켠 항목이 없어도", ("C1",), "- 영역 — docs: README.md\n", docs),
                ("손으로 더한 영역은 항목으로", ("C1", "**W1**"), "- 영역 — docs: README.md\n", both),
                ("뺀 영역은 빼고", ("C1",), "- 더한 영역: cli — 스크립트 / 뺀 영역: docs — web 문서가 아니다\n", f"보조 스킬 — {self.COMMON}"),
                ("뺐다고 적었어도 항목이 켜져 있으면 넣는다", ("C1", "DOC3"), "- 뺀 영역: docs — 이유\n", docs)):
            with self.subTest(name):
                self.assertEqual(self.fill(self.doc(areas, ids, ("README.md",)))[0], [want])

    def test_section_is_made_when_the_block_has_none(self):
        text = self.doc("", section="")
        got, after = self.fill(text)
        self.assertEqual(after.decode(), text.replace("\n### 켠 관점", f"\n### 검증 영역\n- {got[0]}\n\n### 켠 관점", 1))
        got, after = self.fill(self.doc(""))
        self.assertIn(f"### 검증 영역\n- {got[0]}\n\n### 켠 관점", after.decode())

    def test_line_endings_bom_and_every_other_byte_stay(self):
        crlf = self.doc().replace("\n", "\r\n").encode("utf-8")
        for name, raw, eol in (("CRLF", crlf, b"\r\n"), ("BOM", b"\xef\xbb\xbf" + self.doc().encode("utf-8"), b"\n"), ("BOM CRLF", b"\xef\xbb\xbf" + crlf, b"\r\n")):
            with self.subTest(name):
                got, after = self.fill(raw)
                added = eol + f"- {got[0]}".encode("utf-8")
                self.assertEqual(after.count(added), 1)
                self.assertEqual(after.replace(added, b""), raw)

    def test_last_block_with_a_check_table_is_the_one_filled(self):
        old = self.doc().split("## 직전")[0].split("## Gate B")[1]
        text = self.doc().replace("## Gate B", "## Gate B" + old.replace("2026-12-24", "2026-12-01") + "## Gate B", 1)
        got, after = self.fill(text)
        head, tail = after.decode().rsplit("## Gate B", 1)
        self.assertNotIn(got[0], head)
        self.assertIn(got[0], tail)

    def test_unclear_block_is_reported_and_not_written(self):
        """변경 파일은 첫 Gate A 에서, 블록은 마지막 Gate B 에서 읽는다 — 짝이 아니면 옛 계획이나 예시를 고치고 넣었다고 알린다(코드 리뷰)."""
        two = self.doc() + "\n" + self.doc(ids=("C1", "DOC1"), files=("README.md",)).split("# 세션\n\n")[1]
        fenced = self.doc("- 보조 스킬 — x\n") + "\n## 참고\n```\n## Gate B — 예시\n### 검증 항목\n| ID | 항목 |\n|---|---|\n| C1 | 예 |\n```\n"
        for name, text in (("계획이 둘", two), ("코드 펜스 안의 예시", fenced)):
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    self.fill(text)
                with open(self.path, encoding="utf-8") as f:
                    self.assertEqual(f.read(), text)

    def test_documents_that_are_not_a_checked_plan_are_left_alone(self):
        text = self.doc()
        for name, content in (("블록 없음", plan(["a.md"])), ("검증 항목 표 없음", text.replace("### 검증 항목", "### 다른 절")),
                              ("항목 ID 없음", self.doc(ids=())), ("ID 칸이 비었음", self.doc(ids=("—",)))):
            with self.subTest(name):
                self.assertUntouched(content)
        self.assertUntouched(text, os.path.join(self.dir, "ARCHIVE_2026-12-24_X.md"))

    def test_lines_printed_with_the_skill_line_go_in_too(self):
        self.answers('companion_skills:\n  web: ["our-check"]\n')
        got, after = self.fill(self.doc())
        self.assertEqual(got, [f"보조 스킬 — {self.COMMON}, our-check(Gate D web)",
                               "설치 폴더에서 못 찾은 보조 스킬 — our-check (스킬 목록에 있으면 그대로 부른다)"])
        self.assertIn("".join(f"- {ln}\n" for ln in got), after.decode())
        got, _ = self.fill(self.doc("- 영역 — 없음\n- 뺀 보조 스킬: our-check — 이유\n"))
        self.assertEqual(got, [f"보조 스킬 — {self.COMMON}"])

    def test_a_failed_skill_lookup_is_raised_not_written(self):
        with mock.patch("companion_skills.lines", side_effect=RuntimeError("고장")):
            with self.assertRaises(RuntimeError):
                self.fill(self.doc())
            self.assertIn("보조 스킬 확인 못 함 — RuntimeError: 고장", g.report(self.doc(), self.dir))
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), self.doc())

    def breaking_open(self, write):
        """`r+b` 로 연 파일의 첫 쓰기를 `write(파일, 바이트)` 로 바꾼 open. → (open, 쓴 횟수 목록)."""
        calls = []

        class Wrapped:
            def __init__(self, f):
                self.f = f

            def __getattr__(self, name):
                return getattr(self.f, name)

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.f.close()

            def write(self, data):
                calls.append(len(data))
                return write(self.f, data) if len(calls) == 1 else self.f.write(data)

        return (lambda path, mode="r", *a, **k: Wrapped(open(path, mode, *a, **k)) if mode == "r+b" else open(path, mode, *a, **k)), calls

    def test_one_write_call_and_a_broken_write_restores_text_and_length(self):
        def half_then_error(f, data):
            f.write(data[:len(data) - 3])
            raise OSError(28, "No space left on device")

        opener, calls = self.breaking_open(lambda f, data: f.write(data))
        with mock.patch.object(g, "open", opener, create=True):
            self.assertTrue(self.fill(self.doc())[0])
        self.assertEqual(len(calls), 1)
        for name, broken in (("오류", half_then_error), ("일부만 씀", lambda f, data: f.write(data[:len(data) - 3]))):
            with self.subTest(name), mock.patch.object(g, "open", self.breaking_open(broken)[0], create=True):
                with self.assertRaises(OSError):
                    self.fill(self.doc())
                with open(self.path, "rb") as f:
                    self.assertEqual(f.read(), self.doc().encode("utf-8"))

    def test_text_another_command_added_meanwhile_is_not_overwritten(self):
        real = g._companions

        def slow(*args):
            with open(self.path, "a", encoding="utf-8") as f:
                f.write("- 다른 명령이 붙인 줄\n")
            return real(*args)

        with mock.patch.object(g, "_companions", slow), self.assertRaises(OSError):
            self.fill(self.doc())
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), self.doc() + "- 다른 명령이 붙인 줄\n")


@unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "bash · git 필요")
class TestChecklistSearchCommands(unittest.TestCase):
    """점검표에 적힌 찾기 명령을 그대로 돌린다.

    SECRET-NEWFILE-1: C8 이 `git diff | grep` 이라, 아직 추가하지 않은 새 파일에 든 키가 0건으로 통과했다.
    XSS-NEWFILE-1: W4 도 diff 만 보라고 했고, 적힌 식은 괄호가 닫히지 않아 `grep -E` 에서 오류로 끝나 늘 0건이었다."""

    def test_the_secret_command_sees_changed_staged_and_new_files(self):
        self.check("C8", r"PRIVATE KEY'", 'API_KEY = "x"')

    def test_the_raw_html_command_sees_changed_staged_and_new_files(self):
        for line in ("el.innerHTML = name", "<p dangerouslySetInnerHTML={{__html: name}} />", '<p v-html="name"></p>',
                     "this.s.bypassSecurityTrustHtml(name)", "localStorage.setItem('accessToken', t)"):
            with self.subTest(line):
                self.check("W4", r"oken'", line)

    def check(self, item, end, secret):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "gate-b", "CHECKLIST.md")
        with open(path, encoding="utf-8") as f:
            row = next(ln for ln in f if ln.startswith(f"| {item} |"))
        command = re.search(r"`(\{ git diff HEAD.*?" + end + ")`", row).group(1)
        for name, staged, ignored, found in (("추가 전 새 파일", False, False, 1), ("추가한 새 파일", True, False, 1),
                                             ("빈칸이 든 이름.py", False, False, 1), ("무시하는 파일", False, True, 0)):
            with self.subTest(name), tempfile.TemporaryDirectory() as root:
                def sh(cmd):
                    return subprocess.run(["bash", "-c", cmd], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30)
                sh("git init -q && echo a > a.py && git add -A && git -c user.name=t -c user.email=t@example.com commit -qm x")
                self.assertEqual(sh(command).stdout, "", "바뀐 것이 없으면 0건")
                with open(os.path.join(root, name), "w", encoding="utf-8") as f:
                    f.write(secret + "\n")
                if ignored:
                    with open(os.path.join(root, ".git", "info", "exclude"), "a", encoding="utf-8") as f:
                        f.write(name + "\n")
                if staged:
                    sh("git add -A")
                self.assertEqual(sh(command).stdout.count(secret), found)


if __name__ == "__main__":
    unittest.main(verbosity=2)
