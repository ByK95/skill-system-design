---
name: system-design
description: Permanent SQLite catalog of the user's system implementations (services, modules, components) with tags, full-text search, and the interactions between systems. Use when the user wants to record/save/catalog an implementation, asks "do I already have something for X", wants to find reusable components by tag or description, design a new system from existing building blocks, record how two systems interact (calls, publishes_to, depends_on…), or draw the interaction graph. Also use proactively before designing anything new, to check for reusable implementations.
---

# System Design Catalog

A persistent knowledge base of **implementations** (reusable systems/components) and the **interactions** between them, stored in SQLite with FTS5 search. Use it to reuse proven designs and keep integrations consistent as things scale.

All access goes through the connector — never edit the DB directly:

```bash
python3 "<skill_dir>/scripts/sysdb.py" <command> ...
```

`<skill_dir>` is the directory containing this SKILL.md. Output is JSON (`graph` prints Mermaid). DB path: `$SYSDESIGN_DB` or `~/.claude/system-design/systems.db` (created automatically). `info` shows the path and counts.

## Data model

Related: the **system-spec** skill keeps each implementation's full design as `designs/<name>/spec.md` in the repo, and stores code **samples** for it in this database. `get` shows the `design` path and the `samples` list.


- **implementation** — `name` (unique), `summary` (one line, shown in search results), `description` (full design: responsibilities, public API/contract, data model, scaling & failure behaviour, config, reuse notes), `language`, `status` (draft|active|deprecated), `source` (repo path/URL), `tags`.
- **tag** — lowercase free-form labels. Prefer a few consistent axes, e.g. layer (`infra`, `domain`, `api`), capability (`cache`, `queue`, `auth`, `rate-limit`), pattern (`cqrs`, `outbox`, `saga`), tech (`redis`, `kafka`, `postgres`). Run `tags` first and reuse existing tags before inventing new ones.
- **skill** — a Claude skill folder (its `SKILL.md` plus references and scripts, text files only) with a short `description` and an optional `project`. Keyed by the slug of its name, synced like samples. Use it to keep skills made in one project so they can be installed in another.
- **interaction** — directed edge `source --kind--> target` with `protocol` and a `description` of the contract (what flows, sync/async, ordering/delivery guarantees, failure handling). Kinds: `calls, publishes_to, subscribes_to, reads_from, writes_to, depends_on, extends, wraps, replaces, other`.

## Commands

| Goal | Command |
|---|---|
| Find by description | `search "distributed rate limiting" [-t redis] [--limit 10]` |
| Filter by tags (AND) | `list -t auth api [--status active]` |
| Full record + interactions | `get <id-or-name>` |
| Add | `add <name> --summary "..." -d @design.md -t cache,redis --language go --source <path>` |
| Update | `update <ref> [--summary ..] [-d ..] [--add-tags x] [--remove-tags y] [--tags replace all]` |
| Record interaction | `link <source> <kind> <target> --protocol grpc -d "contract..."` |
| Remove interaction | `unlink <source> <target> [--kind calls]` |
| Diagram | `graph [<ref>] [--depth 2]` → Mermaid flowchart |
| Tags in use | `tags` |
| Backup / restore | `export [file.json]` / `import file.json` (upsert by name) |
| Delete | `delete <ref>` (confirm with the user first) |
| Store a Claude skill | `skill add <folder-with-SKILL.md> -d "short description" [--project X]` (re-run to update; description and project are kept) |
| Stored skills | `skill list [--project X]` / `skill get <name> [--files]` |
| Reinstall a skill | `skill install <name> ~/.claude/skills` or `<repo>/.claude/skills` (`--force` to overwrite) |
| Delete a stored skill | `skill delete <name>` (confirm with the user first) |

| Sync with remote (pull → merge → push) | `sync` |
| Dry run of a sync | `status` |
| Merge remote into local only | `pull` |
| Upload local as-is | `push [--force]` (refuses if the remote changed since this device last synced) |

Long text: pass `-d @path/to/file.md` or `-d -` and pipe via stdin. For multi-line descriptions, write a temp file in the scratchpad and use `@file`.

Search is forgiving: words are prefix-matched and OR'd, ranked by BM25 (name > summary > tags > description), and results include a `match` snippet.

## Workflows

**Before designing something new:** `search` with the key capability words and `list -t <relevant tags>`. If a match exists, `get` it and propose reusing/extending it rather than building from scratch. Mention any `deprecated` matches and what `replaces` them.

**Recording an implementation:** gather name, one-line summary, and a structured description (sections: Purpose, Interface/Contract, Data, Scaling, Failure modes, Reuse notes). Check `tags` for existing vocabulary, then `add`. Then ask/infer how it interacts with existing systems and `link` each edge. Confirm what was stored in one short line.

**Designing a composition:** search for the building blocks, `get` each, then `graph <central-system> --depth 2` to show how they connect. Propose new `link`s for the new design and record them once the user agrees.

**Remote sync:** config comes from `<skill_dir>/.env` (`SYSDESIGN_STORAGE=gdrive|local`, credentials). Run `sync` at the start of a design session and after recording changes. Records merge by name, one whole record at a time, and the newer `updated_at` wins. Deletes and renames carry over to other devices through tombstones. Code samples and stored skills sync too, merged by uid. Designs are files and travel with git, not with sync. If `sync` reports an error about a missing refresh token, tell the user to run `auth-google` themselves. It opens a browser sign-in, so never run it for them. Never use `push --force` unless the user explicitly asks to overwrite the remote.

**Keeping it clean:** prefer `update` over adding near-duplicates; when one system supersedes another, set the old one `--status deprecated` and `link new replaces old`.
