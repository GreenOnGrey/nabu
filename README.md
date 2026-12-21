<p align="center">
  <img src="nabu.jpg" alt="Nabu — Building AI future together" width="100%">
</p>

# Nabu

**Nabu is an on-premises platform of AI agents for a company: every employee gets a personal agent
with memory, a workspace and the company's tools, reachable from the web, Telegram and the company's
own products; teams get service agents that other systems call through an API.**

A personal agent keeps one main conversation and topics, remembers facts about its user, works with
files in a personal sandbox, runs scheduled tasks and uses connections from the company catalog
(MCP servers, skills) with the user's own credentials. Service agents run on behalf of products such
as [Hammurapi](../hammurapi): a product starts a run, Nabu executes it with the product's tools and
streams the events back. Administrators choose the models, the harness, the catalog and the clients,
and see usage and an audit trail of every tool call.

This repository holds the **documentation, development harness and reusable deploy workflow**.
The product code lives in three sibling repositories.

| Repository | What it is |
| --- | --- |
| [`nabu-core`](../nabu-core) | Backend: one Go binary with the modes `api`, `worker`, `agent`, `relay`, `sandbox`, `migrate`, `cleaner`; the release image carries the Pi agent |
| [`nabu-web`](../nabu-web) | Frontend: React single-page app (chat, memory, space, tasks, connections, administration) |
| [`nabu-asr`](../nabu-asr) | Speech recognition: one image for the live lane (voice input, dictation) and the batch lane (meetings), Whisper and GigaAM |
| `nabu` (this one) | Docs, local development harness and the reusable deploy workflow (`deploy-component.yml`) |

As for Hammurapi, the charts `nabu-core`, `nabu-web`, `nabu-asr` and the deploy script `bin/nabu-deploy`
live in `installer`, the repository of the stand.

The specifications are `FTR.NAB.CMN-0001` and `FTR.NAB.CMN-0002` (channels and accounts) in
[`hammurapi-specs`](../hammurapi-specs/specs/NAB/CMN).

## Developing Nabu

Start with [the local development guide](docs/development.md). The `./dev` command creates a pair of
isolated branches for a change, runs checks against a snapshot and shows the results to the next
developer or coding agent. With [the local reader](docs/development.md#read-local-requirements),
`./dev context` shows requirements and related QA alongside the selected checks.
See [the pilot results](docs/harness-evaluation.md) for what it detects.

## Features

- **Personal agent** — a name and a tone chosen by the user, a model from the allowed list, a main
  conversation shared by all channels and topic conversations; voice input.
- **Memory** — facts the agent saves and the user can read, edit and delete; they shape every answer.
- **Space** — a personal sandbox pod with the user's files, synchronized with object storage; the agent
  reads, writes and runs commands there.
- **Tasks** — one-off and recurring tasks of the personal agent; the result lands in the main conversation.
- **Connections** — a catalog of MCP servers and skills; personal credentials (OAuth or tokens) or
  platform ones; read-only items expose only reading tools.
- **Channels** — the web, mail (threads become topics), VK Teams, Telegram (linked by a personal
  key) and products through delegation (`Nabu-On-Behalf-Of`), for example the chat of Hammurapi;
  administrators open each channel to everybody or to chosen users.
- **Group agents** — the bot in a Telegram or VK Teams group is a separate agent of the chat with its
  own memory and space and platform connections only.
- **Accounts** — an employee who leaves is archived, not deleted: the data are kept for the retention
  and return on restoring; an API for HR systems.
- **Service agents** — agents with their own instructions, models, tools and limits, started by clients
  through `/client/v1/agents/{name}/runs`; with the sandbox of Nabu a run can take a working copy of
  the client and give back the changed files (FTR.HMR.CMN-0007).
- **Proxies of sandboxes** — named exits of sandboxes to package registries and other addresses
  through the egress gateway, given to service, personal and group agents.
- **Administration** — users, models and connections to LLMs, the harness (system prompt, tools), the
  catalog, service agents, API clients, usage and audit.

## Architecture

```text
             web (nabu.<domain>)                     Telegram, products (Hammurapi)
                    │                                              │
          ┌─────────▼──────────────────── nabu-api.<domain> ───────▼──────────┐
          │ api: site, admin, /client/v1, OAuth, JWKS ── Kafka ── worker:     │
          │      MCP proxy, built-in MCP                          turns, tasks,│
          │                                                       runs, sandbox│
          │ relay: WebSocket channel of workspaces  ◄──────────── agent: Pi   │
          └───────────────▲───────────────────────────────────────────────────┘
                          │ wss
        personal sandboxes (nabu-sandboxes)   ·   runners of service agents
```

Postgres (CloudNativePG), Kafka (Strimzi) and S3 (SeaweedFS) are those of the stand. Pi runs in the
agent operator, one process per session; tools that touch files go to the workspace through `relay`.

## Deployment

On the Hammurapi stand Nabu is deployed into the same minikube, namespaces `nabu` and
`nabu-sandboxes`, by GitHub Actions: a tag `vX.Y.Z` of `nabu-core`, `nabu-web` or `nabu-asr` builds and
signs the image and calls `deploy-component.yml` of this repository, which runs `bin/nabu-deploy` of
`installer` on the machine.
Sign-in is GitHub restricted to an organization (or any OIDC provider). See
[docs/deployment.md](docs/deployment.md) and [docs/configuration.md](docs/configuration.md).

## Documentation

- [Deployment](docs/deployment.md) — the stand, organization variables and secrets, the GitHub OAuth App, releases
- [Configuration](docs/configuration.md) — every environment variable of `nabu-core`
- [Channels and accounts](docs/channels.md) — mail, VK Teams, Telegram, group chats, archiving and restoring
- [Contexts](docs/contexts.md) — a repository of a team as a catalog item: the instruction, the skills and the files of an agent
- [The personal space](docs/space.md) — the four sections, retention, personal skills and the cleanup
- [Isolation of personal agents](docs/isolation.md) — how the data and actions of users are kept apart, and the limits
- [Connecting Hammurapi](docs/hammurapi.md) — the client, the catalog item and service agents for Hammurapi
