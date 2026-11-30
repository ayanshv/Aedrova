"""Screenshots for docs/design-review, with test data only. Run it by name:

    AEDROVA_CAPTURE=docs/design-review/2026-11-29/after \
        QT_QPA_PLATFORM=cocoa uv run pytest -q tests/design_capture.py

The name does not start with test_, so the ordinary test run leaves it alone.
"""

import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from test_connected import setup as light_setup


def setup(qtbot, tmp_path):
    """The usual test window, in the theme named by AEDROVA_THEME."""
    window, service = light_setup(qtbot, tmp_path)
    window.set_theme(os.environ.get("AEDROVA_THEME", "light"), persist=False)
    return window, service


def test_capture(qtbot, tmp_path):
    folder = os.environ.get("AEDROVA_CAPTURE")
    if not folder:
        pytest.skip("Set AEDROVA_CAPTURE to the folder for the screenshots.")
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)

    from aedrova.desktop.preferences import SettingsDialog
    from aedrova.desktop.projects import open_project

    window, _ = setup(qtbot, tmp_path)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.set_reduced_motion(True)
    window.resize(1440, 900)
    window.show()
    qtbot.wait(700)
    window.backdrop.may_drift = lambda: False

    def shot(name, widget):
        qtbot.wait(400)
        image = widget.grab()
        image = image.scaledToWidth(
            min(1200, widget.width() * 2), Qt.TransformationMode.SmoothTransformation
        )
        image.save(str(out / f"{name}.png"))

    shot("01-conversation-empty", window)
    for index, name in enumerate(("05-project", "06-work", "07-files"), 1):
        window.select_tab(index)
        shot(name, window)
    window.select_tab(0)
    for name, dialog in (
        ("10-settings", SettingsDialog(window)),
        ("15-project-settings", open_project(window)),
    ):
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        shot(name, dialog)
        dialog.close()


def test_capture_agent_moments(qtbot, tmp_path):
    """Row 3: the live task list, then the finished build, with made-up data."""
    folder = os.environ.get("AEDROVA_CAPTURE")
    if not folder:
        pytest.skip("Set AEDROVA_CAPTURE to the folder for the screenshots.")
    from types import SimpleNamespace

    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

    from aedrova.desktop.agent_components import DeliveryCard, FourDots, StepChecklist

    class Review(QObject):
        state = Signal(str, object)

        def __init__(self):
            super().__init__()
            change = SimpleNamespace(line_counts=lambda: (48, 7))
            self.review = SimpleNamespace(changes=[change] * 3)

    window, _ = setup(qtbot, tmp_path)
    host = QWidget()
    host.setObjectName("AgentCapture")
    host.setStyleSheet(window.styleSheet())
    host.setPalette(window.palette())
    host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    qtbot.addWidget(host)
    column = QVBoxLayout(host)
    column.setContentsMargins(24, 20, 24, 20)
    column.setSpacing(10)
    header = QHBoxLayout()
    header.addWidget(QLabel("Aedrova"))
    dots = FourDots()
    header.addWidget(dots)
    header.addStretch()
    column.addLayout(header)
    steps = StepChecklist()
    column.addWidget(steps)
    for line in (
        "Preparing an independent copy",
        "Checking workspace access",
        "Gathered 142 messages for context",
        "Preparing response",
        "Plan ready",
        "Running: python -m pytest -q tests/test_hints.py",
    ):
        steps.observe(line)
    dots.set_resting(steps.current() is not None)  # as the live stream does
    column.addSpacing(18)
    card = DeliveryCard(Review())
    column.addWidget(card)
    column.addStretch()
    host.resize(720, 470)
    host.show()
    qtbot.wait(900)
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    host.grab().save(str(out / "20-agent-working-and-result.png"))


def test_capture_work_files_settings(qtbot, tmp_path, monkeypatch):
    """Rows 4 and 5: Work and Files tabs with made-up builds and files, then Settings."""
    folder = os.environ.get("AEDROVA_CAPTURE")
    if not folder:
        pytest.skip("Set AEDROVA_CAPTURE to the folder for the screenshots.")
    from aedrova.desktop.execution import execution_queue
    from aedrova.desktop.preferences import SettingsDialog

    monkeypatch.setattr("aedrova.desktop.preferences.application_origin", lambda: "")
    window, _ = setup(qtbot, tmp_path)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.set_reduced_motion(True)
    shared = [
        {
            "author": author,
            "created_at": "2026-11-29T10:00:00",
            "channel": "general",
            "filename": name,
            "body": "",
        }
        for author, name in (
            ("Priya", "Lesson plan.pdf"),
            ("Sam", "hint-order.png"),
            ("Priya", "quiz results.csv"),
        )
    ]
    monkeypatch.setattr(
        window.collaboration,
        "inventory",
        lambda query, section, channel, done: done({"messages": shared}),
    )
    queue = execution_queue(window)
    queue.timer.stop()
    for task, state, summary in (
        (
            "Add two hints before showing the answer",
            "completed",
            (3, 48, 7, ("app/hints.py", "app/quiz.py", "tests/test_hints.py")),
        ),
        ("Make the score screen work offline", "failed", None),
        (
            "Rename Practice to Review everywhere",
            "completed",
            (11, 64, 64, ("ui/nav.py", "ui/home.py")),
        ),
    ):
        run, _ = queue.ledger.enqueue("u", "w", task, {})
        queue.ledger.update(run, state)
        if summary and hasattr(queue.ledger, "set_summary"):
            queue.ledger.set_summary(run, summary)
    window.resize(1440, 900)
    window.show()
    window._render_pages()
    qtbot.wait(700)
    window.backdrop.may_drift = lambda: False
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)

    def shot(name, widget):
        qtbot.wait(500)
        image = widget.grab()
        image.scaledToWidth(1200, Qt.TransformationMode.SmoothTransformation).save(
            str(out / f"{name}.png")
        )

    for index, name in ((2, "21-work"), (3, "22-files")):
        window.select_tab(index)
        shot(name, window)
    for name, scope in (("23-settings", "personal"), ("24-settings-workspace", "workspace")):
        dialog = SettingsDialog(window, scope=scope)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        shot(name, dialog)
        dialog.close()


