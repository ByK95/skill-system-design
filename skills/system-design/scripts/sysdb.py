#!/usr/bin/env python3
"""sysdb — SQLite connector for the system-design skill.

Permanent store of system implementations, their tags, and how systems
interact with each other. Stdlib only (sqlite3 + FTS5).

DB location: $SYSDESIGN_DB, else ~/.claude/system-design/systems.db
Config is read from the skill's .env (or $SYSDESIGN_ENV); real env vars win.
Every command prints JSON (except `graph`, which prints Mermaid).
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import envfile

DEFAULT_DB = Path.home() / ".claude" / "system-design" / "systems.db"


def designs_dir():
    """Where human-readable designs live (git-versioned): $SYSDESIGN_DESIGNS_DIR or <repo>/designs."""
    return Path(os.environ.get("SYSDESIGN_DESIGNS_DIR") or envfile.REPO_DIR / "designs").expanduser()


def slug(name):
    import re
    return re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-") or "unnamed"


def design_file(name):
    return designs_dir() / slug(name) / "spec.md"


def workflows_dir():
    """Where harvested workflows live (git-versioned): $SYSDESIGN_WORKFLOWS_DIR or <repo>/workflows."""
    return Path(os.environ.get("SYSDESIGN_WORKFLOWS_DIR") or envfile.REPO_DIR / "workflows").expanduser()


def workflow_file(name):
    return workflows_dir() / slug(name) / "workflow.md"
SCHEMA_VERSION = 4


def now():
    """UTC timestamp with ms; sortable as text and comparable across devices (keep clocks synced)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def ikey(source, kind, target):
    """Device-independent key of an interaction (names, not row ids)."""
    return json.dumps([source.lower(), kind, target.lower()])

