# Contexts

A context is a catalog item that carries the whole knowledge of a team — the instruction of its
agent, its skills and its files — from one git repository (`FTR.NAB.CMN-0011`). An administrator
connects a repository once; a user connects one context to their agent and gets an assistant that
knows the canon of the team.

## What a context delivers

The repository is delivered as it is; the layout inside is up to the team. Two paths are named in
the item:

| Path | Default | What Nabu does with it |
| --- | --- | --- |
| Instructions | `AGENTS.md` | appended to the system instruction of the session, after the persona |
| Skills | `skills` | every directory inside becomes a skill of the session |

Everything else lands in the personal space of the user under `.context/` and is read by the agent's
file tools. The tree is read-only: a write into `.context/` is refused (`context_read_only`) — the
source of truth is the repository, changes go through a pull request. The skills are delivered to
`.skills/<context>/<skill>/` and are reachable by the same tools (`FTR.NAB.SPC-0001`).

The card is injected as it is: it is limited to 10 KB and must read as an instruction, not as a
README — it is always in the prompt.

## What a context does not deliver

- `evals/`, `tools/` and other development parts — the administrator excludes them in the item (or
  the repository lists them in `context.yaml`).
- Hidden files and directories — any name that starts with a dot (`.git`, `.github/`,
  `.gitlab-ci.yml`, `.gitignore`) — are excluded always: the machinery of the repository is not the
  context of a team.
- Files of environment and keys (`.env`, `.mcp.env`, `*.pem`, `*.key`, `*.p12`, `id_rsa*`,
  `*.keystore`, `*.pfx`) — a snapshot with such a file is not accepted at all.
- Anything over the bounds: 64 MB and 5000 files of the tree, 10 KB of the card.

## Connections

A context may declare the connections it needs in `context.yaml` at the root of the repository:

```yaml
connections:
  greenplum:
    required: true
    purpose: витрины, которых нет в ClickHouse
  tableau:
    required: false
    purpose: каталог дашбордов

exclude:
  - evals/
  - tools/
```

Nabu reads the file at synchronization and stores the list with the item. A required connection the
user has not connected is named in the card of the context — the context works, but answers about
that system will be incomplete. Publishing is not blocked by a missing connection.

Of a connection Nabu reads `required` and `purpose` only: other fields, such as the `tools:` a
manifest may name for a server, are ignored, and so are comments. An edit of the item in the
administration does not touch what the synchronization found — the connections, the size and the
number of files stay until the next one.

## Administration

**Admin → Catalog → Add a context**: the repository (a full HTTPS address), the branch (`main` by
default), the paths to the card and to the skills, the exclusions. The item shows the state of the
last synchronization, its reason, the date, the size and the number of files, the skills and the
declared connections. **Synchronize** repeats it by hand; otherwise it happens on the six-hour
schedule.

A failed synchronization keeps the previous snapshot: the item goes to «error» with a reason, and
the users keep working with the last good tree.

The branch is not watched by a push hook: the internal git has none for Nabu. A new commit reaches
the agents at the next scheduled synchronization or by the button.

## One context per user

A user connects one context at a time (**Connections → Contexts**). Connecting another one asks to
replace the current: the dialog names both contexts, their skills and the dates of their
synchronization. The database keeps the invariant: a second context row is refused.

The context applies to the personal agent of the user and to their tasks. Group agents and service
agents are not affected.

## Where the files are

The tree of the connected context is written to the personal space under `.context/` and replaced as
a whole when the snapshot changes. The skills are mirrored to `.skills/<context>/<skill>/`. The card
is read from the snapshot itself by the agent operator; the user's own files stay next to
`.context/`, and the agent writes its drafts there. Disconnecting, replacing or revoking the context
removes both directories immediately, not on the next session.
