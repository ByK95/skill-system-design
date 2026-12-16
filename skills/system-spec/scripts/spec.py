#!/usr/bin/env python3
"""spec — human-readable system designs for the system-spec skill.

Designs are Markdown files in the repo (designs/<name>/spec.md, versioned by
git, with a generated diagrams.md that GitHub renders). Code samples that
implement a design live in the shared system-design SQLite DB and sync with it.

Text commands (get, diff, render, template, sample get) print text; the rest print JSON.
"""
import argparse
import hashlib
import html
import json
import re
import subprocess
import sys
import uuid
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR.parent / "system-design" / "scripts"))
import envfile  # noqa: E402
import sysdb    # noqa: E402

BASE_TYPES = {"string", "int", "float", "decimal", "bool", "time", "duration", "bytes", "uuid", "json", "any"}
SECTION_ALIASES = {
    "purpose": "purpose", "overview": "purpose",
    "data": "data", "data model": "data", "entities": "data",
    "state": "state",
    "mutations": "mutations", "commands": "mutations",
    "queries": "queries", "reads": "queries",
    "components": "components", "interfaces": "components",
    "flows": "flows", "flow": "flows",
    "rules": "rules", "invariants": "rules", "core rules": "rules",
    "interactions": "interactions", "dependencies": "interactions",
    "concurrency": "concurrency",
    "errors": "errors", "edge cases": "errors", "errors and edge cases": "errors",
    "notes": "notes", "design notes": "notes",
}
PROFILES = {
    "static": {"go", "golang", "rust", "java", "kotlin", "csharp", "c#", "cpp", "c++", "c", "swift", "scala",
               "typescript", "ts", "dart", "zig", "haskell", "ocaml", "fsharp", "f#"},
    "dynamic": {"python", "py", "javascript", "js", "node", "ruby", "rb", "php", "lua", "perl", "elixir",
                "clojure", "r", "julia", "bash"},
}


# =================================================================== parsing
def _clean(s):
    return re.sub(r"\*\*|`", "", s or "").strip()


def _front_matter(text):
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    meta = {}
    for line in text[4:end].splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            k, _, v = line.partition(":")
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                v = [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()]
            meta[k.strip().lower()] = v
    return meta, text[end + 4:].lstrip("\n")


def _split(body):
    """-> title, preamble lines, {section_key: {"title", "lines", "subs": [{"title", "lines"}]}}, unknown"""
    title, pre, sections, unknown = None, [], {}, []
    cur_sec = cur_sub = None
    in_code = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
        m = None if in_code else re.match(r"^(#{1,3})\s+(.*?)\s*#*\s*$", line)
        if m and len(m.group(1)) == 1 and title is None:
            title = _clean(m.group(2))
            continue
        if m and len(m.group(1)) == 2:
            t = _clean(m.group(2))
            key = SECTION_ALIASES.get(t.lower())
            if not key:
                unknown.append(t)
                key = "x:" + t.lower()
            cur_sec = sections.setdefault(key, {"title": t, "lines": [], "subs": []})
            cur_sub = None
            continue
        if m and len(m.group(1)) == 3 and cur_sec is not None:
            cur_sub = {"title": _clean(m.group(2)), "lines": []}
            cur_sec["subs"].append(cur_sub)
            continue
        (cur_sub["lines"] if cur_sub else cur_sec["lines"] if cur_sec else pre).append(line)
    return title, pre, sections, unknown


def _cells(line):
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") else s
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def _table(lines):
    """First Markdown table in lines -> list of dicts keyed by lowercase header."""
    block, started = [], False
    for line in lines:
        if line.strip().startswith("|"):
            block.append(line)
            started = True
        elif started:
            break
    if len(block) < 2:
        return []
    head = [_clean(h).lower() for h in _cells(block[0])]
    rows = []
    for line in block[1:]:
        if re.match(r"^\s*\|?(\s*:?-+:?\s*\|)*\s*:?-+:?\s*\|?\s*$", line):
            continue
        vals = _cells(line)
        rows.append({h: (vals[i] if i < len(vals) else "") for i, h in enumerate(head)})
    return rows


def _prose(lines):
    return "\n".join(l for l in lines if not l.strip().startswith("|")).strip()


def _col(row, *names):
    for n in names:
        if n in row:
            return row[n]
    return ""


