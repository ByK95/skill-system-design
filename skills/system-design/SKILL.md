---
name: system-design
description: The user's code store. It holds implementations (code samples) and Claude skills in one SQLite database synced across devices, with one search over them and over the designs and workflows in the repo. Use when the user wants to store, find, reuse or reinstall code or a skill, asks "do I already have something for X", or wants to sync or back up the store. Also use proactively before building something new, to check for reusable code, skills and designs.
---

# System Design store

Every kind of thing has exactly one home:

| Thing | Home | Command |
|---|---|---|
| Implementation (code) | **samples** table | `sample add/update/list/get/delete` |
| Claude skill (a folder with SKILL.md) | **skills** table | `skill add/update/list/get/install/delete` |
| Design (`designs/<name>/spec.md`) | git repo only | system-spec skill |
| Workflow (`workflows/<name>/workflow.md`) | git repo only | chat-harvest skill |

Each record describes itself: name, summary, tags, files, and for samples the language, note and the design it follows. There is nothing to register separately. The **catalog** is the search index over samples and skills, rebuilt from them; `search` also reads the designs and workflows in the repo directly.

```bash
S="python3 <skill_dir>/scripts/sysdb.py"
```

`<skill_dir>` is the directory containing this SKILL.md. Output is JSON. The DB path is `$SYSDESIGN_DB`, or `~/.claude/system-design/systems.db` by default; `info` shows it along with the counts. Never edit the DB directly.

## Commands

| Goal | Command |
|---|---|
| Find anything | `$S search "procedural walk ik" [-k sample skill design workflow] [-t gamedev] [--limit 10]` (limit applies per kind) |
| Browse | `$S list [-k sample] [-t python]`, `$S tags` |
| One record | `$S get <uid-or-name>` (sample or skill) |
| Store code | `$S sample add <files/dirs>... -n "Legged walker" -l python -s "one line" -t gamedev,ik [--design mechanical-animation] [-m "what's inside, how to run"]` |
| Change it | `$S sample update <ref> [-n ..] [-s ..] [-m ..] [--add-tags x] [--remove-tags y] [--files <paths> replaces code] [--restamp]` |
| Samples | `$S sample list [--design X] [-l go]`. `stale: true` means the design changed after the code was stored. |
| Use code | `$S sample get <ref> --files` prints it; `-o <dir>` writes it (`--force` to overwrite) |
| Store or refresh a skill | `$S skill add <folder> [-s "one line"] [-t tags] [--project X]`. The summary defaults to the SKILL.md description. Re-run it to refresh the files. |
| Skills | `$S skill list [--project X]`, `$S skill get <name> [--files]`, `$S skill update <name> [-s ..] [--add-tags ..]` |
| Reinstall a skill | `$S skill install <name> ~/.claude/skills` (or `<repo>/.claude/skills`; `--force` overwrites) |
| Delete | `$S sample delete <ref>` / `$S skill delete <name>` (confirm with the user first) |
| Backup / restore | `$S export [file.json]` / `$S import file.json` |
| Sync | `$S sync` (pull, merge, push); `status` is a dry run; `pull` merges only; `push [--force]` |

A `<ref>` for a sample is its uid, a uid prefix, or its exact name. Pass long text as `@file` or `-` (stdin).

Search prefix-matches every word and ORs them. Ranking: name > summary > tags > body. The body covers a sample's note, file names and code, and a skill's files. Results carry a `match` snippet. Designs and workflows are matched by word counts in the repo files.

## Workflows

**Before building anything:** run `search` with the capability words. If a sample, skill or design fits, `get` it and propose reusing or extending it.

**Storing code:**
- One sample is one coherent implementation; several samples can follow the same design.
- Give it a name a person would search for and a one-line summary, check `tags` for the existing vocabulary, and say in `-m` what's inside and how to run it.
- Leave out generated, binary and secret files.

**Storing a skill:** `skill add <folder>` once the skill works. Use `--project` when it was made for one project.

**Sync:**
- Config comes from `.env` (`SYSDESIGN_STORAGE=gdrive|local`, plus credentials).
- Samples and skills merge by uid, one whole record at a time; the newer `updated_at` wins.
- Deletes carry over to other devices through tombstones. The search index is rebuilt locally after each merge.
- Designs and workflows travel with git, not with sync.
- If `sync` reports a missing refresh token, tell the user to run `auth-google` themselves. It opens a browser sign-in, so never run it for them.
- Never run `push --force` unless the user explicitly asks to overwrite the remote.

**Older databases** (schema 5 and earlier, with an `implementations` catalog) upgrade on first open. A copy is kept as `<db>.v5.bak`. Each sample takes over its old entry's summary and tags; entries with no code are dropped, because their designs live in git.
