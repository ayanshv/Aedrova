"""The Build heading speaks to this person about their project, and changes between sessions."""

from types import SimpleNamespace

from test_background_builds import configured

from aedrova.desktop.build_heading import first_name, lines, project_title
from aedrova.desktop.projects import save_binding


def test_folder_names_read_as_titles():
    assert project_title("/x/premium-calculator-5") == "Premium calculator"
    assert project_title("/x/new-project-2") == "" == project_title("")
    assert len(project_title("/x/" + "very-long-name-" * 5)) <= 24


def test_an_email_is_never_used_as_a_name():
    assert first_name(SimpleNamespace(display_name=lambda: "sam@example.com")) == ""
    assert first_name(SimpleNamespace(display_name=lambda: "Sam Lee")) == "Sam"


def test_every_line_is_complete_with_whatever_is_known():
    for name in ("", "Sam"):
        for project in ("", "Atlas"):
            found = lines(name, project)
            assert len(found) == len(set(found)) >= 3
            assert not any("{" in line or ", ?" in line for line in found)


def test_it_changes_with_new_builds_and_sessions_but_not_while_reading(
    qtbot, tmp_path, monkeypatch
):
    window, _, _ = configured(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr(window, "display_name", lambda: "Sam Lee")
    save_binding(window, {"folder": str(tmp_path / "premium-calculator-5")})
    window.set_mode("build")
    page = window.build_page
    first = page.heading.text()
    assert first in lines("Sam", "Premium calculator")
    window.set_mode("collaborate")
    window.set_mode("build")
    assert page.heading.text() == first
    page.new_build.click()
    second = page.heading.text()
    assert second != first
    from aedrova.desktop.build_tab import BuildPage

    later = BuildPage(window)  # as the next launch makes it, from the same settings
    qtbot.addWidget(later)
    later.greet()
    assert later.heading.text() not in (first, second)