STEP_RE = re.compile(r"^\s*(\d+)\.\s+`?([\w\-]+)`?\s*(?:->|→)\s*`?([\w\-]+)(?:\.([\w\-]+))?`?\s*(?:\(([^)]*)\))?\s*(?::\s*(.*))?$")
RULE_RE = re.compile(r"^\s*[-*]\s+(?:\*\*)?([A-Z][A-Z0-9]*-?\d+)(?:\*\*)?\s*[:.\-–]?\s*(.*)$")


def parse(text):
    meta, body = _front_matter(text)
    title, pre, secs, unknown = _split(body)
    summary = meta.get("summary") or next(
        (l.strip()[1:].strip() for l in pre if l.strip().startswith(">")), "")
    tags = meta.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    actors = meta.get("actors", [])
    if isinstance(actors, str):
        actors = [a.strip() for a in actors.split(",") if a.strip()]
    sec = lambda k: secs.get(k, {"title": k, "lines": [], "subs": []})

    entities = []
    for sub in sec("data")["subs"]:
        entities.append({
            "name": sub["title"], "description": _prose(sub["lines"]),
            "fields": [{"name": _clean(_col(r, "field", "name")), "type": _clean(_col(r, "type")),
                        "required": _clean(_col(r, "required", "req")).lower() in ("yes", "y", "true", "✓", "x"),
                        "default": _clean(_col(r, "default")), "description": _col(r, "description", "notes")}
                       for r in _table(sub["lines"])]})

    st = sec("state")
    owner = None
    for l in st["lines"]:
        m = re.match(r"^\s*(?:[-*]\s*)?(?:\*\*)?owner(?:\*\*)?\s*:\s*`?([\w\-]+)`?", l, re.I)
        if m:
            owner = m.group(1)
    state = {"owner": owner, "description": _prose([l for l in st["lines"] if not re.search(r"owner\s*:", l, re.I)]),
             "fields": [{"name": _clean(_col(r, "field", "name")), "type": _clean(_col(r, "type")),
                         "description": _col(r, "description")} for r in _table(st["lines"])]}

    mutations = [{"name": _clean(_col(r, "mutation", "name")), "input": _clean(_col(r, "input")),
                  "effect": _col(r, "effect", "description"), "emits": _clean(_col(r, "emits", "events"))}
                 for r in _table(sec("mutations")["lines"])]

    queries = [{"name": _clean(_col(r, "query", "name")), "input": _clean(_col(r, "input")),
                "output": _clean(_col(r, "output", "returns")), "description": _col(r, "description")}
               for r in _table(sec("queries")["lines"])]

    components = []
    for sub in sec("components")["subs"]:
        components.append({
            "name": sub["title"], "description": _prose(sub["lines"]),
            "operations": [{"name": _clean(_col(r, "operation", "name")), "input": _clean(_col(r, "input")),
                            "output": _clean(_col(r, "output", "returns")), "errors": _clean(_col(r, "errors")),
                            "description": _col(r, "description")} for r in _table(sub["lines"])]})

    flows = []
    for sub in sec("flows")["subs"]:
        steps, notes = [], []
        for l in sub["lines"]:
            m = STEP_RE.match(l)
            if m:
                steps.append({"n": int(m.group(1)), "from": m.group(2), "to": m.group(3), "op": m.group(4),
                              "args": (m.group(5) or "").strip(), "text": (m.group(6) or "").strip()})
            elif re.match(r"^\s*\d+\.\s+", l):
                steps.append({"n": int(l.split(".")[0]), "from": None, "to": None, "op": None, "args": "",
                              "text": l.split(".", 1)[1].strip()})
            elif l.strip():
                notes.append(l.strip())
        flows.append({"name": sub["title"], "steps": steps, "notes": "\n".join(notes)})

    rules, auto = [], 0
    for l in sec("rules")["lines"]:
        m = RULE_RE.match(l)
        if m:
            rules.append({"id": m.group(1), "text": m.group(2).strip(), "auto_id": False})
        elif re.match(r"^\s*[-*]\s+\S", l):
            auto += 1
            rules.append({"id": f"R{auto}?", "text": l.strip()[1:].strip(), "auto_id": True})

    interactions = [{"kind": _clean(_col(r, "kind")), "target": _clean(_col(r, "target", "system")),
                     "protocol": _clean(_col(r, "protocol")), "description": _col(r, "description", "contract")}
                    for r in _table(sec("interactions")["lines"])]

    return {
        "name": meta.get("name") or title, "summary": summary, "tags": tags, "actors": actors,
        "language": meta.get("language") or None, "meta": meta,
        "purpose": _prose(sec("purpose")["lines"]), "entities": entities, "state": state,
        "mutations": mutations, "queries": queries, "components": components, "flows": flows, "rules": rules,
        "interactions": interactions, "concurrency": _prose(sec("concurrency")["lines"]),
        "errors": _prose(sec("errors")["lines"]), "notes": _prose(sec("notes")["lines"]),
        "unknown_sections": unknown,
    }


