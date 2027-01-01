from pathlib import Path


def read_note(name):
    return Path("notes").joinpath(name).read_text(encoding="utf-8")
