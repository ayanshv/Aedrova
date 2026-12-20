"""Bounded read-only evidence from the user's explicitly connected project.

No commands, dependency traversal, symlinks, persistent index or absolute paths sent.
"""

import hashlib
import json
import os
import re
import stat
from pathlib import Path

from aedrova.agents.checkout import excluded, git
from aedrova.security.credentials import credential_rules

TEXT_TYPES = {
    ".md",
    ".txt",
    ".py",
    ".toml",
    ".json",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".css",
    ".sql",
    ".yaml",
    ".yml",
    ".rs",
    ".go",
}
OMIT = {"work", "dist", "build", "coverage", "vendor", "target", "logs"}


def read_local(root, relative):
    if os.open in os.supports_dir_fd:
        descriptors = [os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)]
        try:
            for part in relative.parts[:-1]:
                descriptors.append(
                    os.open(
                        part,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=descriptors[-1],
                    )
                )
            descriptor = os.open(
                relative.name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=descriptors[-1],
            )
            with os.fdopen(descriptor, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > 262144:
                    return None
                return stream.read(262145)
        finally:
            for descriptor in reversed(descriptors):
                os.close(descriptor)

    source = root / relative
    if any(
        (root / Path(*relative.parts[:i])).is_symlink() for i in range(1, len(relative.parts) + 1)
    ):
        return None
    if not source.resolve().is_relative_to(root):
        return None
    with source.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 262144:
            return None
        data = stream.read(262145)
    return data if source.resolve().is_relative_to(root) and not source.is_symlink() else None


def project_evidence(folder, question, cancelled=lambda: False):
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir() or root in {Path.home().resolve(), Path(root.anchor)}:
        raise ValueError("Reconnect a specific project folder in Project settings.")

    def folder_paths():
        pending = [Path()]
        while pending:
            directory = pending.pop()
            dirs, files = [], []
            try:
                with os.scandir(root / directory) as entries:
                    for entry in entries:
                        if cancelled():
                            raise InterruptedError("Reply stopped.")
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name not in OMIT and not excluded(Path(entry.name)):
                                dirs.append(entry.name)
                        else:
                            files.append(entry.name)
            except InterruptedError:
                raise
            except OSError:
                continue
            for name in sorted(files):
                yield directory / name
            pending.extend(directory / name for name in sorted(dirs, reverse=True))

    tracked = (root / ".git").exists()
    if tracked:
        inventory = git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
        paths = (Path(name) for name in inventory.split("\0") if name)
    else:
        paths = folder_paths()
    candidates = []
    for seen, relative in enumerate(paths):
        if cancelled():
            raise InterruptedError("Reply stopped.")
        if seen >= 10000:
            break
        if relative.is_absolute() or ".." in relative.parts or excluded(relative):
            continue
        if ".private." in relative.name or OMIT.intersection(relative.parts):
            continue
        if relative.suffix.lower() in TEXT_TYPES and (
            not tracked or not (root / relative).is_symlink()
        ):
            candidates.append(relative)
    terms = set(re.findall(r"[a-zA-Z0-9_]{3,}", question.casefold()))

    def rank(path):
        name = path.as_posix().casefold()
        return (
            -sum(term in name for term in terms),
            0 if path.name.casefold().startswith("readme") else 1,
            len(path.parts),
            name,
        )

    records, total = [], 0
    for relative in sorted(candidates, key=rank)[:64]:
        if cancelled():
            raise InterruptedError("Reply stopped.")
        source = root / relative

        if any(
            (root / Path(*relative.parts[:i])).is_symlink()
            for i in range(1, len(relative.parts) + 1)
        ):
            continue
        try:
            data = read_local(root, relative)
            if data is None or len(data) > 262144 or b"\0" in data or credential_rules(data):
                continue
            text = data.decode("utf-8")
        except (OSError, UnicodeError):
            continue

        if source.is_symlink() or not source.resolve().is_relative_to(root):
            continue
        # Inspect the whole bounded file for secrets before selecting a relevant excerpt.
        start = 0
        if len(text) > 8000 and terms:
            folded = text.lower()
            hits = [folded.find(term) for term in sorted(terms, key=lambda t: (-len(t), t))[:64]]
            position = next((pos for pos in hits if pos >= 0), 0)
            start = min(max(position - 2000, 0), len(text) - 8000)
        full_text = text
        text = full_text[start : start + 8000]
        if total + len(text.encode()) > 64000:
            break
        total += len(text.encode())
        record = {
            "path": relative.as_posix(),
            "start_line": full_text.count("\n", 0, start) + 1,
            "text": text,
            "truncated": len(full_text) > len(text),
        }
        record["citation"] = (
            "project:"
            + hashlib.sha256((relative.as_posix() + "\0" + text).encode()).hexdigest()[:24]
        )
        records.append({"project_file": record})
    coverage = {
        "project_coverage": {
            "name": root.name,
            "files_read": len(records),
            "candidate_files": len(candidates),
            "untrusted": True,
            "notice": "Selected local text only; excludes secrets, binary, linked/generated files. "
            "Not a complete project audit. File paths are relative to the connected folder.",
        }
    }
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in [coverage, *records])
