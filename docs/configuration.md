# Configuration

`nabu-core` is one binary; the mode is the first argument (`api`, `worker`, `agent`, `relay`,
`sandbox`, `migrate`, `cleaner`). Everything is set by environment variables. On the stand the chart
and `bin/nabu-deploy` set them; this page is the reference. Durations are Go durations with `d` for
days (`15m`, `365d`); sizes accept `KB`, `MB`, `GB`.

## URLs and listeners

| Variable | Purpose | Default |
| --- | --- | --- |
| `PUBLIC_WEB_URL` | The site (`https://nabu.<domain>`) | `http://localhost:5173` |
| `PUBLIC_API_URL` | The API (`https://nabu-api.<domain>`); also the issuer of Nabu's JWTs. The callback of MCP items is `<PUBLIC_API_URL>/api/v1/oauth/mcp/callback`; a provider that checks its redirect allowlist (VK WorkSpace) needs it there | `http://localhost:8080` |
| `INTERNAL_URL` | The internal server of `api` as the agent operator and sandboxes reach it | `http://localhost:8081` |
| `COOKIE_DOMAIN` | Domain of the session cookies shared by the site and the API | — |
| `CORS_ALLOWED_ORIGINS` | Origins allowed to call the API with cookies | — |
| `HTTP_ADDR`, `INTERNAL_ADDR`, `SERVICE_ADDR` | Public API, internal API (MCP, sandbox sync), health and metrics | `:8080`, `:8081`, `:9100` |
| `RELAY_ADDR` | Listener of `relay` | `:8085` |
| `RELAY_INTERNAL_URL` | `relay` as `agent` reaches it | `http://localhost:8085` |
| `RELAY_SANDBOX_WS_URL` | `relay` as sandboxes reach it | from `RELAY_INTERNAL_URL` |
| `EGRESS_URL` | The egress gateway as sandboxes reach it (`http://nabu-egress:3128`); empty — sandboxes get no proxies (FTR.HMR.CMN-0007) | — |
| `EGRESS_LISTEN` | Listener of `egress` | `:3128` |

## Sign-in

