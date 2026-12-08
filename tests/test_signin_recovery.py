"""A sign-in click is never lost, and a failure says what actually happened."""

import errno
from types import SimpleNamespace

import pytest
from test_connected import setup

from aedrova.desktop import account as account_module
from aedrova.desktop.account import AccountJob
from aedrova.desktop.zen_setup import ACCOUNT


@pytest.fixture
def signing(qtbot, tmp_path, monkeypatch):
    window, _ = setup(qtbot, tmp_path)
    account = window.account_dialog
    asked = []
    monkeypatch.setattr(account_module.Connection, "for_application", lambda: object())
    monkeypatch.setattr(account, "factory", lambda connection: SimpleNamespace(user=None))
    monkeypatch.setattr(account, "session_vault", None)
    monkeypatch.setattr(account, "authenticated", lambda user: None)

    def fake(service, cancel=None, **options):
        asked.append("google")
        return None

    monkeypatch.setattr(account_module, "google_sign_in", fake)
    account.service = None
    account.busy = False
    return window, account, asked


def finish(account, result, ok):
    account.finished_job(result, ok)


def test_a_click_while_reconnecting_is_kept_and_runs_next(qtbot, signing):
    _, account, asked = signing
    account.busy, account.job_kind = True, "session_restore"

    account.start_google()
    assert not asked and account.queued_provider == "google"

    finish(account, {"reason": "offline"}, False)  # the reconnect fails

    qtbot.waitUntil(lambda: asked == ["google"])


def test_a_click_right_after_cancel_is_not_swallowed(qtbot, signing):
    _, account, asked = signing
    from threading import Event

    account.busy, account.job_kind, account.oauth_cancel = True, "sign_in", Event()
    account.oauth_cancel.set()

    account.start_google()
    finish(account, {"reason": "failed"}, False)

    qtbot.waitUntil(lambda: asked == ["google"])


def test_clicking_twice_does_not_start_two(signing):
    _, account, asked = signing
    from threading import Event

    account.busy, account.job_kind, account.oauth_cancel = True, "sign_in", Event()

    account.start_google()

    assert account.queued_provider is None and not asked


def caught(error):
    results = []

    def operation():
        raise error

    job = AccountJob(operation)
    job.signals.finished.connect(lambda result, ok: results.append(result))
    job.run()
    return results[0]


@pytest.mark.parametrize(
    "error,words",
    [
        (TimeoutError("Sign-in timed out"), "within three minutes"),
        (RuntimeError("Could not open system browser"), "could not open your browser"),
        (OSError(errno.EADDRINUSE, "Address already in use"), "Another sign-in is still open"),
        (
            PermissionError("Aedrova is in a private beta, and a@b.c is not on the list yet."),
            "private beta",
        ),
        (ConnectionError("refused"), "Check your connection"),
        (ValueError("internal parser detail"), "ValueError"),
    ],
)
def test_each_failure_says_what_happened(signing, error, words):
    _, account, _ = signing
    account.job_kind = "sign_in"

    account.show_request_failure(caught(error), False)

    assert words in account.status.text()
    assert account.last_sign_in_problem == account.status.text()
    assert "internal parser detail" not in account.status.text()


def test_setup_shows_the_real_reason_and_ignores_other_failures(qtbot, signing, monkeypatch):
    from aedrova.desktop.onboarding import SetupDialog

    window, account, _ = signing
    monkeypatch.setattr(account, "start_google", lambda: None)
    flow = SetupDialog(window)
    qtbot.addWidget(flow)
    page = flow.setup
    flow.show()
    page.render(ACCOUNT)
    page.signin("google")
    page.signin("google")  # a retry must not wire everything twice

    account.job_kind = "session_restore"
    account.operation_failed.emit()
    assert "didn’t finish" not in page.wait_note.text()

    account.job_kind = "sign_in"
    account.last_sign_in_problem = "The browser did not finish signing in within three minutes."
    account.operation_failed.emit()
    assert page.wait_note.text() == account.last_sign_in_problem
    page.stop_signin()
    assert page.login_dialog is None