def test_capture_dialogs(qtbot, tmp_path, monkeypatch):
    """Row 6: the everyday dialogs, each on its own, with made-up data."""
    folder = os.environ.get("AEDROVA_CAPTURE")
    if not folder:
        pytest.skip("Set AEDROVA_CAPTURE to the folder for the screenshots.")
    from aedrova.desktop.agent_permissions import FullAccessDialog
    from aedrova.desktop.builds import BuildDialog
    from aedrova.desktop.channel_create import CreateChannelDialog
    from aedrova.desktop.dialogs import CreateDialog
    from aedrova.desktop.execution import RunHistory, execution_queue
    from aedrova.desktop.github_setup import GitHubSetup
    from aedrova.desktop.new_project import NewProjectDialog
    from aedrova.desktop.profile import ProfileDialog
    from aedrova.desktop.review import ReviewDialog
    from aedrova.desktop.team_invite import TeamInviteDialog

    monkeypatch.setattr(GitHubSetup, "detect", lambda self: None)
    monkeypatch.setattr(TeamInviteDialog, "load_code", lambda self: self.code.setText("PLUM-4821"))
    monkeypatch.setattr(ReviewDialog, "refresh", lambda self: None)
    window, _ = setup(qtbot, tmp_path)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.set_reduced_motion(True)
    queue = execution_queue(window)
    queue.timer.stop()
    for task, state in (("Add two hints", "completed"), ("Work offline", "failed")):
        run, _ = queue.ledger.enqueue("u", "w", task, {})
        queue.ledger.update(run, state)
    studio = BuildDialog(window, "Add two hints before showing the answer")
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    for name, make in (
        ("30-new-channel", lambda: CreateChannelDialog(window)),
        ("31-new-workspace", lambda: CreateDialog(window, workspace=True, create=lambda *a: None)),
        ("32-new-project", lambda: NewProjectDialog(window)),
        ("33-invite", lambda: TeamInviteDialog(window, "w", window.connected)),
        ("34-full-access", lambda: FullAccessDialog(window)),
        ("35-build", lambda: studio),
        ("36-build-history", lambda: RunHistory(queue)),
        ("37-review", lambda: ReviewDialog(studio)),
        ("38-github", lambda: GitHubSetup(window)),
        ("39-profile", lambda: ProfileDialog(window, window.account_dialog)),
    ):
        dialog = make()
        if hasattr(dialog, "location"):
            dialog.location.setText("/Users/you/Documents")  # never a real home folder
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        dialog.show()
        qtbot.wait(300)
        image = dialog.grab()
        image.scaledToWidth(
            min(1100, image.width()), Qt.TransformationMode.SmoothTransformation
        ).save(str(out / f"{name}.png"))
        dialog.close()


def test_capture_sidebar_and_empty(qtbot, tmp_path, monkeypatch):
    """Row 7: the sidebar with no Buds, and the empty channel, Work and Files screens."""
    folder = os.environ.get("AEDROVA_CAPTURE")
    if not folder:
        pytest.skip("Set AEDROVA_CAPTURE to the folder for the screenshots.")
    window, service = setup(qtbot, tmp_path)
    service.message_page = lambda *a, **k: []
    window.connected.cache.clear()
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.set_reduced_motion(True)
    monkeypatch.setattr(
        window.collaboration,
        "inventory",
        lambda query, section, channel, done: done({"messages": []}),
    )
    window.resize(1440, 900)
    window.show()
    window._render_pages()
    window._load_channel()
    window.connected.cache["c"] = {}
    window.connected.render_local_messages()
    qtbot.wait(700)
    window.backdrop.may_drift = lambda: False
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    for index, name in ((0, "40-channel-empty"), (2, "41-work-empty"), (3, "42-files-empty")):
        window.select_tab(index)
        qtbot.wait(500)
        window.grab().scaledToWidth(1200, Qt.TransformationMode.SmoothTransformation).save(
            str(out / f"{name}.png")
        )
