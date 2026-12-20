"""Ask before substituting a workspace model for a single main-agent request."""

import re
import shutil

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from aedrova.desktop.dialogs import button
from aedrova.desktop.model_panel import colors, model_icon

MEDIA = {
    "image": r"images?|pictures?|photos?|illustrations?|logos?|svg|diagrams?",
    "audio": r"audio|voiceovers?|speech|sound effects?",
    "video": r"videos?|movies?|clips?|animations?",
    "slides": r"slide decks?|slides?|presentations?|powerpoints?|pptx|pitch decks?",
}


def build_kind(text):
    """Only send a workload label to the selector. Never send the request for ranking."""
    text = text.casefold()
    if re.search(
        r"\b(screenshot|layout|visual|figma|responsive|pixel|ui|redesign|website)\b", text
    ):
        return "visual"
    if re.search(r"\b(repository|monorepo|codebase|migration|refactor)\b", text):
        return "repository"
    if re.search(r"\b(debug|failing|crash|regression|traceback|bug)\b", text):
        return "debug"
    return "engineering"


def task_kind(text):
    text = " ".join(text.casefold().split())
    if re.search(r"\b(?:generate|create|make|render|produce|draw|design|build)\b", text):
        for kind, words in MEDIA.items():
            pattern = rf"\b(?:{words})\b(?! (?:player|app|editor|generator|api|tool|script))"
            if re.search(pattern, text):
                return kind
    if re.search(
        r"\b(?:refactor|migrate|debug|redesign|architect)\b.*\b"
        r"(?:codebase|database|backend|frontend|repository|authentication|architecture)\b",
        text,
    ):
        return "engineering"
    return None


def suggestion(rows, choice, text):
    if not choice or choice[1] == "auto":
        return None
    kind = task_kind(text)
    if (
        not kind
        and build_kind(text) == "visual"
        and re.search(r"\b(inspect|compare|fix|check|review|match)\b", text, re.I)
    ):
        kind = "visual"
    if not kind:
        return None
    allowed = {
        (r["provider"], r["id"]): r
        for r in rows
        if r.get("id") and r.get("provider") and r.get("available", True)
    }
    current = allowed.get(choice[:2])
    if not current:
        return None

    local = None
    if kind == "slides":
        local = "building a slide deck"
    elif kind == "engineering":
        local = "a complex code change"
    elif kind == "image" and re.search(r"\b(svg|logos?|diagrams?|vector)\b", text, re.I):
        local = "drawing vector graphics with code"
    elif kind == "video" and re.search(r"\banimat\w+", text, re.I) and shutil.which("ffmpeg"):
        local = "rendering an animation with local tools"
    elif kind == "audio" and re.search(r"\bsound effects?\b", text, re.I):
        local = "creating a sound effect with code"

    def score(row):
        # Only recommend output types explicitly enabled end to end by the gateway.
        if kind == "visual" and row.get("screenshots"):
            return 3
        if kind in (row.get("supported_tasks") or []):
            return 3
        if local:
            # The building agent can author slide files using local project tools.
            return {"Fast": 0, "Balanced": 1, "Flagship": 2}.get(row.get("tier"), -1)
        return -1

    best = max(allowed, key=lambda key: score(allowed[key]))
    if score(allowed[best]) <= score(current):
        return None
    if score(allowed[best]) < 2:
        return None
    reason = {
        "visual": "checking the interface against screenshots",
        "engineering": "a complex code change",
        "slides": "building a slide deck",
        "image": "image generation",
        "audio": "audio generation",
        "video": "video generation",
    }[kind]
    return best, local if score(allowed[best]) == 2 else reason


class TaskModelCard(QFrame):
    toggle = None
    pending = False

    def __init__(self, picker, source, target, reason):
        super().__init__()
        self.setObjectName("AgentTool")
        theme = colors(picker)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        names = QHBoxLayout()
        layout.addLayout(names)
        for key in (source, target):
            index = picker._index(key)
            logo = QLabel()
            logo.setPixmap(model_icon(picker, index, theme).pixmap(18, 18))
            names.addWidget(logo)
            name = QLabel()
            name.setTextFormat(Qt.TextFormat.PlainText)
            name.setText(picker.rows[index]["label"])
            name.setWordWrap(True)
            names.addWidget(name)
            if key == source:
                names.addWidget(QLabel(" → "))
        names.addStretch()
        label = picker.rows[picker._index(target)]["label"]
        note = f"{label} is a better fit for {reason}. Switch just for this task?"
        if picker.itemData(picker._index(target), Qt.ItemDataRole.ToolTipRole):
            note += " It uses more of your seat’s AI allowance."
        self.summary = note
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setText(note)
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        actions = QHBoxLayout()
        self.accept = button("Switch for this task", role="primary")
        self.keep = button("Keep current", accessible="Keep current model")
        actions.addWidget(self.accept)
        actions.addWidget(self.keep)
        actions.addStretch()
        layout.addLayout(actions)


def offer(window, picker, source, recommended, launch):
    target, reason = recommended
    source = source[:2]
    feed = window.agent_feed
    card = TaskModelCard(picker, source, target, reason)
    workspace = window.workspace_id

    def scope():
        return (
            getattr(window.current_user(), "id", None),
            window.workspace_id,
            window.channel_id,
            window.thread_id,
            getattr(window, "_model_catalog_scope", None),
        )

    original = scope()
    window.activity_channel = window.channel_id
    feed.clear()
    feed.add_row(card)
    window.present_agent_card(workspace)

    def resolve(switch):
        if card not in feed.rows or not card.isEnabled():
            return
        card.setEnabled(False)
        key = target if switch else source
        if (
            original != scope()
            or not picker.isEnabled()
            or picker._index(key) < 1
            or getattr(window, "model_auto_only", False)
        ):
            card.detail.setText("Your workspace or model access changed. Send the request again.")
            return
        feed.remove_row(card)
        if not launch(target if switch else None):
            window.notify("The agent couldn’t start this task. Check access and try again.")

    card.accept.clicked.connect(lambda: resolve(True))
    card.keep.clicked.connect(lambda: resolve(False))
    return True
