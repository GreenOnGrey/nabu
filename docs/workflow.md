# From a goal to linked Nabu changes

Start in the checkout containing `dev`. Read [development.md](development.md) for the product
toolchain, coverage limits and local-only trust model. The same CLI works with either agent
or with a developer. Always inspect scripts and proposed dependencies before running them.
Disposable directories isolate files and Git state. They provide no execution sandbox.
Keep goals, probes, logs and notes free of secrets. Never publish task directories.

## Skills and sequence

Preview links with `python3 -B scripts/install_skills.py --shared ../hammurapi-specs/agent/skills`.
Repeat with `--apply` to expose the seven project skills plus the existing `grilling` and
`code-review` skills in ~/.codex/skills and ~/.claude/skills. Omit `--shared` to install only
Nabu skills. Conflicting paths are preserved. Start a new session to reload skills and keep
the source checkouts in place.

`nabu-task` coordinates the following skills. Each can also be used independently.

1. `nabu-explore` locates requirements, code and tests. Use `./dev find "cancel queued message"`.
   Results are ranked lexical matches. Confirm the feature and local identifier together.
2. `nabu-propose` resolves open questions, then edits affected product, design, arch, tech
   and QA documents in the isolated spec clone. Use `grilling` for a requested design interview.
3. `nabu-plan` records ordered steps and measurable outcomes.
4. `nabu-implement` reproduces the problem, writes regression tests and production code
   across the affected repositories and iterates with `check`.
5. `nabu-verify` compares pinned and proposed inputs, independent probes, component checks
   and mockups. A failure goes back to implementation.
6. `nabu-review` runs the two `code-review` reviewers alongside a third test reviewer.
   Resolve findings, verify the changed snapshot and repeat all three reviews. Prepare one
   draft per repository and link the exact heads and bases. Each repository keeps its own
   CI, publishing and release rules.

## Tools and task boundaries

If `hammurapi-specs` is present, start clones its local HEAD too. Build a trusted context
reader with `context -index` and a separate lint executable at the trusted CI tag. For
the v2.3.0 pin use these commands from this repository.

```sh
mkdir -p .nabu-dev/.tools
go -C ../speclint build -o "$PWD/.nabu-dev/.tools/speclint" ./cmd/speclint
src=$(mktemp -d)
git -C ../speclint archive v2.3.0 | tar -x -C "$src"
go -C "$src" build -o "$PWD/.nabu-dev/.tools/speclint-2.3.0" ./cmd/speclint
```

`verify` reads the pinned workflow, checks the installed contract version and uses the
original lint baseline. It blocks changes to those policy files. The context index
reports added, changed and removed requirement and QA IDs, changed links, affected
documents and related features. Inspect both versions locally with `./dev diff NAME`.
Use `./dev context NAME --focus FTR.NAB.CHAT-0004/R3` for the local excerpts and source
locations of a built-in or declared key. Public summaries should contain only identifiers
and hashes. An explicit `--no-specs` is available for code-only tasks without references.
A feature requires an isolated specification checkout.

```sh
./dev start fix-queue --kind fix --case queue --goal "Cancel a queued message"
./dev plan fix-queue --file /path/to/plan.json
./dev progress fix-queue --question "Which actor can cancel?"
./dev progress fix-queue --decision "Use the existing actor rules"
./dev progress fix-queue --resolve "Which actor can cancel?"
./dev resume fix-queue --json
```

Default kind is `refactor`. Add `--plan FILE` at creation or replace the plan later,
resetting step completion. Each dependency names an earlier step. Keep task files
under `.nabu-dev/NAME` and use the CLI to record changes. Example plan for a fix
whose original revision fails the queue probe follows.

```json
{
  "steps": [
    {"id":"reproduce","description":"Observe the incorrect cancellation."},
    {"id":"implement","description":"Test and repair the queue transition.","after":["reproduce"]},
    {"id":"verify","description":"Verify events and rendered state.","after":["implement"]}
  ],
  "references": ["FTR.NAB.CHAT-0004/QUE-10"],
  "criteria": [
    {"id":"cancel","description":"Preserve foreign queue entries.","check":"queue","failure":"isolated","reference":"FTR.NAB.CHAT-0004/QUE-10"},
    {"id":"stand","description":"Check the deployed cancellation flow separately.","check":"manual"}
  ],
  "decisions": [],
  "questions": []
}
```

Use `./dev progress NAME --done ID` after each finished step. Resume shows the next
available step, open questions, risks and results. The JSON includes the journal.
When an original tracked HEAD moves, `./dev refresh NAME --as NEW` reapplies changes
with Git three-way merging in a fresh task. The original task survives conflicts.
Review the combined diff and repeat the plan, baseline and verification. Explicitly
pinned refs stay pinned. Only committed changes in the original clones are tracked.

## Acceptance and evidence

