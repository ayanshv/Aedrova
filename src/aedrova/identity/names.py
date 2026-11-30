"""One shared name list per workspace for the main agent and Buds.

The database enforces the same rule; this says which name is taken before anything is sent.
"""


def name_key(name):
    """Capitals and extra spaces do not make a different name."""
    return " ".join(str(name or "").split()).casefold()


def name_problem(snapshot, workspace, name, *, kind="bud", own_id=None, previous=None):
    """Why this name cannot be saved, or "" when it can."""
    key = name_key(name)
    if not key or (previous is not None and key == name_key(previous)):
        return ""
    if kind == "bud" and key in {"aedrova", "channel", "everyone"}:
        return "That name is reserved. Choose another name."
    holder = ""
    if kind != "agent" and any(
        row["workspace_id"] == workspace and name_key(row.get("nickname")) == key
        for row in snapshot.get("agent_preferences", [])
    ):
        holder = "the main agent"
    elif any(
        row["workspace_id"] == workspace
        and row.get("id") != own_id
        and name_key(row.get("name")) == key
        for row in snapshot.get("dots", [])
    ):
        holder = "a Bud"
    if not holder:
        return ""
    shown = " ".join(str(name).split())
    return f"“{shown}” is already used by {holder} in this workspace. Choose another name."
