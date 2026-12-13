"""Public progress for workspace model selection in replies and builds."""

CHOOSING = "Choosing the best model…"
SELECTED = "Aedrova Auto chose "


def is_auto(choice):
    return not choice or choice[1] == "auto"


def selection_result(choice, access):
    capabilities = getattr(access, "capabilities", {}) or {}
    label = capabilities.get("label") or access.model
    previous = capabilities.get("fallback_from")
    if is_auto(choice):
        reason = f" · {previous} unavailable" if previous else ""
        return SELECTED + label + reason
    prefix = f"{previous} is unavailable. " if previous else ""
    return prefix + "Using " + label
