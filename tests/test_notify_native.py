"""Native banner plumbing that can be checked without showing a real banner."""

import sys
import xml.dom.minidom

import pytest

from aedrova.desktop import notify_native


def test_toast_xml_is_escaped_silent_and_has_actions():
    text = notify_native.toast_xml('k&"1', "Maya <b>", "a & b")
    document = xml.dom.minidom.parseString(text)
    toast = document.documentElement
    assert toast.getAttribute("launch") == 'open:k&"1'
    assert [t.firstChild.data for t in document.getElementsByTagName("text")] == [
        "Maya <b>",
        "a & b",
    ]
    actions = document.getElementsByTagName("action")
    assert [a.getAttribute("arguments") for a in actions] == ['open:k&"1', 'read:k&"1']
    assert document.getElementsByTagName("audio")[0].getAttribute("silent") == "true"
    bare = xml.dom.minidom.parseString(notify_native.toast_xml("k", "T", "", actions=False))
    assert not bare.getElementsByTagName("actions")
    assert len(bare.getElementsByTagName("text")) == 1


def test_group_ids_are_short_and_stable():
    first = notify_native.group_id(("w", "people.mention", "c"))
    assert first == notify_native.group_id(("w", "people.mention", "c"))
    assert first != notify_native.group_id(("w", "people.mention", "d"))
    assert len(first) == 16  # toast tags must stay short


def test_headless_runs_never_reach_the_system(qtbot):
    backend = notify_native.create()
    assert type(backend) is notify_native.Backend
    assert backend.permission() == notify_native.UNSUPPORTED
    assert backend.show("k", "t", "b", group="g") is False


def test_bundled_sound_names_match_the_packaged_resources(tmp_path, monkeypatch):
    from aedrova.notifications.sounds import bundled

    assert notify_native.mac_sound_name(bundled("mention")) == "Aedrova-mention.wav"
    monkeypatch.setattr(notify_native.Path, "home", lambda: tmp_path)
    custom = tmp_path / "abc.wav"
    custom.write_bytes(b"RIFF")
    assert notify_native.mac_sound_name(custom) == "Aedrova-abc.wav"
    assert (tmp_path / "Library/Sounds/Aedrova-abc.wav").is_file()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS bindings")
def test_macos_delegate_defines_once():
    import objc
    import UserNotifications as un
    from Foundation import NSObject

    first = notify_native._delegate_class(objc, un, NSObject)
    assert notify_native._delegate_class(objc, un, NSObject) is first
    assert first.alloc().init() is not None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows bindings")
def test_windows_toast_bindings_accept_aedrovas_payload():
    from winrt.windows.data.xml.dom import XmlDocument
    from winrt.windows.ui.notifications import (
        ToastActivatedEventArgs,
        ToastNotification,
        ToastNotificationManager,
    )

    document = XmlDocument()
    document.load_xml(notify_native.toast_xml("k", "Title", "Body"))
    toast = ToastNotification(document)
    toast.tag = notify_native.group_id(("w", "ai.build_done", None))
    toast.group = "aedrova"
    assert hasattr(ToastActivatedEventArgs, "_from")
    assert hasattr(ToastNotificationManager, "create_toast_notifier") or hasattr(
        ToastNotificationManager, "create_toast_notifier_with_id"
    )
    assert notify_native.windows_quiet() in (True, False, None)


@pytest.mark.parametrize(
    "identifier,path,expected",
    [
        ("com.aedrova.desktop", "/Applications/Aedrova.app", True),
        ("com.aedrova.desktop.preview", "/Applications/Aedrova Preview.app", True),
        ("org.python.python", "/Library/Python.app", False),
        (None, "/Applications/Aedrova.app", False),
        ("com.aedrova.desktop", "/tmp/python", False),
    ],
)
def test_native_notifications_require_an_aedrova_bundle(monkeypatch, identifier, path, expected):
    from types import SimpleNamespace

    bundle = SimpleNamespace(bundleIdentifier=lambda: identifier, bundlePath=lambda: path)
    foundation = SimpleNamespace(NSBundle=SimpleNamespace(mainBundle=lambda: bundle))
    monkeypatch.setitem(sys.modules, "Foundation", foundation)
    assert notify_native.in_app_bundle() is expected
