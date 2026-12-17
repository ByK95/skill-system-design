#!/usr/bin/env python3
"""sysdb — the code store: implementations (samples) and Claude skills, with one search over both.

Two homes, nothing else:
  samples  code that implements something; each record carries its own name, summary, tags,
           language, note, files and (optionally) the git design it follows
  skills   Claude skill folders (SKILL.md + files), with name, summary, tags, project
The catalog is not a table you write to: it is a full-text index rebuilt from those two.
`search` also reads designs/ and workflows/ in the repo on the fly (they live in git only).

DB location: $SYSDESIGN_DB, else ~/.claude/system-design/systems.db
Config is read from the skill's .env (or $SYSDESIGN_ENV); real env vars win.
Every command prints JSON unless noted.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import envfile

DEFAULT_DB = Path.home() / ".claude" / "system-design" / "systems.db"
SCHEMA_VERSION = 6
PROFILES = {
    "static": {"go", "golang", "rust", "java", "kotlin", "csharp", "c#", "cpp", "c++", "c", "swift", "scala",
               "typescript", "ts", "dart", "zig", "haskell", "ocaml", "fsharp", "f#"},
    "dynamic": {"python", "py", "javascript", "js", "node", "ruby", "rb", "php", "lua", "perl", "elixir",
                "clojure", "r", "julia", "bash"},
}


# ---------------------------------------------------------------- paths in the repo (git)
def designs_dir():
    """Human-readable designs (git): $SYSDESIGN_DESIGNS_DIR or <repo>/designs."""
    return Path(os.environ.get("SYSDESIGN_DESIGNS_DIR") or envfile.REPO_DIR / "designs").expanduser()


def workflows_dir():
    """Harvested workflows (git): $SYSDESIGN_WORKFLOWS_DIR or <repo>/workflows."""
    return Path(os.environ.get("SYSDESIGN_WORKFLOWS_DIR") or envfile.REPO_DIR / "workflows").expanduser()


def slug(name):
    return re.sub(r"[^a-z0-9._-]+", "-", (name or "").lower()).strip("-") or "unnamed"


def design_file(name):
    return designs_dir() / slug(name) / "spec.md"


def workflow_file(name):
    return workflows_dir() / slug(name) / "workflow.md"


def now():
    """UTC timestamp with ms; sortable as text and comparable across devices (keep clocks synced)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def profile_for(language):
    lang = (language or "").lower()
    return next((p for p, langs in PROFILES.items() if lang in langs), None)


