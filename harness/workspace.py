"""Create local task branches and materialize the exact bytes under review."""
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from .cases import CASES, plan, reference, spec_inputs
from . import workflow

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".nabu-dev"
REPOS = ("nabu-core", "nabu-web")
SPECS = "hammurapi-specs"
OPTIONAL = ("nabu-asr", "ui-kit", "installer", "nabu-plugin-dashboards", "nabu-plugin-memory")
PILOT = {
    "nabu-core": "d9be89797c48aca2b169695919b8be947a90cbce",
    "nabu-web": "0fd292fba48d8183c0f3484d927a070faedf586a",
}
FIXTURES = ROOT / "harness/fixtures"


class Blocked(Exception):
    """The harness cannot establish an outcome."""


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(f.name, path)


def git(repo, *args, extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(extra or {})
    result = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
         "-c", "core.excludesFile=/dev/null", *args],
        cwd=repo, env=env, capture_output=True, timeout=90,
    )
    if result.returncode:
        raise Blocked(f"{repo.name} git {args[0]} failed. {os.fsdecode(result.stderr).strip()}")
    return result.stdout


def revision(repo, ref="HEAD"):
    return git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def task_path(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", name):
        raise Blocked("Use a lowercase task name with digits or hyphens.")
    path = STATE / name
    if STATE.is_symlink() or path.is_symlink():
        raise Blocked("Refusing a symlink in the state directory.")
    return path


def create(task, workspace, case, goal, refs, pilot=False, *, include=(), specs=True, kind="refactor"):
    # Local clones isolate refs, indexes, objects and working files. Never copy
    # a developer's uncommitted changes or operate on a configured remote.
    bases = {}
    if set(include) - set(OPTIONAL) or kind not in workflow.KINDS:
        raise Blocked("Unsupported repository or task kind.")
    names = [*REPOS, *sorted(set(include))]
    if specs and (workspace / SPECS / ".git").exists():
        names.append(SPECS)
    if kind == "feature" and SPECS not in names:
        raise Blocked("New behavior requires a local specification checkout.")
    for repo in names:
        src = workspace / repo
        if not (src / ".git").exists():
            raise Blocked(f"Missing {src}. Set --workspace to the parent of both clones.")
        bases[repo] = revision(src, refs.get(repo) or "HEAD")
    task.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        for repo, sha in bases.items():
            dest = task / repo
            git(task, "clone", "--local", "--no-hardlinks", "--no-checkout", "--quiet",
                "--", str(workspace / repo), repo)
            git(dest, "switch", "--quiet", "-c", "feature/" + task.name, sha)
            git(dest, "remote", "remove", "origin")
            if pilot and repo in REPOS:
                if sha != PILOT[repo]:
                    raise Blocked(f"The pilot patch requires {PILOT[repo]}.")
                if repo == "nabu-core":
                    git(dest, "apply", "--unidiff-zero", str(FIXTURES / "relay.patch"))
                else:
                    git(dest, "apply", str(FIXTURES / "catalog.patch"))
        manifest = {"schema": 1, "goal": goal, "case": case, "bases": bases,
                    "workspace": str(workspace), "pilot": pilot, "kind": kind,
                    "tracking": [name for name in names if refs.get(name, "HEAD") == "HEAD"]}
        if SPECS in names:
            manifest["specWorkspace"] = str(task)
        elif not specs:
            manifest["noSpecs"] = True
        write_json(task / "task.json", manifest)
        return manifest
    except BaseException:
        # Only the directory this invocation created can be removed.
        shutil.rmtree(task)
        raise


def read_task(task):
    if not (task / "task.json").is_file():
        raise Blocked(f"Unknown task {task.name}. Run ./dev start {task.name} first.")
    data = json.loads((task / "task.json").read_text())
    if (not isinstance(data, dict) or data.get("schema") != 1 or
            data.get("case") not in ("all", *CASES) or not isinstance(data.get("workspace"), str) or
            not isinstance(data.get("bases"), dict) or
            not set(REPOS) <= set(data["bases"]) <= {*REPOS, SPECS, *OPTIONAL} or
            data.get("kind", "refactor") not in workflow.KINDS or
            not isinstance(data.get("tracking", []), list) or
            not all(n in data["bases"] for n in data.get("tracking", [])) or
            not all(isinstance(s, str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", s)
                    for s in data["bases"].values())):
        raise Blocked("Unknown task format. Start a new task.")
    if SPECS in data["bases"]:
        data["specWorkspace"] = str(task)
    return data


def policy_id():
    files = [ROOT / "dev", ROOT / "AGENTS.md"]
    files += sorted(p for p in (ROOT / "harness").rglob("*")
                    if p.is_file() and "__pycache__" not in p.parts)
    return digest({str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in files})


def check_file(path, name, content):
    # These tests deliberately use short, literal dummy PEM values.
    if name in {"installer/tests/unit/products.bats", "nabu-plugin-memory/internal/plugin/mask_test.go"}:
        content = content.replace(br"-----BEGIN PRIVATE KEY-----\nAAA\nBBB\n-----END PRIVATE KEY-----", b"")
        content = content.replace(br"-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----", b"")
    if (path.name in {".npmrc", ".netrc", "id_rsa", "id_ed25519"} or
            path.name.startswith(".env") or path.suffix in {".key", ".p12", ".pfx"} or
            re.search(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----", content)):
        raise Blocked(f"Sensitive path or private key in {name}.")


def copy_working_tree(repo, dest):
    if git(repo, "ls-files", "-u", "-z"):
        raise Blocked(f"Resolve the merge conflict in {repo.name}.")
    paths = git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    for raw in sorted(set(paths.split(b"\0")) - {b""}):
        name = os.fsdecode(raw)
        if repo.name == "nabu-plugin-memory" and name.startswith("web/node_modules/"):
            continue
        src = repo / name
        if src.resolve() != src or src.is_symlink() or not src.is_relative_to(repo):
            raise Blocked(f"Unsupported symlink in {repo.name}/{name}.")
        if not src.exists():  # unstaged deletion
            continue
        if not src.is_file():
            raise Blocked(f"Unsupported path in {repo.name}/{name}.")
        out = dest / name
        out.parent.mkdir(parents=True, exist_ok=True)
        content = src.read_bytes()
        check_file(src, f"{repo.name}/{name}", content)
        out.write_bytes(content)
        if src.stat().st_mode & stat.S_IXUSR:
            out.chmod(0o755)


def snapshot(repo, base, dest, baseline=False, patch=False):
    """Stage in a temporary index and object store, never in the agent's Git index."""
    if repo.is_symlink() or not (repo / ".git").exists():
        raise Blocked(f"Missing or linked repository at {repo}.")
    repo = repo.resolve()
    git_dir = git(repo, "rev-parse", "--absolute-git-dir").decode().strip()
    objects = git(repo, "rev-parse", "--path-format=absolute", "--git-path", "objects").decode().strip()
    head = base if baseline else revision(repo)
    dest.mkdir()
    with tempfile.TemporaryDirectory() as metadata:
        tmp = Path(metadata)
        (tmp / "objects").mkdir()
        env = {
            "GIT_INDEX_FILE": str(tmp / "index"),
            "GIT_OBJECT_DIRECTORY": str(tmp / "objects"),
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects,
            "GIT_WORK_TREE": str(dest),
            "GIT_DIR": git_dir,
        }

        def staged(*args):
            return git(dest, "-c", "core.autocrlf=false", *args, extra=env)

        staged("read-tree", base)
        # This plugin checks in generated npm links. Never follow or execute them.
        # Keep the original index entries for diff, and reinstall from the lock.
        vendored = repo.name == "nabu-plugin-memory"
        if vendored:
            if not baseline and git(repo, "diff", "--name-only", base, "--", "web/node_modules"):
                raise Blocked("Changes to vendored web/node_modules cannot be verified.")
            staged("rm", "-r", "--cached", "--ignore-unmatch", "--", "web/node_modules")
        if baseline:
            staged("checkout-index", "--all")
        else:
            copy_working_tree(repo, dest)
            staged("add", "--all", "--force", "--", ".")
        if vendored:
            staged("reset", "-q", base, "--", "web/node_modules")
        tree = staged("write-tree").decode().strip()
        paths = staged("diff", "--cached", "--name-only", "--no-renames", "-z", base, "--")
        if patch:
            patch.write(staged("diff", "--cached", "--no-ext-diff", "--no-textconv", "--binary", base, "--"))
    return {"base": base, "head": head, "tree": tree, "bytes": source_id(dest, baseline=baseline),
            "changes": [os.fsdecode(p) for p in paths.split(b"\0") if p]}


def source_id(root, *, baseline=False, built=False):
    """Hash actual source bytes and modes, independent of Git filters and line endings."""
    files = {}
    if not root.is_dir() or root.is_symlink():
        raise Blocked(f"Missing export for {root.name}.")
    for folder, dirs, names in os.walk(root):
        here = Path(folder)
        web = root / "web" if root.name.startswith("nabu-plugin-") else root
        if built and here == web and (root.name in {"nabu-web", "ui-kit"} or web != root):
            dirs[:] = [d for d in dirs if d not in {"node_modules", "dist"}]
            names = [name for name in names if name != "tsconfig.tsbuildinfo"]
        if any((here / d).is_symlink() for d in dirs):
            raise Blocked(f"Unsupported directory link in {root.name}.")
        for filename in names:
            path = here / filename
            if path.is_symlink() or not path.is_file():
                raise Blocked(f"Unsupported path in {root.name}.")
            name, content = str(path.relative_to(root)), path.read_bytes()
            if baseline:
                check_file(path, f"{root.name}/{name}", content)
            files[name] = (path.stat().st_mode & 0o111, hashlib.sha256(content).hexdigest())
    return digest(files)


def materialize(task, manifest, directory, tools, baseline=False, patch=None):
    repos = {}
    for name in manifest["bases"]:
        if patch is not None:
            patch.write(f"### {name}\n".encode())
        repos[name] = snapshot(task / name, manifest["bases"][name], directory / name,
                               baseline, patch)
    inputs = {"task": manifest, "repos": repos, "policy": policy_id(), "tools": tools}
    inputs["acceptance"] = workflow.contract(task)
    inputs["drift"] = {}
    for name in manifest.get("tracking", []):
        source = Path(manifest["workspace"]) / name
        sha = revision(source) if (source / ".git").exists() else "missing"
        if sha != manifest["bases"][name]:
            inputs["drift"][name] = sha
    if baseline and manifest["case"] != "all":
        # Select checks from the current diff, but run them on the pinned bytes.
        # The baseline identity depends on coverage, never on candidate bytes.
        with tempfile.TemporaryDirectory() as work:
            candidate = {name: snapshot(task / name, manifest["bases"][name], Path(work) / name)
                         for name in manifest["bases"]}
        cases = plan({**inputs, "repos": candidate})
    else:
        cases = plan(inputs)
    inputs["cases"] = cases
    inputs["references"] = {case: reference(case) for case in cases}
    inputs["requirements"] = {} if manifest.get("noSpecs") else spec_inputs(manifest, cases)
    if SPECS in repos:
        tools = STATE / ".tools"
        inputs["readers"] = {p.name: workflow.sha(p.read_bytes()) for p in tools.glob("speclint*") if p.is_file()}
        inputs["specProposal"] = source_id_from_task(task, manifest) if baseline else repos[SPECS]["bytes"]
    return {**inputs, "id": digest(inputs)}


def source_id_from_task(task, manifest):
    with tempfile.TemporaryDirectory() as tmp:
        return snapshot(task / SPECS, manifest["bases"][SPECS], Path(tmp) / SPECS)["bytes"]


def refresh(task, destination):
    """Reapply reviewed bytes on current local heads. Preserve the old task even on conflict."""
    data = read_task(task)
    refs = {k: v for k, v in data["bases"].items() if k not in data.get("tracking", [])}
    updated = create(destination, Path(data["workspace"]), data["case"], data["goal"], refs,
                     include=set(data["bases"]) & set(OPTIONAL), specs=SPECS in data["bases"],
                     kind=data.get("kind", "refactor"))
    try:
        for name, base in data["bases"].items():
            buf = io.BytesIO()
            with tempfile.TemporaryDirectory() as tmp:
                snapshot(task / name, base, Path(tmp) / name, patch=buf)
                if buf.tell():
                    patch = Path(tmp) / "changes.patch"
                    patch.write_bytes(buf.getvalue())
                    git(destination / name, "apply", "--3way", "--index", str(patch))
        if (task / "plan.json").is_file():
            write_json(destination / "plan.json", workflow.load_plan(task))
            for key, fingerprint in workflow.contract(task)["probes"].items():
                if fingerprint:
                    (destination / "acceptance").mkdir(exist_ok=True)
                    shutil.copyfile(task / "acceptance" / (key + ".py"), destination / "acceptance" / (key + ".py"))
        for name in workflow.contract(task)["visual"]:
            (destination / "visual").mkdir(exist_ok=True)
            shutil.copyfile(task / "visual" / name, destination / "visual" / name)
        return updated
    except BaseException:
        shutil.rmtree(destination)
        raise
