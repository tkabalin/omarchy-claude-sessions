#!/usr/bin/env python3
"""Prints one JSON array describing every live Claude Code session."""
import glob, json, os, subprocess, sys

HOME = os.path.expanduser("~")
TAIL = 400_000
# What each transcript said last poll, so an unchanged transcript is not read again.
CACHE = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"{HOME}/.cache", "claude-sessions-cache.json")


def tail_rows(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - TAIL))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    rows = []
    for line in data.splitlines()[1:] if size > TAIL else data.splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def describe_tool(block):
    inp = block.get("input") or {}
    detail = inp.get("description") or inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("query") or ""
    detail = " ".join(str(detail).split())
    return (block.get("name", "tool") + (": " + str(detail) if detail else ""))[:140]


def load_cache():
    try:
        with open(CACHE) as f:
            cache = json.load(f)
        return cache if isinstance(cache, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(cache):
    tmp = f"{CACHE}.{os.getpid()}"
    try:
        with open(tmp, "w") as f:
            json.dump(cache, f)
        os.replace(tmp, CACHE)
    except OSError:
        pass


def inspect(session, cache, seen):
    """Reads the session's transcript, or reuses last poll's reading when the file is unchanged."""
    sid = session["sessionId"]
    entry = cache.get(sid) if isinstance(cache.get(sid), dict) else {}
    path = entry.get("path")
    if not (isinstance(path, str) and os.path.isfile(path)):
        matches = glob.glob(f"{HOME}/.claude/projects/*/{sid}.jsonl")
        if not matches:
            return read_transcript(None)
        path = matches[0]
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


def read_transcript(path):
    out = {"model": "", "effort": "", "doing": "", "asking": False, "title": ""}
    if not path:
        return out
    rows = tail_rows(path)
    answered = set()
    for r in rows:
        if r.get("type") == "user":
            c = (r.get("message") or {}).get("content")
            if isinstance(c, list):
                for b in c:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        answered.add(b.get("tool_use_id"))
    for r in reversed(rows):
        t = r.get("type")
        if t == "ai-title" and not out["title"]:
            out["title"] = str(r.get("aiTitle", ""))[:80]
        if t == "api-request" and not out["effort"]:
            p = r.get("params") or {}
            out["effort"] = (p.get("output_config") or {}).get("effort", "")
            out["model"] = out["model"] or p.get("model", "")
        if t == "assistant" and not out["doing"]:
            m = r.get("message") or {}
            out["model"] = m.get("model") or out["model"]
            for b in reversed(m.get("content") or []):
                if b.get("type") == "tool_use":
                    out["doing"] = describe_tool(b)
                    out["asking"] = b.get("id") not in answered and b.get("name") in ("AskUserQuestion", "ExitPlanMode")
                    break
                if b.get("type") == "text" and b.get("text", "").strip():
                    out["doing"] = b["text"].strip().splitlines()[0][:140]
                    break
        if out["effort"] and out["doing"] and out["title"]:
            break
    return out


def windows_by_pid():
    """Hyprland window address for each window's process id."""
    try:
        out = subprocess.run(["hyprctl", "-j", "clients"], capture_output=True, text=True, timeout=2).stdout
        return {c["pid"]: c["address"] for c in json.loads(out)}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {}


def window_for(pid, windows):
    """Walks up from the session's process to the terminal window that owns it."""
    for _ in range(32):
        if pid in windows:
            return windows[pid]
        try:
            with open(f"/proc/{pid}/stat") as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return ""
        if pid <= 1:
            return ""
    return ""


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


def main():
    windows = windows_by_pid()
    cache, seen = load_cache(), {}
    result = []
    for path in glob.glob(f"{HOME}/.claude/sessions/*.json"):
        try:
            s = json.load(open(path))
            if not is_live(s):
                continue
        except (OSError, ValueError, KeyError):
            continue
        window = window_for(int(s["pid"]), windows)
        if not window:
            continue
        info = inspect(s, cache, seen)
        status = s.get("status", "")
        # "shell" means a background shell (e.g. a test run) is still running: that is work, not a prompt.
        if status == "shell":
            status = "busy"
        result.append({
            # A name given with /rename wins; otherwise use Claude Code's generated title.
            "name": (s.get("name") if s.get("nameSource") not in (None, "derived") else "")
            or info["title"] or s.get("name") or os.path.basename(s.get("cwd", "")) or str(s["pid"]),
            "pid": int(s["pid"]),
            "cwd": s.get("cwd", ""),
            "window": window,
            "status": status,
            "needsInput": info["asking"] or status not in ("busy", "idle", ""),
            "updatedAt": s.get("updatedAt", 0),
            "since": s.get("statusUpdatedAt") or s.get("updatedAt", 0),
            **{k: info[k] for k in ("model", "effort", "doing")},
        })
    save_cache(seen)
    result.sort(key=lambda x: (not x["needsInput"], -x["updatedAt"]))
    json.dump(result, sys.stdout)


main()
