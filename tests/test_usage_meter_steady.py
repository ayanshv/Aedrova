"""The AI usage meter shows finished work, not the hold of a request that is still running."""

import pytest
from test_connected import setup


def balance(**values):
    data = {
        "status": "active",
        "available": 900_000,
        "five_hour_budget": 1_000_000,
        "weekly_budget": 2_000_000,
        "five_hour_spent": 100_000,
        "weekly_spent": 100_000,
    }
    data.update(values)
    return data


@pytest.fixture
def meter(qtbot, tmp_path):
    window, _ = setup(qtbot, tmp_path)
    return window.workspace_usage


def test_a_running_request_does_not_move_the_meter(meter):
    meter.show_balance(balance(five_hour_settled=100_000, weekly_settled=100_000))
    assert meter.remaining.text() == "90% left"
    meter.show_balance(
        balance(
            five_hour_spent=600_000,
            weekly_spent=600_000,
            five_hour_settled=100_000,
            weekly_settled=100_000,
        )
    )
    assert meter.remaining.text() == "90% left"
    assert meter.bar.value() == 10


def test_a_hold_filling_the_window_is_not_announced_as_the_limit(meter):
    meter.show_balance(
        balance(
            available=0,
            five_hour_spent=1_000_000,
            five_hour_settled=100_000,
            weekly_settled=100_000,
        )
    )
    assert meter.remaining.text() == "90% left"


def test_a_really_used_up_window_still_says_so(meter):
    meter.show_balance(
        balance(
            available=0,
            five_hour_spent=1_000_000,
            five_hour_settled=1_000_000,
            weekly_settled=1_000_000,
        )
    )
    assert meter.remaining.text() == "Limit reached"


def test_an_older_service_without_settled_figures_behaves_as_before(meter):
    meter.show_balance(balance(five_hour_spent=600_000))
    assert meter.remaining.text() == "40% left"


def test_weekly_reset_date_uses_formats_supported_by_windows(monkeypatch):
    from datetime import UTC, datetime

    from aedrova.desktop import workspace_usage

    class WindowsDatetime(datetime):
        def strftime(self, pattern):
            if "%-" in pattern:
                raise ValueError("Invalid format string")
            return super().strftime(pattern)

    monkeypatch.setattr(workspace_usage, "datetime", WindowsDatetime)
    stamp = int(datetime(2030, 5, 9, 17, 5, tzinfo=UTC).timestamp())
    local = datetime.fromtimestamp(stamp).astimezone()
    result = workspace_usage.WorkspaceUsage.reset_words(stamp, short=False)
    assert result == (
        f"resets {local.strftime('%a %b')} {local.day}, "
        f"{local.hour % 12 or 12}:{local.minute:02d} {local.strftime('%p')}"
    )


def test_one_failed_check_is_tried_again_before_saying_unavailable(meter):
    meter.scope = meter.job_scope = ("service", "u", "w", "https://example.test")
    meter.set_state("Checking…")
    meter.loaded(None, False)
    assert meter.remaining.text() == "Checking…"
    assert meter.retry.isActive()
    meter.job_scope = meter.scope
    meter.loaded(None, False)
    assert meter.remaining.text() == "Unavailable"


def test_one_failed_check_keeps_the_last_reading(meter):
    meter.scope = meter.job_scope = ("service", "u", "w", "https://example.test")
    meter.loaded(balance(), True)
    meter.job_scope = meter.scope
    meter.loaded(None, False)
    assert meter.remaining.text() == "90% left"


def test_the_sidebar_names_the_real_workspace_after_sign_in(meter, monkeypatch):
    window = meter.window
    monkeypatch.setattr(window, "display_name", lambda: "Sam Lee")
    window.footer.setText("Northstar Labs")  # the demo name, set before the workspace loaded
    window._populate_channels()
    assert window.footer.text() == "Real team"
