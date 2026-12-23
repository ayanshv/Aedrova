"""A reply may open with one standalone reaction to its parent message."""

REACTIONS = ("❤️", "👍", "👌", "🙌", "🎉", "😂", "🔥", "👏", "🙏", "💡")
PROMPT = (
    "\nOccasionally, when a reaction adds warmth, you may react to the latest user message. "
    "Put exactly one of these emoji alone on the first line, followed by your normal reply "
    "on the next line: "
    + " ".join(REACTIONS)
    + ". Most replies should have no reaction. Never use a reaction to imply approval, "
    "successful work, consent or a tool result."
)


def split_reaction(text):
    first, _, rest = text.partition("\n")
    if first.strip() in REACTIONS and rest.strip():
        return first.strip(), rest.lstrip("\r\n")
    return None, text


def timeline(rows):
    """Project saved replies without mutating the conversation or guessing a parent."""
    parents = {r["id"] for r in rows if r.get("id") and r["role"] == "user"}
    badges = {}
    output = []
    for row in rows:
        parent = row.get("reply_to")
        if row["role"] == "assistant" and parent in parents:
            emoji, body = split_reaction(row["body"])
            if emoji:
                badges[parent] = emoji
                row = dict(row, body=body)
        output.append(row)
    return [
        dict(row, reaction=badges[row["id"]]) if row.get("id") in badges else row for row in output
    ]