SCHEMA = """
-- Implementations: code, self-describing. files = JSON {relative_path: text}.
-- design = slug of designs/<design>/spec.md it follows (optional); spec_sha = sha256 of that spec when stored.
CREATE TABLE IF NOT EXISTS samples (
    uid        TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    summary    TEXT NOT NULL DEFAULT '',
    tags       TEXT NOT NULL DEFAULT '[]',
    design     TEXT,
    language   TEXT NOT NULL,
    profile    TEXT,
    spec_sha   TEXT,
    note       TEXT NOT NULL DEFAULT '',
    files      TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Claude skills: a folder with SKILL.md. uid = slug(name). files = JSON {relative_path: text}.
CREATE TABLE IF NOT EXISTS skills (
    uid        TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    summary    TEXT NOT NULL DEFAULT '',
    tags       TEXT NOT NULL DEFAULT '[]',
    project    TEXT,
    files      TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Deletion markers so sync does not resurrect records deleted on another device. entity: sample | skill
CREATE TABLE IF NOT EXISTS tombstones (
    entity     TEXT NOT NULL,
    key        TEXT NOT NULL,
    deleted_at TEXT NOT NULL,
    PRIMARY KEY (entity, key)
);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""
# Derived, never synced: rebuilt from samples + skills.
FTS = """CREATE VIRTUAL TABLE IF NOT EXISTS catalog_fts USING fts5(
    kind UNINDEXED, uid UNINDEXED, name, summary, tags, body, tokenize = 'porter unicode61')"""

COLS = {
    "sample": ("samples", ("uid", "name", "summary", "tags", "design", "language", "profile", "spec_sha", "note",
                           "files", "created_at", "updated_at")),
    "skill": ("skills", ("uid", "name", "summary", "tags", "project", "files", "created_at", "updated_at")),
}


# ---------------------------------------------------------------- connection + migration
def _tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}


def _columns(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def _migrate_v5(conn):
    """v1–v5 had an `implementations` catalog that samples hung off. Fold each implementation's
    summary + tags into its samples, keep skills, drop the rest (designs live in git)."""
    tables = _tables(conn)
    impls = {}
    if "implementations" in tables:
        has_tags = {"tags", "implementation_tags"} <= tables
        for r in conn.execute("SELECT * FROM implementations"):
            tags = [t[0] for t in conn.execute(
                "SELECT t.name FROM tags t JOIN implementation_tags it ON it.tag_id = t.id "
                "WHERE it.implementation_id = ? ORDER BY t.name", (r["id"],))] if has_tags else []
            impls[r["name"].lower()] = {"name": r["name"], "summary": r["summary"], "tags": tags}
    if "samples" in tables and "implementation" in _columns(conn, "samples"):
        old = [dict(r) for r in conn.execute("SELECT * FROM samples")]
        per = {}
        for s in old:
            per[s["implementation"].lower()] = per.get(s["implementation"].lower(), 0) + 1
        conn.execute("ALTER TABLE samples RENAME TO samples_v5")
        conn.executescript(SCHEMA)
        for s in old:
            impl = impls.get(s["implementation"].lower(), {"name": s["implementation"], "summary": "", "tags": []})
            head = re.split(r"[:(\n]", s["note"] or "", 1)[0].strip()
            name = head if (per[s["implementation"].lower()] > 1 and head and len(head) <= 60) else impl["name"]
            conn.execute(
                "INSERT INTO samples(uid, name, summary, tags, design, language, profile, spec_sha, note, files, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (s["uid"], name, impl["summary"], json.dumps(_norm_tags(impl["tags"] + [s["language"]])),
                 slug(impl["name"]), s["language"], s["profile"], s["spec_sha"], s["note"] or "", s["files"],
                 s["created_at"], s["updated_at"]))
        conn.execute("DROP TABLE samples_v5")
    if "skills" in tables and "description" in _columns(conn, "skills"):
        conn.execute("ALTER TABLE skills RENAME COLUMN description TO summary")
    if "skills" in tables and "tags" not in _columns(conn, "skills"):
        conn.execute("ALTER TABLE skills ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")
    for t in ("impl_fts", "interactions", "implementation_tags", "tags", "implementations", "spec_versions",
              "translations"):
        if t in tables:
            conn.execute(f"DROP TABLE {t}")
    conn.execute("DELETE FROM tombstones WHERE entity NOT IN ('sample', 'skill')")


def connect(path=None, backup=True):
    path = Path(path or os.environ.get("SYSDESIGN_DB") or DEFAULT_DB).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    legacy = "implementations" in _tables(conn) or (
        "samples" in _tables(conn) and "implementation" in _columns(conn, "samples"))
    if legacy and backup:  # one copy of the old file before the shape changes
        conn.close()
        bak = path.with_name(path.name + ".v5.bak")
        if not bak.exists():
            shutil.copy2(path, bak)
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    if legacy:
        with conn:
            _migrate_v5(conn)
    conn.execute(FTS)
    if legacy or meta_get(conn, "schema_version") != str(SCHEMA_VERSION):
        reindex_all(conn)
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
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


# ---------------------------------------------------------------- search index (derived)
BODY_MAX = 200_000


def reindex(conn, kind, uid):
    conn.execute("DELETE FROM catalog_fts WHERE kind = ? AND uid = ?", (kind, uid))
    table = COLS[kind][0]
    r = conn.execute(f"SELECT * FROM {table} WHERE uid = ?", (uid,)).fetchone()
    if not r:
        return
    files = json.loads(r["files"])
    extra = [r["note"], r["design"] or "", r["language"]] if kind == "sample" else [r["project"] or ""]
    body = "\n".join(extra + list(files) + [files[p] for p in sorted(files)])[:BODY_MAX]
    conn.execute("INSERT INTO catalog_fts(kind, uid, name, summary, tags, body) VALUES (?,?,?,?,?,?)",
                 (kind, uid, r["name"], r["summary"], " ".join(json.loads(r["tags"])), body))


def reindex_all(conn):
    conn.execute("DELETE FROM catalog_fts")
    for kind, (table, _) in COLS.items():
        for (uid,) in conn.execute(f"SELECT uid FROM {table}").fetchall():
            reindex(conn, kind, uid)


# ---------------------------------------------------------------- helpers
def _norm_tags(tags):
    out = []
    for t in tags or []:
        for part in str(t).split(","):
            part = part.strip().lower()
            if part and part not in out:
                out.append(part)
    return out


def _read_text(value):
    """Allow '@path/to/file.md' or '-' (stdin) for long text."""
    if value is None:
        return None
    if value == "-":
        return sys.stdin.read()
    if value.startswith("@"):
        return Path(value[1:]).expanduser().read_text(encoding="utf-8")
    return value


def _fts_query(text):
    """Free text -> forgiving FTS5 query: each word prefix-matched, OR'd."""
    words = [w for w in "".join(c if c.isalnum() else " " for c in text).split() if w]
    return " OR ".join(f'"{w}"*' for w in words)


