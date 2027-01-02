#!/usr/bin/env python3
"""Deterministic, credential-free terminal workloads for DOTS diagnostics.

These workloads exercise escape sequences used by interactive agent CLIs.
They do not open network connections or read credentials.
"""

from __future__ import annotations

import sys
import time


CSI = "\033["


def emit(seq: str) -> None:
    sys.stdout.write(seq)
    sys.stdout.flush()


def native() -> None:
    emit("DOTS native workload\n")
    emit("DOTS_WORKLOAD_OK\n")


def streaming() -> None:
    for i in range(20):
        emit(f"stream {i:02d}\n")
    emit(f"{CSI}1A{CSI}2Kpartial-replaced\n")


def cursor_erase() -> None:
    emit("erase-line-XXXX")
    emit(f"\r{CSI}Kerase-line-OK\n")
    emit("keep\n")
    emit(f"{CSI}2J{CSI}H")
    emit("erase-display-OK\n")


def wrapping() -> None:
    emit("wrap:" + ("W" * 120) + "\n")


def colors() -> None:
    emit(f"{CSI}31mred{CSI}0m {CSI}38;2;255;128;0morange{CSI}0m\n")


def unicode_cells() -> None:
    emit("box ┌─┐│└┘\n")
    emit("combine e\u0301\n")
    emit("wide 漢字\n")
    emit("emoji 🧪\uFE0F\n")


def markdownish() -> None:
    emit("| col | val |\n| --- | --- |\n| a | 1 |\n")
    emit("```\ncode block line\n```\n")


def spinner() -> None:
    for ch in "|/-\\":
        emit(f"\rspin {ch}")
        sys.stdout.flush()
        time.sleep(0.01)
    emit("\nspinner-OK\n")


def alt_cursor() -> None:
    emit(f"{CSI}?1049h{CSI}?25lALT-HIDDEN")
    emit(f"{CSI}?25h{CSI}?1049l")
    emit("alt-restore-OK\n")


def synchronized() -> None:
    emit(f"{CSI}?2026hSYNC-FRAME{CSI}?2026l\n")


def all_workloads() -> None:
    streaming()
    cursor_erase()
    wrapping()
    colors()
    unicode_cells()
    markdownish()
    spinner()
    alt_cursor()
    synchronized()
    emit("DOTS_WORKLOAD_OK\n")


MODES = {
    "native": native,
    "stream": streaming,
    "erase": cursor_erase,
    "wrap": wrapping,
    "color": colors,
    "unicode": unicode_cells,
    "markdown": markdownish,
    "spinner": spinner,
    "alt": alt_cursor,
    "sync": synchronized,
    "all": all_workloads,
}


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else "all"
    fn = MODES.get(mode)
    if fn is None:
        sys.stderr.write(f"unknown workload: {mode}\n")
        return 2
    fn()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
