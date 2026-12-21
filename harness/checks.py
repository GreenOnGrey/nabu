"""Run local checks with explicit evidence and bounded execution time."""
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from .workspace import ROOT, STATE, Blocked

PROBES = ROOT / "harness/probes"
MODULE = "github.com/GreenOnGrey/nabu-core"
ITEST = MODULE + "/internal/itest"
QUEUE_REQUIRED = {(ITEST, name) for name in ("TestChatQueue", "TestChatQueueEdges", "TestNabuQueueWire")}
VOICE_REQUIRED = {(MODULE + "/internal/chat", name) for name in (
    "TestVoiceStreamRouteIsFlat", "TestVoiceStreamProxiesFrames", "TestVoiceStreamChecksTheOrigin")}


def install_probe(core):
    dest = core / "internal/itest/zz_nabu_dev_test.go"
    if dest.exists() or dest.is_symlink():
        raise Blocked(f"Reserved probe path already exists in {core.name}.")
    shutil.copyfile(PROBES / "queue_test.go", dest)
    return dest


def environment(online=False):
    keys = ("HOME", "USER", "LOGNAME", "PATH", "TMPDIR", "LANG", "LC_ALL", "GOPATH",
            "GOMODCACHE", "GOCACHE", "PLAYWRIGHT_BROWSERS_PATH", "npm_config_cache")
    env = {k: os.environ[k] for k in keys if k in os.environ}
    env.update(CI="true", NO_COLOR="1", GOWORK="off", GOENV="off", GOTOOLCHAIN="local",
               npm_config_userconfig=os.devnull, npm_config_audit="false", npm_config_fund="false")
    if not online:
        env.update(GOPROXY="off", npm_config_offline="true")
    return env


def version(env, cmd):
    try:
        p = subprocess.run(cmd, env=env, cwd=ROOT, capture_output=True, text=True, timeout=12)
        if p.returncode == 0:
            return p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "unavailable"


def toolchain(env, pi=False):
    node = version(env, ["node", "--version"])
    if not node.startswith("v24."):
        nvm = Path(os.environ.get("NVM_DIR", Path.home() / ".nvm"))
        choices = [p for p in (nvm / "versions/node").glob("v24.*")
                   if re.fullmatch(r"v24\.\d+\.\d+", p.name) and (p / "bin/node").is_file()]
        if choices:
            latest = max(choices, key=lambda p: tuple(map(int, p.name[1:].split("."))))
            env["PATH"] = str(latest / "bin") + os.pathsep + env["PATH"]
            node = version(env, ["node", "--version"])
    result = {"node": node, "npm": version(env, ["npm", "--version"]),
              "go": version(env, ["go", "version"]), "python": platform.python_version(),
              "git": version(env, ["git", "--version"])}
    if pi:
        local = STATE / ".tools/pi/node_modules/.bin"
        if (local / "pi").is_file():
            env["PATH"] = str(local) + os.pathsep + env["PATH"]
        result["pi"] = version(env, ["pi", "--version"])
    return result


def go_results(output, required, strict=False):
    rows = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    tests = [r for r in rows if r.get("Test")]
    passed = {(r["Package"], r["Test"]) for r in tests if r["Action"] == "pass"}
    result = {"passed": sum(r["Action"] == "pass" for r in tests),
              "tests": sorted({r["Package"] + "." + r["Test"] for r in tests
                               if r["Action"] in {"pass", "fail"}}),
              "skipped": [r["Package"] + "." + r["Test"] for r in tests if r["Action"] == "skip"],
              "failed": [r["Package"] + "." + r["Test"] for r in tests if r["Action"] == "fail"]}
    # A compiler error prevents the package's tests from starting. Keep that
    # failure distinct from unavailable prerequisites or an omitted test.
    builds = sorted({r["ImportPath"] for r in rows if r["Action"] == "build-fail"} |
                    {r["FailedBuild"] for r in rows if r.get("FailedBuild")})
    if builds:
        diagnostics = "".join(r.get("Output", "") for r in rows if r["Action"] == "build-output")
        if "module lookup disabled by GOPROXY=off" in diagnostics:
            result["blocked"] = "Missing Go modules. Retry with --online."
        else:
            result["failed"].extend(builds)
            result["reason"] = "Go build failed in " + ", ".join(builds)
        return result
    if not passed or required - passed:
        missing = [pkg + "." + name for pkg, name in sorted(required - passed)]
        result["missing"] = missing or ["any passing test"]
        if not result["failed"]:
            result["blocked"] = "Missing required tests " + ", ".join(result["missing"])
    if strict and result["skipped"] and not result["failed"]:
        result["blocked"] = "Full Pi verification requires all selected tests to run."
    return result


