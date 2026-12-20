"""Preview a static build in a private, project-scoped web view."""

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from aedrova.delivery.preview import STATIC


def entry_point(project):
    root = Path(project)
    for directory in (root, root / "dist", root / "build", root / "public"):
        page = directory / "index.html"
        if not directory.is_symlink() and not page.is_symlink() and page.is_file():
            return page.resolve()
    return None


class ProjectRequests(QWebEngineUrlRequestInterceptor):
    def __init__(self, root, parent):
        super().__init__(parent)
        self.root = root

    def interceptRequest(self, info):  # noqa: N802
        url = info.requestUrl()
        if url.isLocalFile():
            try:
                relative = Path(url.toLocalFile()).resolve().relative_to(self.root)
                allowed = relative.suffix.lower() in STATIC and not any(
                    part.startswith(".") for part in relative.parts
                )
            except (OSError, RuntimeError, ValueError):
                allowed = False
        else:
            allowed = url.scheme() in {"about", "blob", "data"}
        info.block(not allowed)


class BuildPreview(QWebEngineView):
    def __init__(self, root, entry, parent):
        super().__init__(parent)
        self.profile = QWebEngineProfile()
        self.guard = ProjectRequests(Path(root).resolve(), self.profile)
        self.profile.setUrlRequestInterceptor(self.guard)
        self.profile.downloadRequested.connect(lambda download: download.cancel())
        self.preview_page = QWebEnginePage(self.profile, self)
        self.setPage(self.preview_page)
        self.preview_page.destroyed.connect(self.profile.deleteLater)
        settings = self.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False
        )
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        self.loaded = None
        self.loadFinished.connect(self._load_finished)
        self.setUrl(QUrl.fromLocalFile(str(entry)))

    def _load_finished(self, ok):
        self.loaded = ok

    def release(self):
        from shiboken6 import delete

        self.setPage(None)
        delete(self.preview_page)
