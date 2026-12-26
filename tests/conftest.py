import pytest


@pytest.fixture
def agent_decides_to_build(monkeypatch):
    """Stand in for the model deciding that a mention is a build, for tests about the build."""

    def decide(window, task, *, bud=None, on_build=None):
        return bool(on_build(False))

    monkeypatch.setattr("aedrova.desktop.dot_analysis.start_analysis", decide)


@pytest.fixture(autouse=True)
def this_computers_motion_settings_stay_out(monkeypatch):
    """Tests must not depend on the Mac's Reduce Motion setting or on earlier key presses."""
    from aedrova.desktop import motion

    monkeypatch.setattr(motion, "system_reduces_motion", lambda: False, raising=False)
    if hasattr(motion, "INPUT"):
        motion.INPUT.keyboard = False


@pytest.fixture(autouse=True)
def written_steps_stay_offline(monkeypatch):
    """The checklist pass must never reach the real AI service from a test."""
    from aedrova.agents import step_plan

    def offline(*_args, **_kwargs):
        raise ConnectionError("Tests do not reach included AI.")

    monkeypatch.setattr(step_plan, "reply", offline)


@pytest.fixture(autouse=True)
def this_computers_installed_tools_stay_out(monkeypatch):
    """Builds in tests must not depend on, or wait for, what is installed on this machine."""
    from aedrova.agents import toolchain

    monkeypatch.setattr(toolchain, "this_computer", lambda: "")


@pytest.fixture(autouse=True)
def notifications_stay_in_the_test(monkeypatch, tmp_path_factory):
    """Notification records go to a temporary folder, and no real banner is ever shown."""
    from aedrova.desktop import notifications

    folder = tmp_path_factory.mktemp("notifications")
    monkeypatch.setattr(notifications, "data_folder", lambda: folder)


@pytest.fixture(autouse=True)
def private_run_ledger(tmp_path, monkeypatch):
    """Tests never touch the real list of open AI runs."""
    from aedrova.agents import open_runs

    monkeypatch.setattr(open_runs, "ledger_path", lambda: tmp_path / "open-runs.json")


@pytest.fixture(autouse=True)
def private_failure_record(tmp_path_factory, monkeypatch):
    """Tests never replace the real record of the last failed AI run on this computer."""
    from aedrova.agents import runtime

    monkeypatch.setattr(runtime, "FAILURE_FOLDER", tmp_path_factory.mktemp("failure"))
