"""Schedule or score a privately curated, paired study. Never start a model or publish data."""
import argparse
import collections
import hashlib
import json
import math
import re
from pathlib import Path


def schedule(manifest):
    tasks = manifest["tasks"]
    if (len(tasks) != 12 or len({t["id"] for t in tasks}) != 12 or
            collections.Counter(t["area"] for t in tasks) != dict(web=3, backend=3, contracts=3, risk=3) or
            sum(t.get("noChange") is True for t in tasks) < 2):
        raise ValueError("Provide 12 unique balanced cases with at least two no-change tasks.")
    if not all(manifest.get(key) for key in ("model", "budget", "reviewPolicy", "curator")):
        raise ValueError("Freeze the model, budget, review rules and curator first.")
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    runs = []
    for i, t in enumerate(tasks):
        if (not re.fullmatch(r"[a-z0-9-]+", t["id"]) or not re.fullmatch("[a-f0-9]{64}", t["inputs"]) or
                t.get("controls") != {"good": "passed", "bad": "detected", "base": "verified"}):
            raise ValueError("Each case needs a safe ID, SHA-256 input digest and independently checked controls.")
        for repeat in range(2):
            for arm in ("BD" if (i + repeat) % 2 == 0 else "DB"):
                runs.append({"manifest": digest, "case": t["id"], "repeat": repeat + 1, "arm": arm})
    return runs


def score(runs, results):
    def key(r):
        return r["manifest"], r["case"], r["repeat"], r["arm"]
    if collections.Counter(map(key, runs)) != collections.Counter(map(key, results)):
        raise ValueError("Incomplete, duplicate or unmatched runs.")
    summary = {}
    for arm in ("B", "D"):
        rows = [r for r in results if r["arm"] == arm]
        for r in rows:
            if any(type(r[k]) is not bool for k in ("ready", "accepted", "critical", "linksPreserved")):
                raise ValueError("Expected explicit independent verdicts.")
            for k in ("cost", "minutes", "humanMinutes", "inputTokens", "cachedTokens", "outputTokens"):
                n = r.get(k)
                if n is not None and (type(n) not in (int, float) or not math.isfinite(n) or n < 0):
                    raise ValueError("Use finite, nonnegative measurements or null.")
        accepted = sum(r["accepted"] for r in rows)
        def total(k):
            return sum(r[k] for r in rows) if all(r.get(k) is not None for r in rows) else None
        cost = total("cost")
        summary[arm] = {"accepted": accepted, "attempts": len(rows),
                        "claimedReady": sum(r["ready"] for r in rows),
                        "falseReady": sum(r["ready"] and not r["accepted"] for r in rows),
                        "criticalFalseReady": sum(r["ready"] and not r["accepted"] and r["critical"] for r in rows),
                        "linksPreserved": all(r["linksPreserved"] for r in rows),
                        "costPerAcceptance": cost / accepted if cost is not None and accepted else None,
                        **{k: total(k) for k in ("minutes", "humanMinutes", "inputTokens", "cachedTokens", "outputTokens")}}
    summary["pairedDelta"] = {case: sum((1 if r["arm"] == "D" else -1) * r["accepted"]
                                         for r in results if r["case"] == case)
                              for case in sorted({r["case"] for r in runs})}
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    try:
        runs = schedule(json.loads(args.manifest.read_text()))
        print(json.dumps(score(runs, json.loads(args.results.read_text())) if args.results else runs, indent=2))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