| Variable | Purpose | Default |
| --- | --- | --- |
| `AUTH_PROVIDER` | `github` or `oidc` | `github` |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | OAuth App; callback `<PUBLIC_API_URL>/auth/callback` | — (required for `github`) |
| `GITHUB_ALLOWED_ORG` | Only members of this organization may sign in | — |
| `GITHUB_BASE_URL`, `GITHUB_API_URL` | GitHub Enterprise | `https://github.com`, `https://api.github.com` |
| `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | OIDC provider (PKCE; a verified email is required) | — (required for `oidc`) |
| `OIDC_SCOPES`, `OIDC_PROVIDER_NAME` | Scopes and the name on the sign-in button | `openid email profile`, `Keycloak` |
| `BOOTSTRAP_ADMINS` | Emails that become global administrators on the first sign-in | — |
| `BOOTSTRAP_CLIENTS` | The first service clients, created at the start of `api` if absent, with delegation: a JSON array `[{"name": "hammurapi", "secretSha256": "<sha256 of the secret, hex>", "url": "https://hammurapi.example.com", "agents": []}]`. An existing client stays as an administrator set it. The installer sets it to connect Hammurapi | — |
| `DEFAULT_LANGUAGE`, `DEFAULT_TIMEZONE` | Defaults of new users (`en`, `ru`, `de`, `es`, `zh`) | `en`, `Europe/Moscow` |

## Secrets and storage

| Variable | Purpose | Default |
| --- | --- | --- |
| `SECRETS_KEY` | 32 bytes, base64 or hex: encrypts LLM keys and tokens, signs JWTs | — (required) |
| `DATABASE_URL` | Postgres | — (required) |
| `KAFKA_BROKERS` | Comma-separated brokers | — (required except `migrate`, `relay`, `cleaner`) |
| `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`, `S3_USE_SSL` | Object storage: attachments, spaces, session snapshots | bucket `nabu` |

## Agent

| Variable | Purpose | Default |
| --- | --- | --- |
| `AGENT_ADDR` | The agent operator as `api` and `worker` reach it | `http://localhost:8090` |
| `AGENT_SERVICE_TOKEN` | Shared token of `api`, `worker` and `agent` | — (required for `worker`, `agent`) |
| `AGENT_IDLE_TIMEOUT` | An idle session is saved to S3 and closed | `15m` |
| `TURN_TIMEOUT` | Longest turn of the agent | `30m` |
| `TURN_SILENCE_TIMEOUT` | A turn that gets no events from the agent runtime for this long ends as a failure the user may retry (FTR.NAB.CMN-0010 R10); `0` switches the watchdog off | `3m` |
| `CHAT_QUEUE_MAX` | Messages that may wait in a conversation while the agent answers (FTR.NAB.CHAT-0004); one more is refused (`queue_full`) | `10` |
| `SUBAGENTS_ENABLED` | Agents may start subagents with the tool `subagent` (FTR.NAB.CMN-0009) | `true` |
| `STALL_DETECTOR_ENABLED` | Stop turns that repeat one action with no result (`FTR.NAB.CMN-0010`) | `true` |
| `STALL_REPEAT_LIMIT` | Identical calls with an identical result in a row that stop a turn, and a run of the collector of communications (`FTR.NAB.CMN-0003`) | `5` |
| `STALL_ERROR_LIMIT` | Failed tool calls in a row that stop a turn, and a run of the collector of communications | `5` |
| `STALL_WRAPUP_TIMEOUT` | Time of the final request of a stopped turn or run | `2m` |
| `SUBAGENT_MAX_PARALLEL` | Tasks of one call of `subagent` | `4` |
| `SUBAGENT_MAX_PER_TURN` | Subagents of one turn | `8` |
| `SUBAGENT_TIMEOUT` | Longest task of a subagent (and never past the end of the turn) | `15m` |
| `SUBAGENT_RESULT_CHARS` | The result of a subagent the agent gets back; a longer one is cut | `16000` |
| `SUBAGENT_SLOT_WAIT` | How long a call waits for a free place in the pod of the agent | `1m` |
| `AGENT_SUBAGENT_ADDR` | `agent`: the loopback address where the Pi sessions of the pod start subagents; empty — no subagents | `127.0.0.1:8091` |
| `INBOUND_WORKERS` | Turns processed in parallel by one `worker` | `4` |
| `BOOTSTRAP_LLM_API_KEY`, `BOOTSTRAP_LLM_BASE_URL`, `BOOTSTRAP_LLM_TYPE` | The first LLM connection, created once when there are none | —, `https://api.deepseek.com`, `deepseek` |
| `ASR_URL` | The live lane of the speech recogniser: voice input on the site and voice messages of messengers (FTR.NAB.CHAT-0001 R19–R21, FTR.NAB.MEM-0003 R3); the stand sets it with the chart `nabu-asr`. The old `WHISPER_URL` is an alias | — (voice off) |
| `ASR_BATCH_URL` | The batch lane of the recogniser for recordings of meetings; empty — the live lane is used | `ASR_URL` |
| `TRANSCRIBE_MAX_SECONDS` | The longest voice recording; a longer one is refused (`transcription_too_long`) | `300` |
| `MEETING_MAX_BYTES`, `MEETING_MAX_MINUTES` | The largest recording of a meeting and its longest duration (FTR.NAB.MEM-0003 R1) | `500MB`, `120` |
| `MEETING_ASR_TIMEOUT`, `MEETING_ASR_POLL`, `MEETING_TRANSCRIPT_TTL` | The time limit of the job of a meeting; how often the worker asks how it is going; how long a transcript lives after a failure | `2h`, `5s`, `24h` |
| `MEETING_CONCURRENCY`, `MEETING_RETRIES` | Recordings processed at a time (equal to the batch replicas of `nabu-asr`); attempts before a recording fails | `1`, `3` |
| `MEETING_SUMMARY_CHARS` | The length of a transcript above which the summary is made in parts | `60000` |
| `GIGACHAT_CA_FILE` | A PEM file added to the trusted roots of GigaChat; the Russian Trusted Root CA is built in | — |
| `MODELS_REFRESH_CRON` | Cron of the daily refresh of the models of connections: new models are marked, gone ones too (FTR.NAB.CHAT-0001 R10) | `17 4 * * *` |

Agent pods (`worker`; `api` reads `AGENT_EXECUTOR`). The agent of every user and group agent runs
in its own pod — see [isolation.md](isolation.md):

