"""Which harnesskit made a set of numbers."""

from __future__ import annotations

from pathlib import Path

from harnesskit import __version__, hashing


def source_digest(folder: Path) -> str:
    """One digest over the .py files below a folder, in sorted order."""
    files = sorted(folder.rglob("*.py"), key=lambda p: p.relative_to(folder).as_posix())
    return hashing.hash_data(
        [[p.relative_to(folder).as_posix(), hashing.sha256_file(p)] for p in files]
    )


def of_this_package() -> dict[str, str]:
    digest = source_digest(Path(__file__).parent)
    return {"version": __version__, "source_sha256": digest}
