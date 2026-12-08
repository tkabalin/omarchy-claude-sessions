# Claude Sessions

An [Omarchy](https://omarchy.org) bar widget that lists every running Claude Code session: what it is doing, whether it needs your input, how long it has been in that state, and its model and effort. Clicking a session focuses its terminal window.

<img src="screenshots/popup.png" width="400" alt="The session list: one session waiting for input, one idle, two working">

## Requirements

- Omarchy with the Hyprland desktop. Sessions are matched to windows through Hyprland, and clicking a card focuses the window with `hyprctl` (both Hyprland's Lua and older dispatch syntax are supported).
- `python3` on the `PATH`. Nothing beyond the standard library is used.
- Claude Code, run in a terminal window. Any terminal works, including ones that run every window in one process (Ghostty, a foot server, kitty with `--single-instance`).

## Install

```
omarchy plugin add https://github.com/tkabalin/omarchy-claude-sessions --enable
```

Update with `omarchy plugin update`.

## Remove

```
omarchy plugin remove tkabalin.claude-sessions
```

This deletes the plugin's folder. The widget has no settings, and it only writes a cache file in `$XDG_RUNTIME_DIR`, which is cleared on logout.

## Limitations

- Only sessions running in a terminal window are listed. A background session, or one inside tmux, has no window of its own and is hidden.
- When one terminal process owns several windows, a card can only focus its window if that window's title is the session's name. Otherwise the card is shown but not clickable.

## How it works

`collect.py` reads `sessions/*.json` and the matching transcript under `projects/` in `~/.claude`, in each Omarchy agent account's home, and in `$CLAUDE_CONFIG_DIR` when it is set in the desktop session's environment (one exported only in a shell's rc file is not seen). It keeps only sessions whose process is still the same running `claude` and that have a Hyprland terminal window. Sessions without a window (background sessions, or running in tmux) are hidden. What it read from each transcript is cached in `$XDG_RUNTIME_DIR/claude-sessions-cache.json`, so an unchanged transcript is not read again.

These are Claude Code's on-disk files, not a documented interface, so a Claude Code update may break the widget.