def _fail(msg, **extra):
    raise SystemExit(json.dumps({"error": msg, **extra}))


SKIP_DIRS = {".git", "node_modules", "vendor", "target", "dist", "build", "__pycache__", ".venv", "venv", ".idea"}
MAX_FILE, MAX_TOTAL, MAX_FILES = 512 * 1024, 5 * 1024 * 1024, 300


def collect(paths):
    """Text files under paths -> ({relative path: text}, skipped). Binary, large and hidden files are skipped."""
    files, skipped, total = {}, [], 0
    for p in (Path(x).expanduser() for x in paths):
        if p.is_file():
            items = [(p, p.name)]
        elif p.is_dir():
            items = [(f, f.relative_to(p).as_posix()) for f in sorted(p.rglob("*")) if f.is_file()
                     and not any(x in SKIP_DIRS or x.startswith(".") for x in f.relative_to(p).parts)]
        else:
            _fail(f"not found: {p}")
        for f, rel in items:
            try:
                text = f.read_text(encoding="utf-8") if f.stat().st_size <= MAX_FILE else None
            except UnicodeDecodeError:
                text = None
            if text is None or "\x00" in text:
                skipped.append(rel)
                continue
            total += len(text.encode())
            files[rel] = text
            if len(files) > MAX_FILES or total > MAX_TOTAL:
                _fail(f"too large (>{MAX_FILES} files or >5 MiB of text); pass only the relevant files")
    if not files:
        _fail("no text files found")
    return files, skipped


def _write_files(files, out, force):
    out = Path(out).expanduser()
    bad = [p for p in files if Path(p).is_absolute() or ".." in Path(p).parts]
    if bad:
        return {"error": "unsafe paths in the stored record", "paths": bad}
    clash = [p for p in files if (out / p).exists()]
    if clash and not force:
        return {"error": "files already exist (pass --force to overwrite)", "existing": clash}
    for p, t in files.items():
        (out / p).parent.mkdir(parents=True, exist_ok=True)
        (out / p).write_text(t, encoding="utf-8")
    return {"written": str(out), "files": sorted(files)}


