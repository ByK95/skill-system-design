# skill-system-design

A Claude Code skill that keeps a permanent SQLite catalog of system implementations, their tags, and how systems interact — for building scalable systems out of reusable parts.

## Install

```bash
git clone https://github.com/ByK95/skill-system-design.git
ln -s "$(pwd)/skill-system-design" ~/.claude/skills/system-design
```

Requires Python 3.8+ with SQLite FTS5 (standard in macOS/Linux Python builds). No dependencies.

## Storage

`~/.claude/system-design/systems.db` by default; override with `SYSDESIGN_DB=/path/to.db`. The database lives outside the repo so updating the skill never touches your data. Back up with `python3 scripts/sysdb.py export backup.json`.

## Quick start

```bash
S=scripts/sysdb.py
python3 $S add token-bucket-limiter --summary "Distributed rate limiter on Redis" -t rate-limit,redis,infra
python3 $S add api-gateway --summary "Edge gateway: auth, routing, rate limits" -t api,edge
python3 $S link api-gateway calls token-bucket-limiter --protocol redis -d "INCR+EXPIRE per key; fail-open on timeout"
python3 $S search "rate limit"
python3 $S graph api-gateway
```

## Remote sync

`cp .env.example .env`, then pick a backend with `SYSDESIGN_STORAGE`:

- **`local`**: set `SYSDESIGN_LOCAL_DIR` to any folder. A Dropbox, iCloud or Google Drive for desktop folder works.
- **`gdrive`** (Drive REST API, no extra packages):
  1. In Google Cloud Console, enable the **Google Drive API**. Then create an OAuth client of type **Desktop app**.
  2. Put its id and secret in `.env` as `GDRIVE_CLIENT_ID` and `GDRIVE_CLIENT_SECRET`. Optionally set `GDRIVE_FOLDER_ID`.
  3. Run `python3 scripts/sysdb.py auth-google` once. You sign in through the browser, and it writes `GDRIVE_REFRESH_TOKEN` to `.env`. The `drive.file` scope only lets the app see files it created itself.

```bash
python3 scripts/sysdb.py status   # dry run: incoming / outgoing changes
python3 scripts/sysdb.py sync     # pull -> merge (latest wins) -> push
```

**Merge rules:** records are matched by implementation name. Interactions are matched by source, kind and target. For each record, the version with the newer `updated_at` wins as a whole; ties keep the local copy. Deletes and renames leave tombstones, so a deleted record does not come back on the next sync. An interaction is dropped if either of its endpoints is deleted. Uploads check the remote revision before writing and retry if it changed in the meantime. Keep device clocks synced, because the merge compares timestamps.

**Adding a backend:** subclass `StorageBackend` in `scripts/storage/` and implement `id`, `revision`, `download` and `upload`. Decorate it with `@register("name")` and import it in `storage/__init__.py`. The interface is documented in `scripts/storage/base.py`.

See [SKILL.md](SKILL.md) for the full command reference and workflows.
