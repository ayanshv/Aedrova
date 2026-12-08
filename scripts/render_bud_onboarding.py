"""Render the four Bud onboarding screens in light and dark, with sample data and no network.

Run: QT_QPA_PLATFORM=offscreen uv run python scripts/render_bud_onboarding.py
Writes PNGs to work/bud-onboarding/ for comparison with work/bud-onboarding-mockup/.
"""

from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aedrova.desktop import bud_oauth, dots
from aedrova.desktop.dots import DotDialog
from aedrova.desktop.window import AedrovaWindow

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "work" / "bud-onboarding"
OUTPUT.mkdir(parents=True, exist_ok=True)
app = QApplication([])
app.setStyle("Fusion")
window = AedrovaWindow(settings=QSettings(str(OUTPUT / "capture.ini"), QSettings.Format.IniFormat))
window.show_account()
snapshot = {
    "workspaces": [{"id": "w", "name": "Acme"}],
    "channels": [{"id": "c", "workspace_id": "w", "name": "general", "private": False}],
    "members": [{"workspace_id": "w", "user_id": "u", "role": "owner"}],
    "directory": [{"workspace_id": "w", "user_id": "u", "display_name": "Ayansh Varma"}],
    "invitations": [],
    "agent_preferences": [],
    "dots": [],
}
rows = []
service = SimpleNamespace(
    user=SimpleNamespace(id="u"),
    snapshot=lambda: snapshot,
    message_page=lambda *a, **k: [],
    attachments_for=lambda *_: [],
    realtime_credentials=lambda: None,
    rpc=lambda *a: None,
)


def save_bud(parameters):
    item = {key[2:]: value for key, value in parameters.items() if key.startswith("p_")}
    item.update(
        id="bud-1",
        workspace_id="w",
        version=1,
        status="Needs authorization",
        last_sync=0,
        tools={},
        permissions="Read only",
        connections=[],
    )
    rows[:] = [item]
    return item


service.save_bud = save_bud
CONNECTORS = [
    dict(id=key, name=name, available=True, oauth_available=True, description=name)
    for key, name in [("figma", "Figma"), ("notion", "Notion"), ("github", "GitHub")]
]


class API:
    def request(self, path, body=None, **kwargs):
        if path == "/api/buds/connectors":
            return {"providers": [dict(c) for c in CONNECTORS]}
        if path.endswith("providers"):
            return {
                "providers": [
                    dict(
                        id="github",
                        name="GitHub",
                        configurable=True,
                        available=False,
                        permissions="Read only",
                    )
                ]
            }
        if path == "/api/buds/oauth/start":
            return {"url": "http://127.0.0.1:8090/buds/authorize/" + "c" * 43, "state": "c" * 43}
        if path.startswith("/api/buds/oauth/status"):
            return {"status": "connected"}
        return {"items": [dict(r) for r in rows]}


dots.client = lambda _service: API()
bud_oauth.client = lambda _service: API()
bud_oauth.connector_origin = lambda: "http://127.0.0.1:8090"
bud_oauth.QDesktopServices.openUrl = staticmethod(lambda url: True)
DotDialog.run = lambda self, operation, completed, **kwargs: completed(operation(service))
window.account_dialog.service = service
window.account_dialog.loaded(snapshot)
window.account_dialog.open_dashboard()
window.connected.timer.stop()


def shoot(dialog, name):
    QTest.qWait(1800)
    dialog.grab().save(str(OUTPUT / f"{name}.png"))


for theme in ("dark", "light"):
    window.set_theme(theme, persist=False)
    rows.clear()
    dialog = DotDialog(window, new=True)
    dialog.resize(900, 680)
    dialog.show()
    flow = dialog.intro
    shoot(dialog, f"{theme}-1-meet")
    flow.primary.click()
    flow.stage.picked.emit("designer")
    shoot(dialog, f"{theme}-2-pick")
    flow.primary.click()
    flow.rows["figma"].activate()
    flow.rows["figma"].oauth.poll()
    shoot(dialog, f"{theme}-3-connect")
    flow.primary.click()
    flow.name.setText("Wren")
    shoot(dialog, f"{theme}-4-name")
    dialog.reject()
print(OUTPUT)
