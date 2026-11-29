import pytest


@pytest.fixture
def agent_decides_to_build(monkeypatch):
    """Stand in for the model deciding that a mention is a build, for tests about the build."""

    def decide(window, task, *, bud=None, on_build=None):
        return bool(on_build(False))

    monkeypatch.setattr("aedrova.desktop.dot_analysis.start_analysis", decide)
