# skill-system-design

Three Claude Code skills that share one SQLite database and one remote sync:

| Skill | What it does |
|---|---|
| [system-design](skills/system-design/SKILL.md) | Catalog of system implementations: tags, full-text search, and interactions between systems (Mermaid graph) |
| [system-spec](skills/system-spec/SKILL.md) | Human-readable designs in [`designs/`](designs/README.md), versioned by git, with diagrams that GitHub renders. Translates designs to code in any language and code back into designs. Keeps code samples of each design in the database |
| [chat-harvest](skills/chat-harvest/SKILL.md) | Finds past chat histories (Claude Code sessions, claude.ai/ChatGPT exports, pasted chats), redacts secrets, and distills them into technology-neutral [`workflows/`](workflows/README.md) (roles, steps, decisions, checks, pitfalls; tools only under per-environment Bindings) or system designs |

## Install

```bash
git clone git@github.com:ByK95/skill-system-design.git
cd skill-system-design
ln -s "$(pwd)/skills/system-design" ~/.claude/skills/system-design
ln -s "$(pwd)/skills/system-spec"   ~/.claude/skills/system-spec
ln -s "$(pwd)/skills/chat-harvest"  ~/.claude/skills/chat-harvest
cp .env.example .env
```

Requires Python 3.8+ with SQLite FTS5 (standard in macOS/Linux Python builds). No dependencies.

## Storage

- **Designs:** `designs/<name>/spec.md` (source) and `diagrams.md` (generated) in this repo, versioned by git. Override the location with `SYSDESIGN_DESIGNS_DIR`.
- **Workflows:** `workflows/<name>/workflow.md` (source) and `diagram.md` (generated), versioned by git. Override with `SYSDESIGN_WORKFLOWS_DIR`.
- **Stored skills:** Claude skills made in other projects (each with a short description), in the `skills` table of the same database. `sysdb.py skill list` shows them and `skill install <name> <dest>` writes one back out.
- **Catalog and code samples:** SQLite at `~/.claude/system-design/systems.db` by default; override with `SYSDESIGN_DB=/path/to.db`. Synced by `sysdb.py sync`. Back up with `python3 skills/system-design/scripts/sysdb.py export backup.json`.

## Quick start

```bash
S=skills/system-design/scripts/sysdb.py
P=skills/system-spec/scripts/spec.py
python3 $S add payments --summary "Payment gateway" -t payments
python3 $P save skills/system-spec/examples/order-service.spec.md   # -> designs/order-service/{spec,diagrams}.md + catalog
python3 $S search "idempotent"                                     # design text is searchable
python3 $P profile go                                              # static profile: interfaces, single owner + mutex
python3 $P sample add order-service ./orders -l go -m "reference impl"   # store code as a sample
python3 $P sample list order-service                               # stale = design changed since
python3 $S skill add ~/.claude/skills/my-skill -d "What it does, in one line" --project my-game
python3 $S skill install my-skill ./.claude/skills                 # reinstall it elsewhere

H=skills/chat-harvest/scripts/harvest.py
python3 $H sessions --grep "key value"                             # find a forgotten session
python3 $H outline <session-id>                                    # its prompts, with turn numbers
python3 $H digest <session-id> --tools none --chunk 1              # read it, redacted, in chunks
python3 $H save my-workflow.md                                     # -> workflows/<name>/{workflow,diagram}.md + catalog
```

## Translation profiles

- **Static** (Go, Rust, Java, C#, C++, Swift, TypeScript…): each component becomes an interface. Data is mutable structs. One state owner is the only writer: one method per mutation, guarded by a read/write mutex, and reads return copies.
- **Dynamic** (Python, JS, Ruby, PHP, Lua…): one normalized state structure, with schemas, mutations, rules and flows kept as data tables, and a single `dispatch` as the only writer.

See [skills/system-spec/references/targets.md](skills/system-spec/references/targets.md).

## Remote sync

Pick a backend in `.env` with `SYSDESIGN_STORAGE`:

- **`local`**: set `SYSDESIGN_LOCAL_DIR` to any folder. A Dropbox, iCloud or Google Drive for desktop folder works.
- **`gdrive`** (Drive REST API, no extra packages):
  1. In Google Cloud Console, enable the **Google Drive API**. Then create an OAuth client of type **Desktop app**.
  2. Put its id and secret in `.env` as `GDRIVE_CLIENT_ID` and `GDRIVE_CLIENT_SECRET`. Optionally set `GDRIVE_FOLDER_ID`.
  3. Run `python3 skills/system-design/scripts/sysdb.py auth-google` once. You sign in through the browser, and it writes `GDRIVE_REFRESH_TOKEN` to `.env`. The `drive.file` scope only lets the app see files it created itself.

```bash
python3 skills/system-design/scripts/sysdb.py status   # dry run: incoming / outgoing changes
python3 skills/system-design/scripts/sysdb.py sync     # pull -> merge (latest wins) -> push
```

**Merge rules:**
- Implementations merge by name, interactions by (source, kind, target), code samples by uid, and stored skills by the slug of their name. Designs are files, so they sync through git.
- For each record, the newer `updated_at` wins; ties keep the local copy.
- Deletes and renames leave tombstones, so a deleted record does not come back on the next sync.
- Records whose parent was deleted are dropped too.
- Uploads check the remote revision before writing and retry if it changed in the meantime.
- Keep device clocks synced, because the merge compares timestamps.

**Adding a backend:** subclass `StorageBackend` in `skills/system-design/scripts/storage/` and implement `id`, `revision`, `download` and `upload`. Decorate it with `@register("name")` and import it in `storage/__init__.py`.
