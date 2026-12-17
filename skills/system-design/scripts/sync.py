"""Sync resolver: pull remote DB, cross-check records, merge (latest wins), push.

Identity across devices is the implementation *name* (case-insensitive) and,
for interactions, (source name, kind, target name). Row ids are local only.

Merge rule per record (last-writer-wins):
  * take whichever side has the newer `updated_at` (tie -> local);
  * a tombstone with `deleted_at >= updated_at` deletes it (deletions propagate);
  * an interaction survives only if both endpoints survive.
Tombstones are unioned (newest wins) and dropped once superseded by a newer edit.
"""
import sqlite3
import tempfile
from pathlib import Path

import sysdb
from storage import ConflictError, get_backend

IMPL_FIELDS = ("name", "summary", "description", "language", "status", "source", "created_at", "updated_at")
INTER_FIELDS = ("source", "kind", "target", "protocol", "description", "created_at", "updated_at")
# uid-keyed tables (system-spec skill): entity name -> (table, columns)
UID_TABLES = {
    "sample": ("samples", ("uid", "implementation", "language", "profile", "spec_sha", "note", "files",
                           "created_at", "updated_at")),
    "skill": ("skills", ("uid", "name", "description", "project", "files", "created_at", "updated_at")),
}
MAX_RETRIES = 3


# ------------------------------------------------------------------ snapshot / merge
def snapshot(conn):
    impl = {}
    for r in conn.execute("SELECT * FROM implementations"):
        d = {k: r[k] for k in IMPL_FIELDS}
        d["tags"] = sysdb._tags_of(conn, r["id"])
        impl[r["name"].lower()] = d
    inter = {}
    for r in conn.execute(
            "SELECT s.name AS source, i.kind, t.name AS target, i.protocol, i.description, "
            "i.created_at, i.updated_at FROM interactions i "
            "JOIN implementations s ON s.id = i.source_id JOIN implementations t ON t.id = i.target_id"):
        inter[sysdb.ikey(r["source"], r["kind"], r["target"])] = {k: r[k] for k in INTER_FIELDS}
    tomb = {(r["entity"], r["key"]): r["deleted_at"] for r in conn.execute("SELECT * FROM tombstones")}
    snap = {"impl": impl, "inter": inter, "tomb": tomb}
    for entity, (table, cols) in UID_TABLES.items():
        snap[entity] = {r["uid"]: {c: r[c] for c in cols}
                        for r in conn.execute(f"SELECT {', '.join(cols)} FROM {table}")}
    return snap


def _pick(local, remote, tombs, entity):
    out = {}
    for k in local.keys() | remote.keys():
        l, r = local.get(k), remote.get(k)
        win = l if l and (not r or l["updated_at"] >= r["updated_at"]) else r
        if tombs.get((entity, k), "") < win["updated_at"]:
            out[k] = win
    return out


def merge(local, remote):
    tomb = dict(local["tomb"])
    for k, ts in remote["tomb"].items():
        tomb[k] = max(ts, tomb.get(k, ""))
    impl = _pick(local["impl"], remote["impl"], tomb, "impl")
    inter = {k: v for k, v in _pick(local["inter"], remote["inter"], tomb, "inter").items()
             if v["source"].lower() in impl and v["target"].lower() in impl}
    sample = {k: v for k, v in _pick(local.get("sample", {}), remote.get("sample", {}), tomb, "sample").items()
              if v["implementation"].lower() in impl}
    skill = _pick(local.get("skill", {}), remote.get("skill", {}), tomb, "skill")
    out = {"impl": impl, "inter": inter, "sample": sample, "skill": skill}
    alive = {(e, k) for e, recs in out.items() for k in recs}
    out["tomb"] = {k: v for k, v in tomb.items() if k not in alive}
    return out


LABELS = {
    "impl": lambda v: v["name"],
    "inter": lambda v: f'{v["source"]} -{v["kind"]}-> {v["target"]}',
    "sample": lambda v: f'{v["implementation"]} sample {v["language"]} ({v["uid"][:8]})',
    "skill": lambda v: f'skill {v["name"]}',
}


def diff(before, after):
    """What changes to turn `before` into `after` (names only, for reporting)."""
    out = {}
    for entity, label in LABELS.items():
        b, a = before.get(entity, {}), after.get(entity, {})
        out[entity] = {
            "added": sorted(label(a[k]) for k in a.keys() - b.keys()),
            "updated": sorted(label(a[k]) for k in a.keys() & b.keys() if a[k] != b[k]),
            "deleted": sorted(label(b[k]) for k in b.keys() - a.keys()),
        }
    return out


def _is_empty(d):
    return not any(v for e in d.values() for v in e.values())


