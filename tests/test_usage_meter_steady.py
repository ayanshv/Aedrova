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
            available=0, five_hour_spent=1_000_000, five_hour_settled=100_000,
            weekly_settled=100_000,
        )
    )
    assert meter.remaining.text() == "90% left"


def test_a_really_used_up_window_still_says_so(meter):
    meter.show_balance(
        balance(
            available=0, five_hour_spent=1_000_000, five_hour_settled=1_000_000,
            weekly_settled=1_000_000,
        )
    )
    assert meter.remaining.text() == "Limit reached"


def test_an_older_service_without_settled_figures_behaves_as_before(meter):
    meter.show_balance(balance(five_hour_spent=600_000))
    assert meter.remaining.text() == "40% left"
