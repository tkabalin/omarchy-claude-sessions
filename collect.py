#!/usr/bin/env python3
"""Prints one JSON array describing every live Claude Code session."""
import json, os, sys

HOME = os.path.expanduser("~")
TAIL = 400_000
# A transcript ending in one huge row (an inline image or PDF) is read again with this much.
LONG_TAIL = 4_000_000
# What each transcript said last poll, so an unchanged transcript is not read again. Kept only
# in the per-user runtime directory, because it holds text from private transcripts.
RUNTIME = os.environ.get("XDG_RUNTIME_DIR")
CACHE = os.path.join(RUNTIME, "claude-sessions-cache.json") if RUNTIME else None
# Bump when read_transcript's output changes, so readings cached by an older version are ignored.
CACHE_SCHEMA = 2
# Where an earlier version could put the cache; removed so its transcript text doesn't linger.
OLD_CACHE = f"{HOME}/.cache/claude-sessions-cache.json"


def config_dirs():
    """Every Claude Code config directory: the default, CLAUDE_CONFIG_DIR, and Omarchy's agent accounts."""
    dirs = [f"{HOME}/.claude", os.environ.get("CLAUDE_CONFIG_DIR") or ""]
    accounts = os.path.join(os.environ.get("XDG_STATE_HOME") or f"{HOME}/.local/state", "omarchy/agents/accounts")
    dirs.append(f"{accounts}/claude/.primary")
    try:
        with open(f"{accounts}/claude.json") as f:
            registry = json.load(f)
        dirs += [a["home"] for a in registry["accounts"] if isinstance(a, dict) and isinstance(a.get("home"), str)]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    unique = {}
    for d in dirs:
        d = os.path.expandvars(os.path.expanduser(d))
        if d and os.path.isdir(d):
            unique.setdefault(os.path.realpath(d), d)
    return list(unique.values())


def tail_rows(path, tail):
    """The transcript's last rows, and whether the whole file was read."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - tail))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return [], True
    # Split on newlines only: splitlines() also breaks on U+2028, which JSON leaves unescaped.
    lines = data.split("\n")
    rows = []
    for line in lines[1:] if size > tail else lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows, size <= tail


def describe_tool(block):
    inp = block.get("input")
    inp = inp if isinstance(inp, dict) else {}
    detail = inp.get("description") or inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("query") or ""
    detail = " ".join(str(detail).split())
    return (str(block.get("name", "tool")) + (": " + detail if detail else ""))[:140]


def load_cache():
    if not CACHE:
        return {}
    try:
        with open(CACHE) as f:
            cache = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(cache, dict) or cache.get("schema") != CACHE_SCHEMA or not isinstance(cache.get("sessions"), dict):
        return {}
    return cache["sessions"]


def save_cache(sessions):
    if not CACHE:
        return
    # os.open rather than tempfile, whose imports would add a few milliseconds to every poll.
    tmp = f"{CACHE}.{os.getpid()}"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError:
        return
    try:
        with os.fdopen(fd, "w") as f:
            json.dump({"schema": CACHE_SCHEMA, "sessions": sessions}, f)
        os.replace(tmp, CACHE)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def inspect(session, root, cache, seen):
    """Reads the session's transcript, or reuses last poll's reading when the file is unchanged."""
    sid = session.get("sessionId")
    if not isinstance(sid, str) or not sid:
        return read_transcript(None)
    entry = cache.get(sid) if isinstance(cache.get(sid), dict) else {}
    path = entry.get("path")
    if not (isinstance(path, str) and os.path.isfile(path)):
        path = find_transcript(root, sid)
        if not path:
            return read_transcript(None)
    try:
        st = os.stat(path)
    except OSError:
        return read_transcript(None)
    key = [st.st_mtime_ns, st.st_size]
    if entry.get("path") == path and entry.get("key") == key and isinstance(entry.get("info"), dict):
        info = entry["info"]
    else:
        info = read_transcript(path)
    seen[sid] = {"path": path, "key": key, "info": info}
    return info


def find_transcript(root, sid):
    projects = os.path.join(root, "projects")
    try:
        folders = os.listdir(projects)
    except OSError:
        return ""
    for folder in folders:
        path = os.path.join(projects, folder, f"{sid}.jsonl")
        if os.path.isfile(path):
            return path
    return ""


def read_transcript(path):
    out = {"model": "", "effort": "", "doing": "", "asking": False, "title": ""}
    if not path:
        return out
    rows, whole = tail_rows(path, TAIL)
    # An api-request row follows every tool result, so only an assistant row shows the tail was enough.
    if not whole and not any(r.get("type") == "assistant" for r in rows):
        rows, whole = tail_rows(path, LONG_TAIL)
    answered = set()
    for r in rows:
        if r.get("type") == "user":
            m = r.get("message")
            c = m.get("content") if isinstance(m, dict) else None
            if isinstance(c, list):
                for b in c:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        answered.add(b.get("tool_use_id"))
    seen_request = False
    for r in reversed(rows):
        t = r.get("type")
        if t == "ai-title" and not out["title"]:
            out["title"] = str(r.get("aiTitle", ""))[:80]
        if t == "api-request" and not seen_request:
            # Effort comes from the newest request only, so it always matches the current model.
            seen_request = True
            p = r.get("params") if isinstance(r.get("params"), dict) else {}
            oc = p.get("output_config") if isinstance(p.get("output_config"), dict) else {}
            out["effort"] = str(oc.get("effort") or "")
            out["model"] = out["model"] or model_id(p.get("model"))
        if t == "assistant":
            m = r.get("message") if isinstance(r.get("message"), dict) else {}
            out["model"] = out["model"] or model_id(m.get("model"))
            content = m.get("content") if isinstance(m.get("content"), list) else []
            for b in reversed(content):
                if out["doing"] or not isinstance(b, dict):
                    break
                if b.get("type") == "tool_use":
                    out["doing"] = describe_tool(b)
                    out["asking"] = b.get("id") not in answered and b.get("name") in ("AskUserQuestion", "ExitPlanMode")
                elif b.get("type") == "text" and str(b.get("text", "")).strip():
                    out["doing"] = str(b["text"]).strip().splitlines()[0][:140]
        if seen_request and out["model"] and out["doing"] and out["title"]:
            break
    return out


def model_id(value):
    """The model id, or "" for a placeholder such as "<synthetic>" on error and interrupt rows."""
    return value if isinstance(value, str) and value and not value.startswith("<") else ""


def windows_by_pid():
    """The Hyprland windows each process owns, as (address, title) pairs, or None when Hyprland
    can't be asked. Queried over Hyprland's socket, which is several milliseconds cheaper than
    starting hyprctl on every poll."""
    import socket
    path = os.path.join(RUNTIME or "", "hypr", os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket.sock")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(2)
            sock.connect(path)
            sock.sendall(b"j/clients")
            chunks = []
            while chunk := sock.recv(65536):
                chunks.append(chunk)
        windows = {}
        for c in json.loads(b"".join(chunks)):
            windows.setdefault(c["pid"], []).append((c["address"], str(c.get("title", ""))))
        return windows
    except (OSError, ValueError, KeyError, TypeError):
        return None


def windows_for(pid, windows):
    """Walks up from the session's process to the terminal process that owns windows."""
    for _ in range(32):
        if pid in windows:
            return windows[pid]
        try:
            with open(f"/proc/{pid}/stat") as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return []
        if pid <= 1:
            return []
    return []


