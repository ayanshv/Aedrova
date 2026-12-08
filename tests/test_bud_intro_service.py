"""The shared Bud introduction goes through one narrow database function."""

from types import SimpleNamespace

import pytest

from aedrova.identity.service import Connection, IdentityService


def service_with(rpc):
    fake = SimpleNamespace(
        rpc=rpc,
        auth=SimpleNamespace(
            get_session=lambda: SimpleNamespace(access_token="session"),
            get_user=lambda: SimpleNamespace(user=SimpleNamespace(id="u")),
        ),
    )
    service = IdentityService(
        Connection("https://project.test", "sb_publishable_abcdefghijk"), client=fake
    )
    service.user = SimpleNamespace(id="u")
    return service


def test_introduction_is_posted_with_exact_parameters():
    calls = []

    def rpc(name, parameters):
        calls.append((name, parameters))
        return SimpleNamespace(execute=lambda: SimpleNamespace(data="reply-1"))

    reply = service_with(rpc).post_bud_introduction(
        "w", "c", "bud-1", "Hi, I'm Orbit.", {"appearance": "finance"}
    )
    assert reply == "reply-1"
    name, parameters = calls[0]
    assert name == "post_bud_introduction"
    assert set(parameters) == {"p_id", "p_workspace", "p_channel", "p_dot", "p_body", "p_avatar"}
    assert parameters["p_dot"] == "bud-1" and parameters["p_avatar"] == {"appearance": "finance"}


def test_missing_database_function_means_no_introduction_not_an_error():
    class Missing(Exception):
        code = "PGRST202"

    def rpc(name, parameters):
        def execute():
            raise Missing("Could not find the function")

        return SimpleNamespace(execute=execute)

    assert service_with(rpc).post_bud_introduction("w", "c", "b", "Hi", {}) is None


def test_other_errors_still_surface():
    def rpc(name, parameters):
        def execute():
            raise RuntimeError("network down")

        return SimpleNamespace(execute=execute)

    with pytest.raises(RuntimeError):
        service_with(rpc).post_bud_introduction("w", "c", "b", "Hi", {})


def test_credentials_never_leave_the_app():
    calls = []
    service = service_with(lambda *a: calls.append(a))
    with pytest.raises(ValueError):
        service.post_bud_introduction("w", "c", "b", "ghp_" + "a" * 36, {})
    assert calls == []
