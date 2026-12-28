# Plugins

Nabu supports plugins (FTR.NAB.PLG-0001): a plugin is a separate service with its own database and UI that extends Nabu through a manifest, generic routes, MCP tools, service agents and plugin jobs.

## Repository layout

One repository per plugin, for example `nabu-plugin-memory`:

```text
cmd/plugin/          entry point: serve | migrate
internal/            plugin logic, API, MCP, jobs
migrations/          goose migrations of the plugin database
web/                 UI module (React + @green-on-grey/ui-kit)
plugin.yaml          reference manifest (GET /plugin/manifest serves it)
Dockerfile
deploy/versions.env  DEPLOY_WORKFLOW_REF, CHART_VERSION
.github/workflows/release.yml
```

## Manifest

The plugin serves `GET /plugin/manifest`:

```json
{
  "id": "dashboards",
  "name": "Dashboards",
  "version": "0.1.0",
  "apiVersion": "1",
  "ui": {
    "entry": "/plugins/dashboards/ui/remoteEntry.js",
    "uiKit": "1.31.0",
    "sections": [{ "key": "dashboards", "labelKey": "nav.dashboards", "icon": "chart" }],
    "adminSections": [{ "key": "dashboards-admin", "labelKey": "admin.dashboards.title", "icon": "chart" }],
    "chatNav": [{ "key": "dashboards", "export": "./chat-nav", "labelKey": "nav.dashboards", "before": "topics" }],
    "chatContext": [{ "key": "dashboards-context", "export": "./chat-context" }],
    "chatPage": true,
    "projectTopics": true,
    "spaceSections": [{ "key": "dashboards", "root": ".dashboards", "labelKey": "space.blocks.dashboards", "icon": "chart", "order": 40, "readOnly": true, "entryLabels": "/internal/v1/dashboards/names" }]
  },
  "mcp": { "url": "/mcp" },
  "jobKinds": [{ "kind": "dashboards.refresh", "timeoutSec": 60, "maxAttempts": 2 }],
  "lifecycle": { "userData": true }
}
```

`id` is a DNS label. `apiVersion` must have major version `1`. UI sections always use the generic host routes `/plugins/<id>` and `/admin/plugins/<id>`; absolute paths outside `/plugins/...` are rejected. `uiKit` is the minimum `@green-on-grey/ui-kit` version the plugin was built against: the host accepts it when the major matches and the host minor is not lower; a plugin may lag behind the host within one major, and patch versions are ignored.

`ui.sections` is optional for a plugin that only contributes chat navigation/context or Admin sections; a manifest must declare at least one section in `sections` or `adminSections`. The host renders plugin contributions from this manifest declaratively and does not contain plugin-specific branches.

- **`ui.chatNav`** — slots in the left navigation of Chats. Each slot names a Module Federation export (`export`, for example `./chat-nav`) and a translation key; `before: "topics"` puts it before the topics list. The slot component receives `PluginHostContext` (`navigate`, `apiFetch`, user and locale) plus `conversationId` and the current conversation's `projectId` when present, and is not loaded for a disabled plugin or a user without the grant. The export may be empty when the plugin has no access.
- **`ui.chatContext`** — slots in the chat header for the current theme/conversation. The host passes `PluginHostContext` plus `conversationId` and the conversation's `projectId` when present.
- **`ui.chatPage`** — when `true`, the plugin's user route `/plugins/<id>/*` is rendered inside the Chat section in place of the conversation. The host keeps the left chat navigation (including `chatNav`) and the commitments panel around the plugin page, marks the Chat top-bar item active, and scrolls the page with the commitments panel inside the right-side scroll container. The plugin still renders its own `./routes` component and receives `PluginHostContext`.
- **`ui.projectTopics`** — when `true`, conversations with `projectId` belong to this plugin's own navigation and are hidden from the general Topics and Archive lists while the plugin is active and granted. When the plugin is disabled or not granted, those topics are shown as ordinary topics again. The core also treats this declaration as the project-context contract: before a turn of a project topic it calls `GET /internal/v1/projects/{id}/agent-context` with a user plugin token and expects `{ projectId, name, path, mountMode, mountStatus, instructions, pinnedFacts }`; plugin MCP tool tokens carry the conversation `conv` and project `prj` claims so tools of the current topic can resolve it.
- **`ui.spaceSections`** — extra sections of the personal Space. Every section declares a stable `key`, a top-level directory `root` (starts with `.`, no slash or spaces), a `labelKey`, an optional `icon` and `order`, `readOnly`, and an optional internal `entryLabels` endpoint. The endpoint receives `POST {"ids": [...]}` with the user's plugin token and returns `{id: label}` to label top-level entries of the section. The core builds `/api/v1/space` `extraSections` and `/api/v1/space/tree?section=<key>` from this declaration, filters the section out when the plugin is disabled or not granted, and excludes its root from TTL cleanup even while the plugin is disabled. A `readOnly` section is visible and downloadable from Space but cannot be modified or deleted there.

