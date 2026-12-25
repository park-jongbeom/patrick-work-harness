"""companion_skills.py 시험 — 설치돼 있고 모델이 부를 수 있는 외부 스킬만 영역에 맞춰 찍는다 (COMPANION-SKILL-1)."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import companion_skills as c  # noqa: E402
import gate_areas as g  # noqa: E402


class Case(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.config = os.path.join(self.dir, "설정")
        self.project = os.path.join(self.dir, "프로젝트")
        os.makedirs(self.project)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.config})
        env.start()
        self.addCleanup(env.stop)

    def write(self, *parts, text=""):
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text if isinstance(text, str) else json.dumps(text))
        return path

    def skill(self, base, name, head=""):
        self.write(base, name, "SKILL.md", text=f"---\nname: 다른-이름\ndescription: 설명\n{head}---\n본문\n")

    def user_skill(self, name, head=""):
        self.skill(os.path.join(self.config, "skills"), name, head)

    def plugin(self, key="kit@market", skills=("web-design-guidelines",), enabled=True, folder="skills", manifest=None,
               entry=None, **place):
        name, market = key.split("@")
        root = os.path.join(self.config, "plugins", "cache", market, name)
        for skill in skills:
            self.skill(os.path.join(root, folder), skill)
        self.write(root, ".claude-plugin", "plugin.json", text={"name": name, **(manifest or {})})
        shop = os.path.join(self.dir, "가게")
        self.write(shop, ".claude-plugin", "marketplace.json", text={"plugins": [{"name": "other"}, {"name": name, **(entry or {})}]})
        self.write(self.config, "plugins", "known_marketplaces.json", text={market: {"installLocation": shop}})
        self.write(self.config, "plugins", "installed_plugins.json",
                   text={"version": 2, "plugins": {key: [{"scope": "user", "installPath": root, **place}]}})
        self.write(self.config, "settings.json", text={"enabledPlugins": {key: enabled}})


class TestLines(Case):

    def test_nothing_installed_says_nothing(self):
        self.assertEqual(c.lines(["web", "docs"], self.project), [])

    def test_only_the_areas_the_plan_touches(self):
        for name in ("web-design-guidelines", "supabase-postgres-best-practices", "gha-security-review"):
            self.user_skill(name)
        self.assertEqual(c.lines(["web", "db"], self.project),
                         ["보조 스킬 — web-design-guidelines(Gate D W5), supabase-postgres-best-practices(Gate C PostgreSQL 스키마·질의)"])

    def test_document_skill_is_called_only_when_the_project_names_it(self):
        """설치만 돼 있으면 잇지 않는다(DOC-READER-1) — 프로젝트가 적으면 그대로 부른다."""
        self.user_skill("doc-verification")
        self.assertEqual(c.lines(["docs"], self.project), [])
        self.assertEqual(c.lines(["docs"], self.project, {"docs": ["doc-verification(Gate D DOC1)"]}),
                         ["보조 스킬 — doc-verification(Gate D DOC1)"])

    def test_folder_name_is_the_name_not_the_frontmatter(self):
        self.user_skill("react-best-practices")
        self.assertEqual(c.lines(["web"], self.project), ["보조 스킬 — react-best-practices(Gate C React·Next.js 코드)"])

    def test_same_job_skills_print_once_and_common_needs_no_area(self):
        self.user_skill("diagnosing-bugs")
        self.assertEqual(c.lines([], self.project), ["보조 스킬 — diagnosing-bugs(Gate D 2-B 진전 없음)"])
        self.user_skill("systematic-debugging")
        self.assertEqual(c.lines([], self.project), ["보조 스킬 — systematic-debugging(Gate D 2-B 진전 없음)"])

    def test_skill_only_a_person_can_call_is_left_out(self):
        self.user_skill("webapp-testing", head="disable-model-invocation: true\n")
        self.user_skill("web-design-guidelines", head="disable-model-invocation: false\n")
        self.assertEqual(c.lines(["web"], self.project), ["보조 스킬 — web-design-guidelines(Gate D W5)"])

    def test_byte_order_mark_does_not_hide_the_head_or_the_settings(self):
        """Windows 편집기·PowerShell 이 앞에 붙이는 BOM — 머리말도 설정도 못 읽은 채 지나가면 안 된다."""
        self.write(self.config, "skills", "web-design-guidelines", "SKILL.md",
                   text="\ufeff---\nname: x\ndisable-model-invocation: true\n---\n")
        self.assertEqual(c.lines(["web"], self.project), [])
        self.write(self.config, "settings.json", text='\ufeff{"enabledPlugins": {"a@b": true}}')
        self.assertEqual(c._json(os.path.join(self.config, "settings.json")), {"enabledPlugins": {"a@b": True}})


class TestDeclared(Case):
    """프로젝트가 `companion_skills:` 에 적은 스킬 — 부르는 때는 출력과 같은 꼴로 적을 수 있다."""

    def declared(self, areas, **own):
        for name in ("webapp-testing", "react-best-practices", "our-check", "review"):
            self.user_skill(name)
        return c.lines(areas, self.project, own)

    def test_written_timing_is_kept(self):
        self.assertEqual(self.declared(["mobile"], mobile=["our-check(Gate C 화면 코드)", "review (Gate D M1·M2)"]),
                         ["보조 스킬 — our-check(Gate C 화면 코드), review(Gate D M1·M2)"])

    def test_without_timing_the_area_is_named(self):
        self.assertEqual(self.declared(["web", "docs"], web=["our-check"], docs="review"),
                         ["보조 스킬 — our-check(Gate D web), review(Gate D docs)"])

    def test_rows_of_another_area_are_not_printed(self):
        self.assertEqual(self.declared(["mobile"], mobile=["webapp-testing", "react-best-practices"]),
                         ["보조 스킬 — webapp-testing(Gate D mobile), react-best-practices(Gate C React·Next.js 코드)"])
        self.assertEqual(self.declared(["web"], web=["webapp-testing"]), ["보조 스킬 — webapp-testing(Gate D W1·W2)"])

    def test_unreadable_timing_is_said_and_the_default_is_used(self):
        self.assertEqual(self.declared(["web"], web=["our-check(Gate A)"]),
                         ["보조 스킬 — our-check(Gate D web)",
                          "companion_skills 의 부르는 때를 못 읽음 — our-check(Gate A) (「이름(Gate C …)」·「이름(Gate D …)」 만)"])

    def test_plugin_name_picks_that_plugin_only(self):
        self.plugin(key="kit@market", skills=("review",))
        self.assertEqual(self.declared(["web"], web=["kit:review", "review"]),
                         ["보조 스킬 — kit:review(Gate D web), review(Gate D web)"])
        self.assertEqual(self.declared(["web"], web=["other:review"]),
                         ["보조 스킬 — other:review(Gate D web)",
                          "설치 폴더에서 못 찾은 보조 스킬 — other:review (스킬 목록에 있으면 그대로 부른다)"])


class TestPlugins(Case):

    WEB = ["보조 스킬 — kit:web-design-guidelines(Gate D W5)"]

    def test_enabled_plugin_uses_the_namespaced_name(self):
        self.plugin()
        self.assertEqual(c.lines(["web"], self.project), self.WEB)

    def test_disabled_or_unlisted_plugin_is_not_offered(self):
        self.plugin(enabled=False)
        self.assertEqual(c.lines(["web"], self.project), [])
        self.write(self.config, "settings.json", text={})
        self.assertEqual(c.lines(["web"], self.project), [])

    def test_project_setting_wins_over_the_user_setting(self):
        self.plugin(enabled=False)
        self.write(self.project, ".claude", "settings.json", text={"enabledPlugins": {"kit@market": True}})
        self.assertEqual(c.lines(["web"], self.project), self.WEB)
        self.write(self.project, ".claude", "settings.local.json", text={"enabledPlugins": {"kit@market": False}})
        self.assertEqual(c.lines(["web"], self.project), [])

    def test_plugin_installed_for_another_project_is_not_offered(self):
        self.plugin(scope="project", projectPath=os.path.join(self.dir, "다른 프로젝트"))
        self.assertEqual(c.lines(["web"], self.project), [])
        self.plugin(scope="project", projectPath=self.project)
        self.assertEqual(c.lines(["web"], self.project), self.WEB)

    BOTH = ["보조 스킬 — kit:web-design-guidelines(Gate D W5), kit:webapp-testing(Gate D W1·W2)"]
    NAMES = ("web-design-guidelines", "webapp-testing")

    def test_listed_folders_are_added_to_the_default_folder(self):
        self.plugin(folder="묶음", skills=("webapp-testing",))
        self.plugin(manifest={"skills": "./묶음"})
        self.assertEqual(c.lines(["web"], self.project), self.BOTH)
        self.plugin(entry={"source": "./kit", "skills": ["./묶음"]})
        self.assertEqual(c.lines(["web"], self.project), self.BOTH)

    def test_whole_repo_plugin_exposes_only_its_marketplace_list(self):
        """저장소 하나를 여러 플러그인이 나눠 쓰면 폴더에는 있어도 내놓지 않는 스킬이 있다(supabase/agent-skills)."""
        self.plugin(skills=self.NAMES, entry={"source": "./"})
        self.assertEqual(c.lines(["web"], self.project), self.BOTH)
        self.plugin(skills=self.NAMES, entry={"source": "./", "skills": ["./skills"]})
        self.assertEqual(c.lines(["web"], self.project), self.BOTH)
        root = os.path.join(self.config, "plugins", "cache", "market", "kit")
        self.write(root, "skills", "web-design-guidelines", "SKILL.md", text="---\nname: web-design-guidelines\n---\n")
        self.plugin(skills=(), entry={"source": "./", "skills": ["./skills/web-design-guidelines"]})
        self.assertEqual(c.lines(["web"], self.project), self.WEB)

    def test_directly_listed_folder_is_called_by_its_frontmatter_name(self):
        self.plugin(skills=())
        root = os.path.join(self.config, "plugins", "cache", "market", "kit")
        self.write(root, "extra", "화면", "SKILL.md", text='---\nname: "web-design-guidelines"\n---\n')
        self.plugin(skills=(), manifest={"skills": ["./extra/화면"]})
        self.assertEqual(c.lines(["web"], self.project), self.WEB)

    def test_skill_folder_wins_over_a_plugin_with_the_same_skill(self):
        self.plugin()
        self.skill(os.path.join(self.project, ".claude", "skills"), "web-design-guidelines")
        self.assertEqual(c.lines(["web"], self.project), ["보조 스킬 — web-design-guidelines(Gate D W5)"])


class TestThroughGateAreas(Case):
    """Gate B 가 실제로 부르는 길 — 영역 줄은 그대로 두고 뒤에 붙는다."""

    PLAN = "## Gate A — 계획\n\n### 변경 파일\n1. `web/a.tsx` (수정)\n\n### 실행 순서\n1. 한다\n"
    AREAS = 'verify_areas:\n  web: ["web/**"]\n'

    def report(self, answers=""):
        self.write(self.project, ".claude", "harness-answers.yml", text=self.AREAS + answers)
        return g.report(self.PLAN, self.project)

    def test_line_follows_the_area_lines(self):
        self.user_skill("web-design-guidelines")
        self.assertEqual(self.report(), ["영역 — web: web/a.tsx (선언)", "보조 스킬 — web-design-guidelines(Gate D W5)"])

    def test_project_list_replaces_the_default_for_that_area(self):
        self.user_skill("web-design-guidelines")
        self.user_skill("systematic-debugging")
        self.user_skill("our-ui-check")
        out = self.report('companion_skills:\n  web: ["our-ui-check", "security-review"]\n')
        self.assertEqual(out[1:], ["보조 스킬 — systematic-debugging(Gate D 2-B 진전 없음), our-ui-check(Gate D web), security-review(Gate D web)",
                                   "설치 폴더에서 못 찾은 보조 스킬 — security-review (스킬 목록에 있으면 그대로 부른다)"])

    def test_empty_list_turns_an_area_off_and_unknown_area_is_named(self):
        self.user_skill("web-design-guidelines")
        self.assertEqual(self.report("companion_skills:\n  web: []\n")[1:], [])
        self.assertEqual(self.report('companion_skills:\n  frontend: ["x"]\n')[1:],
                         ["보조 스킬 — web-design-guidelines(Gate D W5)", "companion_skills 의 모르는 영역 이름 — frontend"])

    def test_area_added_by_hand_gets_its_skills(self):
        """웹은 기본 경로가 없어 선언이 없는 프로젝트에서는 스크립트가 못 고른다 — 더한 영역을 넘겨 그 스킬을 받는다."""
        self.user_skill("web-design-guidelines")
        path = self.write(self.project, "CURRENT_SESSION.md", text=self.PLAN)
        self.write(self.project, ".claude", "harness-answers.yml", text="")

        def run(*args):
            with mock.patch.dict(os.environ), contextlib.redirect_stdout(io.StringIO()) as out:
                os.environ.pop("CLAUDE_PROJECT_DIR", None)
                self.assertEqual(g.main([path, *args]), 0)
            return out.getvalue().splitlines()

        plain, line = run(), "보조 스킬 — web-design-guidelines(Gate D W5)"
        self.assertEqual([l for l in plain if l.startswith("보조 스킬")], [])
        for args in (("--add", "web"), ("--add", "db,web"), ("--add", "db,", "web"), ("--add=web",)):
            self.assertEqual(run(*args), plain + [line], args)
        self.assertIn("모르는 영역 이름 — frontend", "\n".join(run("--add", "frontend")))

    def test_broken_records_never_cost_the_area_line(self):
        self.user_skill("web-design-guidelines")
        for broken in ("{", "[]", '{"plugins": []}', '{"plugins": {"kit@market": [{"installPath": 3}, 7]}}'):
            self.write(self.config, "plugins", "installed_plugins.json", text=broken)
            self.write(self.config, "settings.json", text='{"enabledPlugins": {"kit@market": true}}')
            self.assertEqual(self.report(), ["영역 — web: web/a.tsx (선언)", "보조 스킬 — web-design-guidelines(Gate D W5)"], broken)
        with mock.patch.object(c, "installed", side_effect=RuntimeError("고장")):
            self.assertEqual(self.report(), ["영역 — web: web/a.tsx (선언)", "보조 스킬 확인 못 함 — RuntimeError: 고장"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
