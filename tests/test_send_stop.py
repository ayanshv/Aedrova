"""While the agent runs, an empty composer's button stops it."""

from types import SimpleNamespace

from test_build_on_this import ready


def running(qtbot, tmp_path, monkeypatch):
    window = ready(qtbot, tmp_path)
    window.show()
    window.set_mode("build")
    stopped = []
    monkeypatch.setattr(window, "cancel_agent", lambda: stopped.append(1))
    window.dot_query = SimpleNamespace(workspace=window.workspace_id)
    window.update_agent_cancel()
    return window, window.build_page.composer, stopped


def test_an_empty_composer_offers_stop(qtbot, tmp_path, monkeypatch):
    window, composer, stopped = running(qtbot, tmp_path, monkeypatch)
    assert composer.send.accessibleName() == "Stop the agent" and composer.send.isEnabled()
    composer.send.click()
    assert stopped == [1]
    assert window.composer.send.accessibleName() == "Stop the agent"
    assert not hasattr(window, "stop_agent")


def test_typing_brings_send_back_and_finishing_restores_it(qtbot, tmp_path, monkeypatch):
    window, composer, stopped = running(qtbot, tmp_path, monkeypatch)
    composer.editor.setPlainText("and make it dark")
    assert composer.send.accessibleName() == "Send message"
    composer.editor.clear()
    assert composer.send.accessibleName() == "Stop the agent"
    window.dot_query = None
    window.update_agent_cancel()
    assert composer.send.accessibleName() != "Stop the agent"
    assert not stopped
