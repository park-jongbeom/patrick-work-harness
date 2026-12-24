"""gate_b_trigger.py 시험 — Gate B 가 질문할 계획인지 경로와 「되돌리는 법」으로 판정한다."""

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gate_b_trigger as t  # noqa: E402


def plan(files=(), rollback="이 커밋을 되돌리면 끝난다."):
    listed = "\n".join(f"{i}. `{p}` — 수정" for i, p in enumerate(files, 1))
    return ("## Gate A — 계획\n\n### 이해 브리핑\n- **왜 바꾸나**: 왜\n- **어떻게 동작하나**: 어떻게\n"
            f"- **가장 깨지기 쉬운 곳**: 곳\n- **되돌리는 법**: {rollback}\n\n### 변경 파일\n{listed}\n")


class TestPaths(unittest.TestCase):

    def fires(self, path):
        return bool(t.classify([path], "")["reasons"])

    def test_paths_that_are_hard_to_undo_fire(self):
        for path in ("db/migrations/0012_add.py", "migrations/0001.sql", "prisma/schema.prisma", "alembic/env.py",
                     "sql/seed.sql", "app/schema.py",
                     ".env.production", "src/auth/login.py", "lib/auth_middleware.ts", "api/permissions.py",
                     "services/payment_service.py", "billing/invoice.ts", "core/security/token.py", "rbac/roles.py",
                     "deploy/app.yaml", "k8s/api.yaml", "terraform/main.tf", "helm/values.yaml", "Dockerfile",
                     "docker-compose.yml", ".github/workflows/release.yml"):
            self.assertTrue(self.fires(path), path)

    def test_ordinary_code_does_not_fire(self):
        for path in ("src/components/Button.tsx", "hooks/harness_report.py", "skills/gate-b/SKILL.md", "src/author.py",
                     "lib/authoring/tool.py", "src/deployment_notes.py", "src/schemas_note.txt", "package.json"):
            self.assertFalse(self.fires(path), path)

    def test_docs_and_tests_do_not_fire(self):
        """`SECURITY.md`·`tests/auth/` 는 되돌리기 어려운 변경이 아니다."""
        for path in ("SECURITY.md", "docs/migrations/guide.md", "docs/auth/flow.py", "tests/auth/test_login.py",
                     "__tests__/payment.test.ts", "spec/billing/invoice_spec.rb", "fixtures/migrations/a.sql"):
            self.assertFalse(self.fires(path), path)

    def test_reason_names_the_kind_and_the_path(self):
        self.assertEqual(t.classify(["db/migrations/1.sql", "src/a.py"], "")["reasons"], ["데이터: db/migrations/1.sql"])

    def test_windows_path_and_leading_dot_slash(self):
        self.assertTrue(self.fires("db\\migrations\\1.sql"))
        self.assertTrue(self.fires("./deploy/app.yaml"))


