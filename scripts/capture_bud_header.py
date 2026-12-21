"""The Bud header with a long conversation scrolled under it: python capture_bud_header.py <folder>."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import pytest  # noqa: E402


def test_capture(qtbot, tmp_path):
    import test_bud_shell

    window, _ = test_bud_shell.open_shell(qtbot, tmp_path)
    window.resize(1420, 900)
    chat = window.bud_chat
    chat.history = [
        dict(
            id=str(n),
            role="user" if n % 2 else "assistant",
            body=f"Message {n}. " + "A line of the conversation. " * (1 + n % 3),
        )
        for n in range(1, 16)
    ]
    chat.render()
    qtbot.wait(300)
    bar = chat.feed.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    qtbot.wait(300)
    window.grab().save(os.environ["BUD_HEADER_OUT"])


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q", "-p", "no:cacheprovider"]))