def web_results(path):
    data = json.loads(path.read_text())
    # Vitest resolves system symlinks such as /var -> /private/var on macOS.
    # Strip the disposable run root from both paths before comparing test IDs.
    root = path.parent.resolve()
    names = []
    for suite in data["testResults"]:
        filename = Path(suite["name"])
        if filename.is_absolute():
            filename = filename.resolve().relative_to(root)
        names.extend(f"{filename}:{test['fullName']}" for test in suite["assertionResults"]
                     if test["status"] in {"passed", "failed"})
    obs = {"passed": data["numPassedTests"], "failed": data["numFailedTests"],
           "tests": sorted(names),
           "skipped": data["numPendingTests"], "total": data["numTotalTests"],
           "failures": [test["fullName"] for suite in data["testResults"]
                        for test in suite["assertionResults"] if test["status"] == "failed"]}
    if not obs["total"]:
        obs["blocked"] = "Vitest ran no tests."
    elif len(names) != obs["passed"] + obs["failed"]:
        obs["blocked"] = "Vitest totals and named assertions disagree."
    elif obs["passed"] != obs["total"] and not obs["failed"]:
        obs["blocked"] = "Vitest skipped tests."
    return obs


def web_build(output):
    for code in ("TS1261", "TS1149"):
        if code in output and "CatalogTools" in output:
            return {"reason": f"{code}. CatalogTools.tsx collides with catalogTools.ts on this filesystem."}
    return {}


OBSERVATIONS = {
    "audit": ("times", {"Asia/Yekaterinburg": "15:42", "Europe/Moscow": "13:42"}),
    "dictation": ("targets", {"shared": "site", "split": "api"}),
    "queue": ("counts", {"alpha": 0, "beta": 1, "betaQueued": 0, "gamma": 1, "gammaQueued": 1}),
}


def browser_results(output, case, captured):
    if not output.strip():
        raise Blocked("No browser evidence. Check Chromium and retry without --json for diagnostics.")
    data = json.loads(output)
    if (data["scenario"] != case or data["coreFrames"] is not captured or
            [r["width"] for r in data["results"]] != [1280, 390]):
        raise ValueError("Wrong scenario, capture source or viewports")
    field, expected = OBSERVATIONS[case]
    for row in data["results"]:
        if not isinstance(row["failed"], list) or not all(isinstance(s, str) and s for s in row["failed"]):
            raise ValueError("Invalid browser failure list")
        # A failed assertion may stop a viewport before it can record values.
        if row["failed"] and field not in row:
            continue
        values = row.get(field)
        if (not isinstance(values, dict) or values.keys() != expected.keys() or
                any(type(values[k]) is not type(v) for k, v in expected.items())):
            raise ValueError("Incomplete browser observations")
        if not row["failed"] and values != expected:
            row["failed"] = [k for k, v in expected.items() if values[k] != v]
    data["failed"] = [f"{r['width']}px {name}" for r in data["results"] for name in r["failed"]]
    return data


def invoke(argv, cwd, env, timeout):
    with subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, errors="replace", start_new_session=True) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except BaseException:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            raise
        return proc.returncode, stdout, stderr


