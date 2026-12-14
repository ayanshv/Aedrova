"""The composer displays models offered by the signed-in workspace's gateway."""

import json

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QSizePolicy

from aedrova.agents.managed import ManagedClient, application_ai_origin
from aedrova.desktop.controls import ChoiceBox
from aedrova.desktop.jobs import deliver, owns_signals
from aedrova.desktop.model_defaults import DEFAULT_MODELS

AUTO = ("codex", "auto")
USAGE_WARNING = "This model uses more of your seat’s AI allowance."
PICKER_HINT = "Choose the model for the next Aedrova request."
FREE_HINT = "On Free, Aedrova Auto uses Claude Haiku 5.5 for every request."
AUTO_HINT = (
    "Auto prefers Balanced for chat and Flagship for builds and research. "
    "It only picks models your workspace allows."
)

# The catalog's output rate below which a model counts as Low usage. Rates come from the
# workspace catalog (the server's model registry); without one a model is never called Low.
LOW_USAGE_RATE = 3_000_000
USAGE_TIPS = {
    "Low": "Low usage · Each request uses little of your seat’s AI allowance.",
    "Standard": "Standard usage · A typical share of your seat’s AI allowance per request.",
    "High": "High usage · Each request uses more of your seat’s AI allowance.",
}


def high_usage(row):
    family = str(row.get("id", "")).casefold().replace(".", "-").split("-")
    return row.get("high_usage") is True or "astra" in family or "fable" in family


def usage_level(row):
    """Low, Standard or High, from the catalog's own flag and rates."""
    if high_usage(row):
        return "High"
    rate = row.get("output_rate")
    if isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate < LOW_USAGE_RATE:
        return "Low"
    return "Standard"