| Variable | Meaning | Default |
| --- | --- | --- |
| `AGENT_EXECUTOR` | `k8s` — a pod per owner; `local` — every session in the operator at `AGENT_ADDR` (development) | `local` |
| `AGENT_NAMESPACE` | Namespace of agent pods | `nabu-agents` |
| `AGENT_IMAGE` | Image of an agent pod | — (required with `k8s`) |
| `AGENT_POD_CPU_REQUEST`, `AGENT_POD_CPU` | CPU request and limit of a pod | `100m`, `1` |
| `AGENT_POD_MEMORY_REQUEST`, `AGENT_POD_MEMORY` | Memory request and limit of a pod | `256Mi`, `1Gi` |
| `AGENT_POD_WORK` | Size of the working directory of a pod | `1GB` |
| `AGENT_POD_MAX_SESSIONS` | Sessions in a pod | `8` |
| `AGENT_POD_IDLE_TIMEOUT` | A pod without turns is stopped | `15m` |
| `AGENT_POD_MIN_IDLE` | An idle pod may give its place away after this time | `60s` |
| `AGENT_PODS_MAX` | Ceiling of pods; `0` — from the quota of the namespace, otherwise learned from the cluster | `0` |
| `AGENT_START_PARALLEL` | Pods starting at the same time | `10` |
| `AGENT_START_TIMEOUT` | A placed pod must become ready within this time | `60s` |
| `AGENT_SCHEDULE_TIMEOUT` | A pod the cluster cannot place for this long sets the ceiling; raise it to the time a node takes to appear when nodes scale automatically | `15s` |
| `AGENT_QUEUE_TIMEOUT` | Longest wait of a turn for a pod | `10m` |
| `AGENT_WARM_WINDOW` | Activity window of the warm reserve | `3h` |
| `AGENT_WARM_SHARE` | Share of the ceiling kept warm for the most active owners | `0.3` |
| `AGENT_WARM_MAX` | Limit of the warm reserve; `0` — none | `0` |

Agent operator only (`agent`):

| Variable | Purpose | Default |
| --- | --- | --- |
| `AGENT_LISTEN_ADDR` | Listener of the operator | `:8090` |
| `AGENT_MODE` | `pool` — runs of service agents and checks only; `owner` — the pod of one owner (set by `worker`); `all` — everything in one operator | `all` |
| `AGENT_OWNER`, `AGENT_GENERATION`, `AGENT_JWT_PUBLIC_KEY` | Set by `worker` in the pod of an owner (`AGENT_MODE=owner`): whose pod it is, the number of this start and the public key its tokens are checked with. None is a secret | — |
| `AGENT_MAX_SESSIONS`, `AGENT_MAX_RUNS` | Pi processes in total and, of them, runs of service agents | `100`, `10` |
| `AGENT_WORKDIR` | Directories of sessions | `/work` |
| `PI_BINARY`, `PI_EXTENSION_DIR` | Pi and the `nabu-workspace` extension (set in the release image) | `/usr/local/bin/pi`, `/opt/nabu/pi-extensions/nabu-workspace` |
| `PI_EXTRA_ENV` | Extra environment of Pi, space-separated `KEY=VALUE` (e.g. a proxy) | — |

## Spaces (personal sandboxes)

| Variable | Purpose | Default |
| --- | --- | --- |
| `SANDBOX_EXECUTOR` | `k8s` — a pod per user; `none` — no sandboxes | `none` |
| `SANDBOX_NAMESPACE`, `SANDBOX_IMAGE` | Namespace and image of sandbox pods | `nabu-sandboxes`, — |
| `SANDBOX_IDLE_TIMEOUT` | An idle sandbox is synced and stopped | `30m` |
| `SANDBOX_CPU`, `SANDBOX_MEMORY` | Limits of a sandbox pod | `1`, `1Gi` |
| `SPACE_QUOTA` | Size of a user's space, applied to every user at the start; the installer asks for 1–100GB (FTR.NAB.MEM-0003 R7) | `20GB` |
| `SANDBOX_EGRESS_ALLOW` | CIDRs sandboxes may connect to | — |
| `SANDBOX_EXCLUDE` | Extra patterns not synced to S3 (besides `node_modules/`, `.venv/`, `__pycache__/`, `*.tmp`) | — |
| `SANDBOX_PROFILES` | Built-in sandbox profiles, `name=image` pairs (FTR.NAB.CMN-0008): `base=ghcr.io/greenongrey/nabu-sandbox-base:<version>,documents=…`. Empty — one profile `base` with `SANDBOX_IMAGE`, without the init container | — |
| `SANDBOX_DEFAULTS` | Default profiles of `personal`, `group` and `service` agents, `target=profile` pairs; the administration overrides personal and group | `personal=base,group=base,service=base` |
| `SANDBOX_INIT_IMAGE` | Image of the init container that puts the `nabu` binary and the profile manifest into `/nabu` of a sandbox | `AGENT_IMAGE` |
| `SANDBOX_CUSTOM_IMAGES` | Lets administrators add profiles from custom images | `false` |
| `SANDBOX_IMAGE_PREFIXES` | Allowed prefixes of custom images, each ending with `/` (required with `SANDBOX_CUSTOM_IMAGES`) | — |
| `SANDBOX_PULL_SECRETS` | `imagePullSecrets` of sandboxes, probe pods and the `sandbox-prepull` DaemonSet | `ghcr-pull` |
| `SANDBOX_PROBE_TIMEOUT` | How long the check of a custom image may take, the pull included | `5m` |

