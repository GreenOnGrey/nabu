---
name: nabu-task
description: Deliver a Nabu fix, feature or refactor across repositories, from a goal or resumed task through implementation, independent checks, review and linked PR drafts.
---

Use the checkout containing `dev` as the working directory. Read AGENTS.md and docs/development.md, then docs/workflow.md for the plan format and evidence rules.

1. For an existing task run `./dev resume NAME --json`. Use its available steps, journal, outstanding questions, versions and risks. If a tracked base moved, use `./dev refresh NAME --as NEW`, inspect the merge and repeat the baseline. Keep the old task.
2. Use nabu-explore to locate relevant requirements and components. Create a task with the right kind and optional components before editing. Use nabu-propose for behavior or contract changes. Use nabu-plan to order steps, establish observations and record decisions. Resolve material ambiguities before dependent work.
3. Use **nabu-implement** to reproduce the defect or absent behavior, write regression tests, implement the product changes in the printed copies and iterate until the fast checks pass. Never skip implementation just because a plan exists.
4. Use nabu-verify on the combined tree. Resolve failures and gaps with nabu-implement. Use nabu-review for three independent reviews. Any edit requires fresh verification and new verdicts.
5. Present the linked component drafts with pinned bases, changed contracts, evidence, remaining manual work and risks. Keep private excerpts and task files local. Respect each repository's commit and publishing rules. Drafting a PR confers no authority to publish, tag, deploy or merge.
