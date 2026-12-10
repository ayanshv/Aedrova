"""Public progress lines for tools an agent calls, and how the app names them."""

PREFIX = "Tool: "

# Words in a server name that identify a connector with a bundled logo.
PROVIDERS = {
    "github": ("github", "GitHub"),
    "supabase": ("supabase", "Supabase"),
    "figma": ("figma", "Figma"),
    "notion": ("notion", "Notion"),
    "stripe": ("stripe", "Stripe"),
    "vercel": ("vercel", "Vercel"),
    "buffer": ("buffer", "Buffer"),
    "instagram": ("instagram", "Instagram"),
    "tiktok": ("tiktok", "TikTok"),
    "browser": ("search", "the browser"),
    "search": ("search", "web search"),
}


def event(server, tool=""):
    """The line the runtime emits when a tool call starts."""
    return f"{PREFIX}{server}|{tool}"


def parse(text):
    """(provider id or "", display name, tool) for a tool line, or None for any other line."""
    if not isinstance(text, str) or not text.startswith(PREFIX):
        return None
    server, _, tool = text[len(PREFIX) :].partition("|")
    key = server.casefold()
    for word, (provider, name) in PROVIDERS.items():
        if word in key:
            return provider, name, tool.strip()
    label = server.replace("_", " ").replace("-", " ").strip() or "a tool"
    return "", label, tool.strip()


def sentence(parsed):
    """What the person reads: "Using GitHub"."""
    _, name, _ = parsed
    return "Using " + name