## Working copies of runs (FTR.HMR.CMN-0007)

A client uploads a working copy (`PUT /client/v1/uploads/{id}`), a service agent with the sandbox of
Nabu changes it in a temporary sandbox, the client takes the changes (`GET /client/v1/runs/{id}/changes`).

| Variable | Purpose | Default |
| --- | --- | --- |
| `RUN_FILES_MAX_FILES`, `RUN_FILES_MAX_BYTES` | Limits of a working copy: files and unpacked bytes; over them — `413 workspace_too_large` | `5000`, `200MB` |
| `RUN_FILES_UPLOAD_TTL` | An upload no run took is deleted after it | `1h` |
| `RUN_FILES_KEEP` | The copy and the changes of a run are kept after it ends | `24h` |
| `RUN_CHANGES_TIMEOUT` | How long the sandbox may take to collect and upload the changes after the agent | `2m` |

## Previews of office files

FTR.NAB.CHAT-0003: documents and presentations open in the preview of the site as PDF, spreadsheets as sheets. The
stand creates the secret `nabu-docs-preview` with these variables when the service of documents is on (`MCP_DOCGEN`);
without them office files stay download tiles.

| Variable | Purpose | Default |
| --- | --- | --- |
| `PREVIEW_CONVERT_URL`, `PREVIEW_CONVERT_USER`, `PREVIEW_CONVERT_PASSWORD` | Gotenberg of `doc-convert` (LibreOffice) and its basic auth | — |
| `PREVIEW_LEGACY_URL` | The `legacy` sidecar of `doc-convert`: XLS and ODS → XLSX | — |
| `PREVIEW_DOCGEN_URL`, `PREVIEW_DOCGEN_KEY` | `docgen`: the sheets of a workbook | — |
| `PREVIEW_MAX_BYTES` | Largest file with a preview | `25MB` |
| `PREVIEW_PARALLEL` | Conversions at a time per `api` pod | `2` |

## Tasks, channels, retention

