#!/usr/bin/env python3
"""Scenario tests for collect.py against fake Claude Code files. Run: python3 -I tests/test_collect.py"""
import contextlib, io, json, os, shutil, sys, tempfile

COLLECT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "collect.py")
HOME = tempfile.mkdtemp(prefix="claude-sessions-test.")
os.environ.update(HOME=HOME, XDG_RUNTIME_DIR=HOME, XDG_STATE_HOME=f"{HOME}/state")
os.environ.pop("CLAUDE_CONFIG_DIR", None)
CLAUDE = f"{HOME}/.claude"
# Sessions belong to this test's own process, so the liveness check passes.
PID = os.getpid()
with open(f"/proc/{PID}/stat") as f:
    START = f.read().rsplit(")", 1)[1].split()[19]
ONE_WINDOW = {PID: [("0xa", "t")]}


def load():
    """A fresh collect.py module, without running main() or writing bytecode beside it."""
    ns = {"__name__": "collect"}
    with open(COLLECT) as f:
        exec(compile(f.read().replace("\nmain()\n", "\n"), COLLECT, "exec"), ns)
    return ns


def reset():
    shutil.rmtree(HOME, ignore_errors=True)
    os.makedirs(HOME)


def session(root, sid, **fields):
    os.makedirs(f"{root}/sessions", exist_ok=True)
    os.makedirs(f"{root}/projects/p", exist_ok=True)
    with open(f"{root}/sessions/{sid}.json", "w") as f:
        json.dump({"pid": PID, "procStart": START, "sessionId": sid, "cwd": "/x", "status": "idle", **fields}, f)


def transcript(root, sid, rows, raw=""):
    with open(f"{root}/projects/p/{sid}.jsonl", "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows) + raw)


def run(ns, windows=ONE_WINDOW):
    """main()'s parsed output, or a string describing how it ended without printing a list."""
    ns["windows_by_pid"] = lambda: windows
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            ns["main"]()
    except SystemExit as e:
        return f"exit {e.code} with {out.getvalue()!r}"
    except Exception as e:
        return f"crash {type(e).__name__}: {e}"
    return json.loads(out.getvalue())


def assistant(model, content):
    return {"type": "assistant", "message": {"model": model, "content": content}}


def request(model, effort=None):
    params = {"model": model}
    if effort:
        params["output_config"] = {"effort": effort}
    return {"type": "api-request", "params": params}


def text(t):
    return [{"type": "text", "text": t}]


def tool(tid, name, **inp):
    return [{"type": "tool_use", "id": tid, "name": name, "input": inp}]


def result(tid, content):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": content}]}}


def card(r):
    assert isinstance(r, list) and len(r) == 1, r
    return r[0]


TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


@test
def a_session_file_without_session_id_hides_no_other_session():
    session(CLAUDE, "good")
    transcript(CLAUDE, "good", [assistant("claude-opus-5-5", text("hi"))])
    with open(f"{CLAUDE}/sessions/bad.json", "w") as f:
        json.dump({"pid": PID, "procStart": START, "status": "idle"}, f)
    r = run(load())
    assert isinstance(r, list) and "hi" in [c["doing"] for c in r], r


@test
def malformed_rows_and_content_are_skipped():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", "plain string content"), ["not", "an", "object"]])
    card(run(load()))


@test
def a_non_numeric_timestamp_does_not_crash_the_run():
    session(CLAUDE, "s", updatedAt=None, statusUpdatedAt="soon")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", text("hi"))])
    c = card(run(load()))
    assert c["updatedAt"] == 0 and c["since"] == 0, c


@test
def an_unreachable_hyprland_prints_nothing():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", text("hi"))])
    r = run(load(), windows=None)
    assert r == "exit 1 with ''", r


@test
def a_dead_process_is_not_listed():
    session(CLAUDE, "s", procStart="1")
    assert run(load()) == []


@test
def a_session_without_a_terminal_window_is_hidden():
    session(CLAUDE, "s")
    assert run(load(), windows={}) == []


@test
def the_synthetic_model_placeholder_is_ignored():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [request("claude-opus-5-5", "high"), assistant("claude-opus-5-5", text("ok")), assistant("<synthetic>", text("No response requested."))])
    assert card(run(load()))["model"] == "claude-opus-5-5"


@test
def model_ids_without_the_claude_prefix_are_kept():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [assistant("us.anthropic.claude-sonnet-4-20250514-v1:0", text("hi"))])
    assert card(run(load()))["model"].startswith("us.anthropic.")


@test
def the_model_follows_the_newest_request_after_a_switch():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", text("old")), request("claude-sonnet-5-5", "low")])
    c = card(run(load()))
    assert (c["model"], c["effort"]) == ("claude-sonnet-5-5", "low"), c


@test
def effort_is_not_carried_over_from_an_older_request():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [request("claude-opus-5-5", "high"), request("claude-haiku-5-5"), assistant("claude-haiku-5-5", text("x"))])
    assert card(run(load()))["effort"] == ""


