#!/usr/bin/env python3
"""harvest — turn chat histories into technology-neutral workflows (or system designs).

History (read-only; output is redacted unless --no-redact):
  sessions   list Claude Code sessions (and HARVEST_HISTORY_DIRS files), newest first
  search     find past turns by words, across every history
  outline    the user's prompts of one history, with turn numbers (cheap first pass)
  digest     the normalized conversation, chunked to fit a context window

Workflows (workflows/<name>/workflow.md in the repo, versioned by git):
  template, validate, parse, render, save, get, list, index

Text commands (outline, digest, template, render, get) print text; the rest print JSON.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR.parent / "system-design" / "scripts"))
sys.path.insert(0, str(SKILL_DIR.parent / "system-spec" / "scripts"))
import envfile  # noqa: E402
import history  # noqa: E402
import spec     # noqa: E402  (Markdown helpers: front matter, sections, tables)
import sysdb    # noqa: E402

SECTIONS = {
    "purpose": "purpose", "goal": "purpose", "overview": "purpose",
    "when to use": "when", "trigger": "when", "triggers": "when", "when": "when",
    "inputs": "inputs", "input": "inputs",
    "outputs": "outputs", "output": "outputs", "deliverables": "outputs",
    "roles": "roles", "actors": "roles",
    "capabilities": "capabilities", "abilities": "capabilities",
    "steps": "steps", "procedure": "steps", "process": "steps",
    "decisions": "decisions", "decision points": "decisions",
    "rules": "rules", "invariants": "rules", "constraints": "rules",
    "checks": "checks", "acceptance": "checks", "acceptance checks": "checks", "done when": "checks",
    "pitfalls": "pitfalls", "lessons": "pitfalls", "lessons learned": "pitfalls",
    "example": "example", "worked example": "example",
    "bindings": "bindings",
    "provenance": "provenance", "sources": "provenance",
    "notes": "notes",
}
REQUIRED = ("purpose", "inputs", "outputs", "steps")
NEUTRAL = ("purpose", "when", "inputs", "outputs", "roles", "capabilities", "steps", "decisions", "rules",
           "checks", "pitfalls")
STEP_KEYS = {"actor": "actor", "by": "actor", "role": "actor", "uses": "uses", "capability": "uses",
             "in": "in", "inputs": "in", "out": "out", "outputs": "out", "do": "do",
             "done when": "done", "done": "done", "on failure": "on_failure", "on fail": "on_failure",
             "if it fails": "on_failure", "next": "next", "then": "next"}
TECH = sorted({  # unambiguous: matched in any case
    "git", "github", "gitlab", "bitbucket", "svn", "python", "javascript", "typescript", "nodejs", "node.js",
    "npm", "yarn", "pip", "java", "kotlin", "golang", "ruby", "php", "c#", "c++", "bash", "zsh", "powershell",
    "sqlite", "postgres", "postgresql", "mysql", "mongodb", "redis", "kafka", "rabbitmq", "elasticsearch",
    "docker", "kubernetes", "k8s", "helm", "terraform", "ansible", "aws", "amazon s3", "aws lambda", "gcp",
    "azure", "google drive", "gdrive", "dropbox", "icloud", "onedrive", "slack", "microsoft teams", "jira",
    "confluence", "trello", "claude", "anthropic", "openai", "chatgpt", "gpt", "gemini", "llama", "copilot",
    "vscode", "xcode", "mcp", "unreal engine", "godot", "react", "vue", "angular", "django", "flask", "fastapi",
    "mermaid", "markdown", "yaml", "html", "excel", "google sheets", "gmail", "outlook", "macos", "linux",
    "ubuntu", "curl", "grep", "systemd", "jenkins", "circleci", "github actions", "airflow", "pandas", "numpy",
    "pytorch", "tensorflow", "oauth",
}, key=len, reverse=True)
TECH_CASED = sorted({  # also ordinary English words: matched only when capitalized
    "Rust", "Swift", "Node", "Unity", "Unreal", "Notion", "Cursor", "Spring", "Rails", "Lambda", "Teams",
    "Windows", "Chrome", "Safari", "Linear", "Cron",
}, key=len, reverse=True)
TECH_RE = re.compile(r"(?<![\w./-])(?:(?i:" + "|".join(re.escape(x) for x in TECH) + r")|"
                     + "|".join(re.escape(x) for x in TECH_CASED) + r")(?![\w+#-])")
CODE_RE = re.compile(r"`([^`]+)`")
FILE_RE = re.compile(r"\b[\w\-]+\.(py|js|ts|go|rs|rb|sh|java|kt|cs|cpp|sql|ya?ml|toml|ini|env|jsonl?)\b")
SID = re.compile(r"\bS(\d+)\b")


# =================================================================== workflow parsing
def _sections(text):
    meta, body = spec._front_matter(text)
    title, pre, secs, _ = spec._split(body)
    out, unknown = {}, []
    for sec in secs.values():
        key = SECTIONS.get(sec["title"].lower())
        if key:
            out[key] = sec
        else:
            unknown.append(sec["title"])
    return meta, title, out, unknown


def _names(v):
    return [spec._clean(x).strip() for x in re.split(r"[,;]", v or "") if spec._clean(x).strip()]


def _bullets(lines):
    items, cur = [], None
    for l in lines:
        m = re.match(r"^\s*[-*]\s+(.*)$", l)
        if m and not l.startswith("    "):
            cur = m.group(1).strip()
            items.append(cur)
        elif cur is not None and l.strip():
            items[-1] += " " + l.strip()
    return items


def _idlist(lines, prefix):
    out = []
    for b in _bullets(lines):
        m = re.match(r"^(?:\*\*)?([A-Z]+\d+)(?:\*\*)?\s*[:.\-–]?\s*(.*)$", b)
        if m and m.group(1).startswith(prefix):
            out.append({"id": m.group(1), "text": m.group(2).strip()})
        else:
            out.append({"id": "", "text": b})
    return out


def _routes(v):
    """'S2; if approved -> S4; S5 when blocked; end' -> [(target, condition)]"""
    out = []
    for part in re.split(r"[;|]", v or ""):
        part = spec._clean(part)
        if not part:
            continue
        m = re.match(r"^(?:if|when)\s+(.+?)\s*(?:->|→|:)\s*(S\d+|end)\s*$", part, re.I)
        if m:
            out.append((m.group(2), m.group(1)))
            continue
        m = re.match(r"^(?:goto\s+|->\s*|→\s*)?(S\d+|end)(?:\s+(?:if|when)\s+(.+))?$", part, re.I)
        out.append((m.group(1), m.group(2) or "") if m else (None, part))
    return out


def _parse_step(sub):
    m = re.match(r"^(S\d+)\s*[:.\-–—·]?\s*(.*)$", sub["title"])
    sid, name = (m.group(1), m.group(2)) if m else ("", sub["title"])
    st = {"id": sid, "name": name.strip(), "actor": "", "uses": [], "in": [], "out": [], "do": "", "done": "",
          "on_failure": "", "next": [], "extra": []}
    key = None
    for l in sub["lines"]:
        km = re.match(r"^\s*[-*]\s+(?:\*\*)?([A-Za-z ]+?)(?:\*\*)?\s*:\s*(?:\*\*)?\s*(.*)$", l)
        if km and km.group(1).strip().lower() in STEP_KEYS:
            key = STEP_KEYS[km.group(1).strip().lower()]
            val = km.group(2).strip()
            if key in ("uses", "in", "out"):
                st[key] = _names(val)
            elif key == "next":
                st["next"] = _routes(val)
            else:
                st[key] = val
        elif l.strip() and key == "do":
            st["do"] += "\n" + l.rstrip()
        elif l.strip():
            st["extra"].append(l.rstrip())
            key = None
    if not st["do"] and st["extra"]:
        st["do"], st["extra"] = "\n".join(st["extra"]).strip(), []
    st["failure_targets"] = SID.findall(st["on_failure"])
    st["failure_targets"] = ["S" + n for n in st["failure_targets"]]
    return st


def parse(text):
    meta, title, secs, unknown = _sections(text)
    tags = meta.get("tags") or []
    tags = tags if isinstance(tags, list) else _names(tags)
    srcs = meta.get("sources") or []
    rel = meta.get("related") or []
    w = {"name": meta.get("name") or "", "title": title or "", "summary": meta.get("summary") or "",
         "tags": tags, "sources": srcs if isinstance(srcs, list) else _names(srcs),
         "related": rel if isinstance(rel, list) else _names(rel),
         "sections_present": sorted(secs), "unknown_sections": unknown}
    g = lambda k: secs.get(k, {"lines": [], "subs": []})  # noqa: E731
    w["purpose"] = spec._prose(g("purpose")["lines"])
    w["when"] = spec._prose(g("when")["lines"])
    w["inputs"] = [{"name": spec._clean(spec._col(r, "name", "input")), "type": spec._col(r, "type", "kind"),
                    "required": spec._col(r, "required", "req").lower() not in ("no", "false", "optional", "n"),
                    "description": spec._col(r, "description", "notes")} for r in spec._table(g("inputs")["lines"])]
    w["outputs"] = [{"name": spec._clean(spec._col(r, "name", "output")), "type": spec._col(r, "type", "kind"),
                     "description": spec._col(r, "description", "notes")} for r in spec._table(g("outputs")["lines"])]
    w["roles"] = [{"name": spec._clean(spec._col(r, "role", "name", "actor")),
                   "responsibility": spec._col(r, "responsibility", "description", "does")}
                  for r in spec._table(g("roles")["lines"])]
    w["capabilities"] = [{"name": spec._clean(spec._col(r, "capability", "name")),
                          "description": spec._col(r, "description", "used for", "what it does"),
                          "contract": spec._col(r, "contract", "interface", "needs")}
                         for r in spec._table(g("capabilities")["lines"])]
    w["steps"] = [_parse_step(s) for s in g("steps")["subs"]]
    w["decisions"] = [{"id": spec._col(r, "id"), "question": spec._col(r, "question", "decision"),
                       "options": spec._col(r, "options"), "default": spec._col(r, "default", "chosen"),
                       "why": spec._col(r, "why", "reason", "rationale")} for r in spec._table(g("decisions")["lines"])]
    w["rules"] = _idlist(g("rules")["lines"], "R")
    w["checks"] = _idlist(g("checks")["lines"], "C")
    w["pitfalls"] = [{"seen": spec._col(r, "seen", "symptom", "problem"), "cause": spec._col(r, "cause"),
                      "avoid": spec._col(r, "avoid by", "avoid", "fix")} for r in spec._table(g("pitfalls")["lines"])]
    w["bindings"] = {sub["title"]: {spec._clean(spec._col(r, "capability", "name")): spec._col(r, "binding", "with",
                                                                                                "implementation")
                                    for r in spec._table(sub["lines"])} for sub in g("bindings")["subs"]}
    w["example"] = spec._prose(g("example")["lines"]) or "\n".join(
        l for s in g("example")["subs"] for l in s["lines"]).strip()
    w["notes"] = spec._prose(g("notes")["lines"])
    w["_secs"] = secs
    return w


# =================================================================== validation
def _leaks(w):
    found = []
    for key in NEUTRAL:
        sec = w["_secs"].get(key)
        if not sec:
            continue
        lines = sec["lines"] + [l for s in sec["subs"] for l in [s["title"]] + s["lines"]]
        for l in lines:
            for m in TECH_RE.finditer(l):
                found.append({"section": key, "term": m.group(0), "line": l.strip()[:120]})
            for m in FILE_RE.finditer(l):
                found.append({"section": key, "term": m.group(0), "line": l.strip()[:120]})
            for m in CODE_RE.finditer(l):
                c = m.group(1)
                if re.search(r"--\w|/\w|\w\(|\$|\s-\w\b|^\w+\s+\w+\s", c):
                    found.append({"section": key, "term": f"`{c[:40]}`", "line": l.strip()[:120]})
    seen, out = set(), []
    for f in found:
        k = (f["term"].lower(), f["line"])
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


def validate(w, text=""):
    errors, warnings = [], []
    if not w["name"]:
        errors.append("front matter: missing name")
    if not w["summary"]:
        errors.append("front matter: missing summary")
    for k in REQUIRED:
        if k not in w["sections_present"]:
            errors.append(f"missing section: {k}")
    for u in w["unknown_sections"]:
        warnings.append(f"unknown section '{u}' (kept, not parsed)")
    steps = w["steps"]
    if "steps" in w["sections_present"] and not steps:
        errors.append("steps: write each step as an H3 '### S1 Name' with '- Key: value' bullets")
    ids = [s["id"] for s in steps]
    for s in steps:
        if not s["id"]:
            errors.append(f"step '{s['name']}': title must start with an id like S1")
    for d in {i for i in ids if ids.count(i) > 1 and i}:
        errors.append(f"duplicate step id {d}")
    roles = {r["name"].lower() for r in w["roles"]}
    caps = {c["name"].lower() for c in w["capabilities"]}
    inputs = {i["name"].lower() for i in w["inputs"]}
    produced = {o.lower() for s in steps for o in s["out"]}
    idset = set(ids)
    for s in steps:
        tag = s["id"] or s["name"]
        if not s["do"].strip():
            errors.append(f"{tag}: no Do (what happens in this step)")
        if not s["actor"]:
            warnings.append(f"{tag}: no Actor")
        elif roles and s["actor"].lower() not in roles:
            errors.append(f"{tag}: actor '{s['actor']}' is not in Roles")
        for u in s["uses"]:
            if u.lower() not in caps:
                (errors if caps else warnings).append(f"{tag}: uses '{u}' which is not in Capabilities")
        for i in s["in"]:
            if i.lower() not in inputs and i.lower() not in produced:
                warnings.append(f"{tag}: input '{i}' is neither a workflow Input nor any step's Out")
        for t, cond in s["next"]:
            if t is None:
                errors.append(f"{tag}: cannot read Next item '{cond}' (use 'S3', 'end', 'if <cond> -> S4')")
            elif t != "end" and t not in idset:
                errors.append(f"{tag}: Next points to unknown step {t}")
        for t in s["failure_targets"]:
            if t not in idset:
                errors.append(f"{tag}: On failure points to unknown step {t}")
        if not s["done"]:
            warnings.append(f"{tag}: no 'Done when' (how to tell the step finished)")
    for o in w["outputs"]:
        if o["name"].lower() not in produced:
            warnings.append(f"output '{o['name']}' is not any step's Out")
    if steps:
        graph = _edges(w)
        reach, todo = set(), [steps[0]["id"]]
        while todo:
            n = todo.pop()
            if n in reach:
                continue
            reach.add(n)
            todo += [b for a, b, _, _ in graph if a == n and b != "end"]
        for s in steps:
            if s["id"] and s["id"] not in reach:
                warnings.append(f"{s['id']}: unreachable from {steps[0]['id']}")
        if not any(b == "end" for _, b, _, _ in graph):
            warnings.append("no step ends the workflow (add 'Next: end' to the last step)")
    if not w["checks"]:
        warnings.append("no Checks: add acceptance checks so a runner knows the result is right")
    for c in w["capabilities"]:
        if not any(c["name"].lower() in [u.lower() for u in s["uses"]] for s in steps):
            warnings.append(f"capability '{c['name']}' is not used by any step")
    for env, binds in w["bindings"].items():
        for cap in binds:
            if cap.lower() not in caps:
                warnings.append(f"bindings/{env}: '{cap}' is not a Capability")
    leaks = _leaks(w)
    if leaks:
        warnings.append(f"{len(leaks)} technology-specific mention(s) outside Bindings: see 'leaks'; name a "
                        "Capability instead and put the concrete tool under ## Bindings")
    _, n = history.redact(text)
    if n:
        warnings.append(f"{n} possible secret / e-mail / home-path mention(s): run the text through redaction")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "leaks": leaks}


# =================================================================== rendering
def _edges(w):
    """-> [(from, to, label, kind)] kind: next | fail"""
    steps, out = w["steps"], []
    for k, s in enumerate(steps):
        nxt = s["next"]
        if not nxt:
            nxt = [(steps[k + 1]["id"], "")] if k + 1 < len(steps) else [("end", "")]
        for t, cond in nxt:
            if t:
                out.append((s["id"], t, cond, "next"))
        for t in s["failure_targets"]:
            out.append((s["id"], t, "on failure", "fail"))
    return out


def mermaid_flow(w):
    by_actor = defaultdict(list)
    for s in w["steps"]:
        by_actor[s["actor"] or "unassigned"].append(s)
    lines = ["flowchart TD", "  start((start))"]
    for actor, steps in by_actor.items():
        lines.append(f'  subgraph {spec._id("lane_" + actor)}["{spec._txt(actor, 40)}"]')
        for s in steps:
            lines.append(f'    {s["id"]}["{s["id"]} · {spec._txt(s["name"], 48)}"]')
        lines.append("  end")
    lines.append("  done((end))")
    if w["steps"]:
        lines.append(f"  start --> {w['steps'][0]['id']}")
    for a, b, label, kind in _edges(w):
        b = "done" if b == "end" else b
        arrow = "-.->" if kind == "fail" else "-->"
        lines.append(f"  {a} {arrow}|{spec._txt(label, 40)}| {b}" if label else f"  {a} {arrow} {b}")
    return "\n".join(lines)


def _table_md(head, rows):
    esc = lambda v: str(v).replace("|", "/").replace("\n", " ")  # noqa: E731
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
                     + ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows])


def render_markdown(w):
    parts = [f"# {w['name']} — diagram\n", f"> {w['summary']}\n",
             "Generated from [workflow.md](workflow.md) by `harvest.py save`; do not edit by hand.\n",
             "## Flow\n", "Lanes are roles; dashed arrows are failure paths.\n", "```mermaid", mermaid_flow(w), "```\n",
             "## Data passed between steps\n",
             _table_md(["Step", "Actor", "In", "Out", "Uses"],
                       [[f"{s['id']} {s['name']}", s["actor"], ", ".join(s["in"]), ", ".join(s["out"]),
                         ", ".join(s["uses"])] for s in w["steps"]]) + "\n"]
    if w["capabilities"]:
        envs = list(w["bindings"])
        parts += ["## Capabilities and bindings\n",
                  _table_md(["Capability", "Steps"] + envs,
                            [[c["name"], ", ".join(s["id"] for s in w["steps"]
                                                   if c["name"].lower() in [u.lower() for u in s["uses"]])]
                             + [w["bindings"][e].get(c["name"], "—") for e in envs] for c in w["capabilities"]]) + "\n"]
    return "\n".join(parts)


# =================================================================== storage
def _load(target):
    p = Path(target).expanduser()
    if p.suffix in (".md", ".markdown") and p.exists():
        return p.read_text(), p
    f = sysdb.workflow_file(target)
    if not f.exists():
        raise SystemExit(json.dumps({"error": f"no workflow file {f} (and {target!r} is not a .md file)"}))
    return f.read_text(), f


def write_index():
    d = sysdb.workflows_dir()
    rows = []
    for f in sorted(d.glob("*/workflow.md")):
        w = parse(f.read_text())
        rel = f.parent.name
        rows.append(f"| [{w['name']}]({rel}/workflow.md) | {w['summary'].replace('|', '/')} | "
                    f"{', '.join(w['tags'])} | {len(w['steps'])} | [diagram]({rel}/diagram.md) |")
    (d / "README.md").write_text(
        "# Workflows\n\nTechnology-neutral workflows harvested from chat histories (chat-harvest skill). Each folder "
        "has `workflow.md` (source, versioned by git) and `diagram.md` (generated; GitHub renders the Mermaid). "
        "Concrete tools appear only under a workflow's `## Bindings`, so the rest can be reused anywhere.\n\n"
        "| Workflow | Summary | Tags | Steps | View |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n")
    return len(rows)


def write_diagram(w, path):
    out = path.parent / "diagram.md"
    out.write_text(render_markdown(w))
    return out


# =================================================================== commands
def _out_turns(turns, redact_on):
    total = 0
    for t in turns:
        if redact_on:
            t["text"], n = history.redact(t["text"])
            total += n
    return total


def _chunks(turns, max_chars):
    chunks, cur, size = [], [], 0
    for t in turns:
        n = len(t["text"]) + 40
        if cur and size + n > max_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(t)
        size += n
    if cur:
        chunks.append(cur)
    return chunks


def cmd_sessions(a):
    out = []
    for f in history.all_sessions():
        if f.suffix != ".jsonl" or (a.project and a.project.lower() not in str(f).lower()):
            continue
        info = history.session_info(f)
        if not info["prompts"]:
            continue
        hay = " ".join([info["title"], info["cwd"]] + info["_prompts"]).lower()
        if a.grep and not all(w.lower() in hay for w in a.grep.split()):
            continue
        info.pop("_prompts")
        if not a.no_redact:
            for k in ("first_prompt", "title", "cwd"):
                info[k] = history.redact(info[k])[0]
        out.append(info)
        if len(out) >= a.limit:
            break
    others = [str(f) for f in history.all_sessions() if f.suffix != ".jsonl"][:50]
    return {"sessions": out, "other_history_files": others,
            "next": "outline <id> for the prompts, then digest <id> --chunk 1"}


def cmd_search(a):
    terms = [t.lower() for t in a.terms]
    hits = []
    for f in history.all_sessions():
        if a.project and a.project.lower() not in str(f).lower():
            continue
        try:
            h = history.load(f, tools="none")
        except (ValueError, OSError):
            continue
        for t in h["turns"]:
            low = t["text"].lower()
            if all(x in low for x in terms):
                p = low.find(terms[0])
                snip = t["text"][max(0, p - 120): p + 220].replace("\n", " ")
                hits.append({"session": Path(h["source"]).stem, "turn": t["i"], "role": t["role"],
                             "time": t["time"], "title": h["title"],
                             "snippet": snip if a.no_redact else history.redact(snip)[0]})
                if len(hits) >= a.limit:
                    return {"hits": hits, "truncated": True}
    return {"hits": hits, "truncated": False}


def _hist(a, tools="brief"):
    try:
        return history.load(a.source, tools=getattr(a, "tools", tools), sidechains=getattr(a, "sidechains", False),
                            conversation=a.conversation)
    except ValueError as e:
        raise SystemExit(str(e))


def cmd_outline(a):
    h = _hist(a, tools="none")
    users = [t for t in h["turns"] if t["role"] in ("user", "summary")]
    _out_turns(users, not a.no_redact)
    size = sum(len(t["text"]) for t in h["turns"])
    lines = [f"# Outline: {h['title'] or Path(h['source']).stem}",
             f"source: {h['source']}  format: {h['format']}  turns: {len(h['turns'])}  "
             f"text: {size // 1000}k chars (~{size // 4000}k tokens without tool output)", ""]
    for t in users:
        body = re.sub(r"\s+", " ", t["text"])
        body = body if len(body) <= a.width else body[: a.width - 1] + "…"
        tag = "summary of earlier turns" if t["role"] == "summary" else "user"
        lines.append(f"- [{t['i']}] {t['time']} ({tag}) {body}")
    return "\n".join(lines)


def cmd_digest(a):
    h = _hist(a)
    roles = set(a.roles.split(",")) if a.roles else None
    turns = [t for t in h["turns"] if (a.start is None or t["i"] >= a.start) and (a.end is None or t["i"] <= a.end)
             and (roles is None or t["role"] in roles)]
    redacted = _out_turns(turns, not a.no_redact)
    if a.json:
        return json.dumps({**{k: v for k, v in h.items() if k != "turns"}, "redacted": redacted, "turns": turns},
                          ensure_ascii=False, indent=1)
    chunks = _chunks(turns, a.max_chars) or [[]]
    k = min(max(a.chunk, 1), len(chunks))
    body = chunks[k - 1]
    head = [f"# Digest: {h['title'] or Path(h['source']).stem}",
            f"source: {h['source']}  format: {h['format']}  chunk {k}/{len(chunks)}  "
            f"turns {body[0]['i'] if body else '-'}–{body[-1]['i'] if body else '-'} of {len(h['turns'])}  "
            f"redactions: {redacted}"]
    if k < len(chunks):
        head.append(f"next: digest {a.source} --chunk {k + 1}" + (f" --max-chars {a.max_chars}"
                                                                  if a.max_chars != 40000 else ""))
    out = ["\n".join(head), ""]
    for t in body:
        out.append(f"### [{t['i']}] {t['role']}" + (f" · {t['time']}" if t["time"] else ""))
        out.append(t["text"])
        out.append("")
    return "\n".join(out)


def cmd_template(a):
    t = (SKILL_DIR / "templates" / "workflow-template.md").read_text()
    return t.replace("name: my-workflow", f"name: {a.name}") if a.name else t


def cmd_validate(a):
    text, _ = _load(a.target)
    return validate(parse(text), text)


def cmd_parse(a):
    text, _ = _load(a.target)
    w = parse(text)
    w.pop("_secs")
    return w


def cmd_render(a):
    return render_markdown(parse(_load(a.target)[0]))


def cmd_get(a):
    return _load(a.ref)[0]


def cmd_list(a):
    out = []
    for f in sorted(sysdb.workflows_dir().glob("*/workflow.md")):
        w = parse(f.read_text())
        out.append({"name": w["name"], "summary": w["summary"], "tags": w["tags"], "steps": len(w["steps"]),
                    "file": str(f)})
    return {"workflows": out}


def cmd_index(a):
    conn = sysdb.connect(a.db)
    n = 0
    for f in sorted(sysdb.workflows_dir().glob("*/workflow.md")):
        w = parse(f.read_text())
        write_diagram(w, f)
        r = conn.execute("SELECT id FROM implementations WHERE name = ?", (w["name"],)).fetchone()
        if r:
            sysdb._reindex(conn, r["id"])
        n += 1
    conn.commit()
    return {"workflows": n, "index": write_index() and str(sysdb.workflows_dir() / "README.md")}


def cmd_save(a):
    src = Path(a.file).expanduser()
    text = src.read_text()
    w = parse(text)
    v = validate(w, text)
    if not v["ok"] and not a.force:
        return {"error": "workflow has errors (fix them or pass --force)", **v}
    conn = sysdb.connect(a.db)
    ns = argparse.Namespace
    tags = sorted(set(w["tags"]) | {"workflow"})
    if conn.execute("SELECT 1 FROM implementations WHERE name = ?", (w["name"],)).fetchone():
        sysdb.cmd_update(conn, ns(ref=w["name"], name=None, summary=w["summary"], description=None,
                                  language="workflow", status=None, source=None, tags=tags, add_tags=None,
                                  remove_tags=None))
    else:
        sysdb.cmd_add(conn, ns(name=w["name"], summary=w["summary"], description="", language="workflow",
                               status="active", source=None, tags=tags))
    name = sysdb._row(conn, sysdb._impl_id(conn, w["name"]))["name"]
    dest = sysdb.workflow_file(name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    changed = not dest.exists() or dest.read_text() != text
    if changed and src.resolve() != dest.resolve():
        dest.write_text(text)
    diagram = write_diagram(w, dest)
    linked, missing = [], []
    for r in w["related"]:
        if conn.execute("SELECT 1 FROM implementations WHERE name = ?", (r,)).fetchone():
            sysdb.cmd_link(conn, ns(source=name, kind="depends_on", target=r, protocol=None,
                                    description="workflow uses this design"))
            linked.append(r)
        else:
            missing.append(r)
    sysdb._reindex(conn, sysdb._impl_id(conn, name))
    conn.commit()
    write_index()
    return {"workflow": name, "file": str(dest), "diagram": str(diagram), "changed": changed,
            "warnings": v["warnings"], "leaks": v["leaks"], "linked": linked, "related_not_in_catalog": missing,
            "next": f"commit {dest.parent} to version it" if changed else "no content change"}


def build_parser():
    p = argparse.ArgumentParser(prog="harvest", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", help="override catalog database path")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("sessions", help="list chat histories, newest first")
    sp.add_argument("--grep", help="all words must appear in title, folder or a user prompt")
    sp.add_argument("--project", help="substring of the project folder")
    sp.add_argument("--limit", type=int, default=20)
    sp.add_argument("--no-redact", action="store_true")
    sp = sub.add_parser("search", help="find turns containing all the words, across histories")
    sp.add_argument("terms", nargs="+")
    sp.add_argument("--project")
    sp.add_argument("--limit", type=int, default=30)
    sp.add_argument("--no-redact", action="store_true")

    def src(sp):
        sp.add_argument("source", help="file path, or a Claude Code session id (prefix is enough)")
        sp.add_argument("--conversation", help="index, id prefix or title words, for multi-conversation exports")
        sp.add_argument("--no-redact", action="store_true", help="show secrets/e-mails/home paths as they are")

    sp = sub.add_parser("outline", help="the user's prompts with turn numbers")
    src(sp)
    sp.add_argument("--width", type=int, default=300)
    sp = sub.add_parser("digest", help="normalized conversation in chunks")
    src(sp)
    sp.add_argument("--from", dest="start", type=int)
    sp.add_argument("--to", dest="end", type=int)
    sp.add_argument("--roles", help="comma list: user,assistant,tool,summary,system")
    sp.add_argument("--tools", choices=("none", "brief", "full"), default="brief",
                    help="brief: tool calls + errors only (default); full: tool output too")
    sp.add_argument("--sidechains", action="store_true", help="include sub-agent turns")
    sp.add_argument("--max-chars", type=int, default=40000)
    sp.add_argument("--chunk", type=int, default=1)
    sp.add_argument("--json", action="store_true", help="all selected turns as JSON (no chunking)")

    sp = sub.add_parser("template", help="print an empty workflow")
    sp.add_argument("name", nargs="?")
    for name, hlp in (("validate", "check a workflow"), ("parse", "workflow -> JSON"),
                      ("render", "Mermaid diagram markdown")):
        sp = sub.add_parser(name, help=hlp)
        sp.add_argument("target", help="workflow .md file or saved workflow name")
    sp = sub.add_parser("save", help="validate, write workflows/<name>/{workflow,diagram}.md, update catalog")
    sp.add_argument("file")
    sp.add_argument("--force", action="store_true")
    sp = sub.add_parser("get", help="print a saved workflow")
    sp.add_argument("ref")
    sub.add_parser("list", help="saved workflows")
    sub.add_parser("index", help="regenerate every diagram.md + workflows/README.md, reindex search")
    return p


def main(argv=None):
    envfile.load()
    a = build_parser().parse_args(argv)
    result = globals()[f"cmd_{a.cmd}"](a)
    if isinstance(result, str):
        print(result)
        return
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if isinstance(result, dict) and ("error" in result or result.get("ok") is False):
        sys.exit(1)


if __name__ == "__main__":
    main()