class TestRollbackText(unittest.TestCase):

    def fires(self, text):
        return bool(t.classify([], text)["reasons"])

    def test_statements_that_it_cannot_be_undone_fire(self):
        for text in ("운영 DB 마이그레이션이라 되돌리려면 복원이 필요하다.", "이미 나간 메일은 되돌릴 수 없다.", "복구 불가 — 백업에서만 살린다.",
                     "ALTER TABLE 뒤의 데이터가 남는다.", "This step is irreversible."):
            self.assertTrue(self.fires(text), text)

    def test_ordinary_revert_does_not_fire(self):
        for text in ("이 커밋을 되돌리면 끝난다.", "설정 값을 이전으로 바꾼다.", ""):
            self.assertFalse(self.fires(text), text)

    def test_denials_do_not_fire(self):
        """gate-a 가 「되돌릴 수 없는 것」을 적게 해서 「없다」는 문장이 흔하다."""
        for text in ("되돌릴 수 없는 것은 없다.", "되돌릴 수 없는 변경은 없습니다.", "복구할 수 없는 상태는 남지 않는다.",
                     "마이그레이션은 없다.", "마이그레이션 없음.", "migration 없이 코드만 바뀐다.",
                     "되돌릴 수 없는 것도 없다.", "남는 상태가 없고, 되돌릴 수 없는 부분도 없다", "되돌릴 수 없는 일도 없다.",
                     "되돌릴 수 없는 DB 변경도 없다.", "복구할 수 없는 상태도 남지 않는다.", "마이그레이션도 없다.", "복구 불가 항목은 없다.",
                     "되돌릴 수 없는 것은 아무것도 없다.", "되돌릴 수 없는 외부 전송도 없다.", "되돌릴 수 없는 배포·전송은 없다.",
                     "되돌릴 수 없는 작업(배포·전송)은 없다.", "복구 불가능한 것은 없다.",
                     "되돌릴 수 없는 점은 없다.", "복구할 수 없는 동작도 없다.", "되돌릴 수 없는 운영 배포는 없다."):
            self.assertFalse(self.fires(text), text)

    def test_missing_backup_is_not_a_denial(self):
        """문장이 갈라진 뒤의 「없다」는 백업·사본이 없다는 말이다 — 부정으로 읽으면 진짜 경고가 사라진다."""
        for text in ("이미 나간 메일은 되돌릴 수 없고 백업도 없다.", "삭제는 되돌릴 수 없고 백업이 없다.", "복구 불가 — 백업도 없다.",
                     "되돌릴 수 없는데 백업도 없다.", "되돌릴 수 없는 일이고 백업도 없다.", "되돌릴 수 없는 작업이며 사본도 없다.",
                     "되돌릴 수 없으며 남는 사본도 없다.", "마이그레이션도 없다. 다만 이미 나간 메일은 되돌릴 수 없다.",
                     "되돌릴 수 없는 삭제라 백업도 없다.", "되돌릴 수 없는 삭제이므로 사본이 없다.", "복구 불가 백업도 없다.",
                     "되돌릴 수 없는 삭제 뒤에는 사본이 없다.", "되돌릴 수 없는 것도 없지 않다.", "되돌릴 수 없는 삭제라 파일도 없다.",
                     "되돌릴 수 없는 삭제라 남는 것도 없다.", "되돌릴 수 없는 삭제, 남은 것도 없다.", "되돌릴 수 없는 작업, 상태도 없다.",
                     "되돌릴 수 없는 삭제이고 배포도 없다.", "되돌릴 수 없는 삭제이며 전송도 없다.", "되돌릴 수 없는 삭제인데 변경도 없다.",
                     "되돌릴 수 없는 삭제지만 변경도 없다.", "복구 불가 — 변경도 없다."):
            self.assertTrue(self.fires(text), text)

    def test_denial_does_not_hide_a_real_statement_in_the_same_text(self):
        self.assertTrue(self.fires("마이그레이션은 없다. 다만 이미 나간 메일은 되돌릴 수 없다."))

    def test_word_alone_outside_the_rollback_item_is_not_read(self):
        """계획 전체를 읽으면 사소 회차까지 걸렸다(재현 측정) — 「되돌리는 법」과 변경 파일만 본다."""
        doc = plan(["src/a.py"]).replace("- **왜 바꾸나**: 왜", "- **왜 바꾸나**: 지난번 마이그레이션 이후 생긴 문제")
        self.assertEqual(t.verdict(doc)["state"], "미발동")


