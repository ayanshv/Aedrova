"""Operating system notification banners for macOS and Windows.

Native paths:

* macOS: UNUserNotificationCenter through PyObjC. It needs a real, signed app bundle with a
  bundle identifier (the packaged Aedrova.app). Outside a bundle Apple's framework aborts the
  process, so a source run uses the fallback instead.
* Windows: toast notifications through the WinRT bindings, under the AppUserModelID
  `Aedrova.Desktop`, registered for the current user so the toast shows Aedrova's name and
  icon even before an installer shortcut exists.

Fallbacks, when the native path is unavailable:

* Windows and Linux: a QSystemTrayIcon message (a native tray balloon or toast, rendered by
  the system under the tray icon's identity, without action buttons).
* macOS source runs: no banner. The in-app notification center and Dock bounce still work.

Banners never request time-sensitive or critical delivery, so Focus and Do Not Disturb
always win.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Signal

AUMID = "Aedrova.Desktop"
AUTHORIZED, DENIED, NOT_DETERMINED, UNSUPPORTED = (
    "authorized",
    "denied",
    "not_determined",
    "unsupported",
)
OPEN, READ = "open", "read"


def group_id(group_key):
    """A short, stable identifier for a burst group; banners of one group replace each other."""
    text = "|".join("" if part is None else str(part) for part in group_key)
    return "a" + hashlib.sha1(text.encode()).hexdigest()[:15]


class Backend(QObject):
    """The fallback-free interface. Subclasses post banners; the base class does nothing."""

    activated = Signal(str, str)  # notification key, action ("open" or "read")
    permission_changed = Signal(str)
    name = "none"
    native = False
    plays_sound = False  # True when the OS plays the banner's sound itself

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = UNSUPPORTED

    def permission(self):
        return self.state

    def request_permission(self):
        self.permission_changed.emit(self.state)

    def refresh_permission(self):
        self.permission_changed.emit(self.state)

    def show(self, key, title, body, *, group, sound=None, actions=True):
        return False

    def withdraw(self, group):
        pass

    def quiet_now(self):
        """True when the OS says not to disturb (Focus, presentation, full screen).

        None when the system offers no way to ask.
        """
        return None


_mac_backend = None
_mac_delegate = None


def _delegate_class(objc, un, base):
    """The Objective-C delegate, defined once per process (a class cannot be defined twice)."""
    global _mac_delegate
    if _mac_delegate is not None:
        return _mac_delegate
    protocol = objc.protocolNamed("UNUserNotificationCenterDelegate")

    class AedrovaNotificationDelegate(base, protocols=[protocol]):
        def userNotificationCenter_willPresentNotification_withCompletionHandler_(
            self, center, notification, handler
        ):
            # Aedrova already decided this banner is wanted while it is open.
            handler(
                un.UNNotificationPresentationOptionBanner
                | un.UNNotificationPresentationOptionList
                | un.UNNotificationPresentationOptionSound
            )

        def userNotificationCenter_didReceiveNotificationResponse_withCompletionHandler_(
            self, center, response, handler
        ):
            try:
                info = response.notification().request().content().userInfo()
                key = str(info.get("key") or "")
                action = str(response.actionIdentifier())
                if (
                    key
                    and _mac_backend is not None
                    and action != un.UNNotificationDismissActionIdentifier
                ):
                    _mac_backend.activated.emit(key, READ if action == READ else OPEN)
            finally:
                handler()

    _mac_delegate = AedrovaNotificationDelegate
    return _mac_delegate


class MacBackend(Backend):
    name = "macos"
    native = True
    plays_sound = True

    def __init__(self, parent=None):
        super().__init__(parent)
        import objc
        import UserNotifications as un
        from Foundation import NSObject

        self.un = un
        self.state = NOT_DETERMINED
        self.center = un.UNUserNotificationCenter.currentNotificationCenter()
        global _mac_backend
        _mac_backend = self
        self.delegate = _delegate_class(objc, un, NSObject).alloc().init()
        self.center.setDelegate_(self.delegate)
        open_action = un.UNNotificationAction.actionWithIdentifier_title_options_(
            OPEN, "Open", un.UNNotificationActionOptionForeground
        )
        read_action = un.UNNotificationAction.actionWithIdentifier_title_options_(
            READ, "Mark as read", un.UNNotificationActionOptionNone
        )
        category = (
            un.UNNotificationCategory.categoryWithIdentifier_actions_intentIdentifiers_options_(
                "aedrova", [open_action, read_action], [], un.UNNotificationCategoryOptionNone
            )
        )
        self.center.setNotificationCategories_({category})
        self.refresh_permission()

    def _status(self, status):
        un = self.un
        if status in (
            un.UNAuthorizationStatusAuthorized,
            un.UNAuthorizationStatusProvisional,
            un.UNAuthorizationStatusEphemeral,
        ):
            return AUTHORIZED
        if status == un.UNAuthorizationStatusDenied:
            return DENIED
        return NOT_DETERMINED

    def refresh_permission(self):
        def received(settings):
            self.state = self._status(settings.authorizationStatus())
            self.permission_changed.emit(self.state)

        self.center.getNotificationSettingsWithCompletionHandler_(received)

    def request_permission(self):
        un = self.un

        def answered(granted, error):
            self.refresh_permission()

        self.center.requestAuthorizationWithOptions_completionHandler_(
            un.UNAuthorizationOptionAlert | un.UNAuthorizationOptionSound, answered
        )

    def show(self, key, title, body, *, group, sound=None, actions=True):
        un = self.un
        content = un.UNMutableNotificationContent.alloc().init()
        content.setTitle_(title)
        if body:
            content.setBody_(body)
        content.setThreadIdentifier_(group)
        content.setUserInfo_({"key": key})
        content.setInterruptionLevel_(un.UNNotificationInterruptionLevelActive)
        if actions:
            content.setCategoryIdentifier_("aedrova")
        if sound:
            named = mac_sound_name(sound)
            content.setSound_(
                un.UNNotificationSound.soundNamed_(named)
                if named
                else un.UNNotificationSound.defaultSound()
            )
        request = un.UNNotificationRequest.requestWithIdentifier_content_trigger_(
            group, content, None
        )
        self.center.addNotificationRequest_withCompletionHandler_(request, lambda error: None)
        return True

    def withdraw(self, group):
        self.center.removeDeliveredNotificationsWithIdentifiers_([group])


def mac_sound_name(path):
    """The name macOS can find a sound file under, copying it where macOS looks if needed.

    macOS plays notification sounds only from the app bundle's resources or the person's
    ~/Library/Sounds folder. Bundled sounds are packaged into Resources as
    `Aedrova-<name>.wav`; a custom sound is copied into ~/Library/Sounds once.
    """
    path = Path(path)
    if path.parent.name == "sounds" and path.parent.parent.name == "assets":
        return f"Aedrova-{path.stem}.wav"
    target = Path.home() / "Library" / "Sounds" / f"Aedrova-{path.stem}.wav"
    try:
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    except OSError:
        return None
    return target.name


class WindowsBackend(Backend):
    name = "windows"
    native = True

    def __init__(self, parent=None, *, icon=None):
        super().__init__(parent)
        from winrt.windows.ui.notifications import (
            ToastActivatedEventArgs,
            ToastNotificationManager,
        )

        register_windows_identity(icon)
        self.manager = ToastNotificationManager
        self.args_type = ToastActivatedEventArgs
        # pywinrt names overloads by arity; older bindings used the metadata overload name.
        create = getattr(ToastNotificationManager, "create_toast_notifier_with_id", None)
        self.notifier = (
            create(AUMID) if create else ToastNotificationManager.create_toast_notifier(AUMID)
        )
        self.toasts = {}
        self.refresh_permission()

    def refresh_permission(self):
        try:
            setting = int(self.notifier.setting)
        except Exception:
            setting = 0
        # NotificationSetting: 0 enabled; 1 off for Aedrova; 2 off for the user;
        # 3 off by group policy; 4 off by manifest.
        self.state = AUTHORIZED if setting == 0 else DENIED
        self.permission_changed.emit(self.state)

    def request_permission(self):
        # Windows never prompts: toasts are on unless the person turned them off in Settings.
        self.refresh_permission()

    def show(self, key, title, body, *, group, sound=None, actions=True):
        from winrt.windows.data.xml.dom import XmlDocument
        from winrt.windows.ui.notifications import ToastNotification

        document = XmlDocument()
        document.load_xml(toast_xml(key, title, body, actions=actions))
        toast = ToastNotification(document)
        toast.tag = group
        toast.group = "aedrova"
        args_type = self.args_type

        def activated(sender, args):
            try:
                arguments = args_type._from(args).arguments
            except Exception:
                arguments = ""
            action, _, chosen = arguments.partition(":")
            self.activated.emit(chosen or key, READ if action == READ else OPEN)

        toast.add_activated(activated)
        self.toasts[group] = toast
        self.notifier.show(toast)
        return True

    def withdraw(self, group):
        try:
            self.manager.history.remove(group, "aedrova", AUMID)
        except Exception:
            pass
        self.toasts.pop(group, None)

    def quiet_now(self):
        return windows_quiet()


def toast_xml(key, title, body, *, actions=True):
    from xml.sax.saxutils import escape, quoteattr

    lines = [
        f'<toast launch={quoteattr(OPEN + ":" + key)} activationType="foreground">',
        '<visual><binding template="ToastGeneric">',
        f"<text>{escape(title)}</text>",
    ]
    if body:
        lines.append(f"<text>{escape(body)}</text>")
    lines.append("</binding></visual>")
    if actions:
        lines.append(
            "<actions>"
            f'<action content="Open" arguments={quoteattr(OPEN + ":" + key)} '
            'activationType="foreground"/>'
            f'<action content="Mark as read" arguments={quoteattr(READ + ":" + key)} '
            'activationType="foreground"/>'
            "</actions>"
        )
    # Aedrova plays its own sound library, so the toast itself stays silent.
    lines.append('<audio silent="true"/>')
    lines.append("</toast>")
    return "".join(lines)


def register_windows_identity(icon=None):
    """Give toasts Aedrova's name and icon, and tie this process to the same identity."""
    import ctypes
    import winreg

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
    except Exception:
        pass
    try:
        with winreg.CreateKey(
            winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{AUMID}"
        ) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "Aedrova")
            if icon and Path(icon).is_file():
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(icon))
    except OSError:
        pass


