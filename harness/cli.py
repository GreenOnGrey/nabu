"""CLI shared by a developer, Codex and Claude Code."""
import argparse
import fcntl
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import acceptance, workflow
from .cases import CASES, search, spec_root
from .checks import Checks, environment, outcome, toolchain, version
from .context import context, display_context
from .replay import replay
from .workspace import (OPTIONAL, PILOT, ROOT, STATE, Blocked, create, materialize,
                        read_task, refresh, source_id, task_path, write_json)


def arguments():
    parser = argparse.ArgumentParser(prog="./dev", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("replay", help="calibrate probes on pinned defects and good controls")
    sample.add_argument("--case", choices=["all", *CASES], default="all")
    sample.add_argument("--workspace", type=Path, default=ROOT.parent)
    sample.add_argument("--online", action="store_true")
    sample.add_argument("--json", action="store_true")
    find = commands.add_parser("find", help="rank local Nabu features by goal or ID")
    find.add_argument("query")
    find.add_argument("--workspace", type=Path, default=ROOT.parent)
    find.add_argument("--json", action="store_true")
    for command, help_text in [
        ("start", "create isolated branches at local revisions"),
        ("refresh", "apply changes to fresh branches while preserving the original task"),
        ("plan", "replace the plan and reset step completion"),
        ("progress", "show progress or record a completed step, question or decision"),
        ("review", "show verification evidence or record an independent verdict"),
        ("context", "show local requirements, linked QA and checks for this task"),
        ("check", "run the short loop with synthetic server events"),
        ("verify", "test production builds, including core event capture for queue changes"),
        ("resume", "show current coverage and the next step without running tests"),
        ("diff", "show all diffs including new files, relative to pinned bases"),
    ]:
        sub = commands.add_parser(command, help=help_text)
        sub.add_argument("task", **({} if command == "start" else {"nargs": "?"}))
        if command != "diff":
            sub.add_argument("--json", action="store_true", help="machine-readable output")
        if command == "context":
            sub.add_argument("--focus", help="show a selected feature and QA or requirement first, e.g. FTR.NAB.CHAT-0004/QUE-10")
        if command == "refresh":
            sub.add_argument("--as", dest="destination", required=True)
        if command == "plan":
            sub.add_argument("--file", type=Path, required=True)
        if command == "progress":
            events = sub.add_mutually_exclusive_group()
            for action in ("done", "question", "resolve", "decision"):
                events.add_argument("--" + action)
        if command == "review":
            for flag in ("axis", "run", "snapshot", "note"):
                sub.add_argument("--" + flag)
            sub.add_argument("--verdict", choices=("pass", "changes"))
        if command == "start":
            sub.add_argument("--kind", choices=workflow.KINDS, default="refactor")
            sub.add_argument("--include", choices=OPTIONAL, action="append", default=[])
            sub.add_argument("--no-specs", action="store_true")
            sub.add_argument("--plan", type=Path)
            sub.add_argument("--workspace", type=Path, default=ROOT.parent,
                             help="parent of the nabu-core and nabu-web clones")
            sub.add_argument("--case", choices=["all", *CASES], default="all",
                             help="minimum coverage, widened by the actual diff")
            sub.add_argument("--goal", default="", help="short public goal, no credentials")
            sub.add_argument("--web-ref", default="HEAD")
            sub.add_argument("--core-ref", default="HEAD")
            sub.add_argument("--pilot", action="store_true",
                             help="use pinned revisions and apply the two example fixes in the copies")
        if command in {"check", "verify"}:
            sub.add_argument("--retry-reason", help="record why this run was repeated")
            sub.add_argument("--baseline", action="store_true", help="run on the pinned commits")
            sub.add_argument("--online", action="store_true", help="allow missing npm and Go packages to download")
        if command == "verify":
            sub.add_argument("--pi", action="store_true", help="also require the pinned local Pi contract suite")
    return parser.parse_args()


def find_task(name):
    if not name:
        choices = sorted(p.parent.name for p in STATE.glob("*/task.json"))
        if len(choices) != 1:
            raise Blocked("Specify a task. Available tasks: " + (", ".join(choices) or "none"))
        name = choices[0]
    return task_path(name)


def task_tools(task, env, pi):
    tools = toolchain(env, pi)
    repos = read_task(task)["bases"]
    if "installer" in repos:
        tools["helm"] = version(env, ["helm", "version", "--short"])
        tools["kubeconform"] = version(env, ["kubeconform", "-v"])
        for key in ("jq", "yq", "bash"):
            tools[key] = version(env, [key, "--version"])
        for key in ("helm", "kubeconform", "jq", "yq", "bash", "sha256sum"):
            binary = shutil.which(key, path=env.get("PATH"))
            if binary:
                tools[key + ".sha256"] = workflow.sha(Path(binary).read_bytes())
    if "nabu-asr" in repos:
        tools["ruff"] = version(env, ["ruff", "--version"])
        tools["pytest"] = version(env, [sys.executable, "-I", "-B", "-m", "pytest", "--version"])
    return tools


def current(task, pi=False):
    with tempfile.TemporaryDirectory() as d:
        return materialize(task, read_task(task), Path(d), task_tools(task, environment(), pi))


def recorded(task, report):
    run = report.get("started", "")
    if not run or "/" in run:
        return False
    path = task / "history" / (run.replace(":", "-") + ".json")
    return workflow.read(path, None) == report


def compare(task, report):
    """Only compare like-for-like checks against the very same task and policy."""
    path = task / "baseline.json"
    if report["baseline"] or not path.is_file():
        return
    before = json.loads(path.read_text())
    if not before.get("baseline") or not recorded(task, before):
        report["comparisonHint"] = "Missing baseline history. Repeat the baseline and candidate."
        return
    if before.get("online") != report.get("online"):
        report["comparisonHint"] = "Use identical --online settings on the baseline and candidate."
        return
    failed_build = any(s["name"] == "web.build" and s["status"] == "failed" for s in before["steps"])
    unavailable = [s["name"] for s in before["steps"] if s["status"] == "blocked"
                   and not (failed_build and s["name"].startswith("browser.") and
                            s.get("reason", "").startswith("Missing build or capture"))]
    if unavailable:
        report["comparisonHint"] = "Resolve blocked baseline checks: " + ", ".join(unavailable)
        return
    if before["mode"] == report["mode"] and before["cases"] != report["cases"]:
        cmd = f"./dev {report['mode']} {task.name}" + (" --pi" if "pi" in report["snapshot"]["tools"] else "")
        report["comparisonHint"] = f"Coverage changed. Run {cmd} --baseline and then {cmd} to compare."
        return
    if (before["mode"] != report["mode"] or before["status"] not in {"passed", "failed"} or
            any(before["snapshot"].get(key) != report["snapshot"].get(key)
                for key in ("tools", "policy", "task", "requirements", "acceptance",
                            "specProposal", "readers", "drift"))):
        return
    prior = {step["name"]: step["status"] for step in before["steps"]}
    report["comparison"] = {
        "baseline": before["snapshot"]["id"],
        "run": before["started"],
        "changes": {step["name"]: [prior[step["name"]], step["status"]]
                    for step in report["steps"] if step["name"] in prior
                    and prior[step["name"]] != step["status"]},
    }
    return before


def run(task, args):
    full = args.command == "verify"
    pi = getattr(args, "pi", False)
    key = "baseline" if args.baseline else "latest"
    destination = task / (key + ".json")
    env = environment(args.online)
    tools = task_tools(task, env, pi)
    with tempfile.TemporaryDirectory(prefix="nabu-") as tmp:
        snapshot = materialize(task, read_task(task), Path(tmp), tools, args.baseline)
        cases = snapshot["cases"]
        checks = Checks(Path(tmp), env, args.json)
        report = {"task": task.name, "mode": args.command, "baseline": args.baseline,
                  "started": datetime.now(timezone.utc).isoformat(), "snapshot": snapshot,
                  "cases": cases, "steps": checks.steps, "status": "running", "online": args.online}
        if getattr(args, "retry_reason", None):
            report["retryReason"] = args.retry_reason
        write_json(destination, report)
        try:
            if full:
                acceptance.specifications(task, checks, report)
            report["status"] = checks.run(cases, full, tools)
            acceptance.probes(task, checks, snapshot["acceptance"])
            if full:
                acceptance.components(checks, snapshot)
                acceptance.visual(task, checks, report)
            if checks.steps:
                report["status"] = outcome(checks.steps)
        except (Blocked, OSError, subprocess.TimeoutExpired, ValueError) as exc:
            report.update(status="blocked", reason=str(exc))
        if args.baseline:
            with tempfile.TemporaryDirectory() as original:
                after = materialize(task, read_task(task), Path(original),
                                    task_tools(task, environment(), pi), baseline=True)
        else:
            after = current(task, pi)
        changed = [name for name, info in snapshot["repos"].items()
                   if source_id(Path(tmp) / name, built=True) != info["bytes"]]
        if changed:
            report.update(status="stale", reason="Tests changed exported source in " + ", ".join(changed))
        elif after["id"] != snapshot["id"]:
            report.update(status="stale", reason="Inputs changed while checks ran.")
        else:
            before = compare(task, report)
            if not args.baseline:
                report["coverage"] = workflow.coverage(report, before)
                report["evidence"] = workflow.evidence(report, before)
                if full and report["status"] == "passed" and (report["coverage"] or snapshot["drift"]):
                    report.update(status="blocked", reason="Resolve coverage gaps or refresh changed bases.")
        report["finished"] = datetime.now(timezone.utc).isoformat()
        write_json(destination, report)
        history = task / "history"
        history.mkdir(exist_ok=True)
        write_json(history / (report["started"].replace(":", "-") + ".json"), report)
        return report


def last_result(task):
    path = task / "latest.json"
    previous = json.loads(path.read_text()) if path.exists() else None
    pi = previous is not None and "pi" in previous["snapshot"]["tools"]
    snapshot = current(task, pi)
    result = {"task": task.name, "snapshot": snapshot, "cases": snapshot["cases"],
              "status": "untested", "next": "./dev check " + task.name}
    if not previous:
        return result
    if previous["snapshot"]["id"] != snapshot["id"]:
        result.update(status="stale", reason="Code, HEAD, task, requirements, tools or policy changed.")
        return result
    if previous["status"] == "running":
        result.update(status="blocked", reason="Previous run did not finish.")
        return result
    if not recorded(task, previous):
        result.update(status="stale", reason="Latest result differs from the recorded run.")
        return result
    if previous.get("comparison"):
        baseline = workflow.read(task / "baseline.json", {})
        if baseline.get("started") != previous["comparison"].get("run") or not recorded(task, baseline):
            result.update(status="stale", reason="Baseline changed. Repeat candidate verification.")
            return result
    result.update(previous)
    if result["status"] != "passed":
        result["next"] = "./dev " + previous["mode"] + " " + task.name + (" --pi" if pi else "")
    elif result["mode"] == "check":
        result["next"] = "./dev verify " + task.name
    else:
        result["next"] = "Review ./dev diff " + task.name + " and the component CI requirements."
    return result


def resume(task):
    result = last_result(task)
    state = workflow.assessment(task, result)
    result["workflow"] = state
    available = state["progress"]["available"]
    if result["snapshot"]["drift"]:
        result["next"] = f"./dev refresh {task.name} --as <new-name>"
    elif state["plan"].get("questions"):
        result["next"] = "Resolve " + state["plan"]["questions"][0]
    elif available:
        result["next"] = "Continue step " + available[0]
    elif state["stage"] == "ready_for_pr":
        result["next"] = "Prepare linked pull requests and check component CI."
    elif result.get("mode") == "verify" and result["status"] == "passed":
        result["next"] = ("Complete " + ", ".join(state["missing"]) if state["missing"]
                          else "./dev review " + task.name)
    return result


def review(task, args):
    data = resume(task)
    snap = data["snapshot"]
    if any(v is not None for v in (args.axis, args.note, args.run, args.snapshot, args.verdict)):
        if (data["status"] != "passed" or data.get("mode") != "verify" or
                data["started"] != args.run or snap["id"] != args.snapshot or
                not workflow.nonempty(args.note) or not args.verdict):
            raise Blocked("Supply the current passing verify --run, --snapshot, --axis, --verdict and --note.")
        state = data["workflow"]
        allowed = {*workflow.AXES, *("manual." + k for k in state["manual"]), *state["decisions"]}
        if args.axis not in allowed:
            raise Blocked("Unknown review axis.")
        records = workflow.read(task / "reviews.json", [])
        records.append({"axis": args.axis, "note": args.note, "run": args.run,
                        "snapshot": args.snapshot, "verdict": args.verdict, "at": workflow.now()})
        write_json(task / "reviews.json", records)
        data = resume(task)
    data["reviewPaths"] = [name + "/" + path for name, info in snap["repos"].items()
                           for path in info["changes"]]
    data["limits"] = [CASES[c]["limit"] for c in snap["cases"]]
    return data


def save_plan(task, value):
    workflow.validate(value)
    write_json(task / "plan.json", value)
    workflow.record(task, "plan", workflow.contract(task)["plan"], write_json)


def update(task, args):
    if args.command == "plan":
        save_plan(task, json.loads(args.file.read_text()))
        return
    plan = workflow.load_plan(task)
    for action in ("decision", "question", "resolve", "done"):
        value = getattr(args, action)
        if value is None:
            continue
        if not workflow.nonempty(value):
            raise Blocked("Empty event.")
        if action == "resolve":
            plan.get("questions", []).remove(value)
        elif action != "done":
            plan.setdefault(action + "s", []).append(value)
        workflow.record(task, action, value, write_json)
        if action != "done":
            write_json(task / "plan.json", workflow.validate(plan))


def display(data, machine):
    if machine:
        print(json.dumps(data, indent=2))
        return
    if "context" in data:
        print(data["task"], data["goal"])
        display_context(data["context"], Path(data["root"]))
        return
    mode = data.get("mode", "")
    if data.get("baseline"):
        mode += " (baseline)"
    print("  ".join(filter(None, (data["task"], mode, data["status"]))))
    manifest = data.get("manifest") or data["snapshot"]["task"]
    if manifest.get("goal"):
        print(manifest["goal"])
    if "manifest" in data:
        print(data["directory"])
        for name, sha in data["manifest"]["bases"].items():
            print(f"  {name}  {sha}")
        print("  Tools", ", ".join(f"{key}={value}" for key, value in data["tools"].items()))
        if not data["tools"]["node"].startswith("v24."):
            print("  Install Node 24 before running the browser checks.")
    if "snapshot" in data:
        snap = data["snapshot"]
        print("Snapshot", snap["id"])
        for name, info in snap["repos"].items():
            print(f"  {name}  {info['head'][:12]}  paths changed {len(info['changes'])}")
        if "started" in data:
            path = "baseline.json" if data.get("baseline") else "latest.json"
            print("Evidence", task_path(data["task"]) / path)
            print("Run", data["started"])
        if snap["drift"]:
            print("Changed bases", snap["drift"])
    for row in data.get("suggestions", []):
        print(" ", row["feature"], row["title"], row["path"])
    for path in data.get("reviewPaths", []):
        print(" ", path)
    for key, values in data.get("contractDelta", {}).items():
        if values:
            print(key, ", ".join(values))
    for issue in data.get("coverage", []):
        print("Coverage", issue)
    for row in data.get("evidence", []):
        if row["check"] == "manual":
            continue
        print("Criterion", row["id"], row["step"])
        for side in ("before", "after"):
            entry = row[side] or {}
            obs = entry.get("observed", {})
            print(" ", side, entry.get("status", "unavailable"),
                  obs.get("observation") or obs.get("results") or entry.get("reason", ""))
    for limit in data.get("limits", []):
        print("Limit", limit)
    if "workflow" in data:
        state = data["workflow"]
        print("Stage", state["stage"])
        for label in ("missing", "manual", "axes"):
            if state[label]:
                print(label, ", ".join(state[label]))
        for row in state["plan"].get("steps", []):
            print("[x]" if row["id"] in state["progress"]["done"] else "[ ]", row["id"], row["description"])
        for row in state["plan"].get("criteria", []):
            print(row["id"], row["check"], row.get("reference", ""), row["description"])
        for axis, item in state["decisions"].items():
            print(axis, item["verdict"], item["note"])
        for key, paths in state["risks"].items():
            if paths:
                print(key, ", ".join(paths))
    for case in data["cases"]:
        print(" ", CASES[case]["expect"])
        if "manifest" in data or data["status"] in {"untested", "stale"}:
            print("  Read", ", ".join(CASES[case]["read"]))
            if manifest.get("noSpecs"):
                continue
            folder = spec_root(manifest) / CASES[case]["feature"]
            print("  Requirements", folder if folder.is_dir() else "unavailable locally")
    for entry in data.get("summary", []):
        if "unavailable" in entry:
            print("  Context unavailable", entry["key"], entry["unavailable"])
        else:
            tech = " tech section " + entry["tech"] if entry["tech"] else ""
            print(" ", entry["key"], ", ".join(entry["requirements"]), "·", ", ".join(entry["qa"]) + tech)
    if data.get("summary"):
        print("  Local excerpts", "./dev context", data["task"])
    for step in data.get("steps", []):
        detail = step.get("reason", "")
        if "observed" in step and not detail:
            obs = step["observed"]
            if "passed" in obs:
                skipped = obs["skipped"]
                detail = f"{obs['passed']} passed, {len(skipped) if isinstance(skipped, list) else skipped} skipped"
                if obs["failed"]:
                    detail += f", failed {obs.get('failures', obs['failed'])}"
            elif "results" in obs:
                detail = (", ".join(obs["failed"]) if obs.get("failed")
                          else "1280 px and 390 px")
            elif "observation" in obs:
                detail = obs["observation"]
        print(f"  {step['status']:7} {step['name']} {detail}")
    for name, pair in data.get("comparison", {}).get("changes", {}).items():
        print(f"  {name} compared with baseline  {pair[0]} -> {pair[1]}")
    for key in ["comparisonHint", "reason", "screens", "next"]:
        if key in data:
            print(data[key])


def main():
    args = arguments()
    try:
        if args.command == "replay":
            return replay(args)
        if args.command == "find":
            matches = search(spec_root({"workspace": args.workspace.resolve()}), args.query)
            if args.json:
                print(json.dumps(matches, indent=2))
            for row in [] if args.json else matches:
                print(row["feature"], row["title"], row["path"])
            return 0 if matches else 4
        if args.command == "start":
            task = task_path(args.task)
            if task.exists():
                raise Blocked(f"Task exists. Use ./dev resume {task.name}.")
            refs = {"nabu-core": args.core_ref, "nabu-web": args.web_ref}
            if args.pilot and any(ref != "HEAD" for ref in refs.values()):
                raise Blocked("--pilot fixes the two revisions. Omit --web-ref and --core-ref.")
            plan = workflow.validate(json.loads(args.plan.read_text())) if args.plan else {}
            manifest = create(task, args.workspace.resolve(), args.case, args.goal,
                              PILOT if args.pilot else refs, args.pilot,
                              include=args.include, specs=not args.no_specs, kind=args.kind)
            if args.plan:
                save_plan(task, plan)
            cases = list(CASES) if args.case == "all" else [args.case]
            data = {"task": task.name, "manifest": manifest, "directory": str(task),
                    "tools": toolchain(environment(), pi=True),
                    "summary": context(manifest, cases, brief=True, refs=plan.get("references", [])),
                    "suggestions": search(spec_root(manifest), args.goal) if args.goal and not args.no_specs else [],
                    "cases": cases, "status": "created", "next": f"./dev check {task.name} --baseline"}
        else:
            task = find_task(args.task)
            read_task(task)
            with (task / "lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Blocked("Another run owns this task. Wait for it to finish.") from None
                if args.command == "diff":
                    with tempfile.TemporaryDirectory() as d:
                        materialize(task, read_task(task), Path(d), {}, patch=sys.stdout.buffer)
                    return 0
                if args.command == "refresh":
                    dest = task_path(args.destination)
                    refresh(task, dest)
                    data = resume(dest)
                    data["status"] = "created"
                elif args.command in {"progress", "plan"}:
                    update(task, args)
                    data = resume(task)
                    data["status"] = "recorded"
                elif args.command == "review":
                    data = review(task, args)
                elif args.command in {"context", "resume"}:
                    data = resume(task)
                    snap = data["snapshot"]
                    manifest = snap["task"]
                    cases = data["cases"]
                    refs = snap["acceptance"]["references"]
                    if args.command == "context":
                        data = {"task": task.name, "goal": manifest.get("goal", ""), "cases": cases,
                                "status": "available", "root": str(spec_root(manifest).parents[1]),
                                "context": context(manifest, cases, args.focus, hashes=snap["requirements"], refs=refs)}
                    else:
                        data["summary"] = context(manifest, cases, brief=True, hashes=snap["requirements"], refs=refs)
                else:
                    data = run(task, args)
        display(data, args.json)
        return {"failed": 1, "blocked": 2, "stale": 3, "untested": 4}.get(data["status"], 0)
    except (Blocked, OSError, subprocess.TimeoutExpired, ValueError, KeyError) as exc:
        data = {"status": "blocked", "reason": str(exc)}
        if getattr(args, "json", False):
            print(json.dumps(data))
        else:
            print(f"Blocked. {exc}", file=sys.stderr)
        return 2