class TestVerdict(unittest.TestCase):

    def test_fires_from_the_plan(self):
        v = t.verdict(plan(["src/a.py", "db/migrations/1.sql"]))
        self.assertEqual((v["state"], v["reasons"]), ("발동", ["데이터: db/migrations/1.sql"]))

    def test_rollback_text_alone_fires(self):
        self.assertEqual(t.verdict(plan(["src/a.py"], "이미 나간 메일은 되돌릴 수 없다."))["state"], "발동")

    def test_quiet_plan(self):
        v = t.verdict(plan(["src/a.py", "src/b.py"]))
        self.assertEqual((v["state"], v["files"]), ("미발동", 2))

    def test_unreadable_file_list_is_not_a_quiet_plan(self):
        """백틱 없는 목록을 「미발동 — 0개」로 내면 마이그레이션 계획이 조용히 통과한다."""
        doc = plan().replace("### 변경 파일\n", "### 변경 파일\n1. db/migrations/1.sql — 백틱 없음\n")
        self.assertEqual(t.verdict(doc)["state"], "판정 불가")

    def test_rollback_word_still_fires_without_a_file_list(self):
        self.assertEqual(t.verdict(plan((), "운영 DB 의 칸은 남는다."))["state"], "발동")

    def test_files_listed_in_a_table_are_read(self):
        doc = plan().replace("### 변경 파일\n", "### 변경 파일\n| 파일 | 내용 |\n|---|---|\n| `db/migrations/1.sql` | 추가 |\n")
        self.assertEqual(t.verdict(doc)["state"], "발동")

    def test_code_words_in_the_description_are_not_files(self):
        """#6 — 항목 설명 속 코드 글자(`unittest`·`status:`)를 파일로 세지 않는다."""
        doc = plan().replace("### 변경 파일\n", "### 변경 파일 (2개)\n1. `src/a.py` (수정) — `unittest` 시험 추가\n"
                                                  "2. `README.md` (수정) — `status:` 줄\n")
        self.assertEqual((t.verdict(doc)["state"], t.verdict(doc)["files"]), ("미발동", 2))

    def test_risky_word_in_the_description_does_not_fire(self):
        doc = plan().replace("### 변경 파일\n", "### 변경 파일\n1. `src/a.py` (수정) — `.env` 는 읽기만 한다\n"
                                                  "- `src/b.py` — `deploy/` 설명 고침\n")
        self.assertEqual(t.verdict(doc)["state"], "미발동")

    def test_several_paths_at_the_start_of_one_item_all_count(self):
        """한 항목 머리에 여러 경로를 적은 계획은 둘째 경로도 본다 — 첫 글자만 세면 마이그레이션을 놓친다."""
        for line in ("1. `src/a.py`, `db/migrations/1.sql` (생성) — `unittest`\n",
                     "1. **`src/a.py` · `db/migrations/1.sql`** (생성)\n"):
            doc = plan().replace("### 변경 파일\n", "### 변경 파일\n" + line)
            v = t.verdict(doc)
            self.assertEqual((v["state"], v["files"]), ("발동", 2), line)

    def test_table_row_reads_paths_not_the_description_column(self):
        doc = plan().replace("### 변경 파일\n", "### 변경 파일\n| 파일 | 내용 |\n|---|---|\n"
                                                  "| `src/a.py` | `schema` 라는 낱말 설명 |\n")
        v = t.verdict(doc)
        self.assertEqual((v["state"], v["files"]), ("미발동", 1))

    def test_nothing_to_read_cannot_be_judged(self):
        for doc in ("", "# 메모\n", "## Gate A — 계획\n\n### 이해 브리핑\n- **왜 바꾸나**: 왜\n"):
            self.assertEqual(t.verdict(doc)["state"], "판정 불가", doc)

    def test_broken_input_cannot_be_judged(self):
        self.assertEqual(t.verdict(None)["state"], "판정 불가")


