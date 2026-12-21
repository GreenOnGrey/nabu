# AGENTS.md — nabu

Guide for coding agents and developers working in this repository.

## Developing Nabu

Read [the development guide](docs/development.md) before the first task. Run commands here.
For multi-step changes follow [the workflow](docs/workflow.md). Use `nabu-task` to coordinate
exploration, proposal, plan, implementation, verification and independent review.
Use `./dev resume <task>` for existing work or `./dev start <task> --case <audit|queue|dictation|all>`
for a new local task. Edit only the printed copies. Read each component's `AGENTS.md` before editing it.
Keep the goal and expected behavior explicit. Reproduce the baseline with `./dev check <task> --baseline`.
Use `./dev context <task>` for local requirement text, related QA and coverage limits. Keep excerpts private.
If edits widen coverage, repeat the baseline in the same mode before comparing results.

Iterate with `./dev check <task>`. Run `./dev verify <task>` and inspect `./dev diff <task>` for review.
Report skipped and blocked checks. Local results apply only to the named cases and the recorded snapshot.
Follow the affected components' own CI and release rules. A passing run grants no publishing authority.

## Workspace

Nabu is four repositories checked out side by side: `nabu-core` (Go backend), `nabu-web` (SPA),
`nabu` (public docs, the development harness and the reusable deploy workflow) and `nabu-asr` (speech recognition
service: Whisper and GigaAM, live and batch lanes). As with Hammurapi, the charts
`nabu-core`/`nabu-web`/`nabu-asr` and the deploy script `bin/nabu-deploy` live in `installer`, the
repository of the stand. The specification is `hammurapi-specs/specs/NAB/CMN/FTR.NAB.CMN-0001/`.

- Deviations from a spec are written into the spec (version bump, "Принятые решения").
- Do not commit, tag or push unless asked.
- English for code, comments, docs, CI, scripts, logs, test names, and the messages and tool descriptions that services return. Russian stays in test data that exercises Russian text and the specifications in `hammurapi-specs`.

## Contents

```text
README.md, nabu.jpg      overview with the banner
dev, harness/, tests/    local development CLI, acceptance probes and self-tests
docs/                    deployment, configuration (every variable of nabu-core), connecting Hammurapi
.github/workflows/deploy-component.yml   reusable deploy called by nabu-core, nabu-web and nabu-asr releases
.github/workflows/checks.yml             harness tests, actionlint and the payload of the deploy
.github/actionlint.yaml                  checks of the deploy are called through check (SC2317/SC2329)
```

A tag of this repository does not touch the machine: it is only a version of `deploy-component.yml`.
Every change that adds a setting or behaviour visible to operators updates `docs/`
(configuration.md lists every environment variable).

## Checks before a commit

A change is ready when every job of `.github/workflows/checks.yml` passes locally at the versions the workflow pins, plus the
matching lines below. Read the workflow for the exact commands. Install a missing tool outside the repository
at the pinned version. Name any job you could not run in your report, with the reason.

- `deploy-component.yml`: its post-deploy checks describe the charts of `installer`; compare them with the routes of the chart version being released, and tag this repository before bumping `DEPLOY_WORKFLOW_REF`.
- Always, after the checks pass: run the `code-review` skill on the diff to be committed. Fix each finding, or name it in your report with the reason it stays. Ask the user when you doubt a finding.

## Rules

- Configuration and secrets reach the machine as one JSON on the stdin of SSH, built by `jq` from
  `$ENV` — never in arguments, files or logs. `checks.yml` compiles the payload; keep it passing.
- The workflow runs `/opt/installer/current/bin/nabu-deploy`; the chart version is the
  `CHART_VERSION` of the caller (a release of `installer`).
- The workflow is YAML: edit it by hand; do not run generic formatters. `actionlint` must pass with
  shellcheck 0.9 (the runner) and newer; pin actions by SHA.
- Public hosts are `nabu.<domain>` and `nabu-api.<domain>`; they are in `PUBLIC_EXTRA_HOSTS` of the
  stand certificate (`installer`).

## Releases

Charts or `nabu-deploy` changed → tag `installer`. The workflow changed → tag this repository.
Then bump `DEPLOY_WORKFLOW_REF` and `CHART_VERSION` in `nabu-core`, `nabu-web` and `nabu-asr`
(`deploy/sync-ref.sh`) and tag core, web and asr.

## Commits and pull requests

Every commit and every pull request is written in English. The subject of a commit starts with the feature id,
for example `FTR.NAB.MEM-0003: hide the chart table button by default`; a change of several features names the
primary one in the subject and the rest in the body.
