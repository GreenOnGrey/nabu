---
name: nabu-review
description: Review a Nabu task in parallel for code standards, specification compliance and test coverage. Record independent verdicts and repeat after fixes.
---

Read `./dev review NAME --json`, both fixed bases and current heads, `./dev diff NAME` and the component standards. Use the snapshot ID and run timestamp for every decision. Reject stale or incomplete evidence. Do not send private materials outside the authorized workspace.

Use the `code-review` skill for independent standards and spec reviewers. Launch a third independent coverage reviewer concurrently. Provide each with the same pinned local diff including untracked files, component instructions, and the relevant plan, spec paths and evidence. For an uncommitted task use the exported diff against the named bases. Reviewers work read-only, without seeing each other's findings.

- Standards reviews code quality, architecture, migrations, failure handling and repository rules.
- Spec compares each criterion with the actual implementation, linked contracts, QA, mockups and scope.
- Coverage compares old and new tests, assertions, skipped cases, missing names, independent examples and control results. Challenge whether failures are meaningful.

If parallel reviewers are unavailable, leave their decisions pending. Keep the reports separate. Record actual results with `./dev review NAME --snapshot HASH --run TIME --axis standards|spec|coverage --verdict pass|changes --note "evidence"`. Record manual checks separately, including remaining risks. Never invent approval. Route changes to nabu-implement and nabu-verify and repeat all reviews on the new run. Only prepare final linked drafts at ready_for_pr.