def _frontmatter(text):
    meta = {}
    if text.startswith("---"):
        for line in text.splitlines()[1:]:
            if line.strip() == "---":
                break
            k, sep, v = line.partition(":")
            if sep:
                meta[k.strip().lower()] = v.strip().strip("'\"")
    return meta


def _design_text(design):
    f = design_file(design) if design else None
    return f.read_text(encoding="utf-8") if f and f.exists() else None


def _resolve(conn, kind, ref):
    """sample: uid, uid prefix or exact name; skill: name or uid."""
    table = COLS[kind][0]
    if kind == "skill":
        rows = conn.execute("SELECT * FROM skills WHERE uid = ?", (slug(ref),)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM samples WHERE uid LIKE ?", (ref + "%",)).fetchall() or \
            conn.execute("SELECT * FROM samples WHERE lower(name) = lower(?)", (ref,)).fetchall()
    if len(rows) != 1:
        _fail(f"{kind} {ref!r} matched {len(rows)} records",
              matches=[{"uid": r["uid"], "name": r["name"]} for r in rows][:20])
    return rows[0]


def _record(kind, r, files=False):
    d = {k: r[k] for k in COLS[kind][1] if k != "files"}
    d["kind"] = kind
    d["tags"] = json.loads(r["tags"])
    fl = json.loads(r["files"])
    d["files"] = fl if files else sorted(fl)
    if kind == "sample":
        spec = _design_text(r["design"])
        d["stale"] = bool(spec is not None and r["spec_sha"] and r["spec_sha"] != sha(spec))
        d["design_file"] = str(design_file(r["design"])) if spec is not None else None
    return d


# ---------------------------------------------------------------- search / list
def _git_docs():
    """Designs and workflows in the repo: (kind, name, path, text)."""
    out = []
    for kind, d, fname in (("design", designs_dir(), "spec.md"), ("workflow", workflows_dir(), "workflow.md")):
        for f in sorted(d.glob(f"*/{fname}")) if d.exists() else []:
            out.append((kind, f.parent.name, f, f.read_text(encoding="utf-8", errors="replace")))
    return out


def _doc_hits(query, tags, limit):
    words = [w.lower() for w in re.findall(r"\w+", query or "")]
    hits = []
    for kind, name, path, text in _git_docs():
        meta = _frontmatter(text)
        doc_tags = _norm_tags(meta.get("tags", "").strip("[]").split(","))
        if tags and not set(tags) <= set(doc_tags):
            continue
        low = text.lower()
        score = sum(low.count(w) for w in words) + sum(5 for w in words if w in name.lower())
        if words and not score:
            continue
        hit = {"kind": kind, "name": meta.get("name", name), "summary": meta.get("summary", ""),
               "tags": doc_tags, "file": str(path), "_score": score}
        if words:
            i = low.find(next((w for w in words if w in low), words[0]))
            hit["match"] = re.sub(r"\s+", " ", text[max(0, i - 60): i + 100]).strip()
        hits.append(hit)
    hits.sort(key=lambda h: -h["_score"])
    for h in hits:
        h.pop("_score")
    return hits[:limit]


def cmd_search(conn, a):
    tags, kinds = _norm_tags(a.tag), set(a.kind or ["sample", "skill", "design", "workflow"])
    out = []
    db_kinds = kinds & {"sample", "skill"}
    if db_kinds:
        if a.query:
            fq = _fts_query(a.query)
            if not fq:
                return []
            rows = conn.execute(
                "SELECT kind, uid, snippet(catalog_fts, 5, '[', ']', '…', 12) AS snip, "
                "bm25(catalog_fts, 0, 0, 10.0, 5.0, 3.0, 1.0) AS score FROM catalog_fts WHERE catalog_fts MATCH ? "
                "ORDER BY score", (fq,)).fetchall()
        else:
            rows = [{"kind": k, "uid": r["uid"], "snip": None} for k, (t, _) in COLS.items()
                    for r in conn.execute(f"SELECT uid FROM {t} ORDER BY updated_at DESC")]
        for r in rows:
            if r["kind"] not in db_kinds:
                continue
            rec = conn.execute(f"SELECT * FROM {COLS[r['kind']][0]} WHERE uid = ?", (r["uid"],)).fetchone()
            if not rec or (tags and not set(tags) <= set(json.loads(rec["tags"]))):
                continue
            d = {"kind": r["kind"], "uid": rec["uid"], "name": rec["name"], "summary": rec["summary"],
                 "tags": json.loads(rec["tags"])}
            if r["kind"] == "sample":
                d.update(language=rec["language"], design=rec["design"])
            if r["snip"]:
                d["match"] = r["snip"]
            out.append(d)
    if kinds & {"design", "workflow"} and not a.db_only:
        out += [h for h in _doc_hits(a.query, tags, 10 ** 6) if h["kind"] in kinds]
    # --limit applies per kind, so code hits never crowd out designs or the other way round
    seen, kept = {}, []
    for h in out:
        seen[h["kind"]] = seen.get(h["kind"], 0) + 1
        if seen[h["kind"]] <= a.limit:
            kept.append(h)
    return kept


def cmd_list(conn, a):
    a.query = None
    return cmd_search(conn, a)


def cmd_tags(conn, a):
    count = {}
    for _, (table, _) in COLS.items():
        for (t,) in conn.execute(f"SELECT tags FROM {table}"):
            for tag in json.loads(t):
                count[tag] = count.get(tag, 0) + 1
    return [{"name": k, "count": v} for k, v in sorted(count.items(), key=lambda x: (-x[1], x[0]))]


def cmd_get(conn, a):
    """A sample or a skill by uid / name (tries both)."""
    for kind in (a.kind,) if a.kind else ("sample", "skill"):
        try:
            return _record(kind, _resolve(conn, kind, a.ref))
        except SystemExit:
            continue
    _fail(f"no sample or skill matches {a.ref!r}")


# ---------------------------------------------------------------- samples
def _sample_fields(a, old=None):
    return {
        "name": a.name or (old["name"] if old else None),
        "summary": _read_text(a.summary) if a.summary is not None else (old["summary"] if old else ""),
        "note": _read_text(a.note) if a.note is not None else (old["note"] if old else ""),
        "design": slug(a.design) if a.design else (old["design"] if old else None),
        "language": (a.language or (old["language"] if old else "")).lower(),
    }


def cmd_sample_add(conn, a):
    f = _sample_fields(a)
    if not f["name"] or not f["language"]:
        return {"error": "pass --name and --language"}
    profile = a.profile or profile_for(f["language"])
    files, skipped = collect(a.paths)
    spec = _design_text(f["design"])
    tags = _norm_tags((a.tags or []) + [f["language"]])
    ts, uid = now(), str(uuid.uuid4())
    conn.execute("INSERT INTO samples(uid, name, summary, tags, design, language, profile, spec_sha, note, files, "
                 "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                 (uid, f["name"], f["summary"], json.dumps(tags), f["design"], f["language"], profile,
                  sha(spec) if spec else None, f["note"], json.dumps(files, ensure_ascii=False), ts, ts))
    reindex(conn, "sample", uid)
    conn.commit()
    out = _record("sample", _resolve(conn, "sample", uid))
    out["skipped_binary_or_large"] = skipped
    if f["design"] and spec is None:
        out["warning"] = f"no design file {design_file(f['design'])} (kept as a plain reference)"
    return out


