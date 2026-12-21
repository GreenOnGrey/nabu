# Developing Nabu with a coding agent

Use the same commands from a terminal, Codex or Claude Code. The harness lives here in
`nabu`. It tests a pair of local `nabu-web` and `nabu-core` clones. The deployed agent
and its permissions are unchanged.

See [the workflow](workflow.md) for installing skills, plans, independent examples,
the required spec tools when a local spec clone is present and review decisions.

## Start a change

Run from the root of this repository, with the two product repositories alongside it.
On a case-insensitive disk at the pilot revisions, start with [the worked example](#reproduce-the-pilot).

```sh
./dev start audit-timezone --case audit --goal "Display the profile time zone in the audit table"
# Optional, with the local reader installed
./dev context audit-timezone --focus FTR.NAB.CMN-0001/AUD-12
./dev check audit-timezone --baseline
# Edit .nabu-dev/audit-timezone/nabu-web or .nabu-dev/audit-timezone/nabu-core.
./dev check audit-timezone
./dev verify audit-timezone
./dev diff audit-timezone
./dev resume audit-timezone
```

`start` pins both local HEADs and creates independent `feature/<task>` branches under
`.nabu-dev/<task>/`. Each clone has its own objects and index and no remote. Uncommitted
work in the source clones stays there. Use `--workspace /path/to/parent` to select other
clones or `--web-ref` and `--core-ref` to choose local revisions. A task name can be
omitted after creation if exactly one task exists. Keep task names and goals free of secrets.

Read the component instructions before editing. `start` lists the installed tools, the most relevant source paths
and the location of the matching requirements if the sibling spec repository is available.
Apply the product's regular specification process for behavior changes. For a new behavior,
add its own observation and a failing example. This pilot covers exactly the scenarios below.

| Minimum coverage | What the agent should observe |
| --- | --- |
| `audit` | At 10:42 UTC the audit table shows 15:42 for Yekaterinburg and 13:42 for Moscow, with the browser in UTC. |
| `queue` | A cancellation removes only A. Starting B clears its queued mark. An event for a different conversation cannot remove C. Verification also checks access denial and captures the two SSE frames from Go. |
| `dictation` | The WebSocket uses the configured API on separate origins and the site on a shared origin. A generated audio stream drives the UI. Go tests check the route, frame proxying and rejection of an unrelated Origin. |
| `all` (default) | All three. A path outside the [case map](../harness/cases.py) also selects all three. |

The requested case is a lower bound. For example, an edit to `src/chat/adapter.tsx` adds
queue and dictation together. A change to a workflow, permission check, schema or another
unmapped feature still needs the checks and review specific to that change.

## Read local requirements

The optional context reader uses a trusted build of `speclint` with the `context` command.
Keep `hammurapi-specs` next to the product repositories. Use the reader on PATH or build
the sibling checkout into the ignored tools directory. The local binary takes precedence.

```sh
mkdir -p .nabu-dev/.tools
go -C ../speclint build -o "$PWD/.nabu-dev/.tools/speclint" ./cmd/speclint
./dev context audit-timezone
./dev context queue-cancel --focus FTR.NAB.CHAT-0004/QUE-10 --json
```

The last example assumes a task named `queue-cancel` that includes queue checks.
`--focus` accepts a feature key and local QA or requirement ID, including
`FTR.NAB.CHAT-0004/R3`. It changes the reading order and the selected excerpts within
that feature. Every selected case keeps its original checks. A related QA row can
describe behavior beyond the pilot. Review the coverage limits and the component CI.

`start` and `resume` show a short index when available. They still work without the reader
or the private repository. Explicit `context` returns exit 2 if a lookup is blocked.
It prints full requirements, related QA, the selected technical section for dictation,
and file locations with inclusive line ranges and versions. Keep this output local,
including JSON. It is never written to test reports. The reports record identifiers,
paths and document hashes so a later edit invalidates the run.

## Tools and first run

Use macOS or Linux, Python 3.10+ with its standard library, Git, Node 24, npm and the Go
toolchain specified by `nabu-core/go.mod`. The CLI can find an installed Node 24 under
`$NVM_DIR` or `~/.nvm`. Queue verification needs a local Docker daemon for the existing
PostgreSQL 16 integration suite. Run only trusted source trees and dependencies on the host.

Install the browser once with the version locked by the task. This example uses the task above.

```sh
cd .nabu-dev/audit-timezone/nabu-web
npm ci --ignore-scripts --no-audit --no-fund
./node_modules/.bin/playwright install chromium
cd ../../..
```

`check`, `verify` and `replay` use the npm and Go caches by default. Give them `--online`
to fetch missing packages. Docker may still need to pull `postgres:16`. The tests execute
project code on the local machine. They are unsuitable for untrusted pull requests or hosts
with sensitive credentials. Run such changes in a disposable restricted environment.

For the optional Pi contracts, install the pinned version locally or put it on PATH.
The local installation below takes precedence for `--pi` only. The tests use a fake model.

```sh
v=$(sed -n 's/^PI_VERSION=//p' .nabu-dev/audit-timezone/nabu-core/deploy/versions.env)
npm install --prefix .nabu-dev/.tools/pi --ignore-scripts --no-audit --no-fund "@earendil-works/pi-coding-agent@$v"
```

## Understand the result

- `check` runs Vitest, a Vite build, the selected browser cases and relevant Go unit
  packages. Queue events are synthetic. This is the short feedback loop.
- `verify` adds web linting and a production build. For queue or dictation it runs Go
  unit tests across all packages. Queue also runs the integration suite and a test added
  only to the exported copy. It passes the Go SSE frames to the browser. Missing capture
  blocks that check. `--pi` also selects queue, checks the pinned Pi version and requires
  the Pi suites with no skipped Go tests. Without Pi the report lists optional skips.
- `--baseline` tests the pinned commits in a separate export. Run it before the candidate
  in the same mode. If an edit widens coverage, repeat the baseline and the candidate.
  The baseline uses the current diff to select cases and the original commits to run them.
  A compatible baseline gives a per-step comparison. An existing
  failure still fails the candidate if it persists.
- `diff` prints all review patches relative to the pinned commits. The temporary Git
  index and object store include committed work, staged edits, working edits, additions,
  removals and executable bits. If a staged file was edited again, the working bytes win.
  Ignored untracked files stay out. Links and common credential files are refused.
- `resume` recomputes the identity and suggests the next step. A change to the goal, base,
  HEAD, source bytes, tracked file modes, selected requirements, CLI, probes or recorded
  tool versions invalidates a previous result. A running check takes a task lock and
  compares its inputs again on completion. It also hashes the exported source after the tests,
  excluding the generated dependency directory, web build and TypeScript build metadata.

Use `--json` on all commands except `diff` for machine output. For test runs, exit 0
means the selected checks passed, 1 means a failure, 2 means blocked and 3 means stale.
Read `mode`, `baseline` and `status` together. `resume` uses exit 4 for `untested`.
Inspect `.nabu-dev/<task>/latest.json`, `baseline.json` and `history/`. The local reports
contain file names, hashes, tools, observations and commands. `$PROBES` and `$SNAPSHOT`
in a report stand for the harness probe directory and the disposable export.

The CLI leaves out inherited database, model and deployment variables from test processes.
It uses the integration suite's disposable database. Private specification text is never
copied into the public probes. Reports are local records, with no signature or authority to
merge, tag, deploy or publish. Check the component CI, visual requirements and review policy
separately. Keep the task clones until the work has been reviewed and saved.

## Reproduce the pilot

```sh
./dev start example --pilot
# Use example instead of audit-timezone in the first-run commands above.
./dev verify example --pi --baseline --online
./dev verify example --pi --online
./dev resume example
./dev diff example
./dev replay --online
```

`--pilot` pins the two [reference commits](../harness/workspace.py) and applies
[the import rename](../harness/fixtures/catalog.patch) and
[the relay fixture](../harness/fixtures/relay.patch) only inside the new copies.
The unmodified baseline reproduces the Pi test timeout and, on a case-insensitive disk,
the catalog build failure. Run the candidate even after the expected baseline failure.

`replay` needs the original repositories with the historical commits available locally.
It uses temporary exports independent of every active task. Choose one group with
`--case audit`, `--case queue` or `--case dictation`. The queue replay needs Docker.
See [what the pilot measured](harness-evaluation.md) before interpreting a pass.

## Change the harness

Keep the entry point small. Register affected paths and expectations in
[the case map](../harness/cases.py), put independent observations in
[probes](../harness/probes/), and add known-good and known-bad inputs in
[replay](../harness/replay.py). Keep the runner and probes outside the product snapshots.
Run `python3 -B -m unittest discover -s tests -v` and `./dev replay`. The repository
workflow runs the offline self-tests. You can also dispatch [paired verification](../.github/workflows/verify-components.yml)
on two explicitly reviewed component commits.
