"""Personal DM routing. A role selects a method, never an entitlement."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Specialist:
    title: str
    icon: str
    color: str
    summary: str
    skills: tuple[str, ...]
    route: str
    source: str
    plan: str
    deliverable: str
    prompts: tuple[str, ...]


MODES = {
    "general": Specialist(
        "General",
        "general",
        "#ffbe4c",
        "Coordinate the day and unblock the team",
        (),
        "general",
        "Hacker News",
        "Identify the decision and any dependencies. Separate confirmed commitments from "
        "suggestions.",
        "A short decision and one next step with a proposed owner",
        ("Plan our week", "What needs a decision?", "Track developer tools"),
    ),
    "acquisition": Specialist(
        "Customer Acquisition",
        "acquisition",
        "#51c9a2",
        "Find prospects and test growth channels",
        ("marketing", "research"),
        "research",
        "Hacker News",
        "Segment by pain, buyer and buying signal. Compare channels against likely reach. "
        "Verify prospect fit with public evidence. Separate hypotheses from qualified leads. "
        "Draft outreach only, never contact anyone.",
        "A ranked prospect shortlist with evidence, a discovery question and a measurable "
        "channel test",
        (
            "Find potential customers",
            "Research our ideal customer profile",
            "Analyze our growth channels",
            "Draft a discovery email",
        ),
    ),
    "research": Specialist(
        "Research",
        "research",
        "#80abff",
        "Verify claims and track competitors",
        ("research",),
        "research",
        "Cross-source",
        "Frame a falsifiable question. Compare dated primary evidence and independent "
        "reporting. Check contradictions, uncertainty and what changed. Cite actual sources. "
        "Suggest a watch only when useful.",
        "A synthesis with dated citations, confidence and the most important open question",
        ("Investigate competitors", "Research our industry", "Monitor market developments"),
    ),
    "designer": Specialist(
        "Designer",
        "designer",
        "#cb94ff",
        "Review interfaces and design systems",
        ("design", "product"),
        "general",
        "Open source",
        "Walk the user flow. Review hierarchy, accessibility, spacing, component reuse and "
        "error states. Distinguish observed Figma evidence from assumptions. Prioritize the "
        "largest usability obstacle.",
        "A UI specification with states, component changes and a usability check",
        ("Review our onboarding", "Analyze this interface", "Develop a design system"),
    ),
    "engineering": Specialist(
        "Engineering",
        "engineering",
        "#68cdda",
        "Investigate code and plan safe changes",
        ("engineering",),
        "repository",
        "Open source",
        "Reproduce the failure conceptually, trace dependencies from authorized evidence, "
        "isolate the cause and propose the smallest reversible change. Separate proposed "
        "tests from executed tests.",
        "A technical brief with affected components, regression tests and rollback",
        ("Investigate a bug", "Review our architecture", "Plan regression tests"),
    ),
    "product": Specialist(
        "Product",
        "product",
        "#f5af66",
        "Prioritize feedback and scope features",
        ("product", "design"),
        "general",
        "Hacker News",
        "Group customer evidence by problem, weigh impact, confidence and effort. Define the "
        "smallest experiment and the metric that would change our decision.",
        "A feature brief with non-goals, acceptance criteria and a success metric",
        ("Prioritize our roadmap", "Group customer feedback", "Write a feature spec"),
    ),
    "fundraising": Specialist(
        "Fundraising",
        "fundraising",
        "#ed89ae",
        "Compare investors, programs and grants",
        ("finance", "research"),
        "research",
        "Cross-source",
        "Screen opportunities by stage, thesis, location, dilution and eligibility. Verify "
        "deadlines on official pages and flag stale calls. Rank by realistic fit. Never "
        "submit applications.",
        "A funding shortlist with eligibility, verified deadlines, gaps and an application draft",
        ("Find startup grants", "Compare accelerators", "Review our pitch"),
    ),
}


def switch_request(text):
    clean = text.casefold().strip(" .!?").replace("’", "'")
    for key, spec in MODES.items():
        names = {spec.title.casefold(), key}
        if key == "designer":
            names.add("design")
        for name in names:
            if clean in {
                f"switch to {name}",
                f"switch to {name} mode",
                f"go back to {name}",
                f"put on your {name} hat",
                f"let's work on the {name}",
                f"/mode {name}",
            }:
                return key
    return None


def instructions(key, skills):
    spec = MODES[key]
    return (
        f"Your current focus is {spec.title}. {spec.plan} "
        f"For substantial work aim for this outcome. {spec.deliverable}. "
        "Keep quick replies conversational. Use other enabled skills when useful. "
        f"Configured skills are {', '.join(sorted(skills)) or 'none'}. "
        "Use only evidence actually available. For missing tools suggest opening your name "
        "and enabling the relevant skill or selecting a connected source under +. "
        "All external actions require the existing review process.\n"
    )


def connector_allowed(provider, skills):
    allowed = {
        "github": "engineering",
        "figma": "design",
        "stripe": "finance",
        "hubspot": "marketing",
        "salesforce": "marketing",
        "buffer": "marketing",
        "linear": "product",
        "notion": "research",
        "slack": "research",
    }
    return allowed.get(provider.casefold()) in skills