class Checks:
    def __init__(self, directory, env, quiet=False):
        self.core = directory / "nabu-core"
        self.web = directory / "nabu-web"
        self.wire = directory / "wire.json"
        self.env = env
        self.quiet = quiet
        self.steps = []

    def step(self, name, cwd, argv, parse=None, timeout=180, env=None, prerequisite=None):
        command = [str(arg).replace(str(PROBES), "$PROBES").replace(str(cwd.parent), "$SNAPSHOT")
                   for arg in argv]
        row = {"name": name, "command": command, "repo": cwd.name}
        self.steps.append(row)
        start = time.monotonic()
        if not self.quiet:
            print(f"Running {name}", file=sys.stderr, flush=True)
        try:
            code, out, err = invoke(argv, cwd, env or self.env, timeout)
            row["exit"] = code
            row["status"] = "passed" if code == 0 else "failed"
            if code and not self.quiet:
                print((out + err)[-2400:], file=sys.stderr)
            if code and prerequisite:
                raise Blocked(prerequisite)
            if parse:
                obs = parse(out)
                if obs:
                    row["observed"] = obs
                if obs.get("reason"):
                    row["reason"] = obs["reason"]
                if obs.get("blocked"):
                    raise Blocked(obs["blocked"])
                if obs.get("failed"):
                    row["status"] = "failed"
        except subprocess.TimeoutExpired:
            row.update(status="blocked", reason=f"Timed out after {timeout} seconds.")
        except (OSError, Blocked, ValueError, KeyError, TypeError) as exc:
            row.update(status="blocked", reason=str(exc))
        row["seconds"] = round(time.monotonic() - start, 2)
        return row["status"] == "passed"

    def web_suite(self, full):
        if not self.step("web.install", self.web, ["npm", "ci", "--ignore-scripts"],
                         prerequisite="Check the npm cache or retry with --online."):
            return False
        results = self.web.parent / "vitest.json"
        self.step("web.unit", self.web,
                  ["npm", "test", "--", "--reporter=json", f"--outputFile={results}"],
                  lambda _: web_results(results))
        if full:
            self.step("web.lint", self.web, ["npm", "run", "lint"], web_build)
        build = ["npm", "run", "build"] if full else ["node_modules/.bin/vite", "build"]
        return self.step("web.build", self.web, build, web_build)

    def core_suite(self, cases, full, pi):
        env = self.env.copy()
        tests = ["go", "test", "-mod=readonly", "-json", "-count=1"]
        required = set()
        if "dictation" in cases:
            required.update(VOICE_REQUIRED)
        if pi:
            env.update(NABU_PI_CMD="pi", PIRPC_PI_CMD="pi")
            required.update([(MODULE + "/pkg/pirpc", "TestContractCommands"),
                             (MODULE + "/internal/relay", "TestExtensionThroughRelay")])
        targets = ["./internal/chat/"]
        if "dictation" in cases:
            targets.append("./internal/platform/asr/")
        if "queue" in cases:
            targets.extend(["./internal/engine/", "./internal/platform/events/"])
        if full:
            targets = ["./..."]
        self.step("core.unit", self.core, tests + targets, lambda s: go_results(s, required, pi),
                  timeout=420, env=env)
        if not full or "queue" not in cases:
            return False
        dest = install_probe(self.core)
        env["NABU_DEV_WIRE"] = str(self.wire)
        required = QUEUE_REQUIRED.copy()
        if pi:
            required.update([(ITEST, "TestEngineWithPi"), (ITEST, "TestRunCheckWithPi")])
        try:
            self.step("core.integration", self.core, tests + ["-tags", "integration", "./internal/itest/..."],
                      lambda s: go_results(s, required, pi), timeout=600, env=env)
        finally:
            dest.unlink(missing_ok=True)
        return self.wire.is_file()

    def browser(self, case, captured=False, legacy=False):
        argv = ["node", PROBES / "browser.mjs", case]
        if captured:
            argv.append(self.wire)
        if legacy:
            argv.append("--legacy-voice")
        return self.step("browser." + case, self.web, argv,
                         lambda s: browser_results(s, case, captured), timeout=90)

    def run(self, cases, full, tools):
        if not tools["node"].startswith("v24.") or tools["npm"] == "unavailable":
            raise Blocked("Use Node 24 and npm as in nabu-web CI.")
        if "pi" in tools:
            expected = re.search(r"^PI_VERSION=(\S+)", (self.core / "deploy/versions.env").read_text(), re.M)
            if not expected or expected[1] != tools["pi"]:
                raise Blocked("Install the Pi version pinned by nabu-core/deploy/versions.env.")
        built = self.web_suite(full)
        captured = False
        if "queue" in cases or "dictation" in cases:
            captured = self.core_suite(cases, full, "pi" in tools)
        for case in cases:
            if not built or (case == "queue" and full and not captured):
                self.steps.append({"name": "browser." + case, "status": "blocked",
                                   "reason": "Missing build or capture. No substitute fixtures in verify."})
            else:
                self.browser(case, captured and case == "queue")
        return outcome(self.steps)


def outcome(steps):
    if any(s["status"] == "failed" for s in steps):
        return "failed"
    if not steps or any(s["status"] != "passed" for s in steps):
        return "blocked"
    return "passed"
