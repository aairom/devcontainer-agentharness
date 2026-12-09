"""Recursive ``input/`` reader and timestamped ``output/`` writer (project rule: input-output-folders)."""
from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

PLACEHOLDER_NAMES = {".gitkeep", ".DS_Store"}
TIMESTAMP_FORMAT = "%Y%m%d_%H%M%S"


def project_root() -> Path:
    """Repository root (``src/harness_core/io_utils.py`` is two levels below it)."""
    return Path(__file__).resolve().parents[2]


def iter_input_files(input_dir: str | Path | None = None, suffixes: Iterable[str] | None = None) -> list[Path]:
    """All files under ``input_dir`` (default ``<root>/input``), recursively, sorted.

    Placeholders (.gitkeep) and hidden files are skipped. ``suffixes`` filters case-insensitively, e.g. ``{".md"}``.
    """
    base = Path(input_dir) if input_dir is not None else project_root() / "input"
    if not base.is_dir():
        return []
    wanted = {s.lower() for s in suffixes} if suffixes else None
    files = []
    for path in sorted(base.rglob("*")):
        if not path.is_file() or path.name in PLACEHOLDER_NAMES:
            continue
        if any(part.startswith(".") for part in path.relative_to(base).parts):
            continue
        if wanted is not None and path.suffix.lower() not in wanted:
            continue
        files.append(path)
    return files


def read_input_texts(input_dir: str | Path | None = None, suffixes: Iterable[str] | None = None) -> dict[str, str]:
    """Map relative path (posix) to text for every readable text file; undecodable files are skipped."""
    base = Path(input_dir) if input_dir is not None else project_root() / "input"
    texts: dict[str, str] = {}
    for path in iter_input_files(base, suffixes):
        try:
            texts[path.relative_to(base).as_posix()] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
    return texts


def timestamped_name(name: str, now: datetime | None = None) -> str:
    """``YYYYmmdd_HHMMSS_<name>`` with the name reduced to a safe file name."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name).strip("_") or "result"
    return f"{(now or datetime.now()).strftime(TIMESTAMP_FORMAT)}_{safe}"


def write_output(
    name: str,
    content: str | bytes,
    output_dir: str | Path | None = None,
    now: datetime | None = None,
) -> Path:
    """Write ``content`` to ``output/`` under a timestamped name, creating the folder if needed."""
    out = Path(output_dir) if output_dir is not None else project_root() / "output"
    out.mkdir(parents=True, exist_ok=True)
    target = out / timestamped_name(name, now)
    if isinstance(content, bytes):
        target.write_bytes(content)
    else:
        target.write_text(content, encoding="utf-8")
    return target
