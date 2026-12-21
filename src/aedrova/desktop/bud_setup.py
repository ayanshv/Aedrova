"""Reference-led Bud configuration: a quiet native setup panel, one decision at a time."""

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from aedrova.desktop.ai_teammates import Character
from aedrova.desktop.bud_art import LABELS, LOOKS, blinking_sprite, paint_bud, sprite
from aedrova.desktop.controls import ChoiceBox
from aedrova.desktop.dialogs import button, label
from aedrova.dots.roles import ROLES

COLORS = [
    ("Original", "#4388F5"),
    ("Coral", "#F06472"),
    ("Mint", "#55CCA3"),
    ("Purple", "#AD76E3"),
    ("Charcoal", "#35383D"),
    ("Iris", "#8275E6"),
    ("Midnight", "#303035"),
    ("Moonstone", "#A4ABB6"),
    ("Ocean", "#48A9AF"),
    ("Peach", "#E8A575"),
    ("Rose", "#D981A3"),
    ("Moss", "#7D9A78"),
]


class BudLineup(QWidget):
    """The actual bundled characters, without mock participants or fake connection states."""

    def __init__(self, parent=None, *, reduced_motion=False):
        super().__init__(parent)
        self.reduced_motion = reduced_motion
        self.phase = 1.0
        self.timer = QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self.animate)
        self.setFixedHeight(142)
        self.setAccessibleName("Navigator, Designer, Marketing, Finance, Research and Product Buds")

    def animate(self):
        self.phase += 0.08
        self.reduced_motion = QApplication.instance().property("reduceMotion") is True
        self.update()

    def showEvent(self, event):
        if not self.reduced_motion:
            self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        side = min(96, self.width() / 5.1)
        step = side * 0.82
        left = (self.width() - (5 * step + side)) / 2
        for index, look in enumerate(LOOKS):
            paint_bud(
                painter,
                QRectF(
                    left + index * step,
                    (self.height() - side) / 2 + (side * 0.10 if index >= 3 else 0),
                    side,
                    side,
                ),
                {"appearance": look},
                blink=not self.reduced_motion and (self.phase + index * 0.71) % 4.4 < 0.16,
            )


class StepDots(QWidget):
    """Seven quiet progress marks: the current one is a longer pill."""

    def __init__(self, parent=None, *, count=7):
        super().__init__(parent)
        self.count, self.step = count, 0
        self.setFixedSize(count * 14 + 9, 14)
        self.setAccessibleName("Setup progress")

    def set_step(self, step):
        self.step = step
        self.setAccessibleDescription(f"Step {step + 1} of {self.count}")
        self.update()

    def paintEvent(self, event):  # noqa: N802
        from aedrova.desktop.theme import link_color

        dark = self.palette().window().color().lightness() < 128
        active, rest = QColor(link_color(dark)), self.palette().mid().color()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        widths = [18 if i == self.step else 6 for i in range(self.count)]
        x = (self.width() - sum(widths) - 6 * (self.count - 1)) / 2
        for i, width in enumerate(widths):
            painter.setBrush(active if i == self.step else rest)
            painter.drawRoundedRect(QRectF(x, 3, width, 6), 3, 3)
            x += width + 6


