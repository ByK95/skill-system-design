"""Minimal .env loader/writer (stdlib only).

Real environment variables always win over values in the file.
"""
import os
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent   # skills/system-design
REPO_DIR = SKILL_DIR.parent.parent                    # repo root: one .env shared by all skills


def env_path():
    """$SYSDESIGN_ENV, else the skill's own .env if present, else the repo-root .env."""
    if os.environ.get("SYSDESIGN_ENV"):
        return Path(os.environ["SYSDESIGN_ENV"]).expanduser()
    own = SKILL_DIR / ".env"
    return own if own.exists() else REPO_DIR / ".env"


def parse(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:]
        key, _, val = line.partition("=")
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].rstrip()
        out[key.strip()] = val
    return out


def load(path=None):
    path = Path(path) if path else env_path()
    if path.exists():
        for k, v in parse(path).items():
            if v != "":
                os.environ.setdefault(k, v)
    return path


def set_key(path, key, value):
    """Create or replace KEY=value in the env file, keeping other lines; file is chmod 600."""
    path = Path(path)
    lines = path.read_text().splitlines() if path.exists() else []
    new, done = [], False
    for line in lines:
        bare = line.strip()[7:] if line.strip().startswith("export ") else line.strip()
        if bare.split("=", 1)[0].strip() == key:
            if not done:
                new.append(f"{key}={value}")
                done = True
            continue
        new.append(line)
    if not done:
        new.append(f"{key}={value}")
    path.write_text("\n".join(new) + "\n")
    os.chmod(path, 0o600)
