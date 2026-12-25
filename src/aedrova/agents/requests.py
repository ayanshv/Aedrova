"""What a build was asked for, who asked, and what was actually seen to work.

The agent writes the list, but Aedrova decides what to believe. A quote is shown only when
those words are in the message it points at, and a result counts as checked only when Aedrova
itself saw that check pass on the files as they now stand.
"""

import json
import re

from aedrova.agents.checks import _inner, kind, observed_exit
from aedrova.security.credentials import credential_rules

ASK = "AEDROVA_REQUESTS "
TELL = "AEDROVA_RESULTS "
MOST = 12
TITLE, QUOTE, NOTE = 90, 200, 140
EMPTY = {
    "title": "",
    "quote": "",
    "from": "agent",  # team, you or agent
    "person": "",
    "person_id": "",
    "where": "",
    "channel_id": "",
    "message_id": "",
    "state": "waiting",  # waiting, checked, unchecked or missing
    "note": "",
}

PLAN_BRIEF = (
    "\nAfter the whole plan, add one more line that Aedrova reads and the person never sees: "
    + ASK
    + 'followed by a JSON list on that same line, for example [{"title":"A button exports the '
    'table","source":"message:<id>","quote":"Can we get a CSV button?"}]. List what the finished '
    f"work must do, at most {MOST} items, most important first. Each title is a plain result a "
    "teammate can check, under 10 words, not a step or a file name. source is the exact id of "
    'the evidence that asked for it, "request" when the person asked for it in this request, or '
    '"" when nobody asked and you chose it. quote copies the few words that asked for it, exactly '
    "as written and never reworded; leave it out when nobody asked.\n"
)


def result_brief(rows):
    if not rows:
        return ""
    listed = "\n".join(f"{n}. {row['title']}" for n, row in enumerate(rows, 1))
    return (
        "\nThe person will see these results listed, each with whether it was done:\n"
        + listed
        + "\nAfter your whole report, add one more line that Aedrova reads and the person never "
        "sees: "
        + TELL
        + 'followed by a JSON list on that same line, for example [{"n":1,"state":"done","check":'
        '"pytest tests/test_export.py"},{"n":2,"state":"not_done","note":"Needs a finance '
        'account."}]. Give every number once. state is done or not_done. check is the exact '
        "command you ran that shows it works; leave it out when no command shows it. Aedrova "
        "compares it with the checks it saw run. note is one short plain sentence, only when "
        "something is not done or could not be checked.\n"
    )


def take(text, marker):
    """(the text without its hidden line, what that line said or None when it was unreadable)."""
    text = str(text or "")
    found = re.search(rf"(?m)^[ \t]*{re.escape(marker.strip())}\b[ \t]*", text)
    if not found:
        return text, None
    before, after = text[: found.start()], text[found.end() :]
    try:
        value, end = json.JSONDecoder().raw_decode(after)
        after = after[end:]
    except ValueError:
        value, after = None, after.partition("\n")[2]
    fence = re.search(r"```\w*[ \t]*\n[ \t]*$", before)
    if fence and after.lstrip().startswith("```"):
        before, after = before[: fence.start()], after.lstrip()[3:]
    after = after.strip()
    return before.rstrip() + ("\n\n" + after if after else ""), value


def _plain(value, limit):
    text = " ".join(value.split()) if isinstance(value, str) else ""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _said(quote, body):
    """The quote, only when those words are really there."""
    quote = " ".join(quote.split()).strip("\"“”'") if isinstance(quote, str) else ""

    def same(text):
        text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
        return " ".join(text.split()).casefold()

    if len(quote) < 3 or same(quote) not in same(body):
        return ""
    return _plain(quote, QUOTE)


