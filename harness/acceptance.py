"""Independent checks for task-specific behavior and related repositories."""
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from .checks import go_results, invoke, web_results
from .context import lookup
from .workflow import nonempty, sha
from .workspace import OPTIONAL, SPECS, STATE, Blocked, git, snapshot


def probe_result(text, identifier):
    value = json.loads(text)
    if (not isinstance(value, dict) or value.get("id") != identifier
            or value.get("status") not in ("passed", "failed")
            or not nonempty(value.get("observation")) or len(value["observation"]) > 500):
        raise Blocked("Expected a matching probe ID, status and short observation.")
    return {"id": identifier, "observation": value["observation"],
            "failed": [identifier] if value["status"] == "failed" else []}


def probes(task, runner, contract):
    for key, fingerprint in contract["probes"].items():
        name = "probe." + key
        path = task / "acceptance" / (key + ".py")
        if not fingerprint:
            runner.steps.append({"name": name, "status": "blocked", "reason": "Missing or changed probe."})
            continue
        script = runner.web.parent / (key + ".py")
        content = path.read_bytes()
        if sha(content) != fingerprint:
            raise Blocked("Probe changed while reading it.")
        script.write_bytes(content)
        runner.step(name, runner.web, [sys.executable, "-I", "-B", script],
                    lambda text: probe_result(text, key), prerequisite="Probe did not complete.")


def compute_delta(old, new):
    added = sorted(new.keys() - old.keys())
    removed = sorted(old.keys() - new.keys())
    changed = sorted(k for k in old.keys() & new.keys() if old[k] != new[k])
    return {"added": added, "removed": removed, "changed": changed,
            "links": [k for k in added + removed + changed if "/link/" in k or "/links/" in k],
            "removedScenarios": [k for k in removed if "/qa/" in k and k.count("/") == 2]}


def spec_index(root, env):
    command = [STATE / ".tools/speclint", "context", "-root", ".", "-index"]
    code, out, _ = invoke(command, root, env, 45)
    if code:
        raise Blocked("Cannot index contracts. Run speclint context -index locally for details.")
    return json.loads(out)


def specifications(task, runner, report):
    snap = report["snapshot"]
    refs = snap["acceptance"]["references"]
    if SPECS not in snap["repos"]:
        if refs:
            raise Blocked("Plan references require isolated specifications.")
        return
    root = runner.web.parent / SPECS
    info = snap["repos"][SPECS]
    policy = ".github/workflows/speclint.yml"
    baseline = "speclint-baseline.txt"
    if {policy, baseline}.intersection(info["changes"]):
        raise Blocked("Verify spec policy changes separately against the trusted revision.")
    ci = git(task / SPECS, "show", info["base"] + ":" + policy).decode()
    version = re.search(r"(?m)^\s*-\s+uses:\s+GreenOnGrey/speclint@v(\d+\.\d+\.\d+)\s*$", ci)
    if not version:
        raise Blocked("Cannot establish the spec CI pin.")
    checker = STATE / ".tools" / ("speclint-" + version[1])
    code, text, _ = invoke([checker, "version"], root, runner.env, 10)
    if code or not text.strip().endswith("contract " + version[1]):
        raise Blocked("Installed speclint does not match the spec contract pin.")
    runner.step("spec.lint", root, [checker, "spec", "-root", ".", "-baseline", baseline])
    new = spec_index(root, runner.env)
    old = new
    if info["changes"]:
        with tempfile.TemporaryDirectory() as work:
            prior = Path(work) / SPECS
            snapshot(task / SPECS, info["base"], prior, baseline=True)
            old = spec_index(prior, runner.env)
    delta = report["contractDelta"] = compute_delta(old, new)
    delta["documents"] = info["changes"]
    touched = {part for path in info["changes"] for part in path.split("/") if part.startswith("FTR.")}
    delta["related"] = sorted({k for k, v in new.items() if "/link/" in k
                               and (k.split("/")[0] in touched or v in touched)})
    if not report["baseline"]:
        known = {k.split("/")[0] + "/" + k.split("/")[-1] for k in new if k.count("/") == 2}
        missing = sorted(set(refs) - known)
        if missing:
            raise Blocked("Unknown requirement or QA key: " + ", ".join(missing))
        for key in refs:
            lookup(root, None, key)