def cmd_sample_update(conn, a):
    old = _resolve(conn, "sample", a.ref)
    f = _sample_fields(a, old)
    tags = json.loads(old["tags"])
    if a.tags is not None:
        tags = _norm_tags(a.tags)
    tags = [t for t in tags if t not in _norm_tags(a.remove_tags)] + _norm_tags(a.add_tags)
    files = json.loads(old["files"])
    if a.files:
        files, _ = collect(a.files)
    spec_sha = old["spec_sha"]
    if a.files or a.design or a.restamp:  # code (re)written against the current design
        spec = _design_text(f["design"])
        spec_sha = sha(spec) if spec else None
    conn.execute("UPDATE samples SET name=?, summary=?, tags=?, design=?, language=?, note=?, files=?, spec_sha=?, "
                 "updated_at=? WHERE uid=?",
                 (f["name"], f["summary"], json.dumps(_norm_tags(tags)), f["design"], f["language"], f["note"],
                  json.dumps(files, ensure_ascii=False), spec_sha, now(), old["uid"]))
    reindex(conn, "sample", old["uid"])
    conn.commit()
    return _record("sample", _resolve(conn, "sample", old["uid"]))


def cmd_sample_list(conn, a):
    sql, params = "SELECT * FROM samples WHERE 1=1", []
    if a.design:
        sql += " AND design = ?"
        params.append(slug(a.design))
    if a.language:
        sql += " AND language = ?"
        params.append(a.language.lower())
    return [_record("sample", r) for r in conn.execute(sql + " ORDER BY design, name, created_at", params)]


