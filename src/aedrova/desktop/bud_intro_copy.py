"""Words and tool choices for creating a Bud. Plain, short and never ahead of the truth."""

from dataclasses import dataclass

from aedrova.desktop.bud_art import LABELS, LOOKS
from aedrova.dots.roles import NAMES, ROLES


@dataclass(frozen=True)
class Specialty:
    key: str
    label: str
    sentence: str
    glow: str


_SENTENCES = {
    "builder": "Knows your codebase. Explains changes, reviews pull requests and spots what broke.",
    "designer": "Keeps designs and docs in view, and turns feedback into clear next steps.",
    "marketing": "Plans and drafts posts, and keeps your publishing schedule moving.",
    "finance": "Watches revenue and payments, and explains what changed and why.",
    "research": "Searches the web and your docs, and brings back answers with sources.",
    "product": "Connects roadmap notes, designs and the code behind them.",
}
# Display only: the soft wash behind a selected Bud. Never saved as the Bud's color.
_GLOWS = {
    "builder": "#6FA8FF",
    "designer": "#A88BEB",
    "marketing": "#F2C14E",
    "finance": "#A8D47F",
    "research": "#70C8B7",
    "product": "#F29E8A",
}
SPECIALTIES = {
    key: Specialty(key, label, _SENTENCES[key], _GLOWS[key])
    for key, label in zip(LOOKS, LABELS, strict=True)
}
# Left to right on screen; Navigator sits near the middle so its greeting reads first.
ORDER = ("designer", "research", "builder", "marketing", "finance", "product")

_REASONS = {
    "github": "Reads code and opens pull requests for review",
    "supabase": "Checks your schema and logs",
    "vercel": "Follows deploys and flags failures",
    "sentry": "Spots new errors after a release",
    "figma": "Reads frames and comments",
    "notion": "Finds specs, briefs and notes",
    "google_drive": "Reads the docs you share with it",
    "buffer": "Drafts and schedules posts for approval",
    "meta_ads": "Reads campaign results",
    "google_analytics": "Reads traffic and conversions",
    "posthog": "Reads product analytics",
    "stripe": "Reads payments, refunds and payouts",
    "quickbooks": "Reads your books",
    "google_sheets": "Reads the sheets you share with it",
    "search": "Looks things up and cites sources",
    "llm": "Uses your workspace AI access",
    "instagram": "Reads your account's posts and insights",
    "tiktok": "Reads your account's videos and insights",
}


def intro_tools(role, providers):
    """Up to three tools a person can actually connect right now, the role's core ones first."""
    if role not in ROLES:
        role = "builder"
    _, core, additional = ROLES[role]
    known = {provider["id"] for provider in providers}
    chosen = [key for key in dict.fromkeys((*core, *additional)) if key != "llm" and key in known]
    return chosen[:3]


def tool_reason(provider_id):
    return _REASONS.get(provider_id, NAMES.get(provider_id, provider_id))


def continue_label(connected_names, total):
    if not connected_names:
        return "Continue"
    if total and len(connected_names) >= total:
        return "All set · Continue"
    if len(connected_names) == 1:
        return "Continue with " + connected_names[0]
    return f"Continue with {len(connected_names)} tools"


def introduction_text(owner_first_name, bud_name, label, connected_names):
    """Fixed copy, not generated: it can only name tools that finished connecting."""
    greeting = f"Hi {owner_first_name}, I'm" if owner_first_name else "Hi, I'm"
    if connected_names:
        tools = (
            connected_names[0]
            if len(connected_names) == 1
            else ", ".join(connected_names[:-1]) + " and " + connected_names[-1]
        )
        middle = f"Mention @{bud_name} and I'll jump in with what I know from {tools}."
    else:
        middle = f"Mention @{bud_name} and I'll jump in. You can add tools from my settings."
    closing = "I'll always ask before I change anything."
    return f"{greeting} {bud_name}, your {label} Bud. {middle} {closing}"
