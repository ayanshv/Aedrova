"""The bundled sound library and checks for a person's own sound files.

Custom sounds must be short, small, uncompressed PCM WAV. WAV is the one format every
playback path Aedrova uses accepts: Qt's sound effect on both systems and macOS
notification sounds.
"""

from __future__ import annotations

import hashlib
import shutil
import wave
from dataclasses import dataclass
from pathlib import Path

from aedrova.notifications.model import SOUNDS

LIBRARY = Path(__file__).resolve().parents[1] / "desktop" / "assets" / "sounds"
MAX_BYTES = 1024 * 1024
MAX_SECONDS = 5.0
MIN_SECONDS = 0.05
RATES = range(8000, 96001)


@dataclass(frozen=True)
class SoundCheck:
    ok: bool
    problem: str = ""
    seconds: float = 0.0


def bundled(sound):
    """The file for a bundled sound id, or None for an unknown id."""
    if sound not in SOUNDS:
        return None
    path = LIBRARY / f"{sound}.wav"
    return path if path.is_file() else None


def check(path) -> SoundCheck:
    path = Path(path)
    try:
        size = path.stat().st_size
    except OSError:
        return SoundCheck(False, "That file could not be opened.")
    if path.suffix.lower() not in (".wav", ".wave"):
        return SoundCheck(False, "Choose a WAV file.")
    if size > MAX_BYTES:
        return SoundCheck(False, "Choose a file under 1 MB.")
    try:
        with path.open("rb") as stream:
            header = stream.read(12)
        if header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            return SoundCheck(False, "That file is not a WAV sound.")
        with wave.open(str(path), "rb") as stream:
            channels = stream.getnchannels()
            width = stream.getsampwidth()
            rate = stream.getframerate()
            frames = stream.getnframes()
    except (OSError, EOFError, wave.Error):
        return SoundCheck(False, "Use an uncompressed (PCM) WAV file.")
    if channels not in (1, 2) or width not in (1, 2, 3) or rate not in RATES:
        return SoundCheck(False, "Use a mono or stereo WAV at a standard sample rate.")
    seconds = frames / rate if rate else 0.0
    if seconds < MIN_SECONDS:
        return SoundCheck(False, "That sound is too short to hear.")
    if seconds > MAX_SECONDS:
        return SoundCheck(False, "Choose a sound of 5 seconds or less.")
    return SoundCheck(True, seconds=seconds)


def import_custom(path, folder) -> tuple[str, Path]:
    """Copy a checked file into Aedrova's own folder; returns its sound id and stored path.

    The id is derived from the content, so adding the same file twice keeps one copy.
    """
    result = check(path)
    if not result.ok:
        raise ValueError(result.problem)
    data = Path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()[:16]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stored = folder / f"{digest}.wav"
    if not stored.exists():
        temporary = stored.with_suffix(".part")
        shutil.copyfile(path, temporary)
        temporary.replace(stored)
    return "custom:" + digest, stored


def resolve(sound_id, custom):
    """A playable file for a sound id: bundled, or a stored custom file that still checks out."""
    if sound_id in SOUNDS:
        return bundled(sound_id)
    stored = custom.get(sound_id)
    if stored and check(stored).ok:
        return Path(stored)
    return None
