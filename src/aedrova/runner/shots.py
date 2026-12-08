"""Where screenshots from an agent run are kept, so they outlive the run's private folder."""

import os
import shutil
import sys
from pathlib import Path
from uuid import uuid4

KEEP = 20  # newest runs kept; older folders are removed


def root():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Aedrova/screenshots"
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
        return Path(base) / "Aedrova/screenshots"
    return Path.home() / ".local/share/aedrova/screenshots"


def new_folder(base=None):
    """A private folder for one run's pictures. Older runs beyond the newest few are removed."""
    base = Path(base) if base is not None else root()
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    older = sorted((p for p in base.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
    for folder in older[: max(0, len(older) - KEEP + 1)]:
        shutil.rmtree(folder, ignore_errors=True)
    folder = base / str(uuid4())
    folder.mkdir(mode=0o700)
    return folder