Use `audit`, `queue` or `dictation` for matching scenarios. To reproduce a known defect,
set `failure` to its exact [assertion name](../harness/workflow.py). A page error or
an unrelated failing assertion cannot reproduce it. For each additional example,
set `check` to `probe` and create `.nabu-dev/NAME/acceptance/ID.py`. The trusted external
example runs with Python `-I -B` from the disposable web root after the regular suites.
Use `../nabu-core` and the other exported siblings for cross-service checks. Print one
JSON object and exit zero for a completed observation, including an observed failure.

```json
{"id":"cancel","status":"failed","observation":"One foreign queue entry disappeared."}
```

A crash, malformed output, mismatched ID or missing example blocks that check. Use
`passed` for an observed success. Check infrastructure prerequisites before reporting
a product failure. A fix needs a reproduced failure, and a feature needs an external
probe. Every such probe for a fix or feature must fail on the baseline and pass on
the candidate. Use built-in checks or manual criteria for unchanged behavior.
A refactor can keep both sides green. Checks compare named executions and surface
changed test or policy files for the coverage reviewer. Inspect assertion semantics
even when all test names remain present.

```sh
./dev check NAME --baseline
./dev check NAME
./dev verify NAME --pi --baseline
./dev verify NAME --pi
./dev review NAME --json
```

Omit `--pi` on both sides when Pi contracts are outside scope. Use `--online` for missing
dependencies. Repeat both runs after changed checks, policy, coverage, spec inputs or
tools. Use `--retry-reason "..."` to preserve context in history. Reports are local
records. A changed or interrupted run invalidates its approvals. The tool does not
authenticate reviewers or protect records from an operator rewriting all local state.

Place approved reference PNGs in `.nabu-dev/NAME/visual/` using the original web
screen names, for example `admin-catalog-tools-phone-dark.png`. Verification uses
the base Playwright fixtures at 1280 and 390 px and compares selected shots against
the references at zero threshold. Inspect the local HTML report. Compare intentional
changes with design mockups and check readability, focus and overflow manually.
An unchanged screenshot can still contain an existing defect.

Reviewers inspect the same run and snapshot. Record each actual decision separately.

```sh
./dev review NAME --axis coverage --verdict pass --snapshot HASH --run TIME --note "Compared assertions and verified the negative control"
```

Use `standards`, `spec`, `coverage`, `manual.ID`, `manual.visual` or `manual.test-policy`
for an explicit check of changed assertions or CI rules. A `changes` verdict
holds the task for corrections. A passing verify still needs a matching baseline,
completed steps, resolved questions, acceptance criteria and all manual and review
verdicts before `ready_for_pr`. Nothing is published automatically.

## Optional components and CI

Repeat `--include` at start for `ui-kit`, `nabu-asr`, `installer`, `nabu-plugin-dashboards`
or `nabu-plugin-memory`. Full verification runs web lint, tests and build, plugin Go
tests and compilation, ASR Ruff and fake-engine pytest contracts (use a Python 3.12+
environment with ASR dev dependencies), and installer manifest rendering (requires
`--online`, Bash 4+, Helm, kubeconform, GNU sed and coreutils, jq and yq). Prefer a
Linux runner matching installer CI for manifest checks. The harness excludes tracked npm
dependencies of the memory plugin and reinstalls from the lock. Separate package builds use their
own locks. To verify integration with unpublished package edits, add an explicit
combined acceptance probe. The runner does not inherit `TEST_DATABASE_URL`. The ordinary
plugin suites can therefore report skipped database cases. Before approving a plugin,
repeat its CI `go test -count=1 -race ./...` with a disposable Postgres service on
loopback, including pgvector for memory. Record skipped tests, the result and the exact
revisions. Model quality, live integrations, image scans and releases remain separate
component checks.

The paired Actions workflow accepts reviewed full Git SHAs, checks out public web
and core without persisted credentials and verifies their combination. Dispatch it
from a trusted harness ref only. It has no private spec checkout or local task evidence.
CI also runs offline workflow tests for every harness pull request.

## Optional paired study

`python3 -B scripts/pilot.py manifest.json` prints a 48-run B/D schedule for the
existing Hammurapi documents and isolated OpenSpec copies with identical checks,
two repeats and alternating order. No model is started. Keep the manifest private.
Freeze `model`, `budget`, `reviewPolicy`, `curator` and `tasks` before running. Supply
three distinct cases for each area (`web`, `backend`, `contracts`, `risk`) with at least
two `noChange` cases overall. Each task has `id`, `area`, `noChange`, a SHA-256 `inputs`
digest of its frozen materials and independent `controls` of `good=passed`,
`bad=detected` and `base=verified`. Exclude calibration cases and future commits.

Use a new private session for each row and identical budgets and independent exams.
Append boolean `ready`, `accepted`, `critical` and `linksPreserved` outcomes to each
row and measured `cost`, `minutes`, `humanMinutes`, `inputTokens`, `cachedTokens` and
`outputTokens` where available. Run with `--results results.json` to score the complete
array. Missing measurements stay unknown. Report adoption and migration costs separately.
