---
name: system-spec
description: Keep system designs as human-readable spec files in the repo (data tables, single state owner, mutations, queries, component interfaces, flows, rules) with GitHub-rendered diagrams, and keep code implementations of those designs as samples in the database. Use when the user wants to write or update a design/spec, turn a design into code ("implement kv-store in Go"), document existing code as a design ("spec out this module"), see a system's tables, flow or core as diagrams, or look at a design's history. Code implementing a design is stored as a sample by the system-design skill.
---

# System Spec

The skill keeps two kinds of things in two places:

- **Designs** are Markdown specs in the repo at `designs/<name>/spec.md`. Git versions them. Each folder also has a generated `diagrams.md`, which GitHub renders as Mermaid, and `designs/README.md` indexes them all. The location comes from `SYSDESIGN_DESIGNS_DIR` and defaults to `<repo>/designs`.
- **Samples** are code that implements a design in some language. They are stored by the system-design skill (`sysdb.py sample ...`), each naming the design it follows with `--design <name>`, and travel between devices with `sysdb.py sync`. Designs never get database entries: git is their only home.

```bash
SPEC="python3 <skill_dir>/scripts/spec.py"                       # this skill
SYSDB="python3 <skill_dir>/../system-design/scripts/sysdb.py"    # samples, search, sync
```

`<skill_dir>` is the directory containing this SKILL.md.

Read before writing a spec: [references/spec-format.md](references/spec-format.md). Read before generating code or a spec from code: [references/targets.md](references/targets.md). For a complete example, see [examples/order-service.spec.md](examples/order-service.spec.md).

## Commands

| Goal | Command |
|---|---|
| Start a spec | `$SPEC template <name> > <scratch>/<name>.spec.md` |
| Check it | `$SPEC validate <file-or-name>` |
| Store or update a design | `$SPEC save <file>` writes `designs/<name>/spec.md`, `diagrams.md` and `designs/README.md` |
| Read it | `$SPEC get <name>` |
| History / changes | `$SPEC history <name>`, `$SPEC diff <name> [--rev HEAD~1]` (git) |
| Structure as JSON | `$SPEC parse <file-or-name>` |
| Diagrams | `$SPEC render <name>` (Mermaid to stdout); `-f html` writes an ignored `view.html` (needs network) |
| Rebuild all views and the index | `$SPEC index` |
| Target profile | `$SPEC profile <language>` |
| Store a code sample | `$SYSDB sample add <files-or-dirs>... -n "<name>" -l go --design <design> -s "one line" -m "note"` |
| Find samples | `$SYSDB sample list --design <design> [-l go]` (`stale: true` means the design changed after the sample was made) |
| Use a sample | `$SYSDB sample get <ref> --files` or `-o <dir>` |
| Remove a sample | `$SYSDB sample delete <ref>` (confirm first) |

`save` edits files in the repo but never commits. After a save, tell the user which design folder changed and offer to commit it; the commit is the design's version.

## Workflows

**Write or update a design.**
1. Run `$SYSDB search` (it covers designs, samples and skills), then `get` the current spec if one exists.
2. Draft or edit the Markdown in the scratchpad, following spec-format.md.
3. Run `validate`. Fix every error, and fix warnings unless there's a reason not to.
4. Run `save`, then point the user to `designs/<name>/diagrams.md`; it renders on GitHub, or in any Mermaid viewer.

**Design → code.**
1. `get` the spec. Check `$SYSDB sample list --design <name> -l <language>`: if there's a sample that isn't stale, start from it.
2. Run `profile <language>`, read the matching section of targets.md, and follow it strictly.
   - **static profile:** each component becomes an interface. Data is mutable structs. The single State owner is the only writer, has one method per Mutation, and guards them with a read/write mutex; Queries take the read lock and return copies.
   - **dynamic profile:** use one normalized state structure, schemas as data, and a mutation table behind a single `dispatch`. Rules, transitions and flows are data tables where possible.
3. Generate the code where the user wants it, plus tests: one per Rule id, and one per Flow.
4. Offer to store it as a sample with `$SYSDB sample add <paths> -n <name> -l <language> --design <design>`.
5. If the spec is ambiguous, ask the user. Don't guess. Record each decision in the spec's Notes, then `save` again.

**Code → design.** Read the code with the mapping table at the end of targets.md. Write the spec describing what the code actually does, and list design deviations in Notes: scattered mutations, missing locks, concrete dependencies. Then `validate` and `save`. Offer to store the original code as a sample. For a large codebase, write one spec per component-sized unit and connect them through Interactions.

**Keeping code and design aligned.** When a design changes, `sample list <name>` marks older samples `stale`. `diff`/`history` shows what changed, so you can update the code and store a fresh sample.

**Sync.** Designs travel with git: commit and push the repo. Samples and the catalog travel with `$SYSDB sync`. After pulling the repo on another device, run `$SPEC index` to refresh the search index.
