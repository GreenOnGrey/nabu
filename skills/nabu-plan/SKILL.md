---
name: nabu-plan
description: Turn a Nabu goal into an executable plan with ordered dependencies, acceptance criteria, reusable probes and resumable decisions.
---

Read docs/workflow.md for the exact JSON schema. Use the existing task or `./dev start NAME --kind fix|feature|refactor --goal "..."` with each needed `--include`. Preserve an existing plan and progress unless replanning is intentional.

- Specify stable IDs, dependencies in topological order, qualified FTR references and observable outcomes. Include a distinct implementation step with code, tests and integration work between reproduction and verification.
- Match criteria to built-in browser scenarios, independent task probes or explicitly manual evidence. Never assign a built-in scenario to unrelated behavior. New features need an independent failing example. Keep the same probe for old and proposed revisions.
- Save using `./dev plan NAME --file FILE`. Record decisions and open questions using `./dev progress`. Review `./dev resume NAME --json` for available work. If the task is end-to-end, invoke nabu-implement now.
