"""Onboarding copy and tool choice: honest, short and specific to each Bud."""

from aedrova.desktop.bud_art import LOOKS
from aedrova.desktop.bud_intro_copy import (
    ORDER,
    SPECIALTIES,
    continue_label,
    intro_tools,
    introduction_text,
    tool_reason,
)
from aedrova.dots.roles import NAMES


def test_intro_tools_keeps_core_first_and_drops_llm_and_unknown():
    providers = [{"id": i} for i in ("notion", "search", "github")]
    assert intro_tools("research", providers) == ["search", "notion"]
    assert intro_tools("builder", [{"id": "github"}, {"id": "vercel"}]) == ["github", "vercel"]
    assert intro_tools("marketing", []) == []
    assert len(intro_tools("product", [{"id": k} for k in NAMES])) == 3


def test_continue_label_reflects_progress():
    assert continue_label([], 2) == "Continue"
    assert continue_label(["Stripe"], 2) == "Continue with Stripe"
    assert continue_label(["GitHub", "Vercel"], 3) == "Continue with 2 tools"
    assert continue_label(["Stripe", "Notion"], 2) == "All set · Continue"


def test_introduction_names_only_connected_tools():
    text = introduction_text("Ayansh", "Orbit", "Finance", [])
    assert "Stripe" not in text and "@Orbit" in text and "ask" in text
    assert "Stripe" in introduction_text("Ayansh", "Orbit", "Finance", ["Stripe"])
    assert introduction_text("", "Orbit", "Finance", []).startswith("Hi, I'm Orbit")


def test_every_look_has_copy_and_a_glow():
    assert set(SPECIALTIES) == set(LOOKS) == set(ORDER)
    assert all(s.sentence and s.glow.startswith("#") for s in SPECIALTIES.values())
    assert SPECIALTIES["builder"].label == "Navigator"


def test_tool_reason_is_one_line_for_every_known_tool():
    for key in NAMES:
        reason = tool_reason(key)
        assert reason and "\n" not in reason
