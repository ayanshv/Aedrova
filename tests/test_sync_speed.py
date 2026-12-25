"""A refresh must not pay one network round trip per read, one after another."""

import threading
import time
from types import SimpleNamespace as Obj

from aedrova.identity.service import Connection, IdentityService

DELAY = 0.1


class Query:
    def __init__(self, client, name):
        self.client, self.name = client, name

    def __getattr__(self, _step):
        return lambda *args, **kwargs: self

    def execute(self):
        time.sleep(DELAY)
        self.client.calls.append(self.name)
        if self.name == "list_my_workspaces":
            return Obj(data=[{"id": "a"}, {"id": "b"}, {"id": "c"}])
        return Obj(data=[])


class Client:
    def __init__(self):
        self.calls, self.auth_checks = [], 0
        self.lock = threading.Lock()
        user = Obj(id="me")
        self.auth = Obj(
            get_session=lambda: Obj(user=user, access_token="t"),
            get_user=self._get_user,
        )

    def _get_user(self):
        self.auth_checks += 1
        time.sleep(DELAY)
        return Obj(user=Obj(id="me"))

    def rpc(self, name, _params=None):
        return Query(self, name)

    def table(self, name):
        return Query(self, name)


def service():
    client = Client()
    made = IdentityService(
        Connection("http://127.0.0.1:1", "sb_publishable_" + "k" * 30), client=client
    )
    made.user = Obj(id="me")
    return made, client


def test_the_account_snapshot_reads_side_by_side():
    made, client = service()
    started = time.monotonic()
    made.snapshot()
    assert len(client.calls) == 13
    assert time.monotonic() - started < DELAY * 7  # was one DELAY per read
    assert client.auth_checks == 1  # one sign-in check covers the whole batch


def test_sending_is_one_round_trip():
    made, client = service()
    started = time.monotonic()
    made.rpc("send_message", {"p_id": "1"})
    assert client.calls == ["send_message"] and client.auth_checks == 0
    assert time.monotonic() - started < DELAY * 1.6


def test_a_failed_read_still_raises():
    made, client = service()

    def broken():
        raise PermissionError("no")

    try:
        made.gather(lambda: 1, broken)
    except PermissionError:
        return
    raise AssertionError("error was swallowed")