@test
def an_unanswered_question_needs_input_and_an_answered_one_does_not():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", tool("q", "AskUserQuestion"))])
    assert card(run(load()))["needsInput"] is True
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", tool("q", "AskUserQuestion")), result("q", "yes")])
    assert card(run(load()))["needsInput"] is False


@test
def an_answer_containing_a_line_separator_still_counts():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", tool("q", "AskUserQuestion"))], raw=json.dumps(result("q", "a b"), ensure_ascii=False) + "\n")
    assert card(run(load()))["needsInput"] is False


@test
def a_background_shell_counts_as_working():
    session(CLAUDE, "s", status="shell")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", text("hi"))])
    c = card(run(load()))
    assert (c["status"], c["needsInput"]) == ("busy", False), c


@test
def a_huge_last_row_still_finds_model_and_activity():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [request("claude-opus-5-5", "high"), assistant("claude-opus-5-5", tool("t", "Read", file_path="/a.pdf")), result("t", "x" * 500_000), request("claude-opus-5-5", "high")])
    c = card(run(load()))
    assert c["model"] == "claude-opus-5-5" and c["doing"].startswith("Read"), c


@test
def a_rename_wins_over_the_ai_title():
    session(CLAUDE, "s", name="mine", nameSource="user")
    transcript(CLAUDE, "s", [{"type": "ai-title", "aiTitle": "generated"}, assistant("claude-opus-5-5", text("hi"))])
    assert card(run(load()))["name"] == "mine"
    session(CLAUDE, "s", name="derived-name", nameSource="derived")
    assert card(run(load()))["name"] == "generated"


@test
def sessions_under_an_omarchy_agent_account_are_found():
    account = f"{HOME}/account"
    os.makedirs(f"{HOME}/state/omarchy/agents/accounts")
    with open(f"{HOME}/state/omarchy/agents/accounts/claude.json", "w") as f:
        json.dump({"accounts": [{"id": "work", "home": account}]}, f)
    session(account, "w")
    transcript(account, "w", [assistant("claude-opus-5-5", text("hi"))])
    assert card(run(load()))["doing"] == "hi"


@test
def a_shared_terminal_process_picks_the_window_titled_with_the_name():
    session(CLAUDE, "s", name="alpha", nameSource="user")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", text("hi"))])
    r = run(load(), windows={PID: [("0xa", "◑ alpha beta"), ("0xb", "✳ alpha")]})
    assert card(r)["window"] == "0xb"
    r = run(load(), windows={PID: [("0xa", "beta"), ("0xb", "gamma")]})
    assert card(r)["window"] == ""


@test
def a_folder_name_fallback_never_picks_a_shared_window():
    session(CLAUDE, "s", cwd="/home/x/wealth")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", text("hi"))])
    r = run(load(), windows={PID: [("0xa", "✳ Claude Code"), ("0xshell", "wealth")]})
    assert card(r)["window"] == ""


@test
def the_cache_is_private_and_reused_only_while_the_transcript_is_unchanged():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", text("first"))])
    ns = load()
    reads = []
    original = ns["read_transcript"]
    ns["read_transcript"] = lambda path: (reads.append(path), original(path))[1]
    run(ns)
    run(ns)
    assert len(reads) == 1, reads
    assert os.stat(ns["CACHE"]).st_mode & 0o077 == 0
    with open(f"{CLAUDE}/projects/p/s.jsonl", "a") as f:
        f.write(json.dumps(assistant("claude-opus-5-5", text("second"))) + "\n")
    assert card(run(ns))["doing"] == "second" and len(reads) == 2


@test
def a_cache_from_an_older_version_is_ignored():
    session(CLAUDE, "s")
    transcript(CLAUDE, "s", [assistant("claude-opus-5-5", text("hi"))])
    path = f"{CLAUDE}/projects/p/s.jsonl"
    st = os.stat(path)
    with open(f"{HOME}/claude-sessions-cache.json", "w") as f:
        json.dump({"s": {"path": path, "key": [st.st_mtime_ns, st.st_size], "info": {"model": "m"}}}, f)
    assert card(run(load()))["doing"] == "hi"


@test
def an_earlier_cache_left_in_dot_cache_is_removed():
    os.makedirs(f"{HOME}/.cache")
    with open(f"{HOME}/.cache/claude-sessions-cache.json", "w") as f:
        f.write("{}")
    run(load())
    assert not os.path.exists(f"{HOME}/.cache/claude-sessions-cache.json")


def main():
    failed = 0
    for fn in TESTS:
        reset()
        try:
            fn()
            print(f"ok    {fn.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL  {fn.__name__}: {type(e).__name__}: {e}")
    shutil.rmtree(HOME, ignore_errors=True)
    print(f"\n{len(TESTS) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


main()
