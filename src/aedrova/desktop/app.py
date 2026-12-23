"""Launch the milestone 2 local desktop preview."""

import argparse
import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication

from aedrova.desktop.brand import app_icon
from aedrova.desktop.window import AedrovaWindow


def first_run_onboarding(settings):
    """Use the introduction until this installation has an account to reopen."""
    return not settings.value("onboarding/everSignedIn", False, type=bool) and not any(
        key.startswith(("sessionSlot/", "lastWorkspace/")) for key in settings.allKeys()
    )


def main():
    parser = argparse.ArgumentParser(description="Aedrova desktop · local preview")
    parser.add_argument("--theme", choices=("light", "dark", "system"))
    parser.add_argument("--smoke-report", type=Path)
    parser.add_argument("--settings-file", type=Path)
    parser.add_argument("--thread", action="store_true")
    parser.add_argument("--demo", action="store_true", help="Open the local sample chat preview")
    parser.add_argument("--onboarding", action="store_true", help="Open the guided introduction")
    parser.add_argument(
        "--review-profile", action="store_true", help="Review saved profile in guided setup"
    )
    parser.add_argument("--account", action="store_true", help="Open account and workspace setup")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=940)
    parser.add_argument("--browser-mcp", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--run-mcp", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--workspace-mcp", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.browser_mcp:  # the agent's browser tool server: no window, just the tools
        from aedrova.browser.mcp_server import main as serve_browser_tools

        serve_browser_tools()
        return
    if args.run_mcp:  # the agent's run-and-look tool server
        from aedrova.runner.mcp_server import main as serve_run_tools

        serve_run_tools()
        return
    if args.workspace_mcp:  # the agent's project, workspace and checkpoint tool server
        from aedrova.agents.workspace_mcp import main as serve_workspace_tools

        serve_workspace_tools()
        return

    os.environ["QT_MEDIA_BACKEND"] = "ffmpeg"
    # The built-in browser needs these two things before the application object exists.
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    import PySide6.QtWebEngineWidgets  # noqa: F401

    if sys.platform == "win32":
        # One identity for the taskbar, the Start menu shortcut and toast notifications.
        import ctypes

        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Aedrova.Desktop")
        except (AttributeError, OSError):
            pass
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Aedrova")
    app.setOrganizationName("Aedrova")
    app.setStyle("Fusion")
    from aedrova.desktop.appfilters import install as install_filter
    from aedrova.desktop.appfilters import keep_off_application
    from aedrova.desktop.theme import RoundedTooltips

    keep_off_application()

    app.tooltip_filter = RoundedTooltips(app)
    # Through the registry, so it is lifted while a page is open: WebEngine's objects crash
    # PySide when an application-wide filter looks at them, and a build's app preview is a page.
    install_filter(app.tooltip_filter)
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    settings = (
        QSettings(str(args.settings_file), QSettings.Format.IniFormat)
        if args.settings_file
        else None
    )
    window = AedrovaWindow(settings=settings)
    window.enable_guided_onboarding = not args.smoke_report
    window.review_onboarding_profile = args.onboarding and args.review_profile

    class Links(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.FileOpen:
                window.collaboration.open_link(event.url().toString())
                return True
            return False

    links = Links(app)
    from aedrova.desktop.appfilters import install

    install(links)
    if args.theme:
        window.set_theme(args.theme, persist=False)
    window.resize(args.width, args.height)
    normal_launch = not (args.account or args.demo or args.smoke_report or args.onboarding)
    first_run = normal_launch and first_run_onboarding(window.settings)
    show_setup = args.onboarding or first_run
    account_first = args.account or (normal_launch and not first_run)
    if not account_first and not show_setup:
        window.show()
    if show_setup:
        if first_run and not args.settings_file:
            window.ensure_account_dialog().enable_session_restore()
        QTimer.singleShot(0, window.show_setup)
    if args.thread:
        window.open_pinned()
    if account_first:
        window.show_account()
        if not args.smoke_report and not args.settings_file:
            window.account_dialog.enable_session_restore()
    if args.smoke_report:

        def capture():
            args.smoke_report.parent.mkdir(parents=True, exist_ok=True)
            target = window.account_dialog if args.account else window
            saved = target.grab().save(str(args.smoke_report.with_suffix(".png")))
            result = {
                "milestone": 3 if args.account else 2,
                "account_screen": args.account,
                "packaged": bool(getattr(sys, "frozen", False)),
                "theme": window.theme.name,
                "workspace": window.workspace.name,
                "channel": window.channel.name,
                "messages": window.messages.model().rowCount(),
                "tabs": window.pages.count(),
                "thread_open": bool(window.thread_id),
                "width": window.width(),
                "height": window.height(),
                "screenshot_saved": saved,
                "network_services": "not connected; local preview",
            }
            args.smoke_report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            app.exit(0 if saved else 1)

        QTimer.singleShot(500, capture)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
