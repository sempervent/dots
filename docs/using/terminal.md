# Terminal diagnostics

`dots terminal` is a **read-only** inspector for the current terminal and tmux
environment. It does not reload tmux, rewrite `HOME`, or source the live
configuration.

```bash
./dots terminal
./dots terminal --json
./dots terminal --help
```

The default path reports:

- OS and architecture
- `TERM`, `TERM_PROGRAM`, `COLORTERM`, locale
- tmux client and server versions when already inside tmux
- whether `tmux-256color`, `screen-256color`, and `xterm-256color` exist
- client terminal name/type and selected tmux options when inside tmux
- a warning if `~/.tmux.conf` contains the misspelled `allow-passhtrough` option

## Isolated harness

```bash
./dots terminal test --mode T2
./dots terminal test --mode T8
```

Harness modes use unique tmux sockets and disposable directories under `/tmp`.
They never attach to the default tmux server and never restore continuum or
resurrect state.

| Mode | Purpose |
|------|---------|
| T0 | Native terminal synthetic workload |
| T1 | Stock tmux with `/dev/null` config |
| T2 | Minimal modern tmux, no plugins |
| T3 | Current repository tmux config with plugins stripped |
| T4 | Reconstruct unpublished typo `allow-passhtrough` on an isolated server |
| T5 | Candidate corrected config, no plugins |
| T6 | Candidate config with stub plugins |
| T7 | Full candidate config without live plugin restore |
| T8 | Repeated sourcing / idempotence |
| T9 | Multiple attached clients when a PTY is available |

Synthetic workloads in `scripts/terminal/workloads.py` are credential-free. They
cover streaming, cursor addressing, erase operations, wrapping, ANSI/truecolor,
Unicode, markdown-like tables, spinners, alternate-screen restore, and
synchronized-update sequences.

## Capture-pane limitation

`tmux capture-pane` records the server's cell grid after parsing. It **cannot**
prove that the outer terminal emulator rendered every frame correctly. Visual
acceptance remains an operator task. See the PERSPECTIVA acceptance notes for
the physical checklist.

## Testing outside automatic tmux startup

Automatic multiplexer startup lives in `shell/tmux.sh`. To inspect a shell
without auto-attach:

```bash
DOTS_MULTIPLEXER=none DOTS_AUTO_TMUX=0 zsh -l
```

Do not run isolated harness modes against the live default tmux socket.

## Plugin-free diagnostic profile

For interactive agent CLIs without TPM, continuum, or Catppuccin:

```bash
tmux -f "${DOTS_DIR:-$HOME/dots}/syms/tmux.plugin-free.conf" new-session
```

Passthrough remains off unless `~/.config/dots/tmux-passthrough` exists.
Reload with prefix `r`. Full redraw is prefix `R`.

The plugin profile loads Catppuccin once, assigns `status-right`, then re-runs
battery and continuum so those interpolations are not overwritten.
`tmux-continuum` skips automatic save interpolation when another tmux server is
already running.

T8 on the corrected configuration must keep `terminal-features` stable across
repeated `source-file` loads. `source-file` alone does not prove that already
attached clients renegotiated capabilities; start a fresh client when that
matters.
