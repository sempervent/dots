# Terminal, tmux, and agent CLI rendering

Use this when Cursor CLI, Codex CLI, or another interactive agent redraws
incorrectly inside tmux: misplaced cursors, leftover cells, broken Unicode, or
scrollback that jumps after a resize.

Visual confirmation on the real terminal is required. `tmux capture-pane` cannot
prove that the outer emulator painted every frame.

## Read-only diagnosis

```bash
./dots terminal
./dots terminal --json
./dots terminal test --mode T2
```

Do not reload the live tmux server as the first diagnostic step.

## Supported baseline

- Documented tmux floor: **3.2**
- Prefer `default-terminal` `tmux-256color` when that terminfo record exists,
  otherwise `screen-256color`
- Do **not** force `TERM=xterm-256color` inside tmux
- Truecolor needs a client that actually supports RGB. iTerm2 clients commonly
  advertise `xterm-256color` with truecolor available
- DOTS declares `*256col*:Tc` and `*256col*:RGB`. It does not advertise
  synchronized updates or graphics protocols by default
- `allow-passthrough` stays **off** unless `~/.config/dots/tmux-passthrough`
  exists. Passthrough lets pane applications send escape sequences to the outer
  terminal

macOS `/usr/bin/infocmp` is sufficient to detect `tmux-256color` on current
Darwin. SSH sessions need the same terminfo on the remote host.

## Alternate screen and Codex

Codex CLI defaults to an alternate-screen fullscreen transcript. Native tmux
scrollback needs an explicit opt-in:

```bash
codex --no-alt-screen
```

That flag is optional and is not wrapped by DOTS. Cursor CLI (`cursor-agent` /
`agent`) has no equivalent documented `--no-alt-screen` switch in the installed
help. Grok CLI was not on PATH on the PERSPECTIVA host (`Grok Bot.app` is not
the CLI).

## Corruption recovery

1. Prefix `R` for a full client redraw after that binding is installed.
2. Prefix `r` reloads `~/.tmux.conf`. Reloading does not prove already attached
   clients renegotiated capabilities.
3. If a pane is wedged, detach and attach a **new** client. Do not kill the
   operator server unless a staged migration plan says a fresh server is
   required.
4. For shell startup failures, use [Recover broken shell](recover-broken-shell.md).

## Isolated testing

Automatic tmux startup is in `shell/tmux.sh`. Disable it with:

```bash
DOTS_MULTIPLEXER=none DOTS_AUTO_TMUX=0
```

Use the plugin-free profile for agent CLI experiments:

```bash
tmux -f "${DOTS_DIR:-$HOME/dots}/syms/tmux.plugin-free.conf" new-session
```

The plugin profile loads Catppuccin once, then assigns `status-right`, then
re-runs battery and continuum so those interpolations are not overwritten.
`tmux-continuum` skips automatic save interpolation when another tmux server is
already running.

Multiple attached clients can disagree on size (`window-size`). Resize one
client and confirm the others. Nested multiplexers are unsupported for DOTS
auto-start.

## Bash versions

Repository tests and `./dots` expect a modern Bash. macOS `/bin/bash` is 3.2 and
cannot run `mapfile`-based scripts. Use Homebrew Bash (`/opt/homebrew/bin/bash`)
for local validation.
