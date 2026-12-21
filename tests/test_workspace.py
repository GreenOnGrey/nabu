"""Real repositories with synthetic contents. No network, toolchain or checkout required."""
import argparse
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import cli, workspace
from harness.cases import CASES, plan, spec_root
from harness.checks import Checks
from harness.workspace import Blocked, REPOS, create, git, materialize, read_task, revision, task_path


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        for name in REPOS:
            repo = cls.root / name
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
            (repo / ".gitignore").write_text(".env\nnode_modules/\n")
            (repo / "old").write_text("initial\n")
            (repo / "file").write_text("initial\n")
            git(repo, "add", ".")
            git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.org",
                "-c", "commit.gpgsign=false", "commit", "-qm", "Synthetic fixture")
            (repo / "file").write_text("do not copy this dirty file\n")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.task = Path(tmp.name).resolve() / "task"
        self.manifest = create(self.task, self.root, "audit", "test", {})
        self.web = self.task / "nabu-web"
        self.core = self.task / "nabu-core"
        self.args = argparse.Namespace(command="verify", online=False, pi=False,
                                       baseline=False, json=True)
        stub = patch("harness.cli.toolchain", return_value={"node": "v24.0.0"})
        stub.start()
        self.addCleanup(stub.stop)

    def inputs(self, baseline=False, diff=None):
        with tempfile.TemporaryDirectory() as d:
            return materialize(self.task, self.manifest, Path(d), {}, baseline, diff)

    def test_isolated_refs_and_repeatable_original(self):
        self.assertEqual(self.inputs()["id"], self.inputs(baseline=True)["id"])
        for name in REPOS:
            repo = self.task / name
            self.assertEqual(git(repo, "branch", "--show-current"), b"feature/task\n")
            self.assertEqual(git(repo, "remote"), b"")
            self.assertEqual((repo / "file").read_text(), "initial\n")
            self.assertEqual((self.root / name / "file").read_text(), "do not copy this dirty file\n")
            self.assertEqual(revision(repo), self.manifest["bases"][name])
        with self.assertRaises(FileExistsError):
            create(self.task, self.root, "all", "replacement", {})
        self.assertEqual(read_task(self.task), self.manifest)

    def test_review_includes_working_bytes_and_untracked_paths_without_staging(self):
        base = self.inputs()
        (self.web / "old").rename(self.web / "new file")
        (self.web / "file").write_text("index\n")
        git(self.web, "add", "file")
        index = self.web / ".git/index"
        original = index.read_bytes()
        (self.web / "file").write_text("actual\n")
        (self.web / "untracked").write_text("new\n")
        (self.web / ".env").write_text("private\n")
        (self.core / "file").chmod(0o755)
        stream = io.BytesIO()
        candidate = self.inputs(diff=stream)
        self.assertNotEqual(candidate["id"], base["id"])
        self.assertEqual(candidate["repos"]["nabu-web"]["changes"],
                         ["file", "new file", "old", "untracked"])
        self.assertEqual(candidate["repos"]["nabu-core"]["changes"], ["file"])
        self.assertIn(b"+actual", stream.getvalue())
        self.assertIn(b"+new", stream.getvalue())
        self.assertNotIn(b"private", stream.getvalue())
        self.assertEqual(index.read_bytes(), original)
        self.assertEqual(git(self.web, "show", ":file"), b"index\n")
        baseline = self.inputs(baseline=True)
        self.assertEqual(baseline["repos"], base["repos"])
        self.assertEqual(baseline["cases"], candidate["cases"])

    def test_sensitive_inputs_and_link_escape_block(self):
        for name in (".npmrc", ".env.production", "id_ed25519", "key.p12", "key.pem"):
            path = self.web / name
            path.write_text("-----BEGIN PRIVATE KEY-----" if name.endswith(".pem") else "test")
            with self.assertRaises(Blocked):
                self.inputs()
            path.unlink()
        (self.web / "link").symlink_to(self.root / "nabu-core/file")
        with self.assertRaises(Blocked):
            self.inputs()

    def test_committed_work_compared_to_pinned_base(self):
        (self.core / "file").write_text("committed\n")
        git(self.core, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "-c", "commit.gpgsign=false", "commit", "-qam", "Synthetic change")
        result = self.inputs()["repos"]["nabu-core"]
        self.assertNotEqual(result["head"], result["base"])
        self.assertEqual(result["changes"], ["file"])

    def test_resume_invalidates_new_files_policy_goal_and_tools(self):
        with patch.object(Checks, "run", return_value="passed"):
            cli.run(self.task, self.args)
        self.assertEqual(cli.resume(self.task)["status"], "passed")
        with patch("harness.workspace.policy_id", return_value="different"):
            self.assertEqual(cli.resume(self.task)["status"], "stale")
        with patch("harness.cli.toolchain", return_value={"node": "v24.1.0"}):
            self.assertEqual(cli.resume(self.task)["status"], "stale")
        (self.web / "new").write_text("hello")
        self.assertEqual(cli.resume(self.task)["status"], "stale")
        (self.web / "new").unlink()
        changed = {**self.manifest, "goal": "different"}
        workspace.write_json(self.task / "task.json", changed)
        self.assertEqual(cli.resume(self.task)["status"], "stale")

    def test_live_edit_during_run_is_stale(self):
        def mutate(cases, full, tools):
            (self.web / "file").write_text("later")
            return "passed"
        with patch.object(Checks, "run", side_effect=mutate):
            self.assertEqual(cli.run(self.task, self.args)["status"], "stale")
        self.assertEqual(cli.resume(self.task)["status"], "stale")

    def test_build_output_is_allowed_but_rewritten_source_invalidates_the_result(self):
        def mutate(runner, cases, full, tools):
            (runner.web / "dist").mkdir()
            (runner.web / "dist/index.html").write_text("built")
            (runner.web / "tsconfig.tsbuildinfo").write_text("generated")
            if full:
                (runner.web / "file").write_text("unreviewed edit")
            return "passed"
        with patch.object(Checks, "run", mutate):
            self.assertEqual(cli.run(self.task, self.args)["status"], "stale")
            self.args.command = "check"
            self.assertEqual(cli.run(self.task, self.args)["status"], "passed")

    def test_baseline_never_certifies_an_edited_candidate(self):
        self.args.baseline = True
        (self.web / "file").write_text("different")
        with patch.object(Checks, "run", return_value="passed"):
            cli.run(self.task, self.args)
        self.assertEqual(cli.resume(self.task)["status"], "untested")
        self.assertTrue((self.task / "baseline.json").is_file())
        self.assertFalse((self.task / "latest.json").exists())

    def test_interrupted_run_supersedes_green_report(self):
        with patch.object(Checks, "run", return_value="passed"):
            cli.run(self.task, self.args)
        with patch.object(Checks, "run", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                cli.run(self.task, self.args)
        self.assertEqual(cli.resume(self.task)["status"], "blocked")

    def test_requirements_hash_tracks_local_edits_without_copying_text(self):
        manifest = {**self.manifest, "workspace": str(self.task.parent)}
        workspace.write_json(self.task / "task.json", manifest)
        path = spec_root(manifest) / CASES["audit"]["feature"] / "qa/spec.md"
        path.parent.mkdir(parents=True)
        path.write_text("private requirement text")
        with patch.object(Checks, "run", return_value="passed"):
            result = cli.run(self.task, self.args)
        self.assertIn("qa/spec.md", result["snapshot"]["requirements"]["audit"])
        self.assertNotIn("private requirement text", json.dumps(result))
        path.write_text("a new requirement")
        self.assertEqual(cli.resume(self.task)["status"], "stale")

    def test_compare_requires_matching_tools_checks_and_policy(self):
        self.args.baseline = True
        def red(runner, cases, full, tools):
            runner.steps.append({"name": "web.build", "status": "failed"})
            return "failed"
        with patch.object(Checks, "run", red):
            baseline = cli.run(self.task, self.args)
        report = {**baseline, "baseline": False, "steps": [{"name": "web.build", "status": "passed"}]}
        cli.compare(self.task, report)
        self.assertEqual(report.pop("comparison")["changes"], {"web.build": ["failed", "passed"]})
        for key in ("tools", "policy", "requirements", "task"):
            changed = {**report, "snapshot": {**report["snapshot"], key: "changed"}}
            cli.compare(self.task, changed)
            self.assertNotIn("comparison", changed)
        report["mode"] = "check"
        cli.compare(self.task, report)
        self.assertNotIn("comparison", report)

    def test_infrastructure_failure_cannot_mask_an_empty_baseline(self):
        def red(runner, cases, full, tools):
            runner.steps.extend([{"name": "web.unit", "status": "blocked"},
                                 {"name": "probe.red", "status": "failed"}])
            return "failed"
        self.args.baseline = True
        with patch.object(Checks, "run", red):
            cli.run(self.task, self.args)
        self.args.baseline = False
        with patch.object(Checks, "run", return_value="passed"):
            result = cli.run(self.task, self.args)
        self.assertNotIn("comparison", result)
        self.assertIn("web.unit", result["comparisonHint"])
        self.assertEqual(cli.resume(self.task)["workflow"]["stage"], "incomplete")

    def test_review_uses_matching_history_and_network_mode(self):
        self.args.baseline = True
        with patch.object(Checks, "run", return_value="passed"):
            cli.run(self.task, self.args)
            self.args.baseline = False
            self.args.online = True
            result = cli.run(self.task, self.args)
            self.assertNotIn("comparison", result)
            self.assertIn("--online", result["comparisonHint"])
            self.args.online = False
            result = cli.run(self.task, self.args)
            self.assertIn("comparison", result)
            self.assertEqual(cli.resume(self.task)["status"], "passed")
            self.args.baseline = True
            cli.run(self.task, self.args)
            self.assertEqual(cli.resume(self.task)["status"], "stale")

    def test_explicit_code_only_task_avoids_private_inputs(self):
        folder = self.task.parent / "without"
        manifest = create(folder, self.root, "audit", "test", {}, specs=False)
        with patch("harness.workspace.spec_inputs", side_effect=AssertionError), \
                patch("harness.context.lookup", side_effect=AssertionError):
            self.assertFalse(cli.current(folder)["requirements"])
            self.assertEqual(cli.context(manifest, ["audit"], brief=True), [])
            with self.assertRaises(Blocked):
                cli.context(manifest, ["audit"])

    def test_baseline_follows_wider_coverage_without_using_candidate_bytes(self):
        workspace.write_json(self.task / "task.json", {**self.manifest, "case": "queue"})
        def observe(runner, cases, full, tools):
            return "passed" if (runner.web / "src/chat/adapter.tsx").exists() else "failed"
        with patch.object(Checks, "run", observe):
            self.args.baseline = True
            self.assertEqual(cli.run(self.task, self.args)["cases"], ["queue"])
            adapter = self.web / "src/chat/adapter.tsx"
            adapter.parent.mkdir(parents=True)
            adapter.write_text("changed")
            self.args.baseline = False
            self.assertIn("--baseline", cli.run(self.task, self.args)["comparisonHint"])
            self.args.baseline = True
            baseline = cli.run(self.task, self.args)
            self.assertEqual(baseline["cases"], ["dictation", "queue"])
            self.assertEqual(baseline["status"], "failed")
            self.assertEqual(baseline["snapshot"]["repos"]["nabu-web"]["changes"], [])
            self.args.baseline = False
            candidate = cli.run(self.task, self.args)
            self.assertEqual(candidate["status"], "passed")
            self.assertEqual(candidate["comparison"]["baseline"], baseline["snapshot"]["id"])

    def test_no_clone_is_left_after_a_partial_start(self):
        path = self.task.parent / "broken"
        with self.assertRaises(Blocked):
            create(path, self.root, "all", "test", {}, pilot=True)
        self.assertFalse(path.exists())

    def test_actual_diff_only_widens_scope(self):
        self.assertEqual(plan(self.inputs()), ["audit"])
        web = self.web / "src/chat"
        web.mkdir(parents=True)
        (web / "dictation.ts").write_text("test")
        self.assertEqual(plan(self.inputs()), ["audit", "dictation"])
        (web / "adapter.tsx").write_text("test")
        self.assertEqual(plan(self.inputs()), ["audit", "dictation", "queue"])
        (web / "adapter.tsx").unlink()
        (self.web / "unknown").write_text("test")
        self.assertEqual(plan(self.inputs()), ["audit", "dictation", "queue"])

    def test_task_path_and_manifest_validation(self):
        for bad in ("..", ".", "-f", "a/b", "/absolute", "a\nb", ""):
            with self.assertRaises(Blocked):
                task_path(bad)
        path = self.task / "task.json"
        path.write_text(json.dumps({**self.manifest, "schema": 50}))
        with self.assertRaises(Blocked):
            read_task(self.task)


if __name__ == "__main__":
    unittest.main()
