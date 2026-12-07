# Claude Sessions

An [Omarchy](https://omarchy.org) bar widget that lists every running Claude Code session: what it is doing, whether it needs your input, and its model and effort. Clicking a session focuses its terminal window.

## Install

```
omarchy plugin add https://github.com/tkabalin/omarchy-claude-sessions --enable
```

Update with `omarchy plugin update`.

## How it works

`collect.py` reads `~/.claude/sessions/*.json` and the matching transcript under `~/.claude/projects/`, and keeps only sessions whose process is still the same running `claude` and that have a Hyprland terminal window. Sessions without a window (background sessions, or running in tmux) are hidden.

These are Claude Code's on-disk files, not a documented interface, so a Claude Code update may break the widget.