class ModelPicker(ChoiceBox):
    fit_popup_labels = True
    _effort = None
    rows = ()

    @property
    def effort(self):
        return self._effort

    @effort.setter
    def effort(self, level):
        self._effort = level
        self._describe()
        self.updateGeometry()
        self.update()
        self.sync_chip()

    def remembered_effort(self, index):
        """The level last picked for this model, if the model still offers it."""
        if not 0 < index < len(self.rows):
            return None
        row = self.rows[index]
        key = "Effort/" + str(row.get("id", ""))
        if self.preferences:
            settings, prefix = self.preferences
            level = settings.value(prefix + key, "") or None
        else:
            level = getattr(self, "_efforts", {}).get(key)
        return level if level in row.get("reasoning_efforts", []) else None

    def remember_effort(self, index, level):
        if not 0 < index < len(self.rows):
            return
        key = "Effort/" + str(self.rows[index].get("id", ""))
        if self.preferences:
            settings, prefix = self.preferences
            settings.setValue(prefix + key, level or "")
        else:
            self.__dict__.setdefault("_efforts", {})[key] = level

    def label_text(self, metrics=None, available=None):
        """The model's name; its effort shows on the effort chip beside it."""
        name = self.currentText().split(" · ")[0]
        if metrics is None or available is None:
            return name
        if self.currentIndex() == 0 and metrics.horizontalAdvance(name) > available:
            return "Auto"
        return metrics.elidedText(name, Qt.TextElideMode.ElideRight, available)

    def __init__(self):
        super().__init__()
        self.preferences = None
        self.setObjectName("ComposerModelPicker")
        self.setAccessibleName("Main agent model")
        self.setProperty("anchorTooltip", True)
        self.setToolTipDuration(4000)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumContentsLength(13)
        self.setMinimumHeight(30)
        self.setFixedHeight(30)
        from aedrova.desktop.effort_chip import EffortChip

        # The layout that holds the picker places this chip right after it.
        self.chip = EffortChip(self)
        self.currentIndexChanged.connect(self._update_usage_hint)
        self.activated.connect(self._show_usage_warning)
        self.set_catalog([])

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.EnabledChange:
            self.sync_chip()

    def sync_chip(self):
        from shiboken6 import isValid

        chip = getattr(self, "chip", None)
        if chip is not None and isValid(chip):  # gone first when its window closes
            chip.sync()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.sync_chip()

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        self.sync_chip()

    def read_list(self, name):
        if not self.preferences:
            return []
        settings, prefix = self.preferences
        data = settings.value(prefix + name, [])
        return list(data) if isinstance(data, list) else []

    def write_list(self, name, items):
        if self.preferences:
            settings, prefix = self.preferences
            settings.setValue(prefix + name, items)

    def set_catalog(self, rows, *, auto_only=False):
        if hasattr(self, "panel") and self.panel is not None:
            self.panel.close()
        previous = self.currentData()
        old_effort = getattr(self, "effort", None)
        self.effort = None
        # Never an empty picker: the workspace's last catalog, or our built-in models.
        self.fallback = not rows and not auto_only
        if rows and not auto_only:
            self.write_list("catalog", [json.dumps(row) for row in rows])
        elif self.fallback:
            rows = self.saved_catalog() or DEFAULT_MODELS
        rows = (
            []
            if auto_only
            else [
                {"vendor": "Anthropic" if row.get("provider") == "claude_code" else "OpenAI", **row}
                for row in rows
            ]
        )
        explanation = (
            AUTO_HINT
            if any(row.get("tier") for row in rows)
            else ("Auto uses your workspace’s default model. Pick another for your next request.")
        )
        self.rows = [{"description": FREE_HINT if auto_only else explanation}, *rows]
        self.clear()
        auto = (
            AUTO
            if not rows or any(row["provider"] == "codex" for row in rows)
            else (rows[0]["provider"], "auto")
        )
        self.addItem("Aedrova Auto", auto)
        for row in rows:
            self._add_model(row["label"], (row["provider"], row["id"]), row.get("high_usage"))
        self.setCurrentIndex(max(0, self._index(previous)))
        self.show()  # always offered, even before the workspace catalog arrives
        parent = self.parentWidget()
        if parent and parent.objectName() == "Composer" and hasattr(parent, "send"):
            parent.update_mention_label()
        self.setEnabled(not auto_only)
        self._update_usage_hint()
        if old_effort in self.rows[self.currentIndex()].get("reasoning_efforts", []):
            self.effort = old_effort
        self.sync_chip()

    def label_font(self):
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.Medium)
        return font

    def sizeHint(self):  # noqa: N802
        # Measured with the font the label is drawn in: 9px before the mark, the mark and its
        # gap, the label, then the chevron's 23px, so the grey box hugs its contents.
        from PySide6.QtGui import QFontMetrics

        from aedrova.desktop.model_panel import colors, model_icon

        text = QFontMetrics(self.label_font()).horizontalAdvance(self.label_text())
        gap = 22 if not model_icon(self, self.currentIndex(), colors(self)).isNull() else 0
        return QSize(min(248, 9 + gap + text + 23 + 1), 30)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(36, 30)

    def paintEvent(self, event):  # noqa: N802
        from aedrova.desktop.icons import icon
        from aedrova.desktop.model_panel import colors, model_icon

        t = colors(self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isEnabled() and (self.underMouse() or self.hasFocus()):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(t.hover))
            painter.drawRoundedRect(self.rect(), 8, 8)
        color = t.secondary if self.isEnabled() else t.muted
        painter.setPen(QColor(color))
        painter.setFont(self.label_font())
        mark = model_icon(self, self.currentIndex(), t)
        gap = 22 if not mark.isNull() else 0
        available = self.width() - 32 - gap
        metrics = painter.fontMetrics()
        if available >= metrics.horizontalAdvance("Auto"):
            text = self.label_text(metrics, available)
            x = self.width() - 23 - metrics.horizontalAdvance(text)
            mark.paint(painter, x - gap, 7, 16, 16)
            painter.drawText(
                self.rect().adjusted(x, 0, -23, 0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                text,
            )
        else:
            mark.paint(painter, max(0, (self.width() - 36) // 2), 7, 16, 16)
        icon("chevron", color).paint(painter, self.width() - 21, 8, 14, 14)

    def wheelEvent(self, event):  # noqa: N802
        # A stray scroll over the composer must never change the next request's model.
        if getattr(self, "panel", None) and self.panel.isVisible():
            self.panel.models.wheelEvent(event)
        else:
            event.ignore()

    def showPopup(self):  # noqa: N802
        if not self.isEnabled() or not self.count():
            return
        from aedrova.desktop.model_panel import ModelPanel

        if not hasattr(self, "panel"):
            self.panel = ModelPanel(self)
        panel = self.panel
        panel.restyle()
        panel.vendor = None  # it always opens on the providers
        panel.search.clear()
        panel.filter("")
        self.place_panel()
        panel.show()
        if panel.models.currentItem():
            panel.models.scrollToItem(panel.models.currentItem())
        panel.search.setFocus()

    def place_panel(self):
        """Size the panel to what it lists, then hang it above the picker (below if no room).

        Called when it opens and when it moves between the providers and one provider, so the
        edge beside the picker stays put while the far edge follows the content.
        """
        panel = self.panel
        screen = self.screen().availableGeometry()
        anchor = self.mapToGlobal(self.rect().topRight())
        above = anchor.y() + 17 - screen.top()
        below = screen.bottom() - (anchor.y() + self.height() - 10)
        width = min(400, screen.width())
        height = panel.fit(width, max(above, below, 0))
        x = max(screen.left(), min(anchor.x() + 20 - width, screen.right() - width + 1))
        y = anchor.y() - height + 17
        if y < screen.top():
            y = min(anchor.y() + self.height() - 10, screen.bottom() - height + 1)
        # One geometry change, so the panel never shows at its new size in its old place.
        panel.setMinimumSize(0, 0)
        panel.setMaximumSize(16777215, 16777215)
        panel.setGeometry(x, y, width, height)
        panel.setFixedSize(width, height)

    def _add_model(self, label, model, high_usage=False):
        family = model[1].casefold().split("-")
        high_usage = high_usage is True or "astra" in family or "fable" in family
        self.addItem(label + (" · High usage" if high_usage else ""), model)
        if high_usage:
            self.setItemData(self.count() - 1, USAGE_WARNING, Qt.ItemDataRole.ToolTipRole)

    def _update_usage_hint(self):
        tips = getattr(QApplication.instance(), "aedrova_tooltips", None)
        if tips and tips.owner is self:
            tips.hide()
        self.effort = self.remembered_effort(self.currentIndex())

    def _describe(self):
        if not self.count():
            return
        warning = self.currentData(Qt.ItemDataRole.ToolTipRole)
        if self.currentIndex() == 0:
            hint = self.rows[0]["description"]
            self.setAccessibleDescription(hint)
            self.setToolTip(hint)
            return
        from aedrova.desktop.model_panel import LEVEL_NAMES

        level = f" Reasoning effort: {LEVEL_NAMES.get(self.effort)}." if self.effort else ""
        self.setAccessibleDescription((warning or self.currentText()) + level)
        self.setToolTip(
            warning
            or (
                self.currentText()
                if self.currentIndex() > 0
                else PICKER_HINT
                if self.isEnabled()
                else FREE_HINT
            )
        )

    def _show_usage_warning(self, index):
        warning = self.itemData(index, Qt.ItemDataRole.ToolTipRole)
        if warning and self.isVisible():
            from aedrova.desktop.model_panel import colors
            from aedrova.desktop.tooltips import install_tooltips

            install_tooltips().show_text(
                self, warning, colors(self), self.mapToGlobal(self.rect().center())
            )

    def _index(self, value):
        # Qt compares Python tuple objects by identity on some platforms.
        return next((i for i in range(self.count()) if self.itemData(i) == value), -1)

    def choose(self, model):
        if not model:
            self.setCurrentIndex(0)
            return
        index = self._index(model[:2])
        if index < 0:
            if not self.isEnabled() or any(r.get("vendor") for r in self.rows):
                raise ValueError("Choose an available workspace model.")
            self.rows.append({})
            self._add_model(model[1], model[:2])
            index = self.count() - 1
            self.show()
        self.setCurrentIndex(index)
        self.effort = model[2] if len(model) > 2 else None

    def saved_catalog(self):
        rows = []
        for item in self.read_list("catalog"):
            try:
                row = json.loads(item)
            except (TypeError, ValueError):
                return []
            if not isinstance(row, dict) or not all(
                isinstance(row.get(key), str) and row[key] for key in ("id", "label", "provider")
            ):
                return []
            rows.append(row)
        return rows

    def selection(self):
        if self.isHidden():
            return None
        if getattr(self, "fallback", False) and self.currentIndex() == 0:
            return None  # Auto before the catalog arrives: let the server choose
        return (*self.currentData(), self.effort) if self.effort else self.currentData()


class CatalogSignal(QObject):
    ready = Signal(object)


@owns_signals("signal")
class CatalogJob(QRunnable):
    def __init__(self, origin, service, workspace):
        super().__init__()
        self.origin, self.service, self.workspace = origin, service, workspace
        self.signal = CatalogSignal()

    def run(self):
        service = None
        try:
            service = self.service.fork_for_context()
            _, _, token, user = service.realtime_credentials()
            if str(service.user.id) != user:
                raise PermissionError("The account changed.")
            catalog = ManagedClient(self.origin, token).models(self.workspace)
            if catalog.get("catalog_version", 1) != 1 or not isinstance(catalog.get("items"), list):
                raise ValueError("Unsupported model catalog")
            rows = [
                row
                for row in catalog.get("items", [])
                if isinstance(row, dict)
                and row.get("provider") in ("codex", "claude_code")
                and all(isinstance(row.get(key), str) and row[key] for key in ("id", "label"))
            ]
            payload = rows, catalog.get("auto_only") is True, catalog.get("catalog_version", 0)
        except Exception:
            payload = None
        finally:
            if service:
                service.close_context()
        deliver(self.signal.ready, payload)


def sync(window, *, force=False):
    account = getattr(window, "account_dialog", None)
    user = window.current_user()
    service = getattr(account, "service", None)
    try:
        origin = application_ai_origin()
    except ValueError:
        origin = None
    scope = (
        (origin, id(service), str(user.id), window.workspace_id)
        if origin and user and service
        else None
    )
    if not force and scope == getattr(window, "_model_catalog_scope", None):
        return
    changed = scope != getattr(window, "_model_catalog_scope", None)
    window._model_catalog_scope = scope
    refresh = object()
    window._model_catalog_refresh = refresh
    if changed or not scope:
        window.model_catalog_version = 0
        window.model_catalog = []
        window.model_auto_only = False
        for composer in (window.composer, window.thread_composer):
            if scope and getattr(window, "settings", None):
                composer.models.preferences = (
                    window.settings,
                    f"modelPicker/{scope[2]}/{scope[3]}/",
                )
            composer.models.set_catalog([])
    if not scope:
        return

    def received(payload):
        if window._model_catalog_refresh is not refresh:
            return
        window._model_catalog_job = None
        if payload is None:
            window._model_catalog_scope = None
            window.notify(
                "Model choices could not refresh. Check your connection and workspace access."
            )
            return
        rows, auto_only, window.model_catalog_version = payload
        window.model_catalog = rows
        window.model_auto_only = auto_only
        for composer in (window.composer, window.thread_composer):
            if getattr(window, "settings", None):
                composer.models.preferences = (
                    window.settings,
                    f"modelPicker/{scope[2]}/{scope[3]}/",
                )
            composer.models.set_catalog(rows, auto_only=auto_only)
        dialog = getattr(window, "build_dialog", None)
        if (
            dialog
            and getattr(dialog, "workspace", None) == window.workspace_id
            and not dialog.pending
        ):
            dialog.models.set_catalog(rows, auto_only=auto_only)

    job = CatalogJob(origin, service, window.workspace_id)
    job.signal.ready.connect(received)
    window._model_catalog_job = job
    QThreadPool.globalInstance().start(job)