def components(runner, snap):
    for name in sorted(set(OPTIONAL) & snap["repos"].keys()):
        root = runner.web.parent / name
        if name == "nabu-asr":
            if sys.version_info < (3, 12):
                runner.steps.append({"name": "asr.unit", "status": "blocked",
                                     "reason": "Use Python 3.12+ with the nabu-asr dev dependencies installed."})
                continue
            runner.step("asr.lint", root, ["ruff", "check", "--no-cache", "."])
            runner.step("asr.format", root, ["ruff", "format", "--no-cache", "--check", "."])
            runner.step("asr.unit", root, [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider",
                                           "-o", "addopts=", "-v"],
                        pytest_results)
        elif name == "installer":
            if runner.env.get("npm_config_offline"):
                runner.steps.append({"name": "installer.manifests", "status": "blocked",
                                     "reason": "Rendering charts requires --online."})
                continue
            if not all(shutil.which(tool, path=runner.env.get("PATH")) for tool in
                       ("helm", "kubeconform", "jq", "yq", "bash", "sha256sum")) or invoke(
                       ["bash", "-c", "((BASH_VERSINFO[0] >= 4))"], root, runner.env, 10)[0]:
                runner.steps.append({"name": "installer.manifests", "status": "blocked",
                                     "reason": "Install Helm, kubeconform, jq, yq, sha256sum and Bash 4+."})
                continue
            with tempfile.TemporaryDirectory() as tmp:
                runner.step("installer.manifests", root, ["bash", "tests/manifests.sh"], timeout=600,
                            env=dict(runner.env, HOME=tmp, OUT=tmp + "/out"))
        else:
            if name.startswith("nabu-plugin-"):
                runner.step(name + ".go", root, ["go", "test", "-mod=readonly", "-json", "-count=1", "./..."],
                            lambda text: go_results(text, set()), timeout=420)
                runner.step(name + ".compile", root, ["go", "build", "-mod=readonly", "./..."])
                root = root / "web"
            if runner.step(name + ".install", root, ["npm", "ci", "--ignore-scripts"],
                           prerequisite="Check the npm cache or retry with --online."):
                results = runner.web.parent / (name + ".json")
                runner.step(name + ".unit", root, ["npm", "test", "--", "--reporter=json",
                                                   f"--outputFile={results}"], lambda _: web_results(results))
                for command in ("lint", "build"):
                    runner.step(name + "." + command, root, ["npm", "run", command])


def pytest_results(output):
    results = re.findall(r"^(\S+::.+?) (PASSED|FAILED|SKIPPED|ERROR)\b", output, re.M)
    observed = {"tests": [key for key, status in results if status != "SKIPPED"],
                "passed": sum(status == "PASSED" for _, status in results),
                "failed": [key for key, status in results if status in {"FAILED", "ERROR"}],
                "skipped": [key for key, status in results if status == "SKIPPED"]}
    if not observed["tests"]:
        observed["blocked"] = "No ASR test evidence. Check the Python environment."
    return observed


def visual(task, runner, report):
    expected = report["snapshot"]["acceptance"]["visual"]
    if not expected:
        return
    # Use the original screenshot fixtures on both builds. Keep Playwright output
    # outside the source tree. Never serve a task on other interfaces.
    web = runner.web
    base = report["snapshot"]["repos"]["nabu-web"]["base"]
    folder = web.parent / "screens"
    folder.mkdir()
    (folder / "node_modules").symlink_to(web / "node_modules", target_is_directory=True)
    for name in ("playwright.config.ts", "e2e/mock.mjs", "e2e/screens.ts", "e2e/screens.spec.ts", "e2e/compare.mjs"):
        content = git(task / "nabu-web", "show", base + ":" + name)
        out = folder / name
        out.parent.mkdir(exist_ok=True)
        out.write_bytes(content.replace(b"0.0.0.0", b"127.0.0.1").replace(b"localhost:", b"127.0.0.1:"))
    shots = folder / "shots"
    keys = [re.split(r"-(?:phone|desktop)-(?:light|dark)\.png$", name)[0] for name in expected]
    pattern = "(?:" + "|".join(re.escape(key) for key in keys) + ") (?:light|dark)$"
    if not runner.step("visual.capture", folder, ["node_modules/.bin/playwright", "test",
                                                  "screens.spec.ts", "--grep", pattern, "--workers=2"],
                       env=dict(runner.env, DIST=str(web / "dist"), SHOTS_DIR=str(shots)), timeout=600):
        return
    chosen = folder / "chosen"
    chosen.mkdir()
    for name in expected:
        if (shots / name).is_file():
            shutil.copyfile(shots / name, chosen / name)
    dest = task / "screens" / report["started"].replace(":", "-")
    runner.step("visual.compare", folder, ["node", "e2e/compare.mjs", task / "visual", chosen, dest])
    report["screens"] = str(dest / "index.html")
