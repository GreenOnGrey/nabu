---
name: nabu-implement
description: Write Nabu regression tests and production code in isolated branches, reproduce a failing example, fix it and run focused checks across affected components.
---

Start with `./dev resume NAME --json`, the plan, component AGENTS.md files, `./dev context NAME` and the current diff. Edit only the printed task copies. Select the first available step.

1. Add the independent acceptance example outside candidate repositories and run `./dev check NAME --baseline`. Use verify with the same options for integration-only defects. Confirm the expected failure observation. Resolve blocked environments independently.
2. Add a focused regression test to the owning component. Implement the actual product change. Follow the call chain across web, API, core, migrations, events, plugins and ASR as applicable. Preserve backward compatibility and error paths. Run component commands and `./dev check NAME` after each coherent edit.
3. Inspect changed test assertions, skipped cases, dependencies and generated output. Keep required external checks intact. Record each finished step with `./dev progress NAME --done ID`. On widened coverage, changed specs or probes, rerun the matching baseline. Record the reason when repeating checks.
4. Continue through dependent implementation steps, then hand the combined snapshot to nabu-verify. On any review finding reproduce it, fix the root cause, add a regression test and repeat verification and review.
