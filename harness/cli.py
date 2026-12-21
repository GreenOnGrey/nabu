"""CLI shared by a developer, Codex and Claude Code."""
import argparse
import fcntl
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .cases import CASES, spec_root
from .checks import Checks, environment, toolchain
from .context import context, display_context
from .replay import replay
from .workspace import (PILOT, ROOT, STATE, Blocked, create, materialize, read_task,
                        source_id, task_path, write_json)


def arguments():
    parser = argparse.ArgumentParser(prog="./dev", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("replay", help="calibrate probes on pinned defects and good controls")
    sample.add_argument("--case", choices=["all", *CASES], default="all")
    sample.add_argument("--workspace", type=Path, default=ROOT.parent)
    sample.add_argument("--online", action="store_true")
    sample.add_argument("--json", action="store_true")
    for command, help_text in [
        ("start", "create two isolated branches at local revisions"),
        ("context", "show local requirements, linked QA and checks for this task"),
        ("check", "run the short loop with synthetic server events"),
        ("verify", "test production builds, including core event capture for queue changes"),
        ("resume", "show current coverage and the next step without running tests"),
        ("diff", "show both diffs including new files, relative to pinned bases"),
    ]:
        sub = commands.add_parser(command, help=help_text)
        sub.add_argument("task", **({} if command == "start" else {"nargs": "?"}))
        if command != "diff":
            sub.add_argument("--json", action="store_true", help="machine-readable output")
        if command == "context":
            sub.add_argument("--focus", help="show a selected feature and QA or requirement first, e.g. FTR.NAB.CHAT-0004/QUE-10")
        if command == "start":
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


def current(task, pi=False):
    with tempfile.TemporaryDirectory() as d:
        return materialize(task, read_task(task), Path(d), toolchain(environment(), pi))


def compare(task, report):
    """Only compare like-for-like checks against the very same task and policy."""
    path = task / "baseline.json"
    if report["baseline"] or not path.is_file():
        return
    before = json.loads(path.read_text())
    if before["mode"] == report["mode"] and before["cases"] != report["cases"]:
        cmd = f"./dev {report['mode']} {task.name}" + (" --pi" if "pi" in report["snapshot"]["tools"] else "")
        report["comparisonHint"] = f"Coverage changed. Run {cmd} --baseline and then {cmd} to compare."
        return
    if (before["mode"] != report["mode"] or before["status"] not in {"passed", "failed"} or
            any(before["snapshot"][key] != report["snapshot"][key]
                for key in ("tools", "policy", "task", "requirements"))):
        return
    prior = {step["name"]: step["status"] for step in before["steps"]}
    report["comparison"] = {
        "baseline": before["snapshot"]["id"],
        "changes": {step["name"]: [prior[step["name"]], step["status"]]
                    for step in report["steps"] if step["name"] in prior
                    and prior[step["name"]] != step["status"]},
    }


def run(task, args):
    full = args.command == "verify"
    pi = getattr(args, "pi", False)
    key = "baseline" if args.baseline else "latest"
    destination = task / (key + ".json")
    env = environment(args.online)
    tools = toolchain(env, pi)
    with tempfile.TemporaryDirectory(prefix="nabu-") as tmp:
        snapshot = materialize(task, read_task(task), Path(tmp), tools, args.baseline)
        cases = snapshot["cases"]
        checks = Checks(Path(tmp), env, args.json)
        report = {"task": task.name, "mode": args.command, "baseline": args.baseline,
                  "started": datetime.now(timezone.utc).isoformat(), "snapshot": snapshot,
                  "cases": cases, "steps": checks.steps, "status": "running"}
        write_json(destination, report)
        try:
            report["status"] = checks.run(cases, full, tools)
        except (Blocked, OSError) as exc:
            report.update(status="blocked", reason=str(exc))
        if args.baseline:
            with tempfile.TemporaryDirectory() as original:
                after = materialize(task, read_task(task), Path(original),
                                    toolchain(environment(), pi), baseline=True)
        else:
            after = current(task, pi)
        changed = [name for name, info in snapshot["repos"].items()
                   if source_id(Path(tmp) / name, built=True) != info["bytes"]]
        if changed:
            report.update(status="stale", reason="Tests changed exported source in " + ", ".join(changed))
        elif after["id"] != snapshot["id"]:
            report.update(status="stale", reason="Inputs changed while checks ran.")
        else:
            compare(task, report)
        report["finished"] = datetime.now(timezone.utc).isoformat()
        write_json(destination, report)
        history = task / "history"
        history.mkdir(exist_ok=True)
        write_json(history / (report["started"].replace(":", "-") + ".json"), report)
        return report


def resume(task):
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
    result.update(previous)
    if result["status"] != "passed":
        result["next"] = "./dev " + previous["mode"] + " " + task.name + (" --pi" if pi else "")
    elif result["mode"] == "check":
        result["next"] = "./dev verify " + task.name
    else:
        result["next"] = "Review ./dev diff " + task.name + " and the component CI requirements."
    return result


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
    for case in data["cases"]:
        print(" ", CASES[case]["expect"])
        if "manifest" in data or data["status"] in {"untested", "stale"}:
            print("  Read", ", ".join(CASES[case]["read"]))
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
        print(f"  {step['status']:7} {step['name']} {detail}")
    for name, pair in data.get("comparison", {}).get("changes", {}).items():
        print(f"  {name} compared with baseline  {pair[0]} -> {pair[1]}")
    for key in ["comparisonHint", "reason", "next"]:
        if key in data:
            print(data[key])


def main():
    args = arguments()
    try:
        if args.command == "replay":
            return replay(args)
        if args.command == "start":
            task = task_path(args.task)
            if task.exists():
                raise Blocked(f"Task exists. Use ./dev resume {task.name}.")
            refs = {"nabu-core": args.core_ref, "nabu-web": args.web_ref}
            if args.pilot and any(ref != "HEAD" for ref in refs.values()):
                raise Blocked("--pilot fixes the two revisions. Omit --web-ref and --core-ref.")
            manifest = create(task, args.workspace.resolve(), args.case, args.goal,
                              PILOT if args.pilot else refs, args.pilot)
            cases = list(CASES) if args.case == "all" else [args.case]
            data = {"task": task.name, "manifest": manifest, "directory": str(task),
                    "tools": toolchain(environment(), pi=True),
                    "summary": context(manifest, cases, brief=True),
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
                if args.command in {"context", "resume"}:
                    data = resume(task)
                    snap = data["snapshot"]
                    manifest = snap["task"]
                    cases = data["cases"]
                    if args.command == "context":
                        data = {"task": task.name, "goal": manifest.get("goal", ""), "cases": cases,
                                "status": "available", "root": str(spec_root(manifest).parents[1]),
                                "context": context(manifest, cases, args.focus, hashes=snap["requirements"])}
                    else:
                        data["summary"] = context(manifest, cases, brief=True, hashes=snap["requirements"])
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