def cmd_sample_get(conn, a):
    r = _resolve(conn, "sample", a.ref)
    files = json.loads(r["files"])
    if a.out:
        return _write_files(files, a.out, a.force)
    if a.files:
        return "\n".join(f"===== {p} =====\n{t}" for p, t in sorted(files.items()))
    return _record("sample", r)


def cmd_sample_delete(conn, a):
    r = _resolve(conn, "sample", a.ref)
    conn.execute("DELETE FROM samples WHERE uid = ?", (r["uid"],))
    conn.execute("DELETE FROM catalog_fts WHERE kind = 'sample' AND uid = ?", (r["uid"],))
    _tomb(conn, "sample", r["uid"])
    conn.commit()
    return {"deleted": r["uid"], "name": r["name"]}


# ---------------------------------------------------------------- skills
def cmd_skill_add(conn, a):
    folder = Path(a.folder).expanduser()
    if not (folder / "SKILL.md").is_file():
        return {"error": f"no SKILL.md in {folder}"}
    files, skipped = collect([folder])
    fm = _frontmatter(files["SKILL.md"])
    name = a.name or fm.get("name") or folder.resolve().name
    old = conn.execute("SELECT * FROM skills WHERE uid = ?", (slug(name),)).fetchone()
    summary = _read_text(a.summary) or (old["summary"] if old else None) or fm.get("description", "")
    tags = _norm_tags(a.tags) if a.tags is not None else (json.loads(old["tags"]) if old else [])
    project = a.project if a.project is not None else (old["project"] if old else None)
    uid, ts = slug(name), now()
    conn.execute("INSERT OR REPLACE INTO skills(uid, name, summary, tags, project, files, created_at, updated_at) "
                 "VALUES (?,?,?,?,?,?,?,?)",
                 (uid, name, summary.strip(), json.dumps(tags), project, json.dumps(files, ensure_ascii=False),
                  old["created_at"] if old else ts, ts))
    _untomb(conn, "skill", uid)
    reindex(conn, "skill", uid)
    conn.commit()
    out = _record("skill", _resolve(conn, "skill", uid))
    out.update(updated=old is not None, skipped_binary_or_large=skipped)
    return out


def cmd_skill_update(conn, a):
    old = _resolve(conn, "skill", a.ref)
    tags = _norm_tags(a.tags) if a.tags is not None else json.loads(old["tags"])
    tags = [t for t in tags if t not in _norm_tags(a.remove_tags)] + _norm_tags(a.add_tags)
    conn.execute("UPDATE skills SET summary=?, tags=?, project=?, updated_at=? WHERE uid=?",
                 (_read_text(a.summary) if a.summary is not None else old["summary"], json.dumps(_norm_tags(tags)),
                  a.project if a.project is not None else old["project"], now(), old["uid"]))
    reindex(conn, "skill", old["uid"])
    conn.commit()
    return _record("skill", _resolve(conn, "skill", old["uid"]))