# =================================================================== validation
def _type_refs(t, entities):
    """Validate a neutral type; return (problems, refs:[(entity, many, is_ref)])."""
    t = t.strip().rstrip("?")
    m = re.fullmatch(r"(list|set)<(.+)>", t)
    if m:
        probs, refs = _type_refs(m.group(2), entities)
        return probs, [(e, True, r) for e, _, r in refs]
    m = re.fullmatch(r"map<([^,]+),(.+)>", t)
    if m:
        p1, _ = _type_refs(m.group(1), entities)
        p2, refs = _type_refs(m.group(2), entities)
        return p1 + p2, [(e, True, r) for e, _, r in refs]
    m = re.fullmatch(r"ref<([\w\-]+)>", t)
    if m:
        return ([] if m.group(1) in entities else [f"ref to unknown entity {m.group(1)!r}"]), [(m.group(1), False, True)]
    if re.fullmatch(r"enum\(([^)]+)\)", t):
        return [], []
    if t in BASE_TYPES:
        return [], []
    if t in entities:
        return [], [(t, False, False)]
    return [f"unknown type {t!r}"], []


def validate(s):
    errors, warnings = [], []
    if not s["name"]:
        errors.append("missing name (H1 title or front matter `name:`)")
    if not s["summary"]:
        errors.append("missing one-line summary (`> ...` under the title or front matter `summary:`)")
    ents = {e["name"] for e in s["entities"]}

    def dupes(items, what):
        seen = set()
        for i in items:
            if i in seen:
                errors.append(f"duplicate {what} {i!r}")
            seen.add(i)

    dupes([e["name"] for e in s["entities"]], "entity")
    for e in s["entities"]:
        if not e["fields"]:
            warnings.append(f"entity {e['name']!r} has no field table")
        dupes([f["name"] for f in e["fields"]], f"field in {e['name']}")
        for f in e["fields"]:
            for p in _type_refs(f["type"], ents)[0]:
                errors.append(f"{e['name']}.{f['name']}: {p}")
    for f in s["state"]["fields"]:
        for p in _type_refs(f["type"], ents)[0]:
            errors.append(f"state.{f['name']}: {p}")
    if s["state"]["fields"] and not s["state"]["owner"]:
        errors.append("State has fields but no `Owner: <StoreName>` — exactly one owner must control mutations")
    if s["mutations"] and not s["state"]["fields"]:
        warnings.append("Mutations declared but State has no fields")
    if s["state"]["fields"] and not s["mutations"]:
        warnings.append("State declared but no Mutations — how does it change?")
    dupes([m["name"] for m in s["mutations"]] + [q["name"] for q in s["queries"]], "mutation/query")
    dupes([c["name"] for c in s["components"]], "component")
    for c in s["components"]:
        dupes([o["name"] for o in c["operations"]], f"operation in {c['name']}")

    comps = {c["name"]: {o["name"] for o in c["operations"]} for c in s["components"]}
    owner = s["state"]["owner"]
    muts = {m["name"] for m in s["mutations"]} | {q["name"] for q in s["queries"]}
    externals = {i["target"] for i in s["interactions"]}
    known = set(comps) | externals | set(s["actors"]) | ({owner} if owner else set())
    for fl in s["flows"]:
        if not fl["steps"]:
            warnings.append(f"flow {fl['name']!r} has no numbered steps")
        for st in fl["steps"]:
            where = f"flow {fl['name']!r} step {st['n']}"
            if st["to"] is None:
                warnings.append(f"{where}: not in `N. From -> To.operation: text` form")
                continue
            for p in (st["from"], st["to"]):
                if p not in known:
                    warnings.append(f"{where}: unknown participant {p!r} (declare it as a component, "
                                    f"external interaction, state owner, or in front matter `actors:`)")
            if st["op"] and st["to"] in comps and st["op"] not in comps[st["to"]]:
                warnings.append(f"{where}: {st['to']} has no operation {st['op']!r}")
            if st["op"] and st["to"] == owner and owner not in comps and st["op"] not in muts:
                warnings.append(f"{where}: {owner}.{st['op']} is not a declared mutation or query")
    dupes([r["id"] for r in s["rules"] if not r["auto_id"]], "rule id")
    if any(r["auto_id"] for r in s["rules"]):
        warnings.append("some rules have no id — prefix them like `- **R1**: ...` so code/tests can reference them")
    for i in s["interactions"]:
        if i["kind"] not in sysdb.INTERACTION_KINDS:
            errors.append(f"interaction kind {i['kind']!r} not in {list(sysdb.INTERACTION_KINDS)}")
    for u in s["unknown_sections"]:
        warnings.append(f"unknown section {u!r} (kept as text)")
    return {"ok": not errors, "errors": errors, "warnings": warnings}


