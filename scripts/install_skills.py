"""Expose shared project skills to Codex and Claude Code without replacing other skills."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def install(home, shared, apply):
    sources = sorted((ROOT / "skills").glob("nabu-*"))
    if shared:
        sources.extend(shared / key for key in ("code-review", "grilling"))
    links = []
    for source in sources:
        if not (source / "SKILL.md").is_file():
            raise ValueError(f"Missing skill in {source}")
        for client in (".codex", ".claude"):
            target = home / client / "skills" / source.name
            if target.is_symlink() and target.resolve() == source.resolve():
                continue
            if target.exists() or target.is_symlink():
                raise ValueError(f"Preserving existing {target}. Resolve the conflict first.")
            links.append((source, target))
    for source, target in links:
        print(target, "->", source)
        if apply:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(source.resolve(), target_is_directory=True)
    return len(links)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shared", type=Path, help="hammurapi-specs/agent/skills directory")
    parser.add_argument("--apply", action="store_true", help="create the listed links")
    args = parser.parse_args()
    try:
        count = install(Path.home(), args.shared, args.apply)
        print(count, "links created" if args.apply else "links proposed")
    except (OSError, ValueError) as error:
        parser.error(str(error))
