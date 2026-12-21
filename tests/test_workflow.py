"""Exercise the resumable workflow without a network or private checkouts."""
import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import acceptance, cli, workflow, workspace as ws
from harness.cases import search
from harness.checks import Checks, environment
from scripts.install_skills import install


PLAN = {"steps": [{"id": "red", "description": "Reproduce"},
                  {"id": "code", "description": "Implement", "after": ["red"]}],
        "references": ["FTR.NAB.CHAT-0004/R3"],
        "criteria": [{"id": "example", "description": "Show the missing state", "check": "probe",
                      "reference": "FTR.NAB.CHAT-0004/R3"}]}


def commit(root):
    ws.git(root, "add", ".")
    ws.git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org",
           "-c", "commit.gpgsign=false", "commit", "-qm", "Synthetic fixture")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.task = self.root / "task"
        self.task.mkdir()
        cli.save_plan(self.task, PLAN)

    def test_bad_dependencies_duplicate_ids_and_undeclared_refs(self):
        for value in ({"steps": PLAN["steps"][::-1]}, {"steps": PLAN["steps"] * 2},
                      {"criteria": PLAN["criteria"]}, {"references": ["QUE-10"]},
                      {"criteria": [{"id": "../probe", "check": "probe", "description": "bad"}]}):
            with self.assertRaises(ValueError):
                workflow.validate(value)

    def test_dependencies_questions_history_and_replanning(self):
        with self.assertRaises(ValueError):
            workflow.record(self.task, "done", "code", ws.write_json)
        workflow.record(self.task, "done", "red", ws.write_json)
        self.assertEqual(workflow.progress(self.task, PLAN)["available"], ["code"])
        before = workflow.contract(self.task)
        args = argparse.Namespace(command="progress", question="Which state?", decision=None, resolve=None, done=None)
        cli.update(self.task, args)
        self.assertNotEqual(before, workflow.contract(self.task))
        args.resolve, args.question = args.question, None
        cli.update(self.task, args)
        self.assertEqual(workflow.load_plan(self.task)["questions"], [])
        cli.save_plan(self.task, PLAN)
        state = workflow.progress(self.task, PLAN)
        self.assertEqual(state["available"], ["red"])
        self.assertEqual(len(state["journal"]), 5)

    def test_probe_inputs_and_mockups_are_bound_to_plan(self):
        path = self.task / "acceptance/example.py"
        path.parent.mkdir()
        initial = workflow.contract(self.task)
        path.write_text("first")
        changed = workflow.contract(self.task)
        self.assertNotEqual(initial, changed)
        images = self.task / "visual"
        images.mkdir()
        (images / "home-phone-dark.png").write_bytes(b"image")
        self.assertNotEqual(workflow.contract(self.task), changed)
        (images / "other.png").symlink_to(path)
        with self.assertRaises(ValueError):
            workflow.contract(self.task)

    def test_probe_exception_incomplete_and_wrong_output_are_blocked(self):
        folder = self.task / "acceptance"
        folder.mkdir()
        path = folder / "example.py"
        (self.root / "nabu-web").mkdir()
        for code, expected in [('raise SystemExit(1)', "blocked"), ('print("{}")', "blocked"),
                               ('print(\'{"id":"other","status":"passed","observation":"x"}\')', "blocked"),
                               ('print(\'{"id":"example","status":"failed","observation":"observed"}\')', "failed"),
                               ('print(\'{"id":"example","status":"passed","observation":"observed"}\')', "passed")]:
            path.write_text(code)
            runner = Checks(self.root, environment(), quiet=True)
            acceptance.probes(self.task, runner, workflow.contract(self.task))
            self.assertEqual(runner.steps[0]["status"], expected)

    def test_missing_tests_reproduction_and_new_feature_gap(self):
        snap = {"acceptance": workflow.contract(self.task), "task": {"kind": "feature"}}
        after = {"snapshot": snap, "steps": [{"name": "probe.example", "status": "passed"}]}
        before = {"steps": [{"name": "probe.example", "status": "failed", "observed": {"failed": ["example"]}}]}
        self.assertEqual(workflow.coverage(after, before), [])
        before["steps"][0]["status"] = "blocked"
        before["steps"].append({"name": "web.unit", "observed": {"tests": ["removed"]}})
        gaps = workflow.coverage(after, before)
        self.assertIn({"noReproduction": "example"}, gaps)
        self.assertIn({"step": "web.unit", "missing": ["removed"]}, gaps)
        snap["acceptance"]["criteria"] = []
        self.assertIn("gap", workflow.coverage(after, None)[0])

    def test_manual_evidence_and_reviews_are_bound_to_snapshot_and_run(self):
        for step in PLAN["steps"]:
            workflow.record(self.task, "done", step["id"], ws.write_json)
        snap = {"id": "abc", "repos": {"web": {"changes": ["Page.tsx"]}}, "task": {}, "cases": []}
        report = {"snapshot": snap, "status": "passed", "mode": "verify", "started": "1",
                  "comparison": {"baseline": "def"}, "task": "task", "cases": []}
        self.assertEqual(workflow.assessment(self.task, report)["stage"], "manual")
        def result(task):
            return {**report, "workflow": workflow.assessment(task, report)}
        args = argparse.Namespace(run="0", snapshot="abc", axis="manual.visual", verdict="pass", note="reviewed")
        with patch.object(cli, "resume", result):
            with self.assertRaises(ws.Blocked):
                cli.review(self.task, args)
            args.run = "1"
            self.assertEqual(cli.review(self.task, args)["workflow"]["stage"], "review")
            for axis in workflow.AXES:
                args.axis = axis
                cli.review(self.task, args)
            self.assertEqual(workflow.assessment(self.task, report)["stage"], "ready_for_pr")
            args.verdict = "changes"
            self.assertEqual(cli.review(self.task, args)["workflow"]["stage"], "changes_requested")
            report["started"] = "2"
            self.assertEqual(workflow.assessment(self.task, report)["stage"], "manual")

    def test_browser_reproduction_names_the_requested_observation(self):
        criterion = {"id": "cancel", "description": "cancel A", "check": "queue", "failure": "cancel"}
        cli.save_plan(self.task, {"criteria": [criterion]})
        snap = {"acceptance": workflow.contract(self.task), "task": {"kind": "fix"}}
        step = {"name": "browser.queue", "status": "passed", "command": ["node", "queue"]}
        report = {"snapshot": snap, "steps": [step]}
        for failure in ("page-error", "start", "cancel"):
            before = {"steps": [{**step, "status": "failed", "observed": {"failed": ["390px " + failure]}}]}
            self.assertEqual(bool(workflow.coverage(report, before)), failure != "cancel")
            row, = workflow.evidence(report, before)
            self.assertEqual(row["before"]["observed"]["failed"], ["390px " + failure])
            self.assertEqual(row["after"]["command"], step["command"])
        with self.assertRaises(ValueError):
            workflow.validate({"criteria": [{**criterion, "failure": "page-error"}]})

    def test_edited_assertions_require_a_review_even_if_counts_match(self):
        snap = {"id": "abc", "repos": {"core": {"changes": ["internal/demo_test.go"]}}, "task": {}}
        state = workflow.assessment(self.task, {"snapshot": snap, "status": "passed"})
        self.assertIn("test-policy", state["manual"])
        self.assertEqual(state["risks"]["reviewTestsAndPolicy"], ["core/internal/demo_test.go"])

    def test_asr_names_pass_fail_and_skip(self):
        results = acceptance.pytest_results("tests/test_audio.py::test_api PASSED [33%]\n"
                                            "tests/test_audio.py::test_broken FAILED [66%]\n"
                                            "tests/test_audio.py::test_real SKIPPED [100%]\n")
        self.assertEqual(results["passed"], 1)
        self.assertEqual(results["failed"], ["tests/test_audio.py::test_broken"])
        self.assertEqual(results["skipped"], ["tests/test_audio.py::test_real"])
        self.assertIn("blocked", acceptance.pytest_results(".. [100%]"))

    def test_installer_versions_include_local_build_identity(self):
        executable = self.root / "tool"
        executable.write_bytes(b"fixture")
        with patch.object(cli, "read_task", return_value={"bases": {"installer": "abc"}}), \
                patch.object(cli, "toolchain", return_value={}), \
                patch.object(cli.shutil, "which", return_value=str(executable)), \
                patch.object(cli, "version", side_effect=lambda env, argv: " ".join(argv)):
            tools = cli.task_tools(self.task, {}, False)
        self.assertEqual(tools["helm"], "helm version --short")
        self.assertEqual(tools["kubeconform.sha256"], workflow.sha(b"fixture"))

    def test_candidate_references_require_more_than_an_index_match(self):
        ref = PLAN["references"][0]
        snap = {"repos": {ws.SPECS: {"base": "fixture", "changes": []}}, "acceptance": {"references": [ref]}}
        report = {"snapshot": snap, "baseline": False}
        checks = Checks(self.root, environment())
        with patch.object(checks, "step"), \
                patch("harness.acceptance.git", return_value=b"- uses: GreenOnGrey/speclint@v2.3.0"), \
                patch("harness.acceptance.invoke", return_value=(0, "contract 2.3.0", "")), \
                patch("harness.acceptance.spec_index", return_value={ref.replace("/", "/product/"): "hash"}), \
                patch("harness.acceptance.lookup", side_effect=ws.Blocked("unresolved")):
            with self.assertRaisesRegex(ws.Blocked, "unresolved"):
                acceptance.specifications(self.task, checks, report)

    def test_isolation_tracking_refresh_and_conflict_recovery(self):
        for name in (*ws.REPOS, ws.SPECS, "installer"):
            repo = self.root / name
            repo.mkdir()
            ws.git(repo, "init", "-q", "-b", "main")
            (repo / "file").write_text("initial\n")
            commit(repo)
        task = self.root / "feature"
        data = ws.create(task, self.root, "audit", "feature", {}, include=["installer"], kind="feature")
        cli.save_plan(task, PLAN)
        spec = task / ws.SPECS / "file"
        spec.write_text("proposed\n")
        origin = self.root / ws.SPECS
        self.assertEqual((origin / "file").read_text(), "initial\n")
        (origin / "other").write_text("moved")
        commit(origin)
        with tempfile.TemporaryDirectory() as tmp:
            snap = ws.materialize(task, data, Path(tmp), {})
        self.assertIn(ws.SPECS, snap["drift"])
        self.assertEqual(snap["repos"][ws.SPECS]["changes"], ["file"])
        dest = self.root / "new"
        ws.refresh(task, dest)
        self.assertEqual((dest / ws.SPECS / "file").read_text(), "proposed\n")
        self.assertTrue((dest / ws.SPECS / "other").exists())
        self.assertEqual(workflow.load_plan(dest), PLAN)
        (origin / "file").write_text("conflict\n")
        commit(origin)
        with self.assertRaises(ws.Blocked):
            ws.refresh(task, self.root / "conflict")
        self.assertFalse((self.root / "conflict").exists())
        self.assertEqual(spec.read_text(), "proposed\n")

    def test_search_and_contract_deltas(self):
        folder = self.root / "CHAT/FTR.NAB.CHAT-0004/product"
        folder.mkdir(parents=True)
        (folder / "spec.md").write_text("# Queue\n")
        self.assertEqual(search(self.root, "отменить очередь")[0]["case"], "queue")
        prefix = "FTR.NAB.CHAT-0004/qa/"
        old = {prefix + "QUE-10": "old", prefix + "links/QUE-09": "a"}
        new = {prefix + "QUE-11": "new", prefix + "links/QUE-09": "b"}
        delta = acceptance.compute_delta(old, new)
        self.assertEqual(delta["removedScenarios"], [prefix + "QUE-10"])
        self.assertEqual(delta["links"], [prefix + "links/QUE-09"])
        self.assertNotIn("old", json.dumps(delta))

    def test_skills_have_unique_names_and_installer_preserves_conflicts(self):
        target = self.root / ".claude/skills/nabu-task"
        target.mkdir(parents=True)
        with self.assertRaises(ValueError):
            install(self.root, None, True)
        self.assertFalse((self.root / ".codex").exists())
        target.rmdir()
        with patch("builtins.print"):
            self.assertEqual(install(self.root, None, True), 14)
            self.assertEqual(install(self.root, None, True), 0)
        for link in target.parent.iterdir():
            source = (link / "SKILL.md").read_text()
            self.assertTrue(source.startswith("---\nname: " + link.name + "\ndescription: "))