def cmd_skill_list(conn, a):
    sql, params = "SELECT * FROM skills", []
    if a.project:
        sql += " WHERE project = ? COLLATE NOCASE"
        params.append(a.project)
    return [_record("skill", r) for r in conn.execute(sql + " ORDER BY name", params)]


def cmd_skill_get(conn, a):
    r = _resolve(conn, "skill", a.ref)
    if a.files:
        return "\n".join(f"===== {p} =====\n{t}" for p, t in sorted(json.loads(r["files"]).items()))
    return _record("skill", r)


def cmd_skill_install(conn, a):
    """Write the skill to DEST/<uid>/ (DEST = ~/.claude/skills or <repo>/.claude/skills)."""
    r = _resolve(conn, "skill", a.ref)
    res = _write_files(json.loads(r["files"]), Path(a.dest).expanduser() / r["uid"], a.force)
    return {"installed": res.pop("written"), **res} if "written" in res else res


def cmd_skill_delete(conn, a):
    r = _resolve(conn, "skill", a.ref)
    conn.execute("DELETE FROM skills WHERE uid = ?", (r["uid"],))
    conn.execute("DELETE FROM catalog_fts WHERE kind = 'skill' AND uid = ?", (r["uid"],))
    _tomb(conn, "skill", r["uid"])
    conn.commit()
    return {"deleted": r["name"]}


# ---------------------------------------------------------------- backup / info
def cmd_export(conn, a):
    data = {"schema_version": SCHEMA_VERSION}
    for kind, (table, cols) in COLS.items():
        data[table] = [{c: (json.loads(r[c]) if c in ("tags", "files") else r[c]) for c in cols}
                       for r in conn.execute(f"SELECT * FROM {table} ORDER BY name")]
    if a.file:
        Path(a.file).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"exported": a.file, **{t: len(data[t]) for t in ("samples", "skills")}}
    return data


