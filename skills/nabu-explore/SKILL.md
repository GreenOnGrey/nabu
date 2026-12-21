---
name: nabu-explore
description: Investigate a Nabu symptom or implementation question, locate FTR requirements and trace UI, API, database or service boundaries before proposing edits.
---

Investigate read-only. Work from the checkout containing `dev`.

- Run `./dev find "goal" --json`. Compare the top matches with the actual code and the caller's language. Confirm the FTR and local requirement or QA ID together. An ambiguous score needs further investigation.
- For existing tasks run `./dev resume NAME --json` and `./dev context NAME --focus FTR.NAB.CHAT-0004/QUE-10` with the relevant declared key. Read the indicated files, linked decisions, technical sections, mockups and component instructions. Keep private text local.
- Trace a concrete example across entry point, API or events, storage, and visible output. Identify existing tests, uncovered behavior, optional repositories and release dependencies.
- Return the evidence, remaining unknowns, recommended task kind and smallest safe scope. If no change is warranted, explain why. Use nabu-propose when the requested behavior needs a decision.
