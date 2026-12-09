"""A Bud save the database refuses says why; anything unexpected is logged with its cause."""

import logging

import pytest
from postgrest.exceptions import APIError

from aedrova.desktop.dots import call_bud
from aedrova.desktop.projects import Job


def refusal(code, message):
    return APIError({"message": message, "code": code, "hint": None, "details": None})


class Service:
    def __init__(self):
        self.closed = False

    def close_context(self):
        self.closed = True


@pytest.mark.parametrize("code", ["P0001", "42501", "23505", "22023"])
def test_a_refusal_the_database_raises_on_purpose_is_shown(code):
    service = Service()

    def save(_service):
        raise refusal(code, "Your plan allows 3 Buds.")

    with pytest.raises(ValueError, match="Your plan allows 3 Buds."):
        call_bud(save, service)
    assert service.closed


def test_an_internal_database_error_is_not_shown_word_for_word():
    def save(_service):
        raise refusal("42P01", 'relation "public.secret_table" does not exist')

    with pytest.raises(APIError):
        call_bud(save, Service())


def test_an_unexpected_failure_is_logged_with_its_cause(qtbot, caplog):
    def broken():
        raise KeyError("version")

    job = Job(broken)
    results = []
    job.signals.finished.connect(results.append)
    with caplog.at_level(logging.WARNING):
        job.run()
    qtbot.waitUntil(lambda: bool(results))
    assert "did not finish" in results[0]["error"]
    assert any(
        record.exc_info and "version" in str(record.exc_info[1]) for record in caplog.records
    )