# =================================================================== rendering
def _id(s):
    return re.sub(r"\W+", "_", s).strip("_") or "x"


def _txt(s, n=60):
    s = re.sub(r'[;"{}#]', "", s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def mermaid_er(s):
    ents = {e["name"] for e in s["entities"]}
    if not ents:
        return None
    out, rels = ["erDiagram"], []
    for e in s["entities"]:
        out.append(f"    {_id(e['name'])} {{")
        for f in e["fields"]:
            key = " PK" if f["name"].lower() == "id" else (" FK" if "ref<" in f["type"] else "")
            desc = f' "{_txt(f["description"], 40)}"' if f["description"] else ""
            out.append(f"        {_id(f['type'])} {_id(f['name'])}{key}{desc}")
            for target, many, is_ref in _type_refs(f["type"], ents)[1]:
                if target in ents:
                    card = ("||--o{" if many else "}o--||") if is_ref else ("||--o{" if many else "||--||")
                    rels.append(f"    {_id(e['name'])} {card} {_id(target)} : {_id(f['name'])}")
        out.append("    }")
    return "\n".join(out + rels)


def _cls_type(t):
    """Mermaid generics: <> -> ~~, and commas *inside* generics -> _ (top-level commas stay)."""
    out, depth = [], 0
    for ch in t:
        if ch == "<":
            depth += 1
            out.append("~")
        elif ch == ">":
            depth -= 1
            out.append("~")
        elif ch == "," and depth > 0:
            out.append("_")
        elif ch == " " and depth > 0:
            continue
        else:
            out.append(ch)
    return "".join(out)


def mermaid_class(s):
    owner = s["state"]["owner"]
    if not s["components"] and not owner:
        return None
    out = ["classDiagram"]
    for c in s["components"]:
        out.append(f"    class {_id(c['name'])} {{\n        <<interface>>")
        for o in c["operations"]:
            ret = f" {_cls_type(o['output'])}" if o["output"] else ""
            out.append(f"        +{_id(o['name'])}({_txt(_cls_type(o['input']), 40)}){ret}")
        out.append("    }")
    if owner and owner not in {c["name"] for c in s["components"]}:
        out.append(f"    class {_id(owner)} {{\n        <<store>>")
        for f in s["state"]["fields"]:
            out.append(f"        -{_id(f['name'])} : {_cls_type(f['type'])}")
        for m in s["mutations"]:
            out.append(f"        +{_id(m['name'])}({_txt(_cls_type(m['input']), 40)})")
        for q in s["queries"]:
            ret = f" {_cls_type(q['output'])}" if q["output"] else ""
            out.append(f"        +{_id(q['name'])}({_txt(_cls_type(q['input']), 40)}){ret}")
        out.append("    }")
    classes = {c["name"] for c in s["components"]} | ({owner} if owner else set())
    seen = set()
    for fl in s["flows"]:
        for st in fl["steps"]:
            if st["from"] in classes and st["to"] in classes and st["from"] != st["to"]:
                edge = (st["from"], st["to"])
                if edge not in seen:
                    seen.add(edge)
                    out.append(f"    {_id(st['from'])} ..> {_id(st['to'])} : uses")
    return "\n".join(out)


def mermaid_sequence(flow):
    if not flow["steps"]:
        return None
    out, parts = ["sequenceDiagram", "    autonumber"], []
    for st in flow["steps"]:
        for p in (st["from"], st["to"]):
            if p and p not in parts:
                parts.append(p)
    for p in parts:
        out.append(f"    participant {_id(p)} as {p}")
    for st in flow["steps"]:
        if st["to"] is None:
            if parts:
                out.append(f"    Note over {_id(parts[0])}: {_txt(st['text'], 80)}")
            continue
        msg = (st["op"] or "") + (f"({_txt(st['args'], 30)})" if st["op"] else "")
        if st["text"]:
            msg = f"{msg} — {_txt(st['text'], 60)}" if msg else _txt(st["text"], 60)
        out.append(f"    {_id(st['from'])}->>{_id(st['to'])}: {msg or ' '}")
    return "\n".join(out)


def mermaid_interactions(s):
    if not s["interactions"]:
        return None
    out = ["flowchart LR", f'    self["{s["name"]}"]']
    for i in s["interactions"]:
        label = i["kind"] + (f" / {i['protocol']}" if i["protocol"] else "")
        out.append(f'    self -- "{_txt(label, 40)}" --> {_id(i["target"])}["{i["target"]}"]')
    return "\n".join(out)


def diagrams(s):
    d = [("Data model", mermaid_er(s)), ("Components & state owner", mermaid_class(s))]
    d += [(f"Flow: {f['name']}", mermaid_sequence(f)) for f in s["flows"]]
    d.append(("External interactions", mermaid_interactions(s)))
    return [(t, m) for t, m in d if m]


def render_markdown(s):
    out = [f"# {s['name']} — diagrams", ""]
    for title, m in diagrams(s):
        out += [f"## {title}", "", "```mermaid", m, "```", ""]
    return "\n".join(out)


def _html_table(rows, cols):
    if not rows:
        return ""
    e = html.escape
    head = "".join(f"<th>{e(c)}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{e(str(r.get(c.lower(), '')))}</td>" for c in cols) + "</tr>"
                   for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_html(s, version_label=""):
    e = html.escape
    parts = [f"<h1>{e(s['name'])}</h1><p class=sum>{e(s['summary'])}</p>",
             f"<p class=meta>{e(version_label)} · tags: {e(', '.join(s['tags']) or '—')}</p>"]
    if s["purpose"]:
        parts.append(f"<h2>Purpose</h2><p>{e(s['purpose'])}</p>")
    if s["entities"]:
        parts.append("<h2>Data</h2>")
        for ent in s["entities"]:
            rows = [{**f, "required": "yes" if f["required"] else ""} for f in ent["fields"]]
            parts.append(f"<h3>{e(ent['name'])}</h3>{_html_table(rows, ['Name', 'Type', 'Required', 'Default', 'Description'])}")
    if s["state"]["fields"]:
        parts.append(f"<h2>State <small>owner: {e(s['state']['owner'] or '—')}</small></h2>"
                     + _html_table(s["state"]["fields"], ["Name", "Type", "Description"]))
    if s["mutations"]:
        parts.append("<h2>Mutations</h2>" + _html_table(s["mutations"], ["Name", "Input", "Effect", "Emits"]))
    if s["queries"]:
        parts.append("<h2>Queries <small>(read-only)</small></h2>" + _html_table(s["queries"], ["Name", "Input", "Output", "Description"]))
    if s["components"]:
        parts.append("<h2>Components</h2>")
        for c in s["components"]:
            parts.append(f"<h3>{e(c['name'])}</h3><p>{e(c['description'])}</p>"
                         + _html_table(c["operations"], ["Name", "Input", "Output", "Errors", "Description"]))
    if s["rules"]:
        parts.append("<h2>Rules</h2>" + _html_table(s["rules"], ["Id", "Text"]))
    for title, m in diagrams(s):
        parts.append(f"<h2>{e(title)}</h2><pre class=mermaid>{e(m)}</pre>")
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{e(s['name'])} — spec</title>
<style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1f2328}}
table{{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem;font-size:14px}}
th,td{{border:1px solid #d0d7de;padding:6px 10px;text-align:left;vertical-align:top}}
th{{background:#f6f8fa}} .sum{{font-size:1.1rem}} .meta{{color:#656d76}} small{{color:#656d76;font-weight:400}}
pre.mermaid{{background:#fff;border:1px solid #d0d7de;border-radius:6px;padding:1rem}}
</style></head><body>{''.join(parts)}
<script type="module">import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
mermaid.initialize({{startOnLoad:true,securityLevel:"strict"}});</script></body></html>"""


# =================================================================== designs (files in the repo)
def _impl_name(conn, ref):
    return sysdb._row(conn, sysdb._impl_id(conn, ref))["name"]


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _design_text(name):
    f = sysdb.design_file(name)
    return f.read_text() if f.exists() else None


def _load(conn, target):
    """target is a spec .md file or a design/implementation name -> (text, path)."""
    p = Path(target).expanduser()
    if p.suffix in (".md", ".markdown") and p.exists():
        return p.read_text(), p
    f = sysdb.design_file(target)
    if not f.exists():
        raise SystemExit(json.dumps({"error": f"no design file {f} (and {target!r} is not a spec file)"}))
    return f.read_text(), f


def _git(*args):
    d = sysdb.designs_dir()
    r = subprocess.run(["git", "-C", str(d), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(json.dumps({"error": f"git {' '.join(args[:2])}: {r.stderr.strip()[:300]}"}))
    return r.stdout


def write_diagrams(s, spec_path):
    out = spec_path.parent / "diagrams.md"
    body = render_markdown(s).replace(
        f"# {s['name']} — diagrams\n",
        f"# {s['name']} — diagrams\n\n> {s['summary']}\n\nGenerated from [spec.md](spec.md) by "
        f"`spec.py save` — do not edit by hand.\n", 1)
    out.write_text(body)
    return out


def write_index():
    d = sysdb.designs_dir()
    rows = []
    for f in sorted(d.glob("*/spec.md")):
        s = parse(f.read_text())
        rel = f.parent.name
        rows.append(f"| [{s['name']}]({rel}/spec.md) | {s['summary'].replace('|', '/')} | "
                    f"{', '.join(s['tags'])} | [diagrams]({rel}/diagrams.md) |")
    text = ("# Designs\n\nHuman-readable system designs (system-spec format). Each folder has `spec.md` "
            "(source, versioned by git) and `diagrams.md` (generated; GitHub renders the Mermaid).\n"
            "Code samples implementing these designs live in the system-design database "
            "(`spec.py sample list`).\n\n| Design | Summary | Tags | Views |\n|---|---|---|---|\n"
            + "\n".join(rows) + "\n")
    (d / "README.md").write_text(text)
    return len(rows)


def profile_for(language):
    lang = (language or "").lower()
    for prof, langs in PROFILES.items():
        if lang in langs:
            return prof
    return None


# =================================================================== commands
def cmd_template(conn, a):
    t = (SKILL_DIR / "templates" / "spec-template.md").read_text()
    return t.replace("<Name>", a.name) if a.name else t


def cmd_validate(conn, a):
    s = parse(_load(conn, a.target)[0])
    return {"name": s["name"], **validate(s)}


def cmd_parse(conn, a):
    return parse(_load(conn, a.target)[0])


def cmd_save(conn, a):
    src = Path(a.file).expanduser()
    text = src.read_text()
    s = parse(text)
    v = validate(s)
    if not v["ok"] and not a.force:
        return {"error": "spec has errors (fix them or pass --force)", **v}
    ns = argparse.Namespace
    exists = conn.execute("SELECT name FROM implementations WHERE name = ?", (s["name"],)).fetchone()
    if exists:
        sysdb.cmd_update(conn, ns(ref=s["name"], name=None, summary=s["summary"] or None, description=None,
                                  language=s["language"], status=None, source=None,
                                  tags=s["tags"] or None, add_tags=None, remove_tags=None))
    else:
        sysdb.cmd_add(conn, ns(name=s["name"], summary=s["summary"] or "(no summary)", description="",
                               language=s["language"], status="active", source=None, tags=s["tags"]))
    name = _impl_name(conn, s["name"])
    dest = sysdb.design_file(name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    changed = not dest.exists() or dest.read_text() != text
    if changed and src.resolve() != dest.resolve():
        dest.write_text(text)
    diagrams_md = write_diagrams(s, dest)
    linked, missing = [], []
    for i in s["interactions"]:
        if i["kind"] not in sysdb.INTERACTION_KINDS:
            continue
        if conn.execute("SELECT 1 FROM implementations WHERE name = ?", (i["target"],)).fetchone():
            sysdb.cmd_link(conn, ns(source=name, kind=i["kind"], target=i["target"],
                                    protocol=i["protocol"] or None, description=i["description"]))
            linked.append(f"{name} -{i['kind']}-> {i['target']}")
        else:
            missing.append(i["target"])
    sysdb._reindex(conn, sysdb._impl_id(conn, name))
    conn.commit()
    write_index()
    return {"implementation": name, "design": str(dest), "diagrams": str(diagrams_md), "changed": changed,
            "warnings": v["warnings"], "errors": v["errors"], "linked": linked,
            "targets_not_in_catalog": missing,
            "next": f"commit {dest.parent} to version it" if changed else "no content change"}


def cmd_get(conn, a):
    return _load(conn, a.ref)[0]


def cmd_history(conn, a):
    f = sysdb.design_file(a.ref)
    rel = f.relative_to(sysdb.designs_dir())
    out = _git("log", "--follow", "--format=%h%x1f%ad%x1f%an%x1f%s", "--date=short", "--", str(rel))
    commits = [dict(zip(("commit", "date", "author", "message"), l.split("\x1f"))) for l in out.splitlines()]
    dirty = bool(_git("status", "--porcelain", "--", str(rel)).strip())
    return {"design": str(f), "uncommitted_changes": dirty, "commits": commits}


def cmd_diff(conn, a):
    f = sysdb.design_file(a.ref)
    rel = str(f.relative_to(sysdb.designs_dir()))
    return _git("diff", *([a.rev] if a.rev else []), "--", rel) or "(no differences)"


def cmd_render(conn, a):
    text, path = _load(conn, a.target)
    s = parse(text)
    if a.format == "html":
        out = render_html(s, str(path))
        dest = Path(a.output).expanduser() if a.output else path.parent / "view.html"
        dest.write_text(out)
        return json.dumps({"written": str(dest), "note": "diagrams load Mermaid from a CDN (needs network)"})
    out = render_markdown(s)
    if a.output:
        Path(a.output).expanduser().write_text(out)
        return json.dumps({"written": a.output})
    return out


def cmd_index(conn, a):
    d = sysdb.designs_dir()
    done = []
    for f in sorted(d.glob("*/spec.md")):
        s = parse(f.read_text())
        write_diagrams(s, f)
        row = conn.execute("SELECT id FROM implementations WHERE name = ?", (s["name"],)).fetchone()
        if row:
            sysdb._reindex(conn, row["id"])
        done.append({"design": s["name"], "in_catalog": bool(row)})
    conn.commit()
    write_index()
    return {"designs_dir": str(d), "designs": done,
            "hint": "designs not in catalog: run `spec.py save <dir>/spec.md` to add them"}


def cmd_profile(conn, a):
    prof = profile_for(a.language)
    return {"language": a.language, "profile": prof or "unknown — ask the user: static or dynamic?",
            "rules": str(SKILL_DIR / "references" / "targets.md") + (f"#{prof}-profile" if prof else "")}


# ------------------------------------------------------------------- samples (DB)
SKIP_DIRS = {".git", "node_modules", "vendor", "target", "dist", "build", "__pycache__", ".venv", "venv", ".idea"}
MAX_FILE, MAX_TOTAL, MAX_FILES = 512 * 1024, 5 * 1024 * 1024, 300


def _collect(paths):
    files, total = {}, 0
    for p in map(lambda x: Path(x).expanduser(), paths):
        if p.is_file():
            items = [(p, p.name)]
        elif p.is_dir():
            items = []
            for f in sorted(p.rglob("*")):
                rel = f.relative_to(p)
                if f.is_file() and not any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts):
                    items.append((f, str(rel)))
        else:
            raise SystemExit(json.dumps({"error": f"not found: {p}"}))
        for f, rel in items:
            if f.stat().st_size > MAX_FILE:
                continue
            try:
                text = f.read_text()
            except UnicodeDecodeError:
                continue
            if "\x00" in text:  # binary that happens to decode
                continue
            total += len(text.encode())
            files[rel] = text
            if len(files) > MAX_FILES or total > MAX_TOTAL:
                raise SystemExit(json.dumps({"error": f"sample too large (>{MAX_FILES} files or >5 MiB); "
                                                      "pass only the relevant files"}))
    if not files:
        raise SystemExit(json.dumps({"error": "no text files found"}))
    return files


def _sample(conn, ref):
    rows = conn.execute("SELECT * FROM samples WHERE uid LIKE ?", (ref + "%",)).fetchall()
    if len(rows) != 1:
        raise SystemExit(json.dumps({"error": f"sample {ref!r} matched {len(rows)} samples"}))
    return rows[0]


def cmd_sample_add(conn, a):
    name = _impl_name(conn, a.ref)
    prof = a.profile or profile_for(a.language)
    if not prof:
        return {"error": f"unknown profile for {a.language!r}; pass --profile static|dynamic"}
    files = _collect(a.paths)
    spec = _design_text(name)
    ts, uid = sysdb.now(), str(uuid.uuid4())
    conn.execute("INSERT INTO samples(uid, implementation, language, profile, spec_sha, note, files, "
                 "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (uid, name, a.language.lower(), prof, _sha(spec) if spec else None, a.note or "",
                  json.dumps(files), ts, ts))
    conn.commit()
    return {"sample": uid, "implementation": name, "language": a.language.lower(), "profile": prof,
            "files": sorted(files), "linked_to_design": spec is not None}


def cmd_sample_list(conn, a):
    sql, params = "SELECT * FROM samples WHERE 1=1", []
    if a.ref:
        sql += " AND implementation = ?"
        params.append(_impl_name(conn, a.ref))
    if a.language:
        sql += " AND language = ?"
        params.append(a.language.lower())
    out = []
    for r in conn.execute(sql + " ORDER BY implementation, created_at", params):
        spec = _design_text(r["implementation"])
        out.append({"uid": r["uid"], "implementation": r["implementation"], "language": r["language"],
                    "profile": r["profile"], "note": r["note"], "files": sorted(json.loads(r["files"])),
                    "stale": (spec is not None and r["spec_sha"] != _sha(spec)),
                    "created_at": r["created_at"]})
    return out


def cmd_sample_get(conn, a):
    r = _sample(conn, a.uid)
    files = json.loads(r["files"])
    if not a.out:
        return "\n".join(f"===== {p} =====\n{t}" for p, t in sorted(files.items()))
    out = Path(a.out).expanduser()
    clash = [p for p in files if (out / p).exists()]
    if clash and not a.force:
        return {"error": "files already exist (pass --force to overwrite)", "existing": clash}
    for p, t in files.items():
        (out / p).parent.mkdir(parents=True, exist_ok=True)
        (out / p).write_text(t)
    return {"written": str(out), "files": sorted(files)}


def cmd_sample_delete(conn, a):
    r = _sample(conn, a.uid)
    conn.execute("DELETE FROM samples WHERE uid = ?", (r["uid"],))
    sysdb._tomb(conn, "sample", r["uid"])
    conn.commit()
    return {"deleted": r["uid"], "implementation": r["implementation"], "language": r["language"]}


# =================================================================== CLI
def build_parser():
    p = argparse.ArgumentParser(prog="spec", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", help="override database path")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("template", help="print an empty spec")
    sp.add_argument("name", nargs="?")
    for name, hlp in (("validate", "check a spec file or design"), ("parse", "spec -> JSON structure")):
        sp = sub.add_parser(name, help=hlp)
        sp.add_argument("target", help="spec .md file or design name")
    sp = sub.add_parser("save", help="validate, write designs/<name>/spec.md + diagrams.md, update catalog")
    sp.add_argument("file")
    sp.add_argument("--force", action="store_true", help="save even with validation errors")
    sp = sub.add_parser("get", help="print a design's spec")
    sp.add_argument("ref")
    sp = sub.add_parser("history", help="git history of a design")
    sp.add_argument("ref")
    sp = sub.add_parser("diff", help="git diff of a design (default: uncommitted changes)")
    sp.add_argument("ref")
    sp.add_argument("--rev", help="git revision or range, e.g. HEAD~1 or abc123..def456")
    sp = sub.add_parser("render", help="Mermaid markdown to stdout, or -f html -> view.html (needs network)")
    sp.add_argument("target")
    sp.add_argument("--format", "-f", choices=["md", "html"], default="md")
    sp.add_argument("--output", "-o")
    sub.add_parser("index", help="regenerate every diagrams.md + designs/README.md, reindex search")
    sp = sub.add_parser("profile", help="which translation profile a language uses")
    sp.add_argument("language")

    smp = sub.add_parser("sample", help="code samples stored in the DB").add_subparsers(dest="sample_cmd", required=True)
    sp = smp.add_parser("add", help="store code implementing a design")
    sp.add_argument("ref", help="design / implementation name")
    sp.add_argument("paths", nargs="+", help="files or directories")
    sp.add_argument("--language", "-l", required=True)
    sp.add_argument("--profile", choices=["static", "dynamic"])
    sp.add_argument("--note", "-m")
    sp = smp.add_parser("list", help="list samples; `stale` = design changed since")
    sp.add_argument("ref", nargs="?")
    sp.add_argument("--language", "-l")
    sp = smp.add_parser("get", help="print a sample, or write it to --out")
    sp.add_argument("uid", help="uid or prefix")
    sp.add_argument("--out", "-o")
    sp.add_argument("--force", action="store_true")
    sp = smp.add_parser("delete", help="delete a sample")
    sp.add_argument("uid")
    return p


def main(argv=None):
    envfile.load()
    a = build_parser().parse_args(argv)
    conn = sysdb.connect(a.db)
    cmd = a.cmd + (f"_{a.sample_cmd}" if a.cmd == "sample" else "")
    result = globals()[f"cmd_{cmd.replace('-', '_')}"](conn, a)
    if isinstance(result, str):
        print(result)
        return
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if isinstance(result, dict) and "error" in result:
        sys.exit(1)


if __name__ == "__main__":
    main()
