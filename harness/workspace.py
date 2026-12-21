"""Create local task branches and materialize the exact bytes under review."""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from .cases import CASES, plan, reference, spec_inputs

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".nabu-dev"
REPOS = ("nabu-core", "nabu-web")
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


def create(task, workspace, case, goal, refs, pilot=False):
    # Local clones isolate refs, indexes, objects and working files. Never copy
    # a developer's uncommitted changes or operate on a configured remote.
    bases = {}
    for repo in REPOS:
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
            if pilot:
                if sha != PILOT[repo]:
                    raise Blocked(f"The pilot patch requires {PILOT[repo]}.")
                if repo == "nabu-core":
                    git(dest, "apply", "--unidiff-zero", str(FIXTURES / "relay.patch"))
                else:
                    git(dest, "apply", str(FIXTURES / "catalog.patch"))
        manifest = {"schema": 1, "goal": goal, "case": case, "bases": bases,
                    "workspace": str(workspace), "pilot": pilot}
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
            not isinstance(data.get("bases"), dict) or set(data["bases"]) != set(REPOS) or
            not all(isinstance(s, str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", s)
                    for s in data["bases"].values())):
        raise Blocked("Unknown task format. Start a new task.")
    return data


def policy_id():
    files = [ROOT / "dev", ROOT / "AGENTS.md"]
    files += sorted(p for p in (ROOT / "harness").rglob("*")
                    if p.is_file() and "__pycache__" not in p.parts)
    return digest({str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in files})


def check_file(path, name, content):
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
        if baseline:
            staged("checkout-index", "--all")
        else:
            copy_working_tree(repo, dest)
            staged("add", "--all", "--force", "--", ".")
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
        if built and root.name == "nabu-web" and here == root:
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
    for name in REPOS:
        if patch is not None:
            patch.write(f"### {name}\n".encode())
        repos[name] = snapshot(task / name, manifest["bases"][name], directory / name,
                               baseline, patch)
    inputs = {"task": manifest, "repos": repos, "policy": policy_id(), "tools": tools}
    if baseline and manifest["case"] != "all":
        # Select checks from the current diff, but run them on the pinned bytes.
        # The baseline identity depends on coverage, never on candidate bytes.
        with tempfile.TemporaryDirectory() as work:
            candidate = {name: snapshot(task / name, manifest["bases"][name], Path(work) / name)
                         for name in REPOS}
        cases = plan({**inputs, "repos": candidate})
    else:
        cases = plan(inputs)
    inputs["cases"] = cases
    inputs["references"] = {case: reference(case) for case in cases}
    inputs["requirements"] = spec_inputs(manifest, cases)
    return {**inputs, "id": digest(inputs)}