def _sources(context):
    """Every citable source in this run's evidence, with who said it and where."""
    from aedrova.agents.retrieval import ContextIndex

    records = [json.loads(line) for line in context.text.splitlines() if line]
    messages, slack, meetings, memory = {}, {}, {}, {}
    for record in records:
        if isinstance(record.get("message"), dict):
            messages[record["message"]["id"]] = record["message"]
        elif "imported_slack_message" in record:
            slack[record["imported_slack_message"]["citation"]] = record["imported_slack_message"]
        elif "meeting_text" in record:
            meetings["meeting:" + record["meeting_text"]["id"]] = record["meeting_text"]
        elif "product_memory_snapshot" in record:
            for item in record["product_memory_snapshot"].get("items", []):
                memory["memory:" + item["id"]] = item
    index = ContextIndex(context)
    try:
        found = {}
        for source in index.sources:
            entry = {"body": source.body, "where": source.channel, "from": "team"}
            if source.citation.startswith("message:") and source.message_id in messages:
                message = messages[source.message_id]
                entry.update(
                    where="#" + source.channel,
                    person_id=message.get("sender_id") or "",
                    channel_id=message["channel_id"],
                    message_id=message["id"],
                )
            elif source.citation in slack:
                entry.update(person=slack[source.citation].get("author") or "")
            elif source.citation in meetings:
                meeting = meetings[source.citation]
                entry.update(
                    where="a meeting in #" + source.channel,
                    person_id=meeting.get("speaker_id") or "",
                    channel_id=meeting["channel_id"],
                )
            elif source.citation in memory:
                entry.update(
                    where="an agreed decision in #" + source.channel
                    if source.decision == "memory_approved"
                    else "a team note in #" + source.channel,
                    channel_id=memory[source.citation]["channel_id"],
                )
            found[source.citation] = entry
        return found
    finally:
        index.close()


def planned(context, task, payload):
    """The checked list for this plan. Anything malformed is left out, never guessed at."""
    if not isinstance(payload, list):
        return []
    rows, sources = [], None
    for item in payload:
        title = _plain(item.get("title"), TITLE) if isinstance(item, dict) else ""
        if not title or credential_rules(title.encode()):
            continue
        row = {**EMPTY, "title": title}
        cited = str(item.get("source") or "").strip("[]() ")
        if cited == "request":
            row.update({"from": "you", "quote": _said(item.get("quote"), task)})
        elif cited:
            sources = _sources(context) if sources is None else sources
            entry = dict(sources.get(cited, {}))
            body = entry.pop("body", "")
            row.update(entry, quote=_said(item.get("quote"), body))
        if credential_rules(row["quote"].encode()):
            row["quote"] = ""
        rows.append(row)
        if len(rows) == MOST:
            break
    return rows


def _command(text):
    text = _inner(str(text or "")).strip()
    return " ".join(re.sub(r"^cd [^;&|\n]+ &&\s*", "", text).split())


def judged(rows, payload, records, files):
    """Each row with what is known about it. `files` is the project's fingerprint right now."""
    claims = {}
    for item in payload if isinstance(payload, list) else ():
        if isinstance(item, dict) and type(item.get("n")) is int:
            claims[item["n"]] = item
    seen = {}
    for item in records or ():
        if kind(item.get("command")):
            seen[_command(item["command"])] = item  # the last run is the one that counts
    out = []
    for number, row in enumerate(rows, 1):
        claim = claims.get(number)
        note = _plain((claim or {}).get("note"), NOTE)
        if credential_rules(note.encode()):
            note = ""
        if claim is None:
            state, note = "unchecked", "The agent didn’t say whether this is done."
        elif claim.get("state") != "done":
            state = "missing"
        else:
            command = _command(claim.get("check"))
            check = seen.get(command)
            state = "unchecked"
            if check is None:
                note = note or "The agent says it’s done, but no check shows it."
            elif observed_exit(check) != 0:
                note = f"{command} failed." if observed_exit(check) else f"{command} didn’t finish."
            elif not files or check.get("project_fingerprint") != files:
                note = f"Files changed after {command} passed."
            else:
                state, note = "checked", f"{command} passed."
        out.append({**row, "state": state, "note": _plain(note, NOTE)})
    return out


def keepable(rows):
    """The list as it may be saved: words from a place whose access can't be re-checked go."""
    return [
        row
        if row["channel_id"] or row["from"] != "team"
        else {**row, "quote": "", "person": "", "person_id": ""}
        for row in rows
    ]


def visible(rows, channels):
    """A saved list as this person may see it now."""
    return [
        row
        if not row["channel_id"] or row["channel_id"] in channels
        else {**EMPTY, "title": row["title"], "from": "hidden", "state": row["state"]}
        for row in rows
    ]