# ------------------------------------------------------------------ apply
def apply(conn, local, merged):
    """Make the local DB equal to `merged`, preserving remote timestamps."""
    impl_id = lambda name: conn.execute("SELECT id FROM implementations WHERE name = ?", (name,)).fetchone()["id"]
    with conn:
        for k in local["impl"].keys() - merged["impl"].keys():
            iid = impl_id(local["impl"][k]["name"])
            conn.execute("DELETE FROM impl_fts WHERE rowid = ?", (iid,))
            conn.execute("DELETE FROM implementations WHERE id = ?", (iid,))  # cascades interactions
        for k, v in merged["impl"].items():
            if local["impl"].get(k) == v:
                continue
            vals = [v[f] for f in IMPL_FIELDS]
            if k in local["impl"]:
                iid = impl_id(local["impl"][k]["name"])
                conn.execute("UPDATE implementations SET " + ", ".join(f"{f} = ?" for f in IMPL_FIELDS)
                             + " WHERE id = ?", (*vals, iid))
            else:
                iid = conn.execute(f"INSERT INTO implementations({', '.join(IMPL_FIELDS)}) VALUES "
                                   f"({', '.join('?' * len(IMPL_FIELDS))})", vals).lastrowid
            sysdb._set_tags(conn, iid, v["tags"])
            sysdb._reindex(conn, iid)

        local_inter = snapshot(conn)["inter"]  # after cascades
        for k in local_inter.keys() - merged["inter"].keys():
            v = local_inter[k]
            conn.execute("DELETE FROM interactions WHERE source_id = ? AND target_id = ? AND kind = ?",
                         (impl_id(v["source"]), impl_id(v["target"]), v["kind"]))
        for k, v in merged["inter"].items():
            if local_inter.get(k) == v:
                continue
            conn.execute(
                "INSERT INTO interactions(source_id, target_id, kind, protocol, description, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(source_id, target_id, kind) DO UPDATE SET "
                "protocol = excluded.protocol, description = excluded.description, "
                "created_at = excluded.created_at, updated_at = excluded.updated_at",
                (impl_id(v["source"]), impl_id(v["target"]), v["kind"], v["protocol"], v["description"],
                 v["created_at"], v["updated_at"]))

        for entity, (table, cols) in UID_TABLES.items():
            loc, mer = local.get(entity, {}), merged.get(entity, {})
            for uid in loc.keys() - mer.keys():
                conn.execute(f"DELETE FROM {table} WHERE uid = ?", (uid,))
            for uid, v in mer.items():
                if loc.get(uid) != v:
                    conn.execute(f"INSERT OR REPLACE INTO {table}({', '.join(cols)}) VALUES "
                                 f"({', '.join('?' * len(cols))})", [v[c] for c in cols])

        conn.execute("DELETE FROM tombstones")
        conn.executemany("INSERT INTO tombstones(entity, key, deleted_at) VALUES (?,?,?)",
                         [(e, k, ts) for (e, k), ts in merged["tomb"].items()])
        conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM implementation_tags)")


# ------------------------------------------------------------------ remote helpers
def _fetch_remote(backend, tmpdir):
    path = Path(tmpdir) / "remote.db"
    rev = backend.download(path)
    if rev is None:
        return None, None
    rconn = sysdb.connect(path)  # also migrates an older remote schema
    try:
        return snapshot(rconn), rev
    finally:
        rconn.close()


def _export_file(conn, tmpdir):
    """Consistent single-file copy of the local DB (WAL folded in) for upload."""
    dest = Path(tmpdir) / "upload.db"
    out = sqlite3.connect(dest)
    conn.backup(out)
    out.execute("PRAGMA journal_mode = DELETE")
    out.close()
    return dest


def _rev_key(backend):
    return f"sync_rev:{backend.id}"


# ------------------------------------------------------------------ commands
def status(conn, storage=None):
    backend = get_backend(storage)
    with tempfile.TemporaryDirectory() as tmp:
        remote, rev = _fetch_remote(backend, tmp)
    local = snapshot(conn)
    if remote is None:
        return {"remote": backend.id, "remote_exists": False, "note": "first sync/push will upload local DB"}
    merged = merge(local, remote)
    return {"remote": backend.id, "remote_revision": rev,
            "last_synced_revision": sysdb.meta_get(conn, _rev_key(backend)),
            "incoming_to_local": diff(local, merged), "outgoing_to_remote": diff(remote, merged)}


def pull(conn, storage=None):
    backend = get_backend(storage)
    with tempfile.TemporaryDirectory() as tmp:
        remote, rev = _fetch_remote(backend, tmp)
    if remote is None:
        return {"remote": backend.id, "pulled": False, "note": "remote has no database yet"}
    local = snapshot(conn)
    merged = merge(local, remote)
    apply(conn, local, merged)
    sysdb.meta_set(conn, _rev_key(backend), rev)
    return {"remote": backend.id, "revision": rev, "applied_to_local": diff(local, merged),
            "pending_push": diff(remote, merged)}


def push(conn, storage=None, force=False):
    backend = get_backend(storage)
    current = backend.revision()
    last = sysdb.meta_get(conn, _rev_key(backend))
    if not force and current is not None and current != last:
        return {"error": "remote changed since this device last synced; run `sync` to merge, "
                         "or `push --force` to overwrite it", "remote_revision": current, "last_synced": last}
    with tempfile.TemporaryDirectory() as tmp:
        new_rev = backend.upload(_export_file(conn, tmp), expected_revision=current)
    sysdb.meta_set(conn, _rev_key(backend), new_rev)
    return {"remote": backend.id, "pushed": True, "revision": new_rev, "overwrote": current}


def sync(conn, storage=None):
    backend = get_backend(storage)
    for attempt in range(1, MAX_RETRIES + 1):
        with tempfile.TemporaryDirectory() as tmp:
            remote, rev = _fetch_remote(backend, tmp)
            local = snapshot(conn)
            merged = merge(local, remote) if remote else local
            incoming = diff(local, merged)
            outgoing = diff(remote, merged) if remote else None
            apply(conn, local, merged)
            if remote is not None and _is_empty(outgoing):
                sysdb.meta_set(conn, _rev_key(backend), rev)
                return {"remote": backend.id, "revision": rev, "applied_to_local": incoming,
                        "pushed": False, "note": "remote already up to date"}
            try:
                new_rev = backend.upload(_export_file(conn, tmp), expected_revision=rev)
            except ConflictError:
                continue  # someone pushed meanwhile: re-pull and merge again
        sysdb.meta_set(conn, _rev_key(backend), new_rev)
        return {"remote": backend.id, "revision": new_rev, "attempts": attempt,
                "applied_to_local": incoming,
                "pushed_to_remote": outgoing if outgoing is not None else "initial upload"}
    return {"error": f"remote kept changing; gave up after {MAX_RETRIES} attempts"}
