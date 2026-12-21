"""Public entry points for the behaviors this pilot can independently observe."""
import hashlib
import re
from fnmatch import fnmatchcase
from pathlib import Path

CASES = {
    "audit": {
        "feature": "CMN/FTR.NAB.CMN-0001",
        "focus": "AUD-12",
        "checks": ["nabu-web/src/lib/format.test.ts", "harness/probes/browser.mjs (audit)"],
        "limit": "Synthetic audit row and two profiles. Other audit actions need separate checks.",
        "expect": "AUD-12. For 10:42 UTC the two profiles show 15:42 and 13:42.",
        "read": ["nabu-web/src/pages/admin/Audit.tsx", "nabu-web/src/lib/format.ts"],
        "paths": ["nabu-web/src/pages/admin/Audit.tsx", "nabu-web/src/lib/format.*"],
    },
    "queue": {
        "feature": "CHAT/FTR.NAB.CHAT-0004",
        "focus": "QUE-10",
        "checks": ["nabu-web/src/chat/chat0004.test.tsx", "nabu-core/internal/itest/queue_test.go",
                   "harness/probes/queue_test.go", "harness/probes/browser.mjs (queue)"],
        "limit": "Foreign cancellation is a regression case. The deployed QUE-17 flow remains unverified.",
        "expect": "QUE-07/08/10. Cancel A, start B and ignore a foreign cancellation of C.",
        "read": ["nabu-core/internal/chat/api.go", "nabu-core/internal/itest/queue_test.go",
                 "nabu-core/internal/platform/events/sse.go", "nabu-web/src/chat/adapter.tsx"],
        "paths": ["nabu-web/src/chat/adapter.tsx", "nabu-web/src/lib/sse.*",
                  "nabu-core/internal/chat/*", "nabu-core/internal/engine/*",
                  "nabu-core/internal/platform/events/*"],
    },
    "dictation": {
        "feature": "CHAT/FTR.NAB.CHAT-0007",
        "focus": "STR-06",
        "tech": "4",
        "checks": ["nabu-web/src/chat/dictation.test.ts", "nabu-core/internal/chat/voice_stream_test.go",
                   "harness/probes/browser.mjs (dictation)"],
        "limit": "The proxy uses a fake recognizer. Speech quality and deployed origins need separate checks.",
        "expect": "Tech section 4 and STR-06. Route the voice stream to the API or fall back to the site.",
        "read": ["nabu-web/src/chat/dictation.ts", "nabu-web/src/api/base.ts",
                 "nabu-web/src/chat/adapter.tsx", "nabu-core/internal/chat/voice_stream_test.go"],
        "paths": ["nabu-web/src/chat/dictation.*", "nabu-web/src/chat/adapter.tsx",
                  "nabu-core/internal/chat/voice*", "nabu-core/internal/chat/routes*",
                  "nabu-core/internal/platform/asr/*"],
    },
}


def plan(snapshot):
    requested = snapshot["task"]["case"]
    if requested != "all" and requested not in CASES:
        raise ValueError(f"Unknown scenario {requested}.")
    selected = set(CASES) if requested == "all" else {requested}
    selected.update(r["check"] for r in snapshot.get("acceptance", {}).get("criteria", [])
                    if r["check"] in CASES)
    if "pi" in snapshot.get("tools", {}):
        selected.add("queue")
    for repo, info in snapshot["repos"].items():
        for path in info["changes"]:
            matches = {name for name, spec in CASES.items()
                       if any(fnmatchcase(f"{repo}/{path}", rule) for rule in spec["paths"])}
            selected.update(matches or CASES)
    return sorted(selected)


def spec_root(task):
    return Path(task.get("specWorkspace", task["workspace"])) / "hammurapi-specs/specs/NAB"


def reference(case):
    spec = CASES[case]
    return Path(spec["feature"]).name + "/" + spec["focus"]


def search(root, query, limit=5):
    """Rank title and product matches. Never silently resolve ambiguous terms."""
    words = set(re.findall(r"[a-zа-яё0-9]+", query.lower()))
    terms = {w[:6] for w in words if len(w) >= 4}
    hints = {"queue": ("очеред", "отмен", "queue", "queued"),
             "audit": ("аудит", "audit", "timezone"),
             "dictation": ("диктов", "dictat", "voice")}
    scores = []
    for path in sorted(root.glob("*/FTR.*/product/spec.md")):
        if path.is_symlink() or path.resolve() != path.absolute():
            continue
        doc = path.read_text()
        key = path.parents[1].name
        title = next((line[2:] for line in doc.splitlines() if line.startswith("# ")), key)
        case = next((k for k in CASES if key == Path(CASES[k]["feature"]).name), None)
        score = sum(5 if t in title.lower() else int(t in doc.lower()) for t in terms)
        if key.lower() in query.lower():
            score += 100
        if case and any(t in query.lower() for t in hints[case]):
            score += 10
        if score:
            scores.append({"feature": key, "title": title, "case": case, "score": score,
                           "path": str(path)})
    return sorted(scores, key=lambda row: -row["score"])[:limit]


def spec_inputs(task, cases):
    """Keep local source material private. Only paths and hashes enter local state."""
    root = spec_root(task)
    result = {}
    for case in cases:
        folder = root / CASES[case]["feature"]
        files = sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink())
        result[case] = {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in files}
    return result
