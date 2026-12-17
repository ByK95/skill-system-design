# skill-system-design

Three Claude Code skills around one rule: **every thing has exactly one home.**

| Thing | Home | Moves between machines by |
|---|---|---|
| Design: what a system is | [`designs/<name>/spec.md`](designs/README.md) in this repo | git |
| Workflow: how a process is done | [`workflows/<name>/workflow.md`](workflows/README.md) in this repo | git |
| Implementation (code) | `samples` table in the database: name, summary, tags, language, note, files, design it follows | `sysdb.py sync` |
| Claude skill (a folder with SKILL.md) | `skills` table in the database: name, summary, tags, project, files | `sysdb.py sync` |

The **catalog** is not a fifth place: `sysdb.py search` is one search over samples and skills, through an index rebuilt from them, and over the designs and workflows in the repo, read in place.

| Skill | What it does |
|---|---|
| [system-design](skills/system-design/SKILL.md) | The database: store, find, reuse and sync samples and skills; one search over everything |
| [system-spec](skills/system-spec/SKILL.md) | Writes and validates designs, renders their diagrams, and translates designs to code and code to designs |
| [chat-harvest](skills/chat-harvest/SKILL.md) | Finds past chat histories, redacts secrets, and distills them into technology-neutral workflows or designs |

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

- **Database:** SQLite at `~/.claude/system-design/systems.db` by default; override with `SYSDESIGN_DB=/path/to.db`. Back it up with `sysdb.py export backup.json`. A database from schema 5 or earlier upgrades on first open and keeps a `.v5.bak` copy.
- **Repo folders:** override with `SYSDESIGN_DESIGNS_DIR` and `SYSDESIGN_WORKFLOWS_DIR`.

## Quick start

```bash
S=skills/system-design/scripts/sysdb.py
P=skills/system-spec/scripts/spec.py
H=skills/chat-harvest/scripts/harvest.py
python3 $S search "idempotent orders"                              # samples, skills, designs, workflows
python3 $P save skills/system-spec/examples/order-service.spec.md   # -> designs/order-service/{spec,diagrams}.md
python3 $P profile go                                              # static profile: interfaces, single owner + mutex
python3 $S sample add ./orders -n "Order service" -l go --design order-service -s "Reference impl" -m "go test ./..."
python3 $S sample list --design order-service                      # stale = design changed since
python3 $S skill add ~/.claude/skills/my-skill --project my-game   # summary defaults to SKILL.md description
python3 $S skill install my-skill ./.claude/skills                 # reinstall it elsewhere
python3 $H sessions --grep "key value"                             # find a forgotten session
python3 $H outline <session-id>                                    # its prompts, with turn numbers
python3 $H save my-workflow.md                                     # -> workflows/<name>/{workflow,diagram}.md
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
- Samples merge by uid and skills by the slug of their name, each record whole. Designs and workflows are files, so they sync through git.
- For each record, the newer `updated_at` wins; ties keep the local copy.
- Deletes leave tombstones, so a deleted record does not come back on the next sync.
- The search index is rebuilt locally after each merge.
- Uploads check the remote revision before writing and retry if it changed in the meantime.
- Keep device clocks synced, because the merge compares timestamps.

**Adding a backend:** subclass `StorageBackend` in `skills/system-design/scripts/storage/` and implement `id`, `revision`, `download` and `upload`. Decorate it with `@register("name")` and import it in `storage/__init__.py`.
