"""Task plan, acceptance evidence and review states. No product code runs here."""
import hashlib
import json
import re
from datetime import datetime, timezone

AXES = ("standards", "spec", "coverage")
KINDS = ("fix", "feature", "refactor")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}")
REF = re.compile(r"FTR\.[A-Z][A-Z0-9]{1,9}\.[A-Z][A-Z0-9]{1,9}-\d{4}/(?:R\d+[a-z]?|[A-Z][A-Z0-9-]*-\d+[a-z]?)")
ASSERTIONS = {"queue": ("cancel", "start", "isolated"),
              "audit": ("Asia/Yekaterinburg", "Europe/Moscow"),
              "dictation": tuple(mode + suffix for mode in ("shared", "split")
                                 for suffix in ("", ".scheme", ".path", ".language"))}


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path, default):
    return json.loads(path.read_text()) if path.is_file() else default


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate(plan):
    """Steps are a topological ordering. Editing the plan cannot skip prerequisites."""
    if not isinstance(plan, dict) or set(plan) - {"steps", "criteria", "references", "questions", "decisions"}:
        raise ValueError("Unexpected plan fields.")
    for key in ("questions", "decisions", "references", "steps", "criteria"):
        if not isinstance(plan.get(key, []), list):
            raise ValueError(f"{key} must be a list.")
    for key in ("questions", "decisions", "references"):
        for value in plan.get(key, []):
            if not nonempty(value) or (key == "references" and not REF.fullmatch(value)):
                raise ValueError(f"Invalid {key} entry.")
    for group in ("steps", "criteria"):
        seen = set()
        for row in plan.get(group, []):
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not ID.fullmatch(row["id"]):
                raise ValueError(f"Invalid {group} ID.")
            if row["id"] in seen or not nonempty(row.get("description")):
                raise ValueError(f"Duplicate ID or missing description in {group}.")
            if group == "steps":
                deps = row.get("after", [])
                if (set(row) - {"id", "description", "after"} or not isinstance(deps, list)
                        or any(not isinstance(d, str) or d not in seen for d in deps)):
                    raise ValueError("List dependencies before their consumers.")
            elif (set(row) - {"id", "description", "check", "reference", "failure"} or
                  row.get("check") not in ("probe", "manual", "audit", "queue", "dictation") or
                  ("failure" in row and row["failure"] not in ASSERTIONS.get(row["check"], ())) or
                  row["id"] in {"visual", "test-policy"} or
                  ("reference" in row and row["reference"] not in plan.get("references", []))):
                raise ValueError("Use a known check, probe or manual and declare references in the plan.")
            seen.add(row["id"])
    return plan


def load_plan(task):
    return validate(read(task / "plan.json", {}))


def contract(task):
    """Only public identifiers and hashes belong in reports."""
    plan = load_plan(task)
    probes = {}
    folder = task / "acceptance"
    for row in plan.get("criteria", []):
        if row["check"] == "probe":
            path = folder / (row["id"] + ".py")
            if folder.is_symlink() or path.is_symlink():
                raise ValueError("Linked probes are unsupported.")
            probes[row["id"]] = sha(path.read_bytes()) if path.is_file() else None
    visual = {}
    screens = task / "visual"
    if screens.is_symlink():
        raise ValueError("Linked mockups are unsupported.")
    for png in screens.glob("*.png"):
        if png.is_symlink() or not ID.fullmatch(png.stem):
            raise ValueError("Invalid mockup name or link.")
        visual[png.name] = sha(png.read_bytes())
    return {"plan": sha(json.dumps(plan, sort_keys=True).encode()), "visual": visual,
            "references": plan.get("references", []), "probes": probes,
            "criteria": [{k: v for k, v in row.items() if k != "description"}
                         for row in plan.get("criteria", [])]}


def progress(task, plan):
    journal = read(task / "journal.json", [])
    completed = set()
    for event in journal:
        if event["action"] == "plan":
            completed.clear()
        if event["action"] == "done":
            completed.add(event["value"])
    pending = [s for s in plan.get("steps", []) if s["id"] not in completed]
    return {"done": sorted(completed), "pending": [s["id"] for s in pending],
            "available": [s["id"] for s in pending if set(s.get("after", [])) <= completed],
            "journal": journal}


def record(task, action, value, write):
    journal = read(task / "journal.json", [])
    if action == "done" and value not in progress(task, load_plan(task))["available"]:
        raise ValueError("Unknown, completed or blocked step.")
    if not nonempty(value):
        raise ValueError("An event needs a nonempty value.")
    journal.append({"at": now(), "action": action, "value": value})
    write(task / "journal.json", journal)