def pick_window(candidates, name, titled):
    """The session's window. A terminal that runs every window in one process (Ghostty, a foot
    server, kitty --single-instance) owns several; then it is the one Claude Code titled with the
    session's name ("✳ <name>"). A name made up from the folder or pid matches nothing, and with
    no single match the card is left unclickable rather than focus a wrong window."""
    if len(candidates) == 1:
        return candidates[0][0]
    if not titled:
        return ""
    matching = []
    for address, title in candidates:
        if title and not title[0].isalnum():
            title = title[1:].lstrip()
        # The AI title is cut to 80 characters here, so a longer window title only has to start with it.
        if title == name or (len(name) >= 80 and title.startswith(name)):
            matching.append(address)
    return matching[0] if len(matching) == 1 else ""


def is_live(session):
    """True when the session's pid is still the same claude process that wrote the file."""
    pid = int(session["pid"])
    try:
        with open(f"/proc/{pid}/stat") as f:
            start = f.read().rsplit(")", 1)[1].split()[19]
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            exe = f.read().split(b"\0")[0]
    except (OSError, IndexError):
        return False
    # A matching start time already proves the pid was not reused, however claude was launched.
    if "procStart" in session:
        return str(session["procStart"]) == start
    return os.path.basename(exe) == b"claude"


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def describe(s, root, windows, cache, seen):
    """The card for one session file, or None when it has no live process or terminal window."""
    if not is_live(s):
        return None
    candidates = windows_for(int(s["pid"]), windows)
    if not candidates:
        return None
    info = inspect(s, root, cache, seen)
    status = s.get("status") if isinstance(s.get("status"), str) else ""
    # "shell" means a background shell (e.g. a test run) is still running: that is work, not a prompt.
    if status == "shell":
        status = "busy"
    # A name given with /rename wins; otherwise use Claude Code's generated title.
    titled = (s.get("name") if s.get("nameSource") not in (None, "derived") else "") or info["title"]
    name = titled or s.get("name") or os.path.basename(s.get("cwd", "")) or str(s["pid"])
    return {
        "name": str(name),
        "pid": int(s["pid"]),
        "cwd": str(s.get("cwd", "")),
        "window": pick_window(candidates, str(name), bool(titled)),
        "status": status,
        "needsInput": info["asking"] or status not in ("busy", "idle", ""),
        "updatedAt": number(s.get("updatedAt")),
        "since": number(s.get("statusUpdatedAt")) or number(s.get("updatedAt")),
        **{k: info[k] for k in ("model", "effort", "doing")},
    }


def main():
    windows = windows_by_pid()
    if windows is None:
        # Without Hyprland's answer every session would look windowless; print nothing, so the
        # widget keeps its last list instead of showing an empty one.
        sys.exit(1)
    try:
        os.remove(OLD_CACHE)
    except OSError:
        pass
    cache, seen = load_cache(), {}
    result = []
    for root in config_dirs():
        try:
            names = os.listdir(os.path.join(root, "sessions"))
        except OSError:
            continue
        for path in [os.path.join(root, "sessions", n) for n in names if n.endswith(".json")]:
            # One unreadable or unexpected session file must not hide every other session.
            try:
                with open(path) as f:
                    card = describe(json.load(f), root, windows, cache, seen)
            except Exception:
                continue
            if card:
                result.append(card)
    save_cache(seen)
    result.sort(key=lambda x: (not x["needsInput"], -x["updatedAt"]))
    json.dump(result, sys.stdout)


main()
