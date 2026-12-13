"""Workspace-specific AI policy controls. The server verifies admin membership on every call."""

from urllib.parse import quote

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from aedrova.agents.managed import ManagedClient
from aedrova.desktop.account import AccountJob


class ModelAdmin(QDialog):
    def __init__(self, usage):
        super().__init__(usage.window)
        self.usage = usage
        self.scope = usage.scope
        self.setWindowTitle("Workspace AI models")
        self.resize(430, 520)
        layout = QVBoxLayout(self)
        self.note = QLabel("Loading available models…")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        layout.addWidget(self.tree)
        self.save = QPushButton("Save changes")
        self.save.setEnabled(False)
        self.save.clicked.connect(self.submit)
        layout.addWidget(self.save)
        self.fetch()

    def fetch(self, policy=None):
        service, expected, workspace, origin = self.scope

        def operation():
            local = service.fork_for_context()
            try:
                _, _, access, user = local.realtime_credentials()
                if user != expected:
                    raise PermissionError
                client = ManagedClient(origin, access)
                route = "/api/ai/restrictions/" + quote(workspace, safe="")
                if policy is not None:
                    return client.request(route, policy, method="PUT")
                return client.request(route)
            finally:
                local.close_context()

        self.job = AccountJob(operation)
        self.job.signals.finished.connect(self.loaded if policy is None else self.saved)
        from aedrova.desktop.jobs import start as start_job

        start_job(self.job)

    @Slot(object, bool)
    def loaded(self, data, ok):
        if not ok or self.scope is not self.usage.scope:
            self.note.setText("Could not load workspace settings. Check your admin access.")
            return
        self.note.setText(
            "Uncheck providers or models to disable them. Disabling Haiku pauses Free AI."
        )
        self.items = {"providers": {}, "models": {}}
        for row in data["catalog"]:
            name = row["vendor"]
            group = self.items["providers"].setdefault(name, None)
            if group is None:
                group = self.add(self.tree, "providers", name, name, data)
            self.add(group, "models", row["router_id"], row["label"], data)
        self.tree.expandAll()
        self.save.setEnabled(True)

    def add(self, parent, kind, key, label, data):
        item = QTreeWidgetItem(parent, [label])
        item.setCheckState(
            0, Qt.CheckState.Unchecked if key in data[kind] else Qt.CheckState.Checked
        )
        self.items[kind][key] = item
        return item

    def submit(self):
        if self.scope is not self.usage.scope:
            self.reject()
            return
        self.save.setEnabled(False)
        self.tree.setEnabled(False)
        self.fetch(
            {
                kind: [k for k, v in items.items() if v.checkState(0) == Qt.CheckState.Unchecked]
                for kind, items in self.items.items()
            }
        )

    @Slot(object, bool)
    def saved(self, data, ok):
        if ok:
            from aedrova.desktop.model_picker import sync

            sync(self.usage.window, force=True)
            self.accept()
        else:
            self.note.setText("Could not save model restrictions. Check your access and retry.")
            self.save.setEnabled(True)
            self.tree.setEnabled(True)
