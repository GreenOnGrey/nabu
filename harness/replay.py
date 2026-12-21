"""Calibrate the probes with known good, broken and partially repaired snapshots."""
import json
import sys
import tempfile
from pathlib import Path

from .cases import CASES
from .checks import ITEST, QUEUE_REQUIRED, Checks, environment, go_results, install_probe, invoke, toolchain
from .workspace import FIXTURES, PILOT, Blocked, git, policy_id, snapshot

AUDIT_OLD = "589632e6605fe8767ea29759cd65419d2b33ac42"
AUDIT_NEW = "78e52566a0ed757e602140d533b2b90857169d4c"
VOICE_OLD = "a051ba5292c5002ddd5bdf2e751a43b344696f43"
VOICE_NEW = "d02951e7aca3e5e56fc56426e0be31ff43a35722"
WEB = PILOT["nabu-web"]
CORE = PILOT["nabu-core"]
HISTORY = {
    "audit": (AUDIT_OLD, AUDIT_NEW, "src/pages/admin/Audit.tsx", ["Asia/Yekaterinburg", "Europe/Moscow"]),
    "dictation": (VOICE_OLD, VOICE_NEW, "src/chat/adapter.tsx", ["split"]),
}

# One source change per negative control. A missing anchor invalidates the run.
MUTATIONS = {
    "cancel": ("new Set(s).add(d.id)", "new Set(s).add(d.conversationId)"),
    "start": ("if (asked?.queued) put({ ...asked, queued: false });",
              "if (asked?.queued) put({ ...asked, queued: true });"),
    "isolated": ("if (d.conversationId === conv.id) setCancelled((s) => new Set(s).add(d.id));",
                 "setCancelled((s) => new Set(s).add(d.id));"),
    "mapping": ("text: m.text, mark: userMark(t, m), queued: m.queued,",
                "text: m.text, mark: userMark(t, m), queued: false,"),
}
PRODUCER = {"wrong-id": '"id": conv', "key-case": '"ID": id'}


def replace(path, needle, replacement):
    text = path.read_text()
    if text.count(needle) != 1:
        raise Blocked(f"Control anchor changed in {path.name}.")
    path.write_text(text.replace(needle, replacement))


def variants(case):
    if case == "queue":
        yield "good", WEB, []
        for name in MUTATIONS:
            yield name, WEB, ["QUE-10"] if name == "mapping" else [name]
        yield "wrong-id", WEB, [ITEST + ".TestNabuQueueWire"]
        yield "key-case", WEB, ["cancel"]
    elif case in HISTORY:
        old, new, _, errors = HISTORY[case]
        yield "before", old, errors
        yield "fixed", new, []
        yield "partial", new, errors
    else:
        raise Blocked(f"No replay registered for {case}.")


def prepare_web(repo, web, case, name, rev):
    snapshot(repo, rev, web, baseline=True)
    # Identical import disambiguation in every arm, including good controls.
    # This never runs on a normal check, verify or baseline.
    git(web, "apply", str(FIXTURES / "catalog.patch"))
    if case == "dictation":
        admin = web / "src/pages/admin"
        (admin / "CommUsage.tsx").rename(admin / "CommUsagePanel.tsx")
        replace(admin / "Comm.tsx", '"./CommUsage"', '"./CommUsagePanel"')
    if name in MUTATIONS:
        replace(web / "src/chat/adapter.tsx", *MUTATIONS[name])
    elif name == "partial":
        old, _, path, _ = HISTORY[case]
        (web / path).write_bytes(git(repo, "show", f"{old}:{path}"))


def capture(repo, checks, name):
    snapshot(repo, CORE, checks.core, baseline=True)
    if name in PRODUCER:
        replace(checks.core / "internal/chat/api.go", '"id": id, "conversationId": conv',
                PRODUCER[name] + ', "conversationId": conv')
    install_probe(checks.core)
    cmd = ["go", "test", "-mod=readonly", "-json", "-tags", "integration", "-count=1",
           "-run", "^Test(ChatQueue(Edges)?|NabuQueueWire)$", "./internal/itest/"]
    code, out, err = invoke(cmd, checks.core, {**checks.env, "NABU_DEV_WIRE": str(checks.wire)}, 420)
    data = go_results(out, QUEUE_REQUIRED)
    if name == "wrong-id":
        probe = [ITEST + ".TestNabuQueueWire"]
        if (code != 1 or data["failed"] != probe or data.get("missing") != probe or
                "QUE-07: wrong cancellation id" not in out):
            raise Blocked("Wrong-ID control did not fail for the expected reason.")
    elif code or data.get("missing") or not checks.wire.is_file():
        if not checks.quiet:
            print((out + err)[-1000:], file=sys.stderr)
        raise Blocked("Core capture failed. Check Docker, the Go cache and PostgreSQL 16.")
    return data


