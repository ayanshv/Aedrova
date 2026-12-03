"""The Windows build must carry the settings it was built with, never the repository's."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


def packager():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "package_windows_preview", ROOT / "scripts" / "package_windows_preview.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_bundled_assets_are_a_copy_the_build_can_change(tmp_path):
    module = packager()
    source = tmp_path / "assets"
    source.mkdir()
    (source / "public-config.json").write_text('{"supabase_url": "repo"}')
    (source / "icon.png").write_bytes(b"x")
    copy = module.bundled_assets(source, tmp_path / "work" / "assets")
    (copy / "public-config.json").write_text('{"supabase_url": "staging"}')
    assert json.loads((source / "public-config.json").read_text())["supabase_url"] == "repo"
    assert (copy / "icon.png").exists()


def test_a_package_with_the_wrong_settings_fails_the_build(tmp_path):
    module = packager()
    folder = tmp_path / "Aedrova" / "_internal" / "aedrova" / "desktop" / "assets"
    folder.mkdir(parents=True)
    (folder / "public-config.json").write_text('{"supabase_url": "repo"}')
    with pytest.raises(RuntimeError, match="not the ones"):
        module.check_settings(tmp_path / "Aedrova", {"supabase_url": "staging"})
    module.check_settings(tmp_path / "Aedrova", {"supabase_url": "repo"})


def test_the_packager_never_adds_a_second_settings_file():
    text = (ROOT / "scripts" / "package_windows_preview.py").read_text(encoding="utf-8")
    assert '"--add-data", f"{config_path}' not in text
    assert "source / 'desktop/assets'" not in text
