"""A picture of a window the agent's app opened, and only that app's own windows.

On a Mac, Screen Recording is a permission macOS lets only the person grant. Without it the
picture would show other windows or nothing, so capture is refused until it is on. Windows has
no such permission; `win_capture` draws the window with PrintWindow.
"""

import ctypes
import json
import subprocess
import sys
from pathlib import Path

WINDOW_LIST = """
ObjC.import('CoreGraphics');
var list = ObjC.deepUnwrap(ObjC.castRefToObject(
  $.CGWindowListCopyWindowInfo($.kCGWindowListOptionOnScreenOnly, 0)));
JSON.stringify(list.map(function (w) {
  return {id: w.kCGWindowNumber, pid: w.kCGWindowOwnerPID, layer: w.kCGWindowLayer,
          width: w.kCGWindowBounds.Width, height: w.kCGWindowBounds.Height,
          title: w.kCGWindowName || ''};
}));
"""
PERMISSION_STEPS = (
    "Aedrova needs Screen Recording to take a picture of your app. Open System Settings, "
    "Privacy and Security, Screen Recording, turn on Aedrova, then reopen Aedrova."
)


def _core_graphics():
    return ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")


def has_permission():
    if sys.platform == "win32":
        return True
    if sys.platform != "darwin":
        return False
    try:
        return bool(_core_graphics().CGPreflightScreenCaptureAccess())
    except (OSError, AttributeError):
        return False


def ask_permission():
    """Shows macOS's own prompt once. The person still has to turn it on and reopen Aedrova."""
    try:
        _core_graphics().CGRequestScreenCaptureAccess()
    except (OSError, AttributeError):
        pass


def windows_of(pids):
    """Visible, ordinary windows owned by these processes, largest first."""
    if sys.platform == "win32":
        from aedrova.runner import win_capture

        return win_capture.windows_of(pids)
    try:
        result = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", WINDOW_LIST],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        found = json.loads(result.stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []
    windows = [
        w for w in found if w.get("pid") in pids and w.get("layer") == 0 and w.get("width", 0) > 80
    ]
    return sorted(windows, key=lambda w: w["width"] * w["height"], reverse=True)


def capture(window_id, destination):
    """Save one window as a PNG, without its shadow. Returns the path."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        from aedrova.runner import win_capture

        return win_capture.capture(window_id, destination)
    subprocess.run(
        ["screencapture", "-x", "-o", "-l", str(int(window_id)), str(destination)],
        check=True,
        capture_output=True,
        timeout=20,
    )
    if not destination.is_file() or destination.stat().st_size == 0:
        raise ValueError("The window could not be captured.")
    return destination
