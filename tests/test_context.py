import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.cases import CASES, reference
from harness.context import context, lookup
from harness.workspace import Blocked


def example(root, case, key):
    feature, item = key.split("/")
    return {"feature": feature, "focus": item,
            "sources": {"product": {"sha256": "abc"}},
            "requirements": [{"id": "R3", "text": "private text"}],
            "qa": [{"id": "QUE-07"}, {"id": item}],
            "tech": {"id": "4", "text": "private tech"}}


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.task = {"workspace": "/local"}
        self.cases = sorted(CASES)

    @patch("harness.context.lookup", side_effect=example)
    def test_focus_orders_cases_without_narrowing_them(self, reader):
        focus = "FTR.NAB.CHAT-0004/QUE-09"
        results = context(self.task, self.cases, focus)
        self.assertEqual([entry["case"] for entry in results], [focus, "audit", "dictation", "queue"])
        self.assertEqual(results[-1]["key"], reference("queue"))
        self.assertEqual(results[0]["checks"], [])
        self.assertEqual(results[0]["qa"][0]["id"], "QUE-09")
        self.assertEqual(results[0]["key"], focus)
        self.assertEqual(self.cases, sorted(CASES))
        self.assertEqual(reader.call_args_list[0].args, (Path("/local/hammurapi-specs"), focus, focus))
        for unknown in ["QUE-09", "FTR.NAB.CHAT-0007/QUE-09", "FTR.NAB.CHAT-0004/"]:
            with self.assertRaises(Blocked):
                context(self.task, ["queue"], unknown)

    @patch("harness.context.lookup", side_effect=example)
    def test_summary_has_identifiers_only_and_hashes_must_match(self, reader):
        hashes = {"queue": {"product/spec.md": "abc"}}
        summary = context(self.task, ["queue"], brief=True, hashes=hashes)
        self.assertNotIn("private", json.dumps(summary))
        self.assertEqual(summary[0]["requirements"], ["R3"])
        hashes["queue"]["product/spec.md"] = "changed"
        with self.assertRaises(Blocked):
            context(self.task, ["queue"], hashes=hashes)

    @patch("harness.context.lookup", side_effect=Blocked("no reader"))
    def test_optional_summary_and_explicit_failure(self, reader):
        self.assertEqual(context(self.task, ["audit"], brief=True)[0]["unavailable"], "no reader")
        with self.assertRaisesRegex(Blocked, "no reader"):
            context(self.task, ["audit"])

    @patch("harness.context.shutil.which", return_value="/tools/speclint")
    @patch("harness.context.subprocess.run")
    def test_dictation_requires_tech_and_checks_response_identity(self, run, which):
        key = reference("dictation")
        data = example(None, "dictation", key)
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps(data))
        self.assertEqual(lookup(Path.cwd(), "dictation", key), data)
        self.assertEqual(run.call_args.args[0][-3:], ["-tech", "4", key])
        for changes in [{"feature": "FTR.OTHER.XX-0001"}, {"tech": {"id": "5"}}]:
            run.return_value = subprocess.CompletedProcess([], 0, json.dumps({**data, **changes}))
            with self.assertRaises(Blocked):
                lookup(Path.cwd(), "dictation", key)