class TestCommandLine(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = t.main(list(argv))
        return rc, out.getvalue().strip()

    def test_prints_one_line_and_exits_zero(self):
        path = os.path.join(self.root, "CURRENT_SESSION.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(plan(["db/migrations/1.sql"]))
        self.assertEqual(self.run_main(path), (0, "발동 — 데이터: db/migrations/1.sql"))

    def test_quiet_plan_says_how_many_files_it_read(self):
        path = os.path.join(self.root, "CURRENT_SESSION.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(plan(["src/a.py"]))
        self.assertEqual(self.run_main(path), (0, "미발동 — 변경 파일 1개, 해당 없음"))

    def test_empty_argument_falls_back_to_the_project_session_file(self):
        """스킬의 `${CURRENT_SESSION_FILE}` 은 셸 변수가 아니다 — 그대로 실행되면 빈 인자가 온다."""
        with open(os.path.join(self.root, "CURRENT_SESSION.md"), "w", encoding="utf-8") as f:
            f.write(plan(["db/migrations/1.sql"]))
        old = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = self.root
        self.addCleanup(lambda: os.environ.pop("CLAUDE_PROJECT_DIR") if old is None else os.environ.update(CLAUDE_PROJECT_DIR=old))
        self.assertEqual(self.run_main(""), (0, "발동 — 데이터: db/migrations/1.sql"))

    def test_missing_file_does_not_stop_the_gate(self):
        rc, line = self.run_main(os.path.join(self.root, "없음.md"))
        self.assertEqual(rc, 0)
        self.assertTrue(line.startswith("판정 불가 — "), line)

    def write(self, text):
        path = os.path.join(self.root, "CURRENT_SESSION.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_doc_without_this_plan_says_to_write_it_first(self):
        """Gate A 가 계획을 문서에 쓰기 전에 돌리면 지난 세션이 남긴 짧은 문서를 읽는다 — 실행 353회 중 28회(2026-12-15)."""
        stub = ("# 현재 세션 상태\n\n> **세션 ID**: OLD-1\n> **현재 상태**: ✅E 완료 (2026-12-15)\n\n## 대시보드\n\n"
                "| 항목 | 값 |\n|------|-----|\n| 현재 Gate | ✅E 완료 |\n| 변경 파일 | 4 |\n")
        self.assertEqual(self.run_main(self.write(stub)),
                         (0, "판정 불가 — 세션 문서의 Gate A 블록에 변경 파일 절이 없음(계획을 문서에 쓴 뒤 다시 돌린다)"))

    def test_unreadable_list_keeps_its_own_line(self):
        doc = plan().replace("### 변경 파일\n", "### 변경 파일\n1. db/migrations/1.sql — 백틱 없음\n")
        self.assertEqual(self.run_main(self.write(doc)), (0, "판정 불가 — 변경 파일 목록을 읽지 못함"))


class TestCompanionLine(unittest.TestCase):
    """판정을 찍기 전에 블록에서 빠진 「보조 스킬 —」 줄을 문서에 넣는다(COMPANION-LINE-1)."""

    VERDICT = "미발동 — 변경 파일 1개, 해당 없음"
    LINE = "보조 스킬 — web-design-guidelines(Gate D W5)"

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.config = os.path.join(self.root, "설정")
        os.makedirs(os.path.join(self.config, "skills", "web-design-guidelines"))
        with open(os.path.join(self.config, "skills", "web-design-guidelines", "SKILL.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: web-design-guidelines\n---\n")
        self.path = os.path.join(self.root, "CURRENT_SESSION.md")

    DOC = (plan(["src/a.py"]) + "\n## Gate B — 계획 검증 (2026-12-24)\n\n### 검증 영역\n- 영역 — 없음 (기본 경로)\n\n### 검증 항목\n"
           "| ID | 항목 | 계획의 답 | Gate D 검증 | 검토자 |\n|---|---|---|---|---|\n| W5 | 접근성 | 답 | 확인 | — |\n\n### 되돌리기 판정\n")
    FILLED = DOC.replace("(기본 경로)\n", f"(기본 경로)\n- {LINE}\n")

    def write(self, raw, path=None):
        with open(path or self.path, "wb") as f:
            f.write(raw if isinstance(raw, bytes) else raw.encode("utf-8"))

    def read(self):
        with open(self.path, "rb") as f:
            return f.read().decode("utf-8")

    def run_script(self, *argv, shell=None, cwd=None, **env):
        """→ (종료 코드, 표준 출력, 표준 오류). `shell` 이면 그 글을 실제 셸로 돌린다($PY · $SCRIPT · $DOC)."""
        env = {**{k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "PYTHONUNBUFFERED")}, "CLAUDE_CONFIG_DIR": self.config,
               "PY": sys.executable, "SCRIPT": os.path.join(HERE, "gate_b_trigger.py"), "DOC": self.path, **env}
        r = subprocess.run(["sh", "-c", shell] if shell else [sys.executable, env["SCRIPT"], *argv], env=env, cwd=cwd or self.root,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8")

    def test_stdout_stays_one_line_and_the_notice_goes_to_stderr(self):
        self.write(self.DOC)
        for name, env in (("기본", {}), ("cp949", {"PYTHONIOENCODING": "cp949"})):
            with self.subTest(name):
                self.write(self.DOC)
                before = os.stat(self.path).st_ino
                self.assertEqual(self.run_script(self.path, **env), (0, self.VERDICT + "\n", f"블록에 넣음 — {self.LINE}\n"))
                self.assertEqual(self.read(), self.FILLED)
                self.assertEqual(os.stat(self.path).st_ino, before)        # 새 파일로 바꾸지 않는다
                self.assertEqual(self.run_script(self.path, **env), (0, self.VERDICT + "\n", ""))
                self.assertEqual(self.read(), self.FILLED)

    @unittest.skipUnless(shutil.which("sh") and shutil.which("tee"), "sh·tee 없음")
    def test_output_appended_to_the_same_document_loses_nothing(self):
        """실제 대화 기록의 꼴 — 출력을 같은 문서 끝에 붙이는 명령이 8번 있었다. 바꿔치기하거나 판정을 먼저 찍으면 글이 사라진다."""
        for command in ('"$PY" "$SCRIPT" "$DOC" >> "$DOC"', '"$PY" "$SCRIPT" "$DOC" | tee -a "$DOC"'):
            for env in ({}, {"PYTHONUNBUFFERED": "1"}):
                with self.subTest(command, **env):
                    self.write(self.DOC)
                    self.assertEqual(self.run_script(shell=command, **env)[0], 0)
                    self.assertEqual(self.read(), self.FILLED + self.VERDICT + "\n")

    def test_the_document_is_fixed_before_the_verdict_is_printed(self):
        self.write(self.DOC)
        out, seen = io.StringIO(), []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch("gate_areas.fill_companions", lambda *a: seen.append(out.getvalue()) or []):
            self.assertEqual(t.main([self.path]), 0)
        self.assertEqual(seen, [""])
        self.assertEqual(out.getvalue(), self.VERDICT + "\n")

    def test_a_failure_says_so_and_keeps_the_verdict(self):
        self.write(self.DOC)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch("gate_areas.fill_companions", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual(t.main([self.path]), 0)
        self.assertEqual(out.getvalue(), self.VERDICT + "\n")
        self.assertTrue(err.getvalue().startswith("보조 스킬 줄을 넣지 못함 — PermissionError"), err.getvalue())

    def test_a_document_that_is_not_utf8_cannot_be_judged(self):
        raw = self.DOC.encode("cp949", "replace")
        self.write(raw)
        code, out, err = self.run_script(self.path)
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.startswith("판정 불가 — 읽지 못함: "), out)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), raw)

    def test_project_folder_is_the_variable_or_the_folder_of_the_document(self):
        """다른 폴더에서 돌려도 그 프로젝트의 `companion_skills:` 를 읽는다 — `gate_areas.py` 와 같은 규칙."""
        other = os.path.join(self.root, "다른 프로젝트")
        for folder, name in ((self.root, "doc-side"), (other, "env-side")):
            os.makedirs(os.path.join(folder, ".claude"), exist_ok=True)
            with open(os.path.join(folder, ".claude", "harness-answers.yml"), "w", encoding="utf-8") as f:
                f.write(f'companion_skills:\n  web: ["{name}"]\n')
        for env, want in (({}, "doc-side"), ({"CLAUDE_PROJECT_DIR": other}, "env-side")):
            with self.subTest(want):
                self.write(self.DOC)
                self.run_script(self.path, cwd=tempfile.gettempdir(), **env)
                self.assertIn(f"- 보조 스킬 — {want}(Gate D web)\n", self.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
