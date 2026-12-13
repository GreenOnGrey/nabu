# The personal space

The personal space is the working directory of a user's agent (`FTR.NAB.SPC-0001`). Files persist
between conversations, the sandbox sleeps when idle, and the user sees and manages the files on the
**Space** page. The space has four sections:

| Section | What is there | Who writes | Retention |
| --- | --- | --- | --- |
| `.pi-output/` | the full output of a tool call that did not fit into the answer | the `nabu-workspace` extension of Pi, or `bash` | 7 days by default, 0–90 in the administration; `0` keeps forever |
| `.context/` | the tree of the connected context without its skills | only Nabu, from the context snapshot | none; removed when the context is disconnected, replaced or revoked |
| `.skills/<catalog item>/<skill>/` | the files of a delivered skill, one folder per catalog item | only Nabu, from the item snapshot | none; removed when the skill set changes or the item is disconnected |
| `.skills/own/<skill>/` | the personal skills of the user | the user and the agent | none |
| everything else | uploads, drafts, reports and other files | the user and the agent | 30 days by default, 0–365 in the administration |

The retention counts from `modified_at`, so an active file is not removed. The first cleanup after
an upgrade also removes files older than the configured period.

`.context/` and the delivered part of `.skills/` are read-only. A write through the file tools is
refused with `context_read_only`; a direct `SKILL.md` write is refused with `skill_md_reserved`. The
server owns these sections: a change made by `bash` is replaced or removed at the next snapshot, and
a pull from the sandbox does not return it. The UI has no delete action for them — the way to remove
them is to disconnect the context or the catalog item.

## The Space page

Each section is a block with a lazy tree: folder size (the sum of its files), file count, the last
change, download and preview. A folder can be deleted with a confirmation; `.context/` and delivered
skills have a lock instead. Hidden files in **Other files** are shown by a switch. The **Upload**
button at the top of the page puts files into `uploads/` (Other files).

Contents change on the next message in a conversation after an administrator synchronizes the
context or a skill item; a background worker reconciles users without a session. A failed update
keeps the previous version and shows a banner with the reason in the section; the administration
shows the same reason in the catalog.

## Personal skills

`.skills/own/<skill>/` is a full Pi skill: `SKILL.md` with `name` and `description` in the YAML
frontmatter. It appears in the `/` palette with the mark **mine**, can be called with
`/skill <name>`, and works in personal tasks. Group agents and service agents do not get personal
skills.

A personal skill is created, read and changed from a conversation with the agent through the
built-in tools:

- `skill_list` — personal skills and the skills of the session, with `valid: false` for a draft
  without `SKILL.md`;
- `skill_get` — `SKILL.md` and the file list of a personal skill;
- `skill_save` — creates or replaces `SKILL.md` (`overwrite: true` for an existing one). A task run
  may read but not write: `skill_write_unavailable`.

The agent shows the name, description and the gist of the instructions before it saves, unless the
user has already named the skill and its content. A change takes effect on the next message: the
current Pi session keeps the old bundle, then reopens with the new one.

A skill can also be created and edited on the Space page: name, description and instructions; files
or a folder can be uploaded into `.skills/own/<skill>/`. A folder without `SKILL.md` is a draft: it
stays in the space but is not delivered to Pi. The name is immutable; renaming means a new skill and
the removal of the old one. The limits are 50 personal skills, 64 MB and 5000 files per skill,
10 KB for `SKILL.md`. A personal skill whose name matches a catalog skill is shadowed by the
catalog: it stays in the space with the mark **shadowed by a catalog skill**, but `/` and `/skill`
use the catalog one.

Deleting a personal skill is available in the UI only. Its bundle is removed by the hourly sweep of
orphaned bundles after the configured period (1 day by default).

## Administration

**Admin → Settings → Space** has three values:

| Value | Default | Bounds |
| --- | --- | --- |
| Tool output, days | 7 | 0–90; `0` — never |
| Other files, days | 30 | 0–365; `0` — never |
| Orphaned bundles, days | 1 | 0–90; `0` — never |

**Clean up now** selects any of the three categories, shows a preview of the number of files and
bytes, and asks for a confirmation. Space files are swept once a day by the cleaner; orphaned
`skills/<hash>.tar.gz` bundles are swept hourly by the worker. The audit records a change of the
settings, every cleanup with its result, and the deletion of a personal skill.

## Migration from `context/`

An earlier version wrote the context tree to `context/`. On the first session or the next worker
pass it is removed and the context is written to `.context/`; the skills move to
`.skills/<context>/`. A user's files outside `context/` are not touched. The catalog name `own` is
reserved for the personal part of `.skills/`.
