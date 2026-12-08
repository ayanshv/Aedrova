"""Pygments loads its lexers by module name, so both installers must collect all of it."""

from pathlib import Path


def test_both_packagers_collect_pygments():
    mac = Path("scripts/package_desktop.py").read_text()
    windows = Path("scripts/package_windows_preview.py").read_text()
    assert '"--collect-all",\n        "pygments"' in mac
    assert '"pygments",' in windows.split('command.extend(["--collect-all", module])')[0]
