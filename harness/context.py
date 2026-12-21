"""Read local specification excerpts for display, outside persisted test reports."""
import json
import shutil
import subprocess
from pathlib import Path

from .cases import CASES, reference, spec_root
from .checks import environment
from .workspace import STATE, Blocked


def lookup(root, case, key):
    local = STATE / ".tools/speclint"
    binary = local if local.is_file() else shutil.which("speclint")
    if not binary:
        raise Blocked("Build speclint with context support as described in docs/development.md.")
    if not root.is_dir():
        raise Blocked(f"Missing local specification repository at {root}.")
    cmd = [binary, "context", "-root", root]
    if "tech" in CASES.get(case, {}):
        cmd += ["-tech", CASES[case]["tech"]]
    result = subprocess.run([*cmd, key], capture_output=True, timeout=15, text=True, env=environment())
    if result.returncode:
        raise Blocked(f"{key}: {result.stderr.strip() or 'speclint context failed'}")
    data = json.loads(result.stdout)
    if (data["feature"] + "/" + data["focus"] != key or not data["requirements"] or
            ("tech" in CASES.get(case, {}) and data["tech"]["id"] != CASES[case]["tech"])):
        raise Blocked(f"Unexpected speclint response for {key}.")
    return data


def context(task, cases, focus=None, *, brief=False, hashes=None, refs=()):
    """Focus changes presentation only. Include every selected case."""
    if task.get("noSpecs"):
        if brief:
            return []
        raise Blocked("Specifications disabled for this task.")
    keys = {case: reference(case) for case in cases}
    for ref in refs:
        if ref not in keys.values():
            keys[ref] = ref
    if focus:
        feature, _, item = focus.partition("/")
        first = next((name for name, key in keys.items() if key == focus), None)
        if not first and any(key.split("/")[0] == feature for key in keys.values()):
            first = focus
        if not first or not item:
            raise Blocked("Use a qualified focus from this task, for example " + next(iter(keys.values())))
        keys = {first: focus, **{case: key for case, key in keys.items() if case != first}}
    root = spec_root(task).parents[1]
    result = []
    for case, key in keys.items():
        spec = CASES.get(case, {"expect": "Plan reference", "read": [], "checks": [],
                                "limit": "Check the plan and independent acceptance evidence."})
        entry = {"case": case, "key": key}
        result.append(entry)
        try:
            data = lookup(root, case, key)
            if hashes is not None and case in CASES:
                for area, source in data["sources"].items():
                    if hashes[case].get(area + "/spec.md") != source["sha256"]:
                        raise Blocked("Specification changed while reading " + key + ". Retry.")
            if brief:
                entry.update(requirements=[b["id"] for b in data["requirements"]],
                             qa=[b["id"] for b in data["qa"]], tech=spec.get("tech"))
            else:
                data["qa"].sort(key=lambda row: row["id"] != data["focus"])
                entry.update(data, expect=spec["expect"], read=spec["read"], checks=spec["checks"],
                             limit=spec["limit"])
        except (Blocked, OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as exc:
            if not brief:
                raise Blocked(str(exc)) from exc
            entry["unavailable"] = str(exc)
    return result


def display_context(entries, root):
    for entry in entries:
        print("\n" + entry["key"], entry["expect"])
        for area, blocks in [("product", entry["requirements"]), ("qa", entry["qa"]),
                             ("tech", [entry["tech"]] if "tech" in entry else []),
                             ("qa", entry.get("diagnostics", []))]:
            for block in blocks:
                src = entry["sources"][area]
                location = f"{root / src['path']}#L{block['start']}-L{block['end']}"
                print(f"\n{location}  {src['version'] or 'version unknown'}")
                if "problem" in block:
                    print(block["problem"])
                print(block["text"])
        print("\nRead", ", ".join(entry["read"]))
        print("Checks", ", ".join(entry["checks"]))
        print(entry["limit"])
