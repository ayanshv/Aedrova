"""Why a build is what it is: each thing asked for, who asked, and whether it was checked."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from aedrova.agents.requests import EMPTY
from aedrova.desktop.dialogs import button, label

STATES = {
    "waiting": "Not done yet",
    "checked": "Done and checked",
    "unchecked": "Not checked",
    "missing": "Not done",
}
LONGEST_NAME = 24
LEADS = {"checked": "Done. ", "unchecked": "Not checked. ", "missing": "Not done. "}


def summary(rows, phase):
    if phase == "working":
        return "What the agent is building, and who asked for it"
    if phase == "idle":
        return "Nothing was built, so none of these are done"
    if phase == "stopped" or all(row["state"] == "waiting" for row in rows):
        return "The build stopped before it reported on these"
    count = {state: sum(row["state"] == state for row in rows) for state in STATES}
    said = [f"{count['checked']} of {len(rows)} done and checked"]
    if count["unchecked"]:
        said.append(f"{count['unchecked']} not checked")
    if count["missing"]:
        said.append(f"{count['missing']} not done")
    return " · ".join(said)


class Mark(QWidget):
    """An open ring, a filled tick, a dashed ring for unchecked, or a bar for not done."""

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setFixedSize(18, 20)
        self.setAccessibleName(STATES[state])

    def sizeHint(self):  # noqa: N802
        return QSize(18, 20)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = self.palette().windowText().color()  # set per state in the stylesheet
        ring = QRectF(1.5, 2.5, 15, 15)
        pen = QPen(ink, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if self.state == "checked":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink)
            painter.drawEllipse(ring)
            pen.setColor(QColor("#1F1E1B" if ink.lightness() > 128 else "#FFFFFF"))
            pen.setWidthF(1.7)
            painter.setPen(pen)
            painter.drawPolyline([QPointF(5.6, 10.3), QPointF(8, 12.7), QPointF(12.6, 7.7)])
            return
        if self.state == "unchecked":
            pen.setDashPattern([1.6, 2.4])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(ring)
        if self.state == "missing":
            painter.drawLine(QPointF(6, 10), QPointF(12, 10))


class Line(QWidget):
    def __init__(self, row, names, phase, open_source):
        super().__init__()
        across = QHBoxLayout(self)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(12)
        self.mark = Mark(row["state"])
        self.mark.setObjectName("WhyMark")
        self.mark.setProperty("state", row["state"])
        across.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        self.title = label(row["title"], "", wrap=True)
        self.title.setObjectName("WhyTitle")
        self.quote = label(f"“{row['quote']}”" if row["quote"] else "", "", wrap=True)
        self.quote.setObjectName("WhyQuote")
        self.quote.setVisible(bool(row["quote"]))
        self.source = button(said_by(row, names), "", "ghost")
        self.source.setObjectName("WhySource")
        self.source.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        can_open = bool(row["channel_id"] and row["message_id"])
        self.source.setEnabled(can_open)
        if can_open:
            self.source.setCursor(Qt.CursorShape.PointingHandCursor)
            self.source.setToolTip("Open the message")
            self.source.setAccessibleName(f"{self.source.text()}. Open the message")
            self.source.clicked.connect(lambda: open_source(row["channel_id"], row["message_id"]))
        said = LEADS.get(row["state"], "") + row["note"] if phase == "done" else ""
        self.result = label(said.strip(), "", wrap=True)
        self.result.setObjectName("WhyResult")
        self.result.setProperty("state", row["state"])
        self.result.setVisible(bool(said))
        column.addWidget(self.title)
        column.addWidget(self.quote)
        # In a row of its own: its limited width would otherwise narrow the whole column.
        link = QHBoxLayout()
        link.addWidget(self.source)
        link.addStretch(1)
        column.addLayout(link)
        column.addWidget(self.result)
        across.addLayout(column, 1)


def said_by(row, names):
    if row["from"] == "you":
        return "You, in this request"
    if row["from"] == "agent":
        return "Nobody said, so the agent chose this"
    if row["from"] == "hidden":
        return "From a channel you can’t open now"
    person = row["person"] or names.get(row["person_id"], "")
    if len(person) > LONGEST_NAME:
        person = person[: LONGEST_NAME - 1].rstrip() + "…"
    if person:
        return f"{person} in {row['where']}"
    return f"From {row['where']}"


class WhyList(QWidget):
    opened = Signal(str, str)  # channel, message

    def __init__(self, names=dict):
        super().__init__()
        self.names = names
        self.rows, self.phase, self.lines = [], "", []
        self.setAccessibleName("What was asked for")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 4, 0, 6)
        self.column.setSpacing(14)
        self.summary = label("", "muted", wrap=True)
        self.column.addWidget(self.summary)
        self.hide()

    def show_rows(self, rows, phase):
        rows = [{**EMPTY, **row} for row in rows]
        if (rows, phase) == (self.rows, self.phase):
            return
        self.rows, self.phase = rows, phase
        for line in self.lines:
            self.column.removeWidget(line)
            line.hide()
            line.deleteLater()
        self.lines = []
        self.setVisible(bool(rows))
        if not rows:
            self.summary.clear()
            return
        self.summary.setText(summary(rows, phase))
        names = self.names()
        for row in rows:
            line = Line(row, names, phase, self.opened.emit)
            self.column.addWidget(line)
            self.lines.append(line)
