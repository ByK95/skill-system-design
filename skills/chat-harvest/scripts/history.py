"""history — find, read and normalize chat histories into plain turns.

Readers (picked automatically):
  claude-code   Claude Code session transcripts (~/.claude/projects/<project>/<session>.jsonl)
  claude-export claude.ai data export (conversations.json: chat_messages)
  chatgpt       ChatGPT data export (conversations.json: mapping tree)
  json          any JSON list of {role|sender|author, content|text} (or {"messages": [...]})
  text          Markdown / plain text with "User:" / "Assistant:" style speaker lines;
                with no markers the whole text is one user turn

A turn is {"i", "role", "text", "time"}; role is user | assistant | tool | summary | system.
Everything that leaves this module goes through redact() unless the caller turns it off.
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

PROJECTS = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser() / "projects"

# ------------------------------------------------------------------ redaction
_SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "<private-key>"),
    (re.compile(r"\b(?:sk|pk|rk)-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_\-]{16,}"), "<api-key>"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"), "<github-token>"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"), "<slack-token>"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "<aws-key>"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), "<google-key>"),
    (re.compile(r"\bya29\.[0-9A-Za-z_\-]{20,}|\b1//[0-9A-Za-z_\-]{20,}"), "<google-token>"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), "<jwt>"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/\-]{16,}=*"), r"\1 <redacted>"),
    (re.compile(r"(?i)\b([\w\-]*(?:password|passwd|pwd|secret|token|api[_\-]?key|apikey|access[_\-]?key)[\w\-]*)"
                r"(\s*[=:]\s*)([\"']?)([^\s\"',;]{6,})\3"), r"\1\2\3<redacted>\3"),
    (re.compile(r"(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b"), "<email>"),
    (re.compile(r"(/Users/|/home/|C:\\Users\\)[^/\\\s]+"), "~"),
]


def redact(text):
    """-> (text, n_replacements). Secrets, emails and home-directory user names."""
    n = 0
    for rx, rep in _SECRET_PATTERNS:
        text, k = rx.subn(rep, text)
        n += k
    return text, n


# ------------------------------------------------------------------ cleaning
_NOISE = re.compile(
    r"<(system-reminder|local-command-caveat|local-command-stdout|local-command-stderr|command-message|"
    r"command-args|environment_details|user-prompt-submit-hook)>[\s\S]*?</\1>")


def clean(text):
    text = _NOISE.sub("", text or "")
    text = re.sub(r"<command-name>\s*(/?[\w:\-]+)\s*</command-name>", r"[command \1]", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _short(v, n):
    v = re.sub(r"\s+", " ", str(v)).strip()
    return v if len(v) <= n else v[: n - 1] + "…"


_PLUMBING = re.compile(r"^(mcp__ccd_\w+|TodoWrite|ToolSearch|update_plan|wrap_up|mark_chapter)$")


def _tool_name(n):
    return n.split("__")[-1] if n.startswith("mcp__") else n


def _tool_call(block):
    inp = block.get("input") or {}
    key = next((k for k in ("description", "command", "file_path", "path", "pattern", "query", "url",
                            "prompt", "skill", "title") if k in inp), None)
    arg = _short(inp[key], 140) if key else _short(json.dumps(inp, ensure_ascii=False), 140) if inp else ""
    return f"→ {_tool_name(block.get('name', 'tool'))}({arg})"


def _tool_result(block):
    c = block.get("content")
    if isinstance(c, list):
        c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
    c = clean(str(c or ""))
    if block.get("is_error"):
        return "error", f"← error: {_short(c, 300)}"
    return "result", f"← {c[:1500]}{'…' if len(c) > 1500 else ''}"


def render(parts, tools):
    """parts [(kind, text)] -> text for a tools mode. kind: text | call | result | error"""
    keep = {"none": ("text",), "brief": ("text", "call", "error"), "full": ("text", "call", "error", "result")}[tools]
    lines, last, count = [], None, 0
    for kind, text in parts:
        if kind not in keep:
            continue
        if kind == "call" and text == last:
            count += 1
            lines[-1] = f"{text} ×{count}"
            continue
        last, count = (text, 1) if kind == "call" else (None, 0)
        lines.append(text)
    return "\n".join(lines).strip()


# ------------------------------------------------------------------ readers
def _ts(v):
    if v is None or v == "":
        return ""
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, timezone.utc).strftime("%Y-%m-%d %H:%M")
    return str(v)[:16].replace("T", " ")


def read_claude_code(path, sidechains=False):
    """-> turns with "parts"; tool calls and results stay inside the assistant turn, so turn numbers
    are the same whichever tools mode is rendered."""
    turns = []

    def push(role, kind, text, time):
        if not text:
            return
        if turns and turns[-1]["role"] == role and role == "assistant":
            turns[-1]["parts"].append((kind, text))
        else:
            turns.append({"role": role, "parts": [(kind, text)], "time": time})

    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") not in ("user", "assistant") or d.get("isMeta"):
                continue
            if d.get("isSidechain") and not sidechains:
                continue
            msg, time = d.get("message") or {}, _ts(d.get("timestamp"))
            content = msg.get("content")
            role = "user" if d["type"] == "user" else "assistant"
            if d.get("isCompactSummary"):
                push("summary", "text", clean(content if isinstance(content, str) else "\n".join(
                    b.get("text", "") for b in content or [] if isinstance(b, dict))), time)
                continue
            if isinstance(content, str):
                push(role, "text", clean(content), time)
                continue
            for b in content or []:
                t = b.get("type")
                if t == "text":
                    push(role, "text", clean(b.get("text")), time)
                elif t == "tool_use" and not _PLUMBING.match(_tool_name(b.get("name", ""))):
                    push("assistant", "call", _tool_call(b), time)
                elif t == "tool_result":
                    push("assistant", *_tool_result(b), time)
    return turns


def _role(v):
    v = (v or "").lower()
    if v in ("human", "user", "me", "you"):
        return "user"
    if v in ("system", "developer"):
        return "system"
    if v == "tool":
        return "tool"
    return "assistant"


def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        if "parts" in content:
            return "\n".join(p if isinstance(p, str) else p.get("text", "") for p in content["parts"] or []
                             if isinstance(p, (str, dict)))
        return content.get("text", "")
    if isinstance(content, list):
        return "\n".join(_text_of(c) for c in content)
    return ""


def _conversations(data):
    """claude.ai / ChatGPT exports: a list of conversations -> [(id, title, created, reader-fn)]."""
    out = []
    for c in data if isinstance(data, list) else []:
        if not isinstance(c, dict):
            continue
        if "chat_messages" in c:
            out.append((c.get("uuid", ""), c.get("name") or "", c.get("created_at", ""), "claude-export", c))
        elif "mapping" in c:
            out.append((c.get("id") or c.get("conversation_id", ""), c.get("title") or "",
                        _ts(c.get("create_time")), "chatgpt", c))
    return out


def _read_claude_export(c):
    return [{"role": _role(m.get("sender")), "text": clean(m.get("text") or _text_of(m.get("content"))),
             "time": _ts(m.get("created_at"))} for m in c.get("chat_messages", [])]


def _read_chatgpt(c):
    mapping, node, chain = c.get("mapping", {}), c.get("current_node"), []
    if not node:  # fall back to the deepest leaf
        node = next((k for k, v in mapping.items() if not v.get("children")), None)
    while node and node in mapping:
        chain.append(mapping[node])
        node = mapping[node].get("parent")
    turns = []
    for n in reversed(chain):
        m = n.get("message") or {}
        text = clean(_text_of(m.get("content")))
        role = _role((m.get("author") or {}).get("role"))
        if text and role != "system":
            turns.append({"role": role, "text": text, "time": _ts(m.get("create_time"))})
    return turns


_SPEAKER = re.compile(r"^(?:#{1,6}\s*|\*\*|>\s*)?(user|human|me|you|assistant|ai|claude|chatgpt|gpt|bot|model|"
                      r"agent|system)\s*(?:\*\*)?\s*[:：]\s?(?:\*\*)?", re.I | re.M)


def _read_text(text):
    marks = list(_SPEAKER.finditer(text))
    if not marks:
        return [{"role": "user", "text": text.strip(), "time": ""}]
    turns = []
    for k, m in enumerate(marks):
        end = marks[k + 1].start() if k + 1 < len(marks) else len(text)
        body = text[m.end():end].strip()
        if body:
            turns.append({"role": _role(m.group(1)), "text": body, "time": ""})
    return turns


def load(src, tools="brief", sidechains=False, conversation=None):
    """-> {"source", "format", "title", "turns"}; raises ValueError with a hint when ambiguous."""
    path = resolve(src)
    raw = path.read_text(encoding="utf-8", errors="replace")
    fmt, title, turns = None, "", None
    if path.suffix == ".jsonl":
        fmt, title = "claude-code", session_title(path)
        turns = read_claude_code(path, sidechains)
    else:
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        convs = _conversations(data) if data is not None else []
        if convs:
            if conversation is None and len(convs) > 1:
                raise ValueError(json.dumps({"error": "export has several conversations; pass --conversation",
                                             "conversations": [{"index": i, "id": c[0], "title": c[1], "created": c[2]}
                                                               for i, c in enumerate(convs)][:200]}))
            pick = convs[0] if conversation is None else next(
                (c for i, c in enumerate(convs) if str(i) == str(conversation) or c[0].startswith(str(conversation))
                 or str(conversation).lower() in c[1].lower()), None)
            if pick is None:
                raise ValueError(json.dumps({"error": f"no conversation matches {conversation!r}"}))
            fmt, title = pick[3], pick[1]
            turns = _read_claude_export(pick[4]) if fmt == "claude-export" else _read_chatgpt(pick[4])
        elif data is not None:
            msgs = data.get("messages") if isinstance(data, dict) else data
            if isinstance(msgs, list) and all(isinstance(m, dict) for m in msgs):
                fmt = "json"
                turns = [{"role": _role(m.get("role") or m.get("sender") or m.get("author")),
                          "text": clean(_text_of(m.get("content", m.get("text", "")))), "time": _ts(m.get("time"))}
                         for m in msgs]
        if turns is None:
            fmt, turns = "text", _read_text(raw)
    turns = [t for t in turns if t.get("parts") or t.get("text")]
    out = []
    for i, t in enumerate(turns, 1):
        text = render(t.pop("parts"), tools) if "parts" in t else t["text"]
        if text:
            out.append({"i": i, "role": t["role"], "text": text, "time": t["time"]})
    turns = out
    return {"source": str(path), "format": fmt, "title": title, "turns": turns}


# ------------------------------------------------------------------ discovery
def roots():
    extra = [Path(p).expanduser() for p in os.environ.get("HARVEST_HISTORY_DIRS", "").split(os.pathsep) if p]
    return [PROJECTS] + extra


def all_sessions():
    files = []
    for r in roots():
        if r.is_file():
            files.append(r)
        elif r.is_dir():
            files += list(r.glob("*/*.jsonl")) if r == PROJECTS else [
                p for p in r.rglob("*") if p.suffix in (".jsonl", ".json", ".md", ".txt") and p.is_file()]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def resolve(src):
    p = Path(src).expanduser()
    if p.exists():
        return p
    hits = [f for f in all_sessions() if f.stem.startswith(src)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ValueError(json.dumps({"error": f"no file or session id matching {src!r}"}))
    raise ValueError(json.dumps({"error": f"{src!r} matches several sessions", "matches": [str(h) for h in hits]}))


def session_title(path):
    title = ""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"custom-title"' in line or '"summary"' in line[:40]:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                title = d.get("customTitle") or d.get("title") or d.get("summary") or title
    return title if isinstance(title, str) else ""


def session_info(path):
    """Cheap overview of one Claude Code session: prompts are the spine of what happened."""
    prompts, cwd, first_ts = [], "", ""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"type":"user"' not in line.replace(" ", ""):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("isSidechain") or d.get("isMeta") or d.get("isCompactSummary"):
                continue
            c = (d.get("message") or {}).get("content")
            text = c if isinstance(c, str) else "\n".join(
                b.get("text", "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")
            text = clean(text)
            if text:
                prompts.append(text)
                cwd = cwd or d.get("cwd", "")
                first_ts = first_ts or _ts(d.get("timestamp"))
    st = path.stat()
    return {"id": path.stem, "project": path.parent.name if path.parent.parent == PROJECTS else str(path.parent),
            "cwd": cwd, "title": session_title(path), "started": first_ts,
            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "kb": st.st_size // 1024, "prompts": len(prompts), "first_prompt": _short(prompts[0], 160) if prompts else "",
            "_prompts": prompts}