def build_setup(d, window):
    from aedrova.desktop.brand import BrandLockup
    from aedrova.desktop.icons import assign
    from aedrova.desktop.zen_theme import resolve_theme

    d.setWindowTitle("Aedrova · Configure your Buds")
    d.setObjectName("BudSetup")
    d.setMinimumSize(760, 560)
    d.resize(900, 640)
    d.theme = resolve_theme(window.theme_mode)
    root = QVBoxLayout(d)
    root.setContentsMargins(0, 0, 0, 0)
    d.surface = QFrame()
    d.surface.setObjectName("BudSurface")
    dark = d.theme.name == "dark"
    canvas, ink = ("#212121", "#FAFAFA") if dark else ("#FFFFFF", "#101010")
    d.surface.setStyleSheet(f"""
        QFrame#BudSurface {{background:{canvas};}}
        QPushButton#BudContinue {{background:{ink};color:{canvas};border:none;
            border-radius:20px;padding:6px 12px;font-weight:600;}}
        QPushButton#BudContinue:disabled {{background:#888;color:#EEE;}}
        QPushButton#BudContinue:hover:enabled {{background:{"#DDD" if dark else "#333"};}}
        QLineEdit#BudIntroName {{font-size:23px;font-weight:600;background:transparent;
            color:{ink};border:1px solid #999;border-radius:12px;}}
    """)
    root.addWidget(d.surface)
    outer = QVBoxLayout(d.surface)
    outer.setContentsMargins(18, 24, 18, 20)
    outer.setSpacing(14)
    toolbar = QHBoxLayout()
    toolbar.setSpacing(14)
    d.brand = BrandLockup(24, 15)
    toolbar.addWidget(d.brand)
    toolbar.addStretch()
    d.dots = StepDots(d.surface)
    toolbar.addWidget(d.dots)
    d.new = button("New Bud")
    d.new.setObjectName("BudBack")
    d.new.clicked.connect(d.new_dot)
    d.personal = button("My Bud")
    d.personal.clicked.connect(d.edit_personal)
    toolbar.addWidget(d.personal)
    toolbar.addWidget(d.new)
    outer.addLayout(toolbar)
    d.list = QListWidget(d)
    d.list.setProperty("accountList", True)
    d.list.setAccessibleName("Your workspace Buds")
    d.list.setMaximumHeight(60)
    d.list.hide()
    d.list.currentRowChanged.connect(d.pick)
    outer.addWidget(d.list)
    panel = QFrame(d)
    panel.setObjectName("BudSetupPanel")
    d.setup_panel = panel
    panel.setMinimumWidth(500)
    panel.setMaximumWidth(560)
    outer.addWidget(panel, 1, Qt.AlignmentFlag.AlignHCenter)
    column = QVBoxLayout(panel)
    column.setContentsMargins(0, 8, 0, 0)
    column.setSpacing(12)
    d.back = button("Back")
    d.back.setObjectName("BudBack")
    assign(d.back, "back")
    d.back.clicked.connect(lambda: d.show_step(max(0, d.pages.currentIndex() - 1)))
    d.progress = label("1 / 7", "muted")
    d.progress.hide()
    d.exit_button = button("Finish later")
    d.exit_button.setObjectName("BudBack")
    d.exit_button.clicked.connect(d.finish_later)
    d.capacity_note = label("", "muted")
    d.capacity_note.setAccessibleName("Workspace Bud capacity")
    d.capacity_note.hide()
    column.addWidget(d.capacity_note)
    d.tabs = QTabBar(panel)
    d.tabs.setObjectName("BudTabs")
    d.tabs.setExpanding(False)
    d.tabs.setDrawBase(False)
    d.tabs.setAccessibleName("Bud settings")
    for title in ("Look", "Name and color", "Purpose", "Working style", "Tools"):
        d.tabs.addTab(title)
    d.tabs.currentChanged.connect(lambda i: d.editing and d.show_step(i + 1))
    d.tabs.hide()
    column.addWidget(d.tabs, alignment=Qt.AlignmentFlag.AlignLeft)
    d.pages = QStackedWidget(panel)
    column.addWidget(d.pages, 1)
    d.character = Character(parent=panel, reduced_motion=window.reduced_motion)
    d.summary = label("A little teammate. A useful connection.", "muted", wrap=True)
    d.summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
    d.capabilities = label("", "muted", wrap=True)
    d.status = label("Loading your workspace…", "muted", wrap=True)
    d.status.setTextFormat(Qt.TextFormat.PlainText)
    d.status.setObjectName("BudSetupStatus")
    d.character_layouts = {}

    def page(title, subtitle, *, centered=False):
        area = QScrollArea(panel)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget(area)
        body.setObjectName("BudSetupPage")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(4, 12, 8, 8)
        layout.setSpacing(12)
        heading = label(title, "heading", wrap=True)
        note = label(subtitle, "muted", wrap=True)
        if centered:
            heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(heading)
        layout.addWidget(note)
        area.setWidget(body)
        d.pages.addWidget(area)
        return layout

    welcome = page(
        "Create a Bud",
        "A teammate that knows your tools.\nA few choices, and it feels like yours.",
        centered=True,
    )
    welcome.addStretch(1)
    welcome.addWidget(BudLineup(panel, reduced_motion=window.reduced_motion))
    welcome.addWidget(d.summary)
    welcome.addStretch(1)

    looks = page("Pick your Bud’s look", "Same useful teammate. A personality you can recognize.")
    preview = QVBoxLayout()
    looks.addLayout(preview)
    d.character_layouts[1] = preview
    d.color, d.shape, d.appearance = ChoiceBox(d), ChoiceBox(d), ChoiceBox(d)
    for control in (d.color, d.shape, d.appearance):
        control.hide()
    for title, value in COLORS:
        d.color.addItem(title, value)
    for title, value in [("Planet", "round"), ("Moon", "squircle"), ("Ringed", "cloud")]:
        d.shape.addItem(title, value)
    d.appearance.addItem("Match role", "auto")
    for title, value in zip(LABELS, LOOKS, strict=True):
        d.appearance.addItem(title, value)
    grid = QGridLayout()
    grid.setSpacing(10)
    d.appearance_group = QButtonGroup(d)
    d.appearance_group.setExclusive(True)
    d.appearance_buttons, d.planet_buttons = [], []
    for index, (title, value) in enumerate(zip(LABELS, LOOKS, strict=True)):
        tile = QToolButton(panel)
        tile.setText(title)
        tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        tile.setCursor(Qt.CursorShape.PointingHandCursor)
        tile.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        tile.setCheckable(True)
        tile.setProperty("budAppearance", True)
        tile.setIcon(QIcon(sprite(value)))
        tile.setIconSize(QSize(52, 52))
        tile.setMinimumHeight(92)
        tile.setAccessibleName("Choose " + title + " appearance")

        tile.toggled.connect(lambda checked, v=value: choose_look(d, v) if checked else None)
        d.appearance_group.addButton(tile)
        grid.addWidget(tile, index // 3, index % 3)
        d.appearance_buttons.append((tile, value))
    if not window.reduced_motion:
        d.appearance_blink = QTimer(d)
        d.appearance_blink.setInterval(90)
        d.appearance_blink_phase = 1.0

        def blink_tiles():
            if not d.isVisible() or d.pages.currentIndex() != 1 or window.reduced_motion:
                return
            d.appearance_blink_phase += 0.09
            for index, (tile, value) in enumerate(d.appearance_buttons):
                closed = (d.appearance_blink_phase + index * 0.71) % 4.4 < 0.18
                tile.setIcon(QIcon((blinking_sprite if closed else sprite)(value)))

        d.appearance_blink.timeout.connect(blink_tiles)
        d.appearance_blink.start()
        d.finished.connect(d.appearance_blink.stop)
    looks.addLayout(grid)
    looks.addStretch()

    identity = page("Make it yours", "Give your Bud a name and choose its color.")
    custom = QHBoxLayout()
    custom.setSpacing(28)
    artwork = QVBoxLayout()
    custom.addLayout(artwork, 1)
    d.character_layouts[2] = artwork
    fields = QVBoxLayout()
    custom.addLayout(fields, 2)
    d.name = QLineEdit("Orbit", panel)
    d.name.setMaxLength(32)
    d.name.setAccessibleName("Bud name")
    fields.addWidget(label("Bud name", "muted"))
    fields.addWidget(d.name)
    fields.addSpacing(14)
    fields.addWidget(label("Color", "muted"))
    swatches = QGridLayout()
    swatches.setSpacing(10)
    d.swatch_buttons = []
    for index, (title, value) in enumerate(COLORS):
        swatch = button("")
        swatch.setFixedSize(28, 28)
        swatch.setToolTip(title)
        swatch.setAccessibleName("Bud color " + title)
        swatch.clicked.connect(
            lambda checked=False, v=value: d.color.setCurrentIndex(d.color.findData(v))
        )
        swatches.addWidget(swatch, index // 4, index % 4)
        d.swatch_buttons.append((swatch, value))
    fields.addLayout(swatches)
    custom_color = button("Custom color…")
    custom_color.clicked.connect(d.custom_color)
    d.custom_color_button = custom_color
    fields.addWidget(custom_color)
    identity.addSpacing(12)
    identity.addLayout(custom)
    identity.addWidget(label("Use its name with @ in your conversation.", "muted", wrap=True))
    identity.addStretch(2)

    purpose = page("Give it a purpose", "What would make this Bud useful to your team?")
    d.job_role = ChoiceBox(panel)
    d.job_role.setAccessibleName("Bud specialty")
    for key, (title, _, _) in ROLES.items():
        d.job_role.addItem(title, key)
    purpose.addWidget(label("Specialty", "muted"))
    purpose.addWidget(d.job_role)
    d.role = QLineEdit(panel)
    d.role.setMaxLength(240)
    d.role.setPlaceholderText("e.g. Help us stay on top of engineering")
    d.role.setAccessibleName("Bud role or purpose")
    d.instructions = QPlainTextEdit(panel)
    d.instructions.setPlaceholderText("Focus on open pull requests and explain changes concisely.")
    d.instructions.setAccessibleName("Bud instructions")
    d.instructions.setMinimumHeight(120)
    purpose.addWidget(label("Role or purpose", "muted"))
    purpose.addWidget(d.role)
    purpose.addWidget(label("A little guidance · optional", "muted"))
    purpose.addWidget(d.instructions, 1)

    personality = page(
        "How should your Bud work?",
        "A working style, tuned to you. Slide anywhere between the extremes.",
    )
    from aedrova.desktop.bud_personality import build_personality

    build_personality(d, personality)

    tools = QWidget(panel)
    d.tools_layout = QVBoxLayout(tools)
    d.tools_layout.setContentsMargins(0, 12, 0, 0)
    d.pages.addWidget(tools)
    d.embedded_connectors = None
    d.provider = ChoiceBox(panel)
    d.provider.setAccessibleName("Bud connected tool")
    d.provider.currentIndexChanged.connect(d.provider_changed)
    d.resource = QLineEdit(panel)
    d.resource.setAccessibleName("Bud tool resource")
    d.recommendations = label("", "muted", wrap=True)
    d.connection_hint = label("", "muted", wrap=True)
    d.connect = button("Connect GitHub", role="primary")
    d.connect.clicked.connect(d.authorize)
    d.connector_gallery = button("Browse connectors")
    d.connector_gallery.clicked.connect(d.open_connectors)
    d.save = button("Save changes")
    d.save.clicked.connect(d.save_dot)
    d.disconnect = button("Disconnect my access")
    d.disconnect.clicked.connect(d.disconnect_dot)
    for control in (
        d.provider,
        d.resource,
        d.recommendations,
        d.capabilities,
        d.connection_hint,
        d.connect,
        d.connector_gallery,
        d.save,
        d.disconnect,
    ):
        control.hide()

    ready = page(
        "Meet your Bud", "A familiar face. Your tools. Right in your conversation.", centered=True
    )
    ready.addSpacing(12)
    final_art = QVBoxLayout()
    ready.addLayout(final_art)
    d.character_layouts[6] = final_art
    d.ready_copy = label("", "title", wrap=True)
    d.ready_copy.setAlignment(Qt.AlignmentFlag.AlignCenter)
    ready.addWidget(d.ready_copy)
    note = label(
        "Mention its name to bring your connected context into the work.", "muted", wrap=True
    )
    note.setAlignment(Qt.AlignmentFlag.AlignCenter)
    ready.addWidget(note)
    d.open_brief = button("Open Bud brief", role="outline")
    d.open_brief.setToolTip("The Markdown file that tells this Bud its role and purpose")
    d.open_brief.clicked.connect(d.show_brief)
    ready.addWidget(d.open_brief, alignment=Qt.AlignmentFlag.AlignHCenter)
    ready.addStretch(2)
    column.addWidget(d.status)
    actions = QHBoxLayout()
    actions.setSpacing(10)
    actions.addWidget(d.back)
    d.remove = button("Remove Bud", role="outline")
    d.remove.clicked.connect(d.remove_dot)
    actions.addWidget(d.remove)
    actions.addStretch()
    actions.addWidget(d.exit_button)
    d.next = button("Get started", role="primary")
    d.next.setObjectName("BudContinue")
    d.next.setMinimumWidth(120)
    d.next.setMinimumHeight(38)
    d.next.setDefault(True)
    d.next.clicked.connect(d.continue_setup)
    actions.addWidget(d.next)
    column.addLayout(actions)
    d.job_role.currentIndexChanged.connect(d.role_changed)
    for field in (d.name, d.role):
        field.textChanged.connect(d.preview)
    d.instructions.textChanged.connect(d.update_controls)
    for slider in d.personality_sliders.values():
        slider.valueChanged.connect(d.update_controls)
    d.personality_voice.textChanged.connect(d.update_controls)
    for control in (d.color, d.shape, d.appearance):
        control.currentIndexChanged.connect(d.preview)

    from aedrova.desktop.bud_intro import BudIntro

    d.intro_active, d.intro_finished = False, False
    d.intro = BudIntro(d)
    d.intro.completed.connect(d.intro_done)
    outer.addWidget(d.intro, 1)
    d.after_refresh = None
    d.show_step(0)


def choose_look(dialog, look):
    """A visual specialty selection also selects its actual role and tool recommendations."""
    dialog.appearance.setCurrentIndex(dialog.appearance.findData(look))
    dialog.job_role.setCurrentIndex(dialog.job_role.findData(look))


def slide_out(d, forward):
    """The step you leave glides away and fades while the next one arrives (zen onboarding)."""
    from PySide6.QtCore import QParallelAnimationGroup, QPoint, QPropertyAnimation
    from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel

    from aedrova.desktop import motion

    if motion.reduced() or not d.isVisible():
        return
    area = d.pages
    ghost = QLabel(area)
    ghost.setPixmap(area.grab())
    ghost.setGeometry(area.rect())
    ghost.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    effect = QGraphicsOpacityEffect(ghost)
    ghost.setGraphicsEffect(effect)
    ghost.show()
    ghost.raise_()
    group = QParallelAnimationGroup(ghost)
    fade = QPropertyAnimation(effect, b"opacity", ghost)
    fade.setStartValue(1.0)
    fade.setEndValue(0.0)
    slide = QPropertyAnimation(ghost, b"pos", ghost)
    slide.setStartValue(QPoint(0, 0))
    slide.setEndValue(QPoint(-36 if forward else 36, 0))
    for part in (fade, slide):
        part.setDuration(140)  # leaving is quicker than arriving
        part.setEasingCurve(motion.EASE)
        group.addAnimation(part)
    group.finished.connect(ghost.deleteLater)
    group.start()
    d.ghost = ghost