def measure(workspace, folder, env, case, name, rev, expected, quiet):
    row = {"case": case, "variant": name, "web": rev, "expected": expected}
    checks = Checks(folder, env, quiet)
    if case == "queue":
        row["core"] = CORE
        row["go"] = capture(workspace / "nabu-core", checks, name)
        if name == "wrong-id":
            return {**row, "observed": row["go"]["failed"], "detectedBy": "core.probe"}
    prepare_web(workspace / "nabu-web", checks.web, case, name, rev)
    checks.web_suite(full=True)
    for step in checks.steps:
        target = "failed" if name == "mapping" and step["name"] == "web.unit" else "passed"
        if step["status"] != target:
            raise Blocked(f"{name} unexpected {step['name']} result. " + step.get("reason", ""))
    row["unit"] = next(s["observed"] for s in checks.steps if s["name"] == "web.unit")
    if name == "mapping":
        unit = row["unit"]
        if unit["failed"] != 1 or len(unit["failures"]) != 1 or "QUE-10" not in unit["failures"][0]:
            raise Blocked("Unit control must fail only QUE-10.")
        return {**row, "observed": ["QUE-10"], "detectedBy": "web.unit"}
    checks.browser(case, captured=case == "queue", legacy=case == "dictation")
    step = checks.steps[-1]
    if step["status"] == "blocked" or step["exit"] not in (0, 1):
        raise Blocked(f"{case}/{name} could not run the browser probe.")
    data = step["observed"]
    for result in data["results"]:
        if result["failed"] != expected or step["exit"] != int(bool(expected)):
            raise Blocked(f"Unexpected result for {case}/{name} at {result['width']} px. {result}")
        if case == "audit":
            times = {"Asia/Yekaterinburg": "10:42" if expected else "15:42",
                     "Europe/Moscow": "10:42" if expected else "13:42"}
            if result["times"] != times:
                raise Blocked("Unexpected audit times.")
        if case == "dictation" and result["targets"] != {"shared": "site", "split": "site" if expected else "api"}:
            raise Blocked("Unexpected WebSocket origin.")
        if case == "queue":
            counts = {"alpha": int("cancel" in expected), "beta": 1, "betaQueued": int("start" in expected),
                      "gamma": int("isolated" not in expected), "gammaQueued": int("isolated" not in expected)}
            if result["counts"] != counts:
                raise Blocked("Unexpected visible messages or markers.")
    return {**row, "browser": data, "observed": data["results"][0]["failed"],
            "detectedBy": "browser" if expected else None}


def replay(args):
    workspace = args.workspace.resolve()
    policy = policy_id()
    env = environment(args.online)
    tools = toolchain(env)
    if not tools["node"].startswith("v24."):
        raise Blocked("Use Node 24 for the historical snapshots.")
    rows = []
    for case in CASES if args.case == "all" else [args.case]:
        for name, rev, expected in variants(case):
            print(f"Replaying {case}/{name}", file=sys.stderr, flush=True)
            with tempfile.TemporaryDirectory(prefix="nabu-replay-") as tmp:
                row = measure(workspace, Path(tmp), env, case, name, rev, expected, args.json)
            if row["expected"] != row["observed"]:
                raise Blocked(f"Unexpected control outcome in {case}/{name}.")
            rows.append(row)
    if policy != policy_id():
        raise Blocked("The harness changed during replay. Repeat the run.")
    report = {"policy": policy, "tools": tools, "status": "passed", "variants": rows}
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for row in rows:
            print(f"{row['case']:10} {row['variant']:10} {row['detectedBy'] or 'good control'}")
        print(f"Reproduced {len(rows)} expected outcomes.")
    return 0