def check_name(row):
    if row["check"] in ("probe", "manual"):
        return row["check"] + "." + row["id"]
    return "browser." + row["check"]


def evidence(report, before):
    """Keep side-by-side measurements tied to stable criterion identifiers."""
    def observations(run):
        return {s["name"]: {k: s[k] for k in ("command", "observed", "reason", "status") if k in s}
                for s in run["steps"]} if run else {}
    prior, current = observations(before), observations(report)
    return [{**row, "step": check_name(row), "before": prior.get(check_name(row)),
             "after": current.get(check_name(row))} for row in report["snapshot"]["acceptance"]["criteria"]]


def coverage(report, before):
    """Compare named executions, including tests which disappeared without a skip."""
    issues = []
    contract = report["snapshot"]["acceptance"]
    kind = report["snapshot"]["task"].get("kind", "refactor")
    previous = {s["name"]: s for s in before["steps"]} if before else {}
    current = {s["name"]: s for s in report["steps"]}
    for name, old in previous.items():
        required = set(old.get("observed", {}).get("tests", []))
        actual = set(current.get(name, {}).get("observed", {}).get("tests", []))
        if required - actual:
            issues.append({"missing": sorted(required - actual), "step": name})
    reproduced = False
    for row in contract["criteria"]:
        check = row["check"]
        if check == "manual":
            continue
        name = check_name(row)
        if current.get(name, {}).get("status") != "passed":
            issues.append({"unverified": row["id"]})
        prior = previous.get(name, {})
        if kind in {"fix", "feature"} and (check == "probe" or "failure" in row):
            failures = prior.get("observed", {}).get("failed", [])
            expected = ([row["id"]] if check == "probe" else
                        [f"{width}px {row['failure']}" for width in (1280, 390)])
            if prior.get("status") != "failed" or not set(expected).intersection(failures):
                issues.append({"noReproduction": row["id"]})
            elif check == "probe" or kind == "fix":
                reproduced = True
    if kind in {"fix", "feature"} and not reproduced:
        issues.append({"gap": "Add an independent failing example for the requested behavior."})
    return issues


def risks(snap):
    paths = [name + "/" + path for name, info in snap["repos"].items() for path in info["changes"]]
    tests = [p for p in paths if re.search(r"(/tests?/|/test_|_test\.go$|\.(?:spec|test)\.|"
                                          r"/e2e/|/\.github/|/package\.json$|/vitest\.|/go\.mod$)", p)]
    interfaces = [p for p in paths if re.search(r"(/api/|/migrations/|openapi|\.proto$|/routes\.|/events/)", p)]
    return {"reviewTestsAndPolicy": tests, "contractsAndData": interfaces}


def assessment(task, report):
    plan = load_plan(task)
    state = progress(task, plan)
    missing = []
    snap = report["snapshot"]
    records = read(task / "reviews.json", [])
    run = report.get("started")
    decisions = {r["axis"]: r for r in records if r["snapshot"] == snap["id"] and r["run"] == run}
    if not plan.get("criteria"):
        missing.append("acceptance criteria")
    if not plan.get("steps"):
        missing.append("implementation plan")
    if snap["task"].get("kind") == "feature" and not plan.get("references"):
        missing.append("feature references")
    if plan.get("questions"):
        missing.append("open questions")
    if state["pending"]:
        missing.append("unfinished steps")
    if report["status"] != "passed" or report.get("mode") != "verify":
        missing.append("passing verification")
    if not report.get("comparison"):
        missing.append("matching verification baseline")
    if report.get("coverage"):
        missing.append("coverage gaps")
    if snap.get("drift"):
        missing.append("updated component bases")
    manual = [c["id"] for c in plan.get("criteria", []) if c["check"] == "manual"]
    risk = risks(snap)
    if risk["reviewTestsAndPolicy"]:
        manual.append("test-policy")
    if snap.get("acceptance", {}).get("visual") or any(n.endswith(("mockups.html", ".css", ".tsx")) for info in snap["repos"].values()
           for n in info["changes"]):
        manual.append("visual")
    remaining = [m for m in manual if decisions.get("manual." + m, {}).get("verdict") != "pass"]
    axes = [a for a in AXES if decisions.get(a, {}).get("verdict") != "pass"]
    if missing:
        stage = "incomplete"
    elif remaining:
        stage = "manual"
    elif any(r["verdict"] == "changes" for r in decisions.values()):
        stage = "changes_requested"
    else:
        stage = "review" if axes else "ready_for_pr"
    return {"stage": stage, "missing": missing, "manual": remaining, "axes": axes, "risks": risk,
            "decisions": decisions, "progress": state, "plan": plan}
