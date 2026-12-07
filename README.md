# Claude Sessions

An [Omarchy](https://omarchy.org) bar widget that lists every running Claude Code session: what it is doing, whether it needs your input, how long it has been in that state, and its model and effort. Clicking a session focuses its terminal window.

## Install

```
omarchy plugin add https://github.com/tkabalin/omarchy-claude-sessions --enable
```

Update with `omarchy plugin update`.

## How it works

`collect.py` reads `sessions/*.json` and the matching transcript under `projects/` in `~/.claude`, in each Omarchy agent account's home, and in `$CLAUDE_CONFIG_DIR` when it is set in the desktop session's environment (one exported only in a shell's rc file is not seen). It keeps only sessions whose process is still the same running `claude` and that have a Hyprland terminal window. Sessions without a window (background sessions, or running in tmux) are hidden. What it read from each transcript is cached in `$XDG_RUNTIME_DIR/claude-sessions-cache.json`, so an unchanged transcript is not read again.

These are Claude Code's on-disk files, not a documented interface, so a Claude Code update may break the widget.
