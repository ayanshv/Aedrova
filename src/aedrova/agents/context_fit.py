"""Keep a long build inside the AI service's request limit.

Every step resends the whole conversation, and most of it is old tool output: a file listing,
a file read twice, the workspace evidence. When a request is too large, the oldest of it is
shortened first and the agent is told so, because it can always read a file again. The task,
the agent's instructions and its latest steps are kept.
"""

import json

LIMIT = "This request exceeds the beta model context limit."
OVERHEAD = 8192 + 2048  # what the service adds to a request before it measures it, and a margin
NOTE = "\n[Shortened to save room. Run the command or read the file again if you need it.]\n"
LEFT_OUT = {
    "type": "message",
    "role": "user",
    "content": [
        {
            "type": "input_text",
            "text": "[Aedrova left out the oldest steps of this run to save room. Their work is "
            "saved in the project, so look at the files instead of repeating it.]",
        }
    ],
}
KEEP = 3  # the latest tool results and calls, shortened only when nothing else is left
CALLS = {"function_call", "custom_tool_call", "local_shell_call"}
RESULTS = {"function_call_output", "custom_tool_call_output"}


def is_limit(message):
    return isinstance(message, str) and message.startswith(LIMIT)


def size(value):
    """The size the service measures: the parsed request, written back as plain JSON."""
    return len(json.dumps(value, sort_keys=True, separators=(",", ":")))


def short(text, room):
    if not isinstance(text, str) or len(text) <= room + len(NOTE):
        return text
    head = room * 2 // 3
    return text[:head] + NOTE + text[len(text) - (room - head) :]


def short_result(item, room):
    output = item.get("output")
    if isinstance(output, list):
        parts = []
        for part in output:
            if isinstance(part, dict) and "image_url" in part:
                part = {"type": "input_text", "text": "[Earlier screenshot left out.]"}
            elif isinstance(part, dict) and "text" in part:
                part = {**part, "text": short(part["text"], room)}
            parts.append(part)
        return {**item, "output": parts}
    return {**item, "output": short(output, room)}


def short_strings(value, room):
    if isinstance(value, str):
        return short(value, room)
    if isinstance(value, list):
        return [short_strings(part, room) for part in value]
    if isinstance(value, dict):
        return {key: short_strings(part, room) for key, part in value.items()}
    return value


def short_call(item, room):
    item = dict(item)
    if isinstance(item.get("input"), str):
        item["input"] = short(item["input"], room)
    if isinstance(item.get("arguments"), str):
        try:  # arguments have to stay valid JSON
            item["arguments"] = json.dumps(short_strings(json.loads(item["arguments"]), room))
        except ValueError:
            pass
    return item


def fit(body, budget):
    """A copy of the request no larger than `budget`, or as small as it can sensibly get."""
    history = body.get("input") if isinstance(body, dict) else None
    if not isinstance(history, list):
        return body
    items, total = list(history), size(body)

    def replace(index, item):
        nonlocal total
        saved = size(items[index]) - size(item)
        if saved > 0:
            items[index], total = item, total - saved

    def places(kinds):
        return [i for i, x in enumerate(items) if isinstance(x, dict) and x.get("type") in kinds]

    results, calls = places(RESULTS), places(CALLS)
    steps = [(i, short_result, 400) for i in results[:-KEEP]]
    steps += [(i, short_call, 400) for i in calls[:-KEEP]]
    for room in (12_000, 4_000, 1_000):
        steps += [(i, short_result, room) for i in results[-KEEP:]]
        steps += [(i, short_call, room) for i in calls[-KEEP:]]
    # Private reasoning about finished steps goes first: the steps themselves say what was done.
    latest = calls[-KEEP] if len(calls) >= KEEP else 0
    for index in places({"reasoning"}):
        if total <= budget or index >= latest - 1:
            break
        total -= size(items[index]) + 1
        items[index] = None
    for index, shorten, room in steps:
        if total <= budget:
            break
        replace(index, shorten(items[index], room))
    items = [item for item in items if item is not None]
    if total > budget:
        items = without_oldest_steps(items, total - budget)
    return {**body, "input": items}


def without_oldest_steps(items, excess):
    """Drop the oldest finished steps, each call with its own result, and say so once."""
    ids = [x.get("call_id") for x in items if isinstance(x, dict) and x.get("type") in CALLS]
    droppable = ids[:-KEEP]
    if not droppable:
        return items
    sizes = {}
    for item in items:
        if isinstance(item, dict) and item.get("type") in CALLS | RESULTS:
            key = item.get("call_id")
            sizes[key] = sizes.get(key, 0) + size(item) + 1
    gone, freed = set(), -size(LEFT_OUT) - 1
    for key in droppable:
        if freed >= excess:
            break
        gone.add(key)
        freed += sizes[key]
    last = max(i for i, x in enumerate(items) if isinstance(x, dict) and x.get("call_id") in gone)
    kept, noted = [], False
    for index, item in enumerate(items):
        kind = item.get("type") if isinstance(item, dict) else None
        dropped = kind in CALLS | RESULTS and item.get("call_id") in gone
        # A step's private reasoning means nothing without the step.
        if dropped or (kind == "reasoning" and index < last):
            if not noted:
                kept.append(LEFT_OUT)
                noted = True
            continue
        kept.append(item)
    return kept
