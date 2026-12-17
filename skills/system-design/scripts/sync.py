"""Sync resolver: pull remote DB, cross-check records, merge (latest wins), push.

Two record types, both keyed by uid: samples (code) and skills. Row content travels whole,
so a record's name, summary, tags and files never drift apart.

Merge rule per record (last-writer-wins):
  * take whichever side has the newer `updated_at` (tie -> local);
  * a tombstone with `deleted_at >= updated_at` deletes it (deletions propagate).
Tombstones are unioned (newest wins) and dropped once superseded by a newer edit.
The search index is derived and rebuilt locally after a merge; it is never compared.
"""
import sqlite3
import tempfile
from pathlib import Path

import sysdb
from storage import ConflictError, get_backend

MAX_RETRIES = 3


# ------------------------------------------------------------------ snapshot / merge
def snapshot(conn):
    snap = {"tomb": {(r["entity"], r["key"]): r["deleted_at"] for r in conn.execute("SELECT * FROM tombstones")}}
    for entity, (table, cols) in sysdb.COLS.items():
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
    out = {e: _pick(local.get(e, {}), remote.get(e, {}), tomb, e) for e in sysdb.COLS}
    alive = {(e, k) for e in sysdb.COLS for k in out[e]}
    out["tomb"] = {k: v for k, v in tomb.items() if k not in alive}
    return out


def _label(entity, v):
    return f'{entity} {v["name"]} ({v["uid"][:8]})' if entity == "sample" else f'{entity} {v["name"]}'


def diff(before, after):
    """What changes to turn `before` into `after` (labels only, for reporting)."""
    out = {}
    for e in sysdb.COLS:
        b, a = before.get(e, {}), after.get(e, {})
        out[e] = {
            "added": sorted(_label(e, a[k]) for k in a.keys() - b.keys()),
            "updated": sorted(_label(e, a[k]) for k in a.keys() & b.keys() if a[k] != b[k]),
            "deleted": sorted(_label(e, b[k]) for k in b.keys() - a.keys()),
        }
    return out


def _is_empty(d):
    return not any(v for e in d.values() for v in e.values())


# ------------------------------------------------------------------ apply
def apply(conn, local, merged):
    """Make the local DB equal to `merged`, preserving remote timestamps."""
    with conn:
        for entity, (table, cols) in sysdb.COLS.items():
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
        sysdb.reindex_all(conn)


# ------------------------------------------------------------------ remote helpers
def _fetch_remote(backend, tmpdir):
    path = Path(tmpdir) / "remote.db"
    rev = backend.download(path)
    if rev is None:
        return None, None
    rconn = sysdb.connect(path, backup=False)  # also migrates an older remote schema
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
