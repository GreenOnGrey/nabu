import unittest

from scripts.pilot import schedule, score


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.data = {"model": "fixture", "budget": 1, "reviewPolicy": "test", "curator": "test",
                     "tasks": [{"area": area, "id": area + str(i), "inputs": "f" * 64, "noChange": i == 0,
                                "controls": {"good": "passed", "bad": "detected", "base": "verified"}}
                               for area in ("web", "backend", "contracts", "risk") for i in range(3)]}

    def test_schedule_balances_order_and_rejects_unchecked_cases(self):
        runs = schedule(self.data)
        self.assertEqual(len(runs), 48)
        self.assertEqual("".join(r["arm"] for r in runs[:8]), "BDDBDBBD")
        self.data["tasks"][0]["controls"]["bad"] = "blocked"
        with self.assertRaises(ValueError):
            schedule(self.data)

    def test_unknown_cost_or_tokens_are_never_inferred(self):
        runs = schedule(self.data)
        observations = [dict(r, ready=True, accepted=r["arm"] == "B", critical=False,
                             linksPreserved=True, cost=2) for r in runs]
        result = score(runs, observations)
        self.assertEqual(result["B"]["costPerAcceptance"], 2)
        self.assertIsNone(result["D"]["costPerAcceptance"])
        self.assertIsNone(result["B"]["cachedTokens"])
        self.assertEqual(result["D"]["falseReady"], 24)
        with self.assertRaises(ValueError):
            score(runs, observations[:-1])