## Host API

- Public API: `/api/v1/plugins/<id>/*` (user session and plugin grant required).
- Admin API: `/admin/api/v1/plugins/<id>/*` (administrator role required).
- UI static assets: `/plugins/<id>/ui/*`.
- Core calls the plugin with a signed JWT (`aud = nabu:plugin:<id>`, `user` claim, scope `user`, `admin`, `internal`, `service`). Plugins verify it with `/.well-known/jwks.json` of Nabu.
- Plugin calls the core internal API with `Authorization: Bearer <PLUGIN_SECRET>`: `/internal/v1/plugins/<id>/...` (jobs, user status, events, agent runs).

## UI and ui-kit (Module Federation)

The plugin UI is a Module Federation remote named `nabu_plugin_<id>` (a hyphen in the id becomes `_`), exposing `./routes` with a React component receiving `PluginHostContext` (`pluginId`, `basePath`, `pathname`, `admin`, `locale`, `theme`, `previewOffice`, `user`, `navigate`, `apiFetch`, `apiUrl`, `onEvent`). `pathname` changes when the host route changes, `previewOffice` reports whether document/spreadsheet previews are enabled on the stand, `apiUrl(path)` returns the full URL of an API path for links and downloads on another origin, and `onEvent(type, handler)` subscribes the component to a host SSE event such as `space.state` and returns an unsubscribe function. `navigate(path)` accepts an absolute host path such as `/chat/<id>` or `${basePath}/<id>`; use `basePath` to build routes inside the plugin section. A plugin that declares chat slots also exposes the corresponding modules referenced by `chatNav[].export` and `chatContext[].export`, for example `./chat-nav` and `./chat-context`. Build it with `@module-federation/vite`:

```ts
federation({
  name: "nabu_plugin_dashboards",
  filename: "remoteEntry.js",
  exposes: { "./routes": "./src/routes.tsx" },
  shared: {
    react: { singleton: true, strictVersion: false },
    "react-dom": { singleton: true, strictVersion: false },
    "react/jsx-runtime": { singleton: true, strictVersion: false },
    "react-router-dom": { singleton: true, strictVersion: false },
    "@tanstack/react-query": { singleton: true, strictVersion: false },
    i18next: { singleton: true, strictVersion: false },
    "react-i18next": { singleton: true, strictVersion: false },
    "@green-on-grey/ui-kit": { singleton: true, requiredVersion: "1.31.0" },
  },
});
```

The host provides those singletons; the manifest `ui.uiKit` is the minimum kit version. A plugin built against an older minor of the same major loads on a newer host and uses the host singleton; a different major or a plugin that requires a newer minor than the host is not loaded and the admin shows the incompatibility. In Module Federation use the range `^<uiKit>` for `@green-on-grey/ui-kit`. Static files live at `/plugins/<id>/ui/*` and `ui.entry` points to `remoteEntry.js`.

Use explicit update and cache handling for the plugin UI:

- the core registry exposes `revision` (a short hash of the manifest) in `GET /api/v1/config`; the admin can call `POST /admin/api/v1/plugins/<id>/refresh` to re-read `/plugin/manifest` of a running plugin without restarting the core or deploying an image;
- `nabu-web` loads `remoteEntry.js?v=<version>&r=<revision>` and gives each version/revision a unique Module Federation remote name; a failed load is retried once with a cache-busting parameter, and the error screen offers Retry;
- serve `remoteEntry.js`, `index.html` and `/plugin/manifest` with `Cache-Control: no-cache, no-store, must-revalidate` and hashed `/assets/*` with `public, max-age=31536000, immutable`; this prevents a new host bundle from running against a stale plugin entry. Use `@green-on-grey/ui-kit` components and tokens; do not restyle kit classes. CI of the plugin runs `ui-kit-check`. The plugin UI uses the i18next instance of the host: menu label keys (`nav.<plugin>`, `admin.<...>.title`) live in the five locales of Nabu (`nabu-web/locales/*.json`); the screen strings of a plugin travel in its own UI bundle for the same five languages (`en`, `ru`, `de`, `es`, `zh`) and are added with `i18n.addResourceBundle`.

## Agent prompt

A plugin may declare `agentPrompt` in its manifest. While the plugin is enabled and granted to the user, the core adds this instruction to the system prompt of the user's personal agent in every chat channel (web, messengers, tasks). The prompt is part of the persona hash, so a new session picks it up, and an already open session gets the active plugin prompts with the next turn; disabling the plugin or revoking the grant removes them. Keep it short and specific — tell the agent when to use the plugin's tools, for example to create a live chart card instead of a static image. The limit is 8 KiB.

## MCP tools

The plugin serves an MCP Streamable HTTP JSON-RPC endpoint at `mcp.url` (`tools/list`, `tools/call`). The core aggregates the tools of enabled plugins granted to the user; every call is checked again and written to the unified audit (`agent_kind = plugin`). Use prefixed names `mcp__<plugin>__<tool>` for new plugins; a name collision rejects the second plugin.

## Service agents

A plugin can start an allowed service agent through the internal API (`POST /internal/v1/plugins/<id>/agent-runs`) with a delegated `userId`. The core runs the agent in its pools and records the plugin as the initiator.

## Jobs

Declare kinds in `jobKinds`. Create jobs through `POST /internal/v1/plugins/<id>/jobs` with `{ kind, schedule | onceAt, payload, userId? }`. The core stores schedules/runs in `plugin_jobs` / `plugin_job_runs`, calls `POST /internal/v1/jobs/{kind}` on the plugin with `{ jobId, runId, kind, payload, userId, leaseUntil }` and expects idempotency by `runId`. Disabling a plugin pauses its jobs without deleting them.

## Data lifecycle

Disabling a plugin never deletes its data or group grants. If the plugin stores user data, set `lifecycle.userData = true` and handle `POST /internal/v1/events` with `user.archived`, `user.restored`, `user.purged`:
- archived users keep their data and their jobs are paused;
- restored users get them back;
- delete user data only on `user.purged` (or after checking `GET /internal/v1/plugins/<id>/users/{userId}/status`).

## Database and deploy

The plugin owns its PostgreSQL database and migrates it with `migrate`. The installer (`bin/nabu-deploy`) creates the role, database, secret `nabu-plugin-<id>-secrets` (`DATABASE_URL`, `PLUGIN_SECRET`) and registry entry in ConfigMap `nabu-plugins` (`PLUGINS` env of the core). The generic chart `charts/nabu-plugin` runs the service; its ports are `/healthz` and `8080`.

## Release

`deploy/versions.env` pins `DEPLOY_WORKFLOW_REF` and `CHART_VERSION`. A tag `vX.Y.Z` builds the image, runs Trivy and cosign, calls the reusable `deploy-component.yml` of the `nabu` repository with `component: nabu-plugin-<id>`, and opens a version PR in `installer` after the rollout. A failed migration stops the rollout and leaves the data intact.
