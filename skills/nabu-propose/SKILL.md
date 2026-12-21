---
name: nabu-propose
description: Design Nabu behavior changes and update isolated Hammurapi requirements, architecture, technical contracts, visual designs and QA before implementation.
---

Read docs/workflow.md. Work in the task's isolated hammurapi-specs clone. If missing, start a new task with specs. Read its AGENTS.md and the instructions for each affected area.

1. Compare the requested behavior with `./dev context NAME` and its linked documents. Use `grilling` when the user requests a design interview. Independently resolve factual questions. Record unresolved product decisions with `./dev progress NAME --question "..."`.
2. Establish observable examples, invariants, negative cases and rollout effects. For a behavior change edit the affected product, design and mockups, arch, tech and QA documents together. Follow local version and decision conventions, preserve IDs and update dependent features. Record intentional removals and changed links. A fix restoring specified behavior may need only a QA update.
3. Inspect `./dev diff NAME` privately. Pin references and examples in nabu-plan. Compare the contract delta from verify, check the spec CI pin and reconcile every missing scenario before review. Include identifiers, scope and expected effects in the handoff. Keep proprietary excerpts in the isolated checkout.
