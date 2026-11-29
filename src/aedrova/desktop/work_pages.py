"""The Work, Files and People tabs of a signed-in workspace."""

from aedrova.desktop.dialogs import label
from aedrova.desktop.tab_layout import CentredPanel, note, row, section, tab_page


def work_page(window):
    from aedrova.desktop.build_evidence import SharedBuilds
    from aedrova.desktop.builds import open_build
    from aedrova.desktop.execution import execution_queue

    page, column = tab_page("Work", "Plans, builds and reviews from your team.")
    section(
        column,
        "",
        [
            row(
                "terminal",
                "Start a build",
                "Plan, code and test in a separate local copy",
                lambda: open_build(window),
            )
        ],
    )
    section(
        column,
        "History",
        [
            row(
                "activity",
                "Queue & run history",
                "Past and running builds",
                lambda: execution_queue(window).show_history(),
            ),
            row(
                "context",
                "Shared build evidence",
                "Reviews and receipts your team shared",
                lambda: SharedBuilds(window).show(),
            ),
        ],
    )
    note(column, "You can also mention your agent in a conversation to start a build.")
    column.addStretch(1)
    return page


def files_page(window):
    page, column = tab_page("Files", "What your team has shared in conversations you can see.")
    section(
        column,
        "",
        [
            row(
                "folder",
                "Browse workspace files",
                "Search and open shared files",
                lambda: window.collaboration.panel("files"),
            )
        ],
    )
    note(column, "To share a file, attach it from the message box.")
    column.addStretch(1)
    return page


def dress_people(panel):
    """Give the People panel the same header, column and gaps as the other tabs."""
    layout = panel.layout()
    old = layout.itemAt(0).widget()
    old.hide()
    layout.setSpacing(0)
    title = label("People", "heading")
    layout.insertWidget(0, title)
    layout.insertSpacing(1, 4)
    layout.insertWidget(2, label("Everyone in this conversation.", "muted", wrap=True))
    layout.insertSpacing(3, 24)
    layout.insertSpacing(layout.indexOf(panel.search) + 1, 12)
    panel.results.setSpacing(0)
    CentredPanel(panel)
