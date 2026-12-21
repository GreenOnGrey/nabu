---
name: nabu-verify
description: Independently verify a Nabu change against its original bases, requirements, behavior examples, component CI, API and database integration and mockups.
---

From the checkout containing dev, inspect `./dev resume NAME --json`, docs/workflow.md, the component instructions and `./dev diff NAME`. Read the original tests and policy before relying on modified ones.

- Run `./dev verify NAME --baseline` then `./dev verify NAME` with identical flags, adding `--pi` for Pi contracts. Use explicit retry reasons. Stop on changed inputs, stale bases or missing dependencies. A blocked assertion provides no reproduction.
- Check every criterion against actual commands, observed values and pinned revisions. Verify expected red-to-green behavior, removed scenarios, links, named tests, skips and weaker assertions. Inspect independent API and database effects as well as browser output. Check version pins and component CI separately.
- For UI changes compare desktop and phone, themes and relevant states to the approved mockups. Use the pinned image workflow when available. Record specific differences and remaining manual work. Only record verdicts for checks personally observed.
- Return the run and snapshot, gaps, manual checks and risks. Route failures to nabu-implement, then rerun the pair as needed. Passing automation alone cannot approve a PR.
