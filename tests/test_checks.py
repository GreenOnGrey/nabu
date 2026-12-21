import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.cases import CASES, plan
from harness.checks import (MODULE, OBSERVATIONS, Checks, browser_results, environment, go_results,
                            install_probe, invoke, outcome, web_results)
from harness.replay import HISTORY, variants
from harness.workspace import Blocked


class ChecksTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.runner = Checks(self.root, environment(), quiet=True)

    def test_no_inherited_database_or_model_credentials(self):
        denied = ["NABU_TEST_DATABASE_URL", "NABU_API", "OPENAI_API_KEY", "GITHUB_TOKEN",
                  "NODE_OPTIONS", "NABU_PI_CMD", "PIRPC_PI_CMD", "DOCKER_HOST", "UI_KIT_SRC"]
        with patch.dict(os.environ, dict.fromkeys(denied, "secret")):
            env = environment()
        self.assertTrue(set(env).isdisjoint(denied))
        self.assertEqual(env["GOPROXY"], "off")
        self.assertEqual(env["npm_config_offline"], "true")

    def test_missing_or_skipped_go_test_cannot_pass(self):
        output = '\n'.join(json.dumps({"Action": action, "Package": pkg, "Test": name})
                           for pkg, name, action in [("chat", "A", "pass"), ("chat", "B", "skip"),
                                                     ("decoy", "B", "pass")])
        with patch("harness.checks.invoke", return_value=(0, output, "")):
            ok = self.runner.step("go", self.root, ["go"], lambda s: go_results(s, {("chat", "B")}))
        self.assertFalse(ok)
        self.assertEqual(self.runner.steps[0]["status"], "blocked")
        self.assertEqual(self.runner.steps[0]["observed"]["missing"], ["chat.B"])
        self.assertIn("missing", go_results("", set()))

    def test_empty_web_suite_blocks(self):
        path = self.root / "vitest.json"
        path.write_text(json.dumps({"numTotalTests": 0, "numPassedTests": 0, "numFailedTests": 0,
                                    "numPendingTests": 0, "testResults": []}))
        with patch("harness.checks.invoke", return_value=(0, "", "")):
            self.assertFalse(self.runner.step("web.unit", self.root, ["npm"], lambda _: web_results(path)))
        self.assertEqual(outcome(self.runner.steps), "blocked")

    def test_vitest_normalizes_temporary_symlinks_but_keeps_distinct_suite_paths(self):
        for folder in ("before", "after"):
            directory = self.root / folder
            directory.mkdir()
            alias = self.root / (folder + "-alias")
            alias.symlink_to(directory.resolve(), target_is_directory=True)
            path = alias / "vitest.json"
            suites = [{"name": str(directory.resolve() / "web" / module / "page.test.ts"),
                       "assertionResults": [{"fullName": "renders", "status": "passed"}]}
                      for module in ("admin", "user")]
            data = {"numTotalTests": 2, "numPassedTests": 2, "numFailedTests": 0,
                    "numPendingTests": 0, "testResults": suites}
            path.write_text(json.dumps(data))
            self.assertEqual(web_results(path)["tests"], ["web/admin/page.test.ts:renders",
                                                           "web/user/page.test.ts:renders"])
            suites.pop()
            path.write_text(json.dumps(data))
            self.assertIn("blocked", web_results(path))

    def test_build_failure_precedes_missing_tests_but_offline_cache_is_blocked(self):
        for error, expected in [("undefined: id", "failed"),
                                ("module lookup disabled by GOPROXY=off", "blocked")]:
            output = "\n".join(map(json.dumps, [
                {"Action": "build-output", "ImportPath": "chat", "Output": error},
                {"Action": "build-fail", "ImportPath": "chat"},
                {"Action": "fail", "Package": "chat", "FailedBuild": "chat"},
            ]))
            with patch("harness.checks.invoke", return_value=(1, output, "")):
                self.runner.step("go", self.root, ["go"], lambda s: go_results(s, {("chat", "A")}))
            self.assertEqual(self.runner.steps[-1]["status"], expected)

    def test_each_viewport_needs_complete_and_correct_values(self):
        for case, (field, values) in OBSERVATIONS.items():
            with self.subTest(case=case):
                rows = [{"width": w, "failed": [], field: values.copy()} for w in [1280, 390]]
                data = {"scenario": case, "coreFrames": False, "results": rows}
                self.assertEqual(browser_results(json.dumps(data), case, False)["failed"], [])
                key = next(iter(values))
                rows[1][field][key] = 1 if case == "queue" else "unexpected"
                self.assertEqual(browser_results(json.dumps(data), case, False)["failed"], ["390px " + key])
                rows[1][field][key] = False
                with self.assertRaises(ValueError):
                    browser_results(json.dumps(data), case, False)
                del rows[1][field][key]
                with self.assertRaises(ValueError):
                    browser_results(json.dumps(data), case, False)

    def test_incomplete_or_wrong_capture_is_rejected(self):
        data = {"scenario": "queue", "coreFrames": False,
                "results": [{"width": 1280, "failed": []}, {"width": 390, "failed": []}]}
        with self.assertRaises(ValueError):
            browser_results(json.dumps(data), "queue", True)
        with self.assertRaises(ValueError):
            browser_results(json.dumps(data), "audit", False)
        data["results"].pop()
        with self.assertRaises(ValueError):
            browser_results(json.dumps(data), "queue", False)

    def test_verification_never_substitutes_a_fixture_for_missing_core_events(self):
        with patch.object(self.runner, "web_suite", return_value=True), \
             patch.object(self.runner, "core_suite", return_value=False), \
             patch.object(self.runner, "browser") as browser:
            result = self.runner.run(["queue"], True, {"node": "v24.0.0", "npm": "11"})
            browser.assert_not_called()
        self.assertEqual(result, "blocked")

    def test_infrastructure_failure_does_not_count_as_detection(self):
        with patch("harness.checks.invoke", return_value=(1, "", "browser missing")):
            self.assertFalse(self.runner.browser("queue"))
        self.assertEqual(outcome(self.runner.steps), "blocked")
        self.assertEqual(outcome([]), "blocked")

    def test_timeout_is_bounded_and_reported(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            invoke([sys.executable, "-c", "import time; time.sleep(20)"], self.root, {}, 0.1)
        with patch("harness.checks.invoke", side_effect=subprocess.TimeoutExpired("go", 1)):
            self.runner.step("go", self.root, ["go"], timeout=1)
        self.assertEqual(outcome(self.runner.steps), "blocked")

    def test_each_scenario_has_a_good_control_and_a_defect(self):
        self.assertEqual(set(CASES), {"queue", *HISTORY})
        with self.assertRaises(Blocked):
            list(variants("unknown"))
        for case in CASES:
            expected = [item[2] for item in variants(case)]
            self.assertIn([], expected)
            self.assertTrue(any(expected))

    def test_changes_to_shared_paths_select_all_consumers(self):
        data = {"task": {"case": "queue"}, "repos": {
            "nabu-core": {"changes": ["internal/chat/voice_stream.go"]}}}
        self.assertEqual(plan(data), ["dictation", "queue"])
        data["repos"]["nabu-web"] = {"changes": ["src/api/base.ts"]}
        self.assertEqual(plan(data), ["audit", "dictation", "queue"])

    def test_go_missing_required_voice_check_blocks_a_green_command(self):
        response = json.dumps({"Package": MODULE + "/internal/chat", "Test": "TestVoiceStreamProxiesFrames",
                               "Action": "pass"})
        with patch("harness.checks.invoke", return_value=(0, response, "")):
            self.runner.core_suite(["dictation"], True, False)
        result = self.runner.steps[0]
        self.assertEqual(result["status"], "blocked")
        self.assertIn(MODULE + "/internal/chat.TestVoiceStreamChecksTheOrigin", result["observed"]["missing"])

    def test_reserved_go_probe_is_never_overwritten(self):
        path = self.root / "internal/itest/zz_nabu_dev_test.go"
        path.parent.mkdir(parents=True)
        path.write_text("existing work")
        with self.assertRaises(Blocked):
            install_probe(self.root)
        self.assertEqual(path.read_text(), "existing work")

    def test_transcript_assertion_is_a_product_failure(self):
        output = json.dumps({"scenario": "dictation", "coreFrames": False,
                             "results": [{"width": w, "failed": ["shared.transcript"]} for w in [1280, 390]]})
        with patch("harness.checks.invoke", return_value=(1, output, "")):
            self.runner.browser("dictation")
        self.assertEqual(outcome(self.runner.steps), "failed")

    def test_wire_cannot_be_substituted_by_empty_output(self):
        with patch("harness.checks.invoke", return_value=(0, "{}", "")):
            self.runner.browser("queue", captured=True)
        self.assertEqual(outcome(self.runner.steps), "blocked")


if __name__ == "__main__":
    unittest.main()
