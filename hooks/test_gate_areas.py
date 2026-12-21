"""gate_areas.py 시험 — 계획의 변경 파일을 프로젝트가 선언한 영역 경로로 고른다 (GATE-B-VERIFY-1)."""

import contextlib
import io
import os
import shutil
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
