#!/usr/bin/env python3
"""Fail if handwritten profile tables drift from configs/bootstrap/profiles/*.toml."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILES = ROOT / "configs" / "bootstrap" / "profiles"
HAND = ROOT / "docs" / "concepts" / "profiles.md"
GENERATED = ROOT / "docs" / "reference" / "generated" / "profiles.md"


def load_packages(path: Path) -> list[str]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return list((data.get("profile") or {}).get("packages") or [])


def main() -> int:
    hand = HAND.read_text(encoding="utf-8")
    generated = GENERATED.read_text(encoding="utf-8")
    errors: list[str] = []
    for toml_path in sorted(PROFILES.glob("*.toml")):
        name = toml_path.stem
        packages = load_packages(toml_path)
        if f"`{name}`" not in hand and f"## `{name}`" not in generated:
            errors.append(f"{name}: missing from profile docs")
        for pkg in packages:
            token = f"`{pkg}`"
            if token not in hand:
                errors.append(f"{name}: handwritten docs omit package group {pkg}")
            if token not in generated:
                errors.append(f"{name}: generated docs omit package group {pkg}")
    if errors:
        print("profile table drift:", file=sys.stderr)
        for err in errors:
            print(f"  {err}", file=sys.stderr)
        return 1
    print("profile tables match configs/bootstrap/profiles/*.toml")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
