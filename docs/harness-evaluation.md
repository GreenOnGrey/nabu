# What the Nabu harness caught

Local pilot on 21 December 2026. Reproduce it from the [development guide](development.md#reproduce-the-pilot).
The question was whether an independent observation could separate working code from plausible
incomplete fixes that survive the existing tests. The checks run against public component code
and synthetic data. They make no calls to a production deployment.

## Two real blockers in the development environment

The [web revision](https://github.com/GreenOnGrey/nabu-web/commit/0fd292fba48d8183c0f3484d927a070faedf586a)
and [core revision](https://github.com/GreenOnGrey/nabu-core/commit/d9be89797c48aca2b169695919b8be947a90cbce)
were the same in both runs. The candidate contains only two [example patches](../harness/fixtures).
The environment was macOS arm64 on a case-insensitive volume with Node 24.22.3, npm 11.19.1,
Go 1.27.4, Pi 1.10.0, PostgreSQL 16 and Playwright Chromium 156.0.8078.4.

| Check | Original commits | Patched copies |
| --- | --- | --- |
| Vitest | 82 passed | 82 passed |
| Web lint and build | Both failed with TS1261 | Both passed |
| Go unit suite with Pi | 312 passed | 312 passed |
| Go integration suite including the new wire probe | 87 passed, `TestRunCheckWithPi` failed | 88 passed |
| Browser cases | Blocked by the missing build | All three passed at 1280 and 390 CSS pixels |

Go counts are named passing test and subtest events from `go test -json`. The suite uses a real Pi
process with a fake model. No paid model calls are needed.

1. On a case-insensitive disk, the component import `./CatalogTools` resolved to the helper
   `catalogTools.ts`. Renaming `CatalogTools.tsx` to `CatalogToolsPanel.tsx` and updating its import
   restored the build. The component body is unchanged. The existing catalog screenshot suite
   completed 28 cases. Manual inspection of the narrow tools dialog still showed overlapping
   controls. The screenshot tests confirm rendering and do not check for this overlap.
2. The fake relay in `TestRunCheckWithPi` answered HTTP requests but lacked a row in
   `workspace_connections`. `Sandboxes.waitStart` exhausted its deadline. Registering and
   unregistering the fixture through `space.RelayStore` restored the real Pi integration test.

These patches are opt-in. Regular `check`, `verify` and `--baseline` run the selected source as is.

## Replaying known defects

`./dev replay --json` runs the [registered variants](../harness/replay.py) in disposable copies.
Each historical pair uses its own lockfile and API path. The import rename above is applied equally
to every web arm. The older dictation pair also needs the same treatment for `CommUsage.tsx`.
Every measured web variant passed lint and the production build after these adjustments.

| Variant | Existing tests passed | What distinguished the result |
| --- | --- | --- |
| Audit before the [time zone fix](https://github.com/GreenOnGrey/nabu-web/commit/78e52566a0ed757e602140d533b2b90857169d4c) | 81/81 web | Both profiles showed 10:42 |
| Audit with the helper and new test, old screen | 82/82 web | Both profiles still showed 10:42 |
| Audit fixed | 82/82 web | 15:42 and 13:42 |
| Queue unchanged | 82/82 web, 2/2 Go | A gone, B started, C still queued |
| Queue cancels the wrong ID | 82/82 web, 2/2 Go | A remained |
| Queue ignores the start | 82/82 web, 2/2 Go | B remained queued |
| Queue accepts a foreign cancellation | 82/82 web, 2/2 Go | C disappeared |
| Queue loses the initial marker | 81/82 web, 2/2 Go | Existing Vitest `QUE-10` failed |
| Core emits the conversation ID as the message ID | 2/2 Go | New Go probe rejected the ID before browser launch |
| Core emits `ID` instead of `id` | 82/82 web, 2/2 Go | Go decoded the field, the browser left A visible |
| Dictation before the [API selection fix](https://github.com/GreenOnGrey/nabu-web/commit/d02951e7aca3e5e56fc56426e0be31ff43a35722) | 85/85 web | Separate API configured, socket still opened on the site |
| Dictation with the helper and new test, old caller | 86/86 web | Same wrong host |
| Dictation fixed | 86/86 web | The socket chose the API when configured and the site otherwise |

The Go comparison here is limited to `TestChatQueue` and `TestChatQueueEdges`. Each queue
trial also runs `TestNabuQueueWire` with a disposable database. It captures the actual event
publisher inputs and serializes them through `events.Stream`. The browser consumes those
frames through a loopback SSE endpoint, with synthetic initial messages, a foreign cancellation
and a final ordering marker. This bypasses production transport and authentication. The
dictation test intercepts the WebSocket in Playwright. Separate Go tests exercise the real
proxy with a fake recognizer, including both allowed and rejected origins.

All 13 expected outcomes were reproduced. Three controls passed. Of ten deliberately selected
defective versions, one failed an existing unit test, one failed the new Go probe and eight
were identified in Chromium. A browser startup error or missing required test cannot satisfy
a negative control. The set mixes real historical failures and injected defects. It is a
calibration set. It cannot estimate a production defect rate, developer throughput or the
benefit of a particular model or specification format.

## Why these checks

Sources were checked against their original publications in the 21 November to
21 December 2026 window. Team reports describe practices. The two research papers are
preprints. Local results above are the evidence for adopting the specific Nabu checks.

- [OpenAI, 24 November](https://developers.openai.com/blog/production-monitoring-with-codex)
  describes rehearsing an operational workflow on prior incidents.
  [Anthropic, 17 December](https://claude.com/resources/articles/the-path-to-an-ai-native-sdlc-where-and-how-to-start)
  recommends building evaluations from confirmed failures and fixes. We replay a broken,
  partially repaired and repaired revision for both historical web bugs.
- [AWS and Prime Video, 8 December](https://aws.amazon.com/blogs/migration-and-modernization/agentic-validation-for-specification-driven-development-with-a-production-case-study/)
  show how validating the exact outcome exposed a wrong validation order.
  [Kiro, 17 December](https://kiro.dev/blog/validation-agent/) describes checking requirements
  independently. Here an expected failure must name the right observable at both widths.
- [SpecEngineeringBench, 24 November](https://arxiv.org/abs/2611.32973) distinguishes a test
  passing on a repaired snapshot from one that also fails on a defective snapshot. Its Python
  benchmark motivated the controls. Its numerical results do not transfer directly to Nabu.
  [Coding Agents (Don't) Adhere to Process Requirements, 8 December](https://arxiv.org/abs/2612.12229)
  motivated checking the actual files and execution results before reusing a report.
- [Meta Engineering, 7 December](https://engineering.fb.com/2026/12/07/ml-applications/from-domain-expertise-to-ai-agents-scaling-ads-inference-fleet-optimization-at-meta/)
  describes separating domain knowledge, data access and execution in another operational setting.
  In this pilot the case map, Git snapshots and test runner can be changed independently.
- [OpenSpec 2.4.0, 11 December](https://github.com/Fission-AI/OpenSpec/releases/tag/v2.4.0)
  documents shared presets and separate store checkouts. Neither the release nor our replay
  measures a migration of Nabu's requirements. We kept the existing repository boundaries
  and used optional local requirement hashes. A format comparison would need independent
  tasks and the same acceptance tests in both arms.
