"""Generate Aedrova's notification sounds from scratch.

Every sound is synthesized here from sine partials and an envelope: no samples, recordings
or third-party material. Output is deterministic, so running this again produces identical
files. The sounds are original works of the Aedrova project, dedicated to the public domain
under CC0 1.0 (see src/aedrova/desktop/assets/sounds/LICENSE.md).

    uv run python scripts/generate_notification_sounds.py
"""

import math
import struct
import wave
from pathlib import Path

RATE = 44100
OUTPUT = Path(__file__).resolve().parents[1] / "src/aedrova/desktop/assets/sounds"

# A soft, bell-like timbre: a strong fundamental with quiet upper partials.
PARTIALS = ((1.0, 1.0), (2.0, 0.22), (3.0, 0.06), (4.2, 0.025))


def note(frequency, start, length, level=1.0, decay=7.0):
    return (frequency, start, length, level, decay)


def frequency(name):
    names = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "B": 2}
    letter, octave = name[0], int(name[-1])
    shift = 1 if "#" in name else 0
    return 440.0 * 2 ** ((names[letter] + shift + 12 * (octave - 4)) / 12)


# Short and understated. Rising for good news, falling for problems, a quiet double tap for
# people. Peak level stays well under full scale so nothing startles.
SOUNDS = {
    "general": [note(frequency("E5"), 0.0, 0.42, 1.0, 8.0)],
    "agent_done": [
        note(frequency("C5"), 0.0, 0.32, 0.8),
        note(frequency("G5"), 0.09, 0.42, 1.0),
    ],
    "build_success": [
        note(frequency("C5"), 0.0, 0.28, 0.7),
        note(frequency("E5"), 0.07, 0.28, 0.8),
        note(frequency("G5"), 0.14, 0.46, 1.0),
    ],
    "failure": [
        note(frequency("A4"), 0.0, 0.32, 1.0, 6.5),
        note(frequency("F4"), 0.12, 0.48, 0.9, 6.0),
    ],
    "mention": [
        note(frequency("B5"), 0.0, 0.16, 0.75, 14.0),
        note(frequency("B5"), 0.11, 0.3, 0.9, 10.0),
    ],
    "approval": [
        note(frequency("D5"), 0.0, 0.3, 0.8),
        note(frequency("G5"), 0.1, 0.3, 0.9),
        note(frequency("G5"), 0.3, 0.4, 0.55, 9.0),
    ],
    "important": [
        note(frequency("C5"), 0.0, 0.75, 0.75, 4.5),
        note(frequency("G5"), 0.0, 0.75, 0.45, 4.5),
        note(frequency("C6"), 0.16, 0.6, 0.5, 5.5),
    ],
}

PEAK = 0.32  # about -10 dBFS


def render(notes):
    length = max(start + duration for _, start, duration, _, _ in notes) + 0.02
    samples = [0.0] * int(length * RATE)
    for freq, start, duration, level, decay in notes:
        first = int(start * RATE)
        count = int(duration * RATE)
        attack = int(0.006 * RATE)
        release = int(0.03 * RATE)
        for i in range(count):
            t = i / RATE
            envelope = math.exp(-decay * t)
            if i < attack:
                envelope *= i / attack
            if i > count - release:
                envelope *= max(0.0, (count - i) / release)
            value = sum(
                weight * math.sin(2 * math.pi * freq * ratio * t) for ratio, weight in PARTIALS
            )
            index = first + i
            if index < len(samples):
                samples[index] += level * envelope * value
    top = max(abs(s) for s in samples) or 1.0
    return [s / top * PEAK for s in samples]


def write(path, samples):
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(RATE)
        stream.writeframes(
            b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples)
        )


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, notes in SOUNDS.items():
        write(OUTPUT / f"{name}.wav", render(notes))
        print("wrote", name)


if __name__ == "__main__":
    main()