| Variable | Purpose | Default |
| --- | --- | --- |
| `TASK_TICK`, `TASK_RUN_TIMEOUT` | Scheduler tick and the longest run of a task | `15s`, `30m` |
| `TASK_MIN_INTERVAL`, `TASK_MAX_ACTIVE`, `TASK_MAX_FAILURES` | Limits of recurring tasks per user | `15m`, `20`, `3` |
| `TASK_CATCHUP_WINDOW` | After downtime only the last missed run within this window is executed | `1h` |
| `MEMORY_GRAPH_MAX_NODES` | The most linked people and topics the graph of communications returns (FTR.NAB.CMN-0003) | `150` |
| `MEMORY_GRAPH_NODE_EDGES` | The strongest links of each node the graph of communications keeps (FTR.NAB.MEM-0001 R24) | `8` |
| `MEMORY_GRAPH_MAX_EDGES` | The links the graph of communications returns in all (FTR.NAB.MEM-0001 R24) | `600` |
| `MEMORY_COMPACT_ENABLED` | The nightly compaction of the records of communications: days of a chat into weeks, weeks into months, long mail threads rewritten (FTR.NAB.MEM-0001); `false` stops it | `true` |
| `MEMORY_COMPACT_EVERY` | How often the worker looks for users in their night (00:00–06:00 of their time zone) with closed periods | `10m` |
| `MEMORY_COMPACT_CONCURRENCY` | Users compacted at a time by one worker | `4` |
| `MEMORY_COMPACT_GROUPS` | Conversations compacted in one run of a user | `20` |
| `MEMORY_COMPACT_TIMEOUT` | The time limit of a run of the compaction of a user | `20m` |
| `MEMORY_COMPACT_MAX_KEY_MESSAGES` | Key messages a compacted record keeps open in its card | `20` |
| `MEMORY_COLLECT_CONCURRENCY`, `MEMORY_BATCH_THREADS` | Runs of the collector of communications at a time; threads in a batch of one run. The administrator overrides the threads in Administration → Memory of communications, without a restart | `40`, `8` |
| `MEMORY_RUN_TIMEOUT`, `MEMORY_BACKFILL_DAYS` | The longest run of the collector, overridden in the same section; the depth of the first collection | `20m`, `30` |
| `MEMORY_HOUSEKEEPING_EVERY` | How often paused collections are checked: the access to a source is back, the monthly limit allows | `10m` |
| `MEMORY_BACKFILL_POOL_SHARE`, `MEMORY_EMBED_BATCH` | The share of concurrent runs a first collection may take; notes per request of embeddings | `0.3`, `64` |
| `MEMORY_GMAIL_OVERLAP` | How far before its cursor the adapters of mail search (Gmail, IMAP, VK WorkMail); what is already collected is told apart by message ids | `24h` |
| `MEMORY_VK_OVERLAP` | How far before its cursor the VK Teams source of VK WorkSpace reads chats; repeated messages are told apart by their ids | `1h` |
| `MEMORY_VK_CHAT_LIMIT` | Messages of one VK Teams chat a run of the collection reads, from the latest; the run result names the chats where it stopped ([memory.md](memory.md)) | `1000` |
| `MEMORY_AGENT_ADDR` | The pool of the collector agent (`agent-memory`); empty — the common pool `AGENT_ADDR` | — |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` | The first configuration of the Telegram channel: copied into the channel once, later the channel is managed in **Admin → Channels** | — |
| `TELEGRAM_API_URL` | Bot API | `https://api.telegram.org` |
| `TG_TABLE_MAX_COLS` | Tables wider than this go to Telegram as a code block | `8` |
| `KEY_PEPPER` | HMAC key of the personal Telegram keys; empty — derived from `SECRETS_KEY` | — |
| `EMAIL_REPLY_LIMIT_PER_HOUR` | Letters of the bot to one address per hour | `20` |
| `EMAIL_ATTACH_MAX` | Total size of files attached to an answer; the rest go as links | `10MB` |
| `EMAIL_INBOUND_MAX` | Total size of attachments accepted from a letter | `25MB` |
| `CONFIRMATION_TTL` | How long a held action waits for the confirmation of the user | `24h` |
| `PURGE_SCHEDULE` | Cron of the purge of archived accounts (time zone `DEFAULT_TIMEZONE`) | `30 3 * * *` |
| `AUDIT_RETENTION` | Audit partitions older than this are dropped | `365d` |
| `TOPIC_ARCHIVE_AFTER` | Idle topic conversations are archived | `14d` |
| `UPLOAD_MAX_BYTES` | Largest attachment | `50MB` |

## Observability

| Variable | Purpose | Default |
| --- | --- | --- |
| `LOG_LEVEL` | `debug`, `info`, `warn`, `error` | `info` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Traces | — |

Metrics are served on `SERVICE_ADDR` at `/metrics`; health at `/healthz` and `/readyz`. Channels and
accounts add `nabu_channel_inbound_total`, `nabu_channel_outbound_total`,
`nabu_email_auth_rejected_total`, `nabu_imap_connected`, `nabu_vkteams_poll_lag_seconds`,
`nabu_pending_confirmations`, `nabu_users{status}` and `nabu_purge_deleted_total`. Alert when
`nabu_imap_connected` is 0 for 5 minutes while the mail channel is enabled and when rejected letters grow.

## Plugins (FTR.NAB.PLG-0001)

| Variable | Purpose | Default |
| --- | --- | --- |
| `PLUGINS` | JSON array of installed plugins `{id, name, url, secret}`; written by `nabu-deploy` to ConfigMap `nabu-plugins` | — |
| `PLUGINS_ENABLED` | Global switch of the plugin platform | `true` |
| `PLUGIN_GATEWAY_TIMEOUT` | Timeout of a request through the plugin gateway | `30s` |
| `PLUGIN_GATEWAY_MAX_BODY` | Request body limit of the plugin gateway | `1MiB` |