def windows_quiet():
    """Ask Windows whether now is a bad time (presentation, full screen app, quiet time)."""
    import ctypes

    state = ctypes.c_int(0)
    try:
        result = ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    except Exception:
        return None
    if result != 0:
        return None
    return state.value != 5  # QUNS_ACCEPTS_NOTIFICATIONS


class TrayBackend(Backend):
    """A tray message. Native rendering on Windows and Linux, without action buttons."""

    name = "tray"

    def __init__(self, parent=None, *, icon=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QSystemTrayIcon

        self.tray = QSystemTrayIcon(icon, self) if icon is not None else QSystemTrayIcon(self)
        self.tray.setToolTip("Aedrova")
        self.last_key = ""
        self.tray.messageClicked.connect(
            lambda: self.last_key and self.activated.emit(self.last_key, OPEN)
        )
        available = QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()
        self.state = AUTHORIZED if available else UNSUPPORTED
        if available:
            self.tray.show()

    def show(self, key, title, body, *, group, sound=None, actions=True):
        if self.state != AUTHORIZED:
            return False
        from PySide6.QtWidgets import QSystemTrayIcon

        self.last_key = key
        self.tray.showMessage(title, body or " ", QSystemTrayIcon.MessageIcon.NoIcon, 8000)
        return True

    def quiet_now(self):
        return windows_quiet() if sys.platform == "win32" else None


def in_app_bundle():
    """True only inside an Aedrova release or preview macOS app bundle."""
    try:
        from Foundation import NSBundle
    except ImportError:
        return False
    bundle = NSBundle.mainBundle()
    return bundle.bundleIdentifier() in {
        "com.aedrova.desktop",
        "com.aedrova.desktop.preview",
    } and str(bundle.bundlePath()).endswith(".app")


def create(parent=None, *, icon=None, icon_path=None):
    """The best banner backend this system and build can use."""
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.platformName() in ("offscreen", "minimal"):
        return Backend(parent)  # tests and headless runs never touch the real system
    if sys.platform == "darwin":
        if in_app_bundle():
            try:
                return MacBackend(parent)
            except Exception:
                pass
        return Backend(parent)
    if sys.platform == "win32":
        try:
            return WindowsBackend(parent, icon=icon_path)
        except Exception:
            pass
    try:
        return TrayBackend(parent, icon=icon)
    except Exception:
        return Backend(parent)