INTERACTION_KINDS = (
    "calls", "publishes_to", "subscribes_to", "reads_from", "writes_to",
    "depends_on", "extends", "wraps", "replaces", "other",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS implementations (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    summary     TEXT NOT NULL,              -- one line, shown in search results
    description TEXT NOT NULL DEFAULT '',   -- full design: responsibilities, API, data model, scaling notes
    language    TEXT,                       -- e.g. python, go, any
    status      TEXT NOT NULL DEFAULT 'active',  -- draft | active | deprecated
    source      TEXT,                       -- repo path / URL / file reference
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS tags (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS implementation_tags (
    implementation_id INTEGER NOT NULL REFERENCES implementations(id) ON DELETE CASCADE,
    tag_id            INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (implementation_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_impl_tags_tag ON implementation_tags(tag_id);

CREATE TABLE IF NOT EXISTS interactions (
    id          INTEGER PRIMARY KEY,
    source_id   INTEGER NOT NULL REFERENCES implementations(id) ON DELETE CASCADE,
    target_id   INTEGER NOT NULL REFERENCES implementations(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,              -- see INTERACTION_KINDS
    protocol    TEXT,                       -- http, grpc, kafka, in-process, sql ...
    description TEXT NOT NULL DEFAULT '',   -- contract: what flows, sync/async, guarantees
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (source_id, target_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_inter_target ON interactions(target_id);

-- Deletion markers so sync does not resurrect records deleted on another device.
-- entity: 'impl' (key = lower(name)) | 'inter' (key = ikey(source, kind, target))
CREATE TABLE IF NOT EXISTS tombstones (
    entity     TEXT NOT NULL,
    key        TEXT NOT NULL,
    deleted_at TEXT NOT NULL,
    PRIMARY KEY (entity, key)
);

-- Code samples: implementations of a design (designs/<name>/spec.md in the repo) in some language.
-- `files` is JSON {relative_path: text}. spec_sha = sha256 of spec.md the sample was written from.
CREATE TABLE IF NOT EXISTS samples (
    uid            TEXT PRIMARY KEY,
    implementation TEXT NOT NULL COLLATE NOCASE,   -- implementations.name
    language       TEXT NOT NULL,
    profile        TEXT NOT NULL,                  -- static | dynamic
    spec_sha       TEXT,
    note           TEXT NOT NULL DEFAULT '',
    files          TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_samples_impl ON samples(implementation);

-- Full-text index: name, summary, description, tags (kept in sync by sysdb.py)
CREATE VIRTUAL TABLE IF NOT EXISTS impl_fts USING fts5(
    name, summary, description, tags,
    tokenize = 'porter unicode61'
);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


# ---------------------------------------------------------------- connection
def connect(path=None):
    path = Path(path or os.environ.get("SYSDESIGN_DB") or DEFAULT_DB).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    # v1 -> v2: interactions.updated_at
    if "updated_at" not in [r[1] for r in conn.execute("PRAGMA table_info(interactions)")]:
        conn.execute("ALTER TABLE interactions ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE interactions SET updated_at = created_at")
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
                 (str(SCHEMA_VERSION),))
    conn.commit()
    return conn


def meta_get(conn, key):
    r = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return r["value"] if r else None


def meta_set(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))
    conn.commit()


def _tomb(conn, entity, key, ts=None):
    conn.execute("INSERT OR REPLACE INTO tombstones(entity, key, deleted_at) VALUES (?,?,?)",
                 (entity, key, ts or now()))


def _untomb(conn, entity, key):
    conn.execute("DELETE FROM tombstones WHERE entity = ? AND key = ?", (entity, key))


def _inter_keys(conn, impl_id):
    """(row id, ikey) of every interaction touching impl_id."""
    return [(r["id"], ikey(r["s"], r["kind"], r["t"])) for r in conn.execute(
        "SELECT i.id, i.kind, s.name AS s, t.name AS t FROM interactions i "
        "JOIN implementations s ON s.id = i.source_id JOIN implementations t ON t.id = i.target_id "
        "WHERE i.source_id = ? OR i.target_id = ?", (impl_id, impl_id))]


def _norm_tags(tags):
    out = []
    for t in tags or []:
        for part in str(t).split(","):
            part = part.strip().lower()
            if part and part not in out:
                out.append(part)
    return out


def _impl_id(conn, ref):
    """Resolve an implementation by numeric id or name."""
    if str(ref).isdigit():
        row = conn.execute("SELECT id FROM implementations WHERE id = ?", (int(ref),)).fetchone()
    else:
        row = conn.execute("SELECT id FROM implementations WHERE name = ?", (ref,)).fetchone()
    if not row:
        raise SystemExit(json.dumps({"error": f"implementation not found: {ref}"}))
    return row["id"]


def _tags_of(conn, impl_id):
    return [r["name"] for r in conn.execute(
        "SELECT t.name FROM tags t JOIN implementation_tags it ON it.tag_id = t.id "
        "WHERE it.implementation_id = ? ORDER BY t.name", (impl_id,))]


def _set_tags(conn, impl_id, tags):
    conn.execute("DELETE FROM implementation_tags WHERE implementation_id = ?", (impl_id,))
    for t in _norm_tags(tags):
        conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (t,))
        tid = conn.execute("SELECT id FROM tags WHERE name = ?", (t,)).fetchone()["id"]
        conn.execute("INSERT OR IGNORE INTO implementation_tags VALUES (?, ?)", (impl_id, tid))
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM implementation_tags)")


def _reindex(conn, impl_id):
    conn.execute("DELETE FROM impl_fts WHERE rowid = ?", (impl_id,))
    r = conn.execute("SELECT name, summary, description FROM implementations WHERE id = ?",
                     (impl_id,)).fetchone()
    if r:
        body = r["description"]
        for f in (design_file(r["name"]), workflow_file(r["name"])):
            if f.exists():
                body += "\n\n" + f.read_text()
        conn.execute(
            "INSERT INTO impl_fts(rowid, name, summary, description, tags) VALUES (?,?,?,?,?)",
            (impl_id, r["name"], r["summary"], body, " ".join(_tags_of(conn, impl_id))),
        )


def _row(conn, impl_id, full=True):
    r = conn.execute("SELECT * FROM implementations WHERE id = ?", (impl_id,)).fetchone()
    d = dict(r)
    d["tags"] = _tags_of(conn, impl_id)
    if not full:
        d.pop("description", None)
    return d


def _interactions(conn, impl_id):
    q = """SELECT i.id, i.kind, i.protocol, i.description,
                  s.name AS source, t.name AS target
           FROM interactions i
           JOIN implementations s ON s.id = i.source_id
           JOIN implementations t ON t.id = i.target_id
           WHERE i.{col} = ? ORDER BY i.kind, s.name, t.name"""
    return {
        "outgoing": [dict(r) for r in conn.execute(q.format(col="source_id"), (impl_id,))],
        "incoming": [dict(r) for r in conn.execute(q.format(col="target_id"), (impl_id,))],
    }


def _read_text(value):
    """Allow '@path/to/file.md' or '-' (stdin) for long descriptions."""
    if value is None:
        return None
    if value == "-":
        return sys.stdin.read()
    if value.startswith("@"):
        return Path(value[1:]).expanduser().read_text()
    return value


def _fts_query(text):
    """Turn free text into a forgiving FTS5 query: each word prefix-matched, OR'd."""
    words = [w for w in "".join(c if c.isalnum() else " " for c in text).split() if w]
    return " OR ".join(f'"{w}"*' for w in words)


# ---------------------------------------------------------------- commands
def cmd_add(conn, a):
    ts = now()
    cur = conn.execute(
        "INSERT INTO implementations(name, summary, description, language, status, source, "
        "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        (a.name, a.summary, _read_text(a.description) or "", a.language, a.status, a.source, ts, ts),
    )
    iid = cur.lastrowid
    _untomb(conn, "impl", a.name.lower())
    _set_tags(conn, iid, a.tags)
    _reindex(conn, iid)
    conn.commit()
    return _row(conn, iid)


def cmd_update(conn, a):
    iid = _impl_id(conn, a.ref)
    ts = now()
    old_name = _row(conn, iid)["name"]
    renamed = a.name is not None and a.name.lower() != old_name.lower()
    if renamed:  # sync identity is the name: old name and its interaction keys become deletions
        _tomb(conn, "impl", old_name.lower(), ts)
        for _, k in _inter_keys(conn, iid):
            _tomb(conn, "inter", k, ts)
    fields = {k: v for k, v in {
        "name": a.name, "summary": a.summary, "description": _read_text(a.description),
        "language": a.language, "status": a.status, "source": a.source,
    }.items() if v is not None}
    sets = "".join(f"{k} = ?, " for k in fields)
    conn.execute(f"UPDATE implementations SET {sets}updated_at = ? WHERE id = ?", (*fields.values(), ts, iid))
    if renamed:
        _untomb(conn, "impl", a.name.lower())
        conn.execute("UPDATE samples SET implementation = ?, updated_at = ? WHERE implementation = ?",
                     (a.name, ts, old_name))
        conn.execute("UPDATE interactions SET updated_at = ? WHERE source_id = ? OR target_id = ?", (ts, iid, iid))
        for _, k in _inter_keys(conn, iid):
            _untomb(conn, "inter", k)
    if a.tags is not None:
        _set_tags(conn, iid, a.tags)
    else:
        tags = _tags_of(conn, iid)
        if a.add_tags or a.remove_tags:
            rm = set(_norm_tags(a.remove_tags))
            _set_tags(conn, iid, [t for t in tags if t not in rm] + _norm_tags(a.add_tags))
    _reindex(conn, iid)
    conn.commit()
    return _row(conn, iid)


def cmd_get(conn, a):
    iid = _impl_id(conn, a.ref)
    d = _row(conn, iid)
    d["interactions"] = _interactions(conn, iid)
    f = design_file(d["name"])
    d["design"] = str(f) if f.exists() else None
    d["samples"] = [dict(r) for r in conn.execute(
        "SELECT uid, language, profile, note, created_at FROM samples WHERE implementation = ? "
        "ORDER BY created_at", (d["name"],))]
    return d


def cmd_search(conn, a):
    tags = _norm_tags(a.tag)
    params, where = [], []
    if a.query:
        fq = _fts_query(a.query)
        if not fq:
            return []
        sql = ("SELECT i.id, bm25(impl_fts, 10.0, 5.0, 1.0, 3.0) AS score, "
               "snippet(impl_fts, 2, '[', ']', '…', 12) AS snippet "
               "FROM impl_fts JOIN implementations i ON i.id = impl_fts.rowid "
               "WHERE impl_fts MATCH ?")
        params.append(fq)
    else:
        sql = "SELECT i.id, 0 AS score, NULL AS snippet FROM implementations i WHERE 1=1"
    for t in tags:  # AND semantics across tags
        where.append("EXISTS (SELECT 1 FROM implementation_tags it JOIN tags t ON t.id = it.tag_id "
                     "WHERE it.implementation_id = i.id AND t.name = ?)")
        params.append(t)
    if a.status:
        where.append("i.status = ?")
        params.append(a.status)
    if where:
        sql += " AND " + " AND ".join(where)
    sql += " ORDER BY score, i.updated_at DESC LIMIT ?"
    params.append(a.limit)
    out = []
    for r in conn.execute(sql, params):
        d = _row(conn, r["id"], full=False)
        if r["snippet"]:
            d["match"] = r["snippet"]
        out.append(d)
    return out


def cmd_list(conn, a):
    a.query = None
    return cmd_search(conn, a)


def cmd_tags(conn, a):
    return [dict(r) for r in conn.execute(
        "SELECT t.name, COUNT(it.implementation_id) AS count FROM tags t "
        "LEFT JOIN implementation_tags it ON it.tag_id = t.id GROUP BY t.id ORDER BY count DESC, t.name")]


def cmd_link(conn, a):
    if a.kind not in INTERACTION_KINDS:
        raise SystemExit(json.dumps({"error": f"kind must be one of {list(INTERACTION_KINDS)}"}))
    s, t = _impl_id(conn, a.source), _impl_id(conn, a.target)
    ts = now()
    conn.execute(
        "INSERT INTO interactions(source_id, target_id, kind, protocol, description, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(source_id, target_id, kind) DO UPDATE SET "
        "protocol = excluded.protocol, description = excluded.description, updated_at = excluded.updated_at",
        (s, t, a.kind, a.protocol, _read_text(a.description) or "", ts, ts),
    )
    _untomb(conn, "inter", ikey(_row(conn, s)["name"], a.kind, _row(conn, t)["name"]))
    conn.commit()
    return _interactions(conn, s)


def cmd_unlink(conn, a):
    s, t = _impl_id(conn, a.source), _impl_id(conn, a.target)
    sql, params = "SELECT kind FROM interactions WHERE source_id = ? AND target_id = ?", [s, t]
    if a.kind:
        sql += " AND kind = ?"
        params.append(a.kind)
    kinds = [r["kind"] for r in conn.execute(sql, params)]
    sname, tname = _row(conn, s)["name"], _row(conn, t)["name"]
    for k in kinds:
        conn.execute("DELETE FROM interactions WHERE source_id = ? AND target_id = ? AND kind = ?", (s, t, k))
        _tomb(conn, "inter", ikey(sname, k, tname))
    conn.commit()
    return {"removed": len(kinds)}


def cmd_delete(conn, a):
    iid = _impl_id(conn, a.ref)
    name = _row(conn, iid)["name"]
    ts = now()
    _tomb(conn, "impl", name.lower(), ts)
    for _, k in _inter_keys(conn, iid):
        _tomb(conn, "inter", k, ts)
    for r in conn.execute("SELECT uid FROM samples WHERE implementation = ?", (name,)).fetchall():
        _tomb(conn, "sample", r["uid"], ts)
    conn.execute("DELETE FROM samples WHERE implementation = ?", (name,))
    conn.execute("DELETE FROM impl_fts WHERE rowid = ?", (iid,))
    conn.execute("DELETE FROM implementations WHERE id = ?", (iid,))
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM implementation_tags)")
    conn.commit()
    return {"deleted": name}


def cmd_graph(conn, a):
    """Mermaid flowchart of interactions; optionally around one implementation, N hops deep."""
    edges = [dict(r) for r in conn.execute(
        "SELECT s.id AS sid, s.name AS source, t.id AS tid, t.name AS target, i.kind, i.protocol "
        "FROM interactions i JOIN implementations s ON s.id = i.source_id "
        "JOIN implementations t ON t.id = i.target_id")]
    if a.ref:
        keep = {_impl_id(conn, a.ref)}
        for _ in range(a.depth):
            keep |= {e["tid"] for e in edges if e["sid"] in keep} | {e["sid"] for e in edges if e["tid"] in keep}
        edges = [e for e in edges if e["sid"] in keep and e["tid"] in keep]
    lines = ["flowchart LR"]
    nodes = {}
    for e in edges:
        nodes[e["sid"]], nodes[e["tid"]] = e["source"], e["target"]
    for nid, name in sorted(nodes.items()):
        lines.append(f'    n{nid}["{name}"]')
    for e in edges:
        label = e["kind"] + (f" / {e['protocol']}" if e["protocol"] else "")
        lines.append(f'    n{e["sid"]} -- "{label}" --> n{e["tid"]}')
    return "\n".join(lines)


def cmd_export(conn, a):
    impls = [_row(conn, r["id"]) for r in conn.execute("SELECT id FROM implementations ORDER BY name")]
    inter = [dict(r) for r in conn.execute(
        "SELECT s.name AS source, t.name AS target, i.kind, i.protocol, i.description "
        "FROM interactions i JOIN implementations s ON s.id = i.source_id "
        "JOIN implementations t ON t.id = i.target_id ORDER BY s.name, t.name")]
    data = {"schema_version": SCHEMA_VERSION, "implementations": impls, "interactions": inter}
    if a.file:
        Path(a.file).write_text(json.dumps(data, indent=2))
        return {"exported": a.file, "implementations": len(impls), "interactions": len(inter)}
    return data


def cmd_import(conn, a):
    data = json.loads(Path(a.file).read_text())
    n = 0
    for d in data.get("implementations", []):
        row = conn.execute("SELECT id FROM implementations WHERE name = ?", (d["name"],)).fetchone()
        vals = (d.get("summary", ""), d.get("description", ""), d.get("language"),
                d.get("status", "active"), d.get("source"))
        ts = now()
        if row:
            iid = row["id"]
            conn.execute("UPDATE implementations SET summary=?, description=?, language=?, status=?, "
                         "source=?, updated_at=? WHERE id=?", (*vals, ts, iid))
        else:
            iid = conn.execute("INSERT INTO implementations(name, summary, description, language, status, "
                               "source, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                               (d["name"], *vals, ts, ts)).lastrowid
        _untomb(conn, "impl", d["name"].lower())
        _set_tags(conn, iid, d.get("tags", []))
        _reindex(conn, iid)
        n += 1
    for e in data.get("interactions", []):
        s, t = _impl_id(conn, e["source"]), _impl_id(conn, e["target"])
        ts = now()
        conn.execute(
            "INSERT INTO interactions(source_id, target_id, kind, protocol, description, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(source_id, target_id, kind) DO UPDATE SET "
            "protocol=excluded.protocol, description=excluded.description, updated_at=excluded.updated_at",
            (s, t, e["kind"], e.get("protocol"), e.get("description", ""), ts, ts))
        _untomb(conn, "inter", ikey(e["source"], e["kind"], e["target"]))
    conn.commit()
    return {"imported_implementations": n, "imported_interactions": len(data.get("interactions", []))}


def cmd_info(conn, a):
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    count = lambda t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    return {"db": path, "env_file": str(envfile.env_path()),
            "storage": a.storage or os.environ.get("SYSDESIGN_STORAGE"),
            "implementations": count("implementations"), "tags": count("tags"),
            "interactions": count("interactions"), "samples": count("samples"),
            "tombstones": count("tombstones"), "designs_dir": str(designs_dir())}


# ---------------------------------------------------------------- remote sync
def cmd_status(conn, a):
    import sync
    return sync.status(conn, a.storage)


def cmd_pull(conn, a):
    import sync
    return sync.pull(conn, a.storage)


def cmd_push(conn, a):
    import sync
    return sync.push(conn, a.storage, force=a.force)


def cmd_sync(conn, a):
    import sync
    return sync.sync(conn, a.storage)


def cmd_auth_google(conn, a):
    from storage import gdrive
    path = envfile.env_path()
    gdrive.authorize(os.environ, lambda tok: envfile.set_key(path, "GDRIVE_REFRESH_TOKEN", tok))
    return {"ok": True, "saved": f"GDRIVE_REFRESH_TOKEN in {path}"}


# ---------------------------------------------------------------- CLI
def build_parser():
    p = argparse.ArgumentParser(prog="sysdb", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", help="override database path")
    sub = p.add_subparsers(dest="cmd", required=True)

    def impl_fields(sp, required):
        sp.add_argument("--summary", required=required, help="one-line summary")
        sp.add_argument("--description", "-d", help="full design text; '@file.md' or '-' for stdin")
        sp.add_argument("--language")
        sp.add_argument("--status", choices=["draft", "active", "deprecated"],
                        default="active" if required else None)
        sp.add_argument("--source", help="repo path, URL or file reference")

    sp = sub.add_parser("add", help="add an implementation")
    sp.add_argument("name")
    impl_fields(sp, True)
    sp.add_argument("--tags", "-t", nargs="*", default=[], help="tags (space or comma separated)")

    sp = sub.add_parser("update", help="update an implementation (by id or name)")
    sp.add_argument("ref")
    sp.add_argument("--name")
    impl_fields(sp, False)
    sp.add_argument("--tags", "-t", nargs="*", help="replace all tags")
    sp.add_argument("--add-tags", nargs="*")
    sp.add_argument("--remove-tags", nargs="*")

    sp = sub.add_parser("get", help="full record + interactions")
    sp.add_argument("ref")

    for name in ("search", "list"):
        sp = sub.add_parser(name, help="full-text search" if name == "search" else "list/filter")
        if name == "search":
            sp.add_argument("query")
        sp.add_argument("--tag", "-t", nargs="*", default=[], help="require ALL these tags")
        sp.add_argument("--status")
        sp.add_argument("--limit", type=int, default=20)

    sub.add_parser("tags", help="all tags with usage counts")

    sp = sub.add_parser("link", help="record how SOURCE interacts with TARGET")
    sp.add_argument("source")
    sp.add_argument("kind", choices=INTERACTION_KINDS)
    sp.add_argument("target")
    sp.add_argument("--protocol")
    sp.add_argument("--description", "-d", default="", help="contract; '@file.md' or '-' for stdin")

    sp = sub.add_parser("unlink", help="remove interaction(s)")
    sp.add_argument("source")
    sp.add_argument("target")
    sp.add_argument("--kind")

    sp = sub.add_parser("delete", help="delete an implementation (and its interactions)")
    sp.add_argument("ref")

    sp = sub.add_parser("graph", help="Mermaid diagram of interactions")
    sp.add_argument("ref", nargs="?")
    sp.add_argument("--depth", type=int, default=1)

    sp = sub.add_parser("export", help="dump everything as JSON")
    sp.add_argument("file", nargs="?")

    sp = sub.add_parser("import", help="upsert from an export JSON")
    sp.add_argument("file")

    sub.add_parser("info", help="database path and counts")

    sub.add_parser("status", help="dry run: what sync would pull and push")
    sub.add_parser("pull", help="download remote, merge into local (latest wins), no upload")
    sp = sub.add_parser("push", help="upload local DB (refuses if remote changed since last sync)")
    sp.add_argument("--force", action="store_true", help="overwrite remote even if it changed")
    sub.add_parser("sync", help="pull + merge + push, retrying on concurrent changes")
    sub.add_parser("auth-google", help="one-time browser sign-in; saves GDRIVE_REFRESH_TOKEN to .env")
    return p


def main(argv=None):
    envfile.load()
    p = build_parser()
    p.add_argument("--storage", help="override SYSDESIGN_STORAGE (gdrive, local, ...)")
    a = p.parse_args(argv)
    conn = connect(a.db)
    try:
        result = globals()[f"cmd_{a.cmd.replace('-', '_')}"](conn, a)
    except Exception as e:  # noqa: BLE001 - report as JSON for the agent
        from storage import StorageError
        if not isinstance(e, (sqlite3.IntegrityError, StorageError)):
            raise
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)
    if isinstance(result, dict) and "error" in result:
        print(json.dumps(result, indent=2), file=sys.stderr)
        sys.exit(1)
    print(result if isinstance(result, str) else json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