def cmd_import(conn, a):
    data = json.loads(Path(a.file).read_text(encoding="utf-8"))
    n = {}
    for kind, (table, cols) in COLS.items():
        for d in data.get(table, []):
            vals = [json.dumps(d.get(c, [] if c == "tags" else {}), ensure_ascii=False) if c in ("tags", "files")
                    else d.get(c) for c in cols]
            conn.execute(f"INSERT OR REPLACE INTO {table}({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                         vals)
            _untomb(conn, kind, d["uid"])
            reindex(conn, kind, d["uid"])
            n[table] = n.get(table, 0) + 1
    conn.commit()
    return {"imported": n}


def cmd_info(conn, a):
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    count = lambda t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
    return {"db": path, "env_file": str(envfile.env_path()), "schema_version": SCHEMA_VERSION,
            "storage": a.storage or os.environ.get("SYSDESIGN_STORAGE"),
            "samples": count("samples"), "skills": count("skills"), "tombstones": count("tombstones"),
            "designs_dir (git)": str(designs_dir()), "workflows_dir (git)": str(workflows_dir())}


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
    p.add_argument("--storage", help="override SYSDESIGN_STORAGE (gdrive, local, ...)")
    sub = p.add_subparsers(dest="cmd", required=True)

    kinds = ("sample", "skill", "design", "workflow")
    for name in ("search", "list"):
        sp = sub.add_parser(name, help="one search over samples, skills, designs and workflows" if name == "search"
                            else "everything, newest first")
        if name == "search":
            sp.add_argument("query")
        sp.add_argument("--kind", "-k", nargs="*", choices=kinds, help="limit to these kinds")
        sp.add_argument("--tag", "-t", nargs="*", default=[], help="require ALL these tags")
        sp.add_argument("--db-only", action="store_true", help="skip designs/workflows in the repo")
        sp.add_argument("--limit", type=int, default=20)
    sub.add_parser("tags", help="tags in use, with counts")
    sp = sub.add_parser("get", help="a sample or skill by uid or name")
    sp.add_argument("ref")
    sp.add_argument("--kind", choices=("sample", "skill"))

    def meta_args(sp, add):
        sp.add_argument("--summary", "-s", help="one line; '@file' or '-' for stdin")
        sp.add_argument("--tags", "-t", nargs="*", help="replace tags" if not add else "tags")
        if not add:
            sp.add_argument("--add-tags", nargs="*")
            sp.add_argument("--remove-tags", nargs="*")

    smp = sub.add_parser("sample", help="implementations (code)").add_subparsers(dest="sub", required=True)
    sp = smp.add_parser("add", help="store code as a new sample")
    sp.add_argument("paths", nargs="+", help="files or directories")
    sp.add_argument("--name", "-n", required=True)
    sp.add_argument("--language", "-l", required=True)
    sp.add_argument("--design", help="designs/<design>/spec.md this code follows")
    sp.add_argument("--profile", choices=("static", "dynamic"))
    sp.add_argument("--note", "-m", help="what is in it, how to run it")
    meta_args(sp, True)
    sp = smp.add_parser("update", help="change a sample's metadata or replace its files")
    sp.add_argument("ref", help="uid, uid prefix or exact name")
    sp.add_argument("--name", "-n")
    sp.add_argument("--language", "-l")
    sp.add_argument("--design")
    sp.add_argument("--note", "-m")
    sp.add_argument("--files", nargs="+", help="replace the stored files with these files/dirs")
    sp.add_argument("--restamp", action="store_true", help="mark as matching the current design (clears stale)")
    meta_args(sp, False)
    sp = smp.add_parser("list", help="samples; stale = its design changed since it was stored")
    sp.add_argument("--design")
    sp.add_argument("--language", "-l")
    sp = smp.add_parser("get", help="metadata; --files prints the code; --out writes it")
    sp.add_argument("ref")
    sp.add_argument("--files", action="store_true")
    sp.add_argument("--out", "-o")
    sp.add_argument("--force", action="store_true")
    sp = smp.add_parser("delete", help="delete a sample")
    sp.add_argument("ref")

    sk = sub.add_parser("skill", help="Claude skills").add_subparsers(dest="sub", required=True)
    sp = sk.add_parser("add", help="store or refresh a skill folder (one with SKILL.md)")
    sp.add_argument("folder")
    sp.add_argument("--name", help="default: SKILL.md front-matter name, else the folder name")
    sp.add_argument("--project")
    meta_args(sp, True)
    sp.add_argument("--description", "-d", dest="summary", help=argparse.SUPPRESS)
    sp = sk.add_parser("update", help="change a skill's summary, tags or project")
    sp.add_argument("ref")
    sp.add_argument("--project")
    meta_args(sp, False)
    sp = sk.add_parser("list", help="stored skills")
    sp.add_argument("--project")
    sp = sk.add_parser("get", help="metadata, or every file's text with --files")
    sp.add_argument("ref")
    sp.add_argument("--files", action="store_true")
    sp = sk.add_parser("install", help="write the skill to DEST/<name>/")
    sp.add_argument("ref")
    sp.add_argument("dest", help="e.g. ~/.claude/skills or <repo>/.claude/skills")
    sp.add_argument("--force", action="store_true")
    sp = sk.add_parser("delete", help="delete a stored skill")
    sp.add_argument("ref")

    sp = sub.add_parser("export", help="dump samples and skills as JSON")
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
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to a legacy code page
        sys.stdout.reconfigure(encoding="utf-8")
    envfile.load()
    a = build_parser().parse_args(argv)
    conn = connect(a.db)
    try:
        cmd = a.cmd.replace("-", "_") + (f"_{a.sub}" if a.cmd in ("sample", "skill") else "")
        result = globals()[f"cmd_{cmd}"](conn, a)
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
