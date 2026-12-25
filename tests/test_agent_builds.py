"""Buds talk with you. Only the agent builds."""

import pytest
from test_build_on_this import ready

BUD = {"id": "b", "name": "Pip", "color": "blue", "shape": "round", "face": "happy"}


def with_bud(window):
    row = {**BUD, "accessory": "none", "workspace_id": window.workspace_id, "version": 1}
    window.account_dialog.snapshot["dots"] = [row]
    return row


@pytest.mark.parametrize("entry", ["open_build", "start_background_build"])
def test_no_build_entry_point_hands_the_work_to_a_bud(qtbot, tmp_path, monkeypatch, entry):
    from aedrova.desktop import builds

    window = ready(qtbot, tmp_path)
    seen = {}
    monkeypatch.setattr(builds, "_start_background_build", lambda *a, **k: seen.update(k) or True)
    monkeypatch.setattr("aedrova.desktop.projects.binding", lambda *a, **k: {})
    getattr(builds, entry)(window, "add a form", bud=with_bud(window))
    built = getattr(window, "build_dialog", None)
    assert not seen.get("bud")
    assert built is None or not built.bud
    assert window.agent_feed.character_config is None


def test_a_bud_named_in_build_is_swapped_for_the_agent(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    with_bud(window)
    sent = []
    monkeypatch.setattr(window, "start_agent_request", lambda text, **k: sent.append(text) or True)
    window.set_mode("build")
    window.build_page.submit("@Pip add a signup form")
    assert sent == ["@Aedrova add a signup form"]
