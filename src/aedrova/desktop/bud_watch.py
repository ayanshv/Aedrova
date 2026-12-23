"""Private watches requested in a personal DM."""

import re
from uuid import uuid4

RATES = {
    "every 5 minutes": 5,
    "every five minutes": 5,
    "every fifteen minutes": 15,
    "every 6 hours": 360,
    "every 15 minutes": 15,
    "hourly": 60,
    "every hour": 60,
    "every six hours": 360,
    "daily": 1440,
    "every day": 1440,
    "weekly": 10080,
    "every week": 10080,
}
START = re.compile(
    r"^(?:(?:hey[, ]+)?(?:can you |could you |please |would you )?)(?:monitor|track"
    r"|watch|keep tabs on|keep an eye (?:on|out for)"
    r"|keep (?:a |an )?lookout for|keep checking|notify me (?:when|about)"
    r"|let me know (?:when|whenever|if)|alert me (?:when|about))\s+(.+)",
    re.I,
)


def plan(text):
    text = " ".join(text.split()).rstrip("?.!")
    if re.search(r"\b(?:do not|don’t|don't|stop|never) (?:watch|track|monitor|keep)", text, re.I):
        return None
    follow = re.search(
        r"(?:[.!] | and )(keep (?:an eye (?:on|out for)|(?:an? )?lookout for) .+)$", text, re.I
    )
    if follow and re.match(r"^(find|look for|search for) ", text, re.I):
        text = follow[1]
    text = re.sub(
        r"^(?:can you |could you |please )(?=find |look for |check |search for )",
        "",
        text,
        flags=re.I,
    )
    leading = re.match(r"^(" + "|".join(RATES) + r"),? (.+)$", text, re.I)
    if leading:
        text = leading[2] + " " + leading[1]
    rate = re.search(r"\s+(" + "|".join(RATES) + r")$", text, re.I)
    topic = text[: rate.start()] if rate else text
    request = START.fullmatch(topic)
    if request:
        topic = request[1]
    elif rate and re.match(r"^(?:find|check|look for|search for) ", topic, re.I):
        topic = re.sub(r"^(?:find|check|look for|search for) ", "", topic, flags=re.I)
    else:
        return None
    source = "Public web"
    if "://" in topic:
        link = re.fullmatch(
            r"(?:.*?\s)?(https://\S+)(?: for (?:updates|changes|price changes))?", topic, re.I
        )
        if link and topic.count("://") == 1:
            topic = link[1]
        if not re.fullmatch(
            r"https://(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,63}(?:/[a-zA-Z0-9._~/%+-]*)?", topic
        ):
            return "Send me just the public HTTPS link, without any query parameters."
        source = "Public page"
    else:
        from aedrova.desktop.bud_web import public_topic

        if not public_topic(topic):
            return "Give me a short public topic without contact details or credentials."
    if len(topic) > 180 or re.search(r"\bevery\s+\d+", topic, re.I):
        return "Can you give me a shorter topic and a schedule like hourly or daily?"
    return dict(
        source=source, p_body=topic, minutes=RATES[rate[1].lower()] if rate else 1440, shared=False
    )


def public_destinations(topic):
    import httpx

    from aedrova.desktop.bud_conversation import safe_url
    from aedrova.desktop.open_search import discover_web

    try:
        with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
            return [[title, url] for title, url in discover_web(client, topic) if safe_url(url)]
    except (ValueError, httpx.HTTPError):
        return []


def handle(chat, question):
    text = question["body"]
    data = plan(text)
    if text.lower().strip(".! ") in (
        "what are you watching",
        "what are you watching?",
        "list my watches",
        "show my watches",
    ):
        data = {"list": True}
    if not data:
        return False

    chat.last_user.receipt.setText("Read")

    def reply(body):
        chat.thinking.hide()
        chat.activity.finish("Ended")
        chat.unsaved_reply = dict(
            p_id=str(uuid4()),
            p_body=body,
            p_reply_to=question["id"],
            p_bud=chat.bud["id"],
            specialist=chat.turn_mode,
        )
        chat.save_answer(chat.unsaved_reply)

    if "research" not in chat.bud["skills"]:
        reply("Turn on Research in My Bud → Skills first, then ask me again.")
    elif isinstance(data, dict) and data.get("list"):

        def watches():
            activity = chat.service.rpc(
                "personal_work",
                dict(
                    p_workspace=chat.workspace, p_bud=chat.bud["id"], p_action="activity", p_data={}
                ),
            )
            lines = []
            for item in activity["missions"]:
                if item["mine"] and not item["shared"]:
                    schedule = next(
                        (label for label, n in RATES.items() if n == item.get("minutes")),
                        "scheduled",
                    )
                    lines.append(
                        f"• {item['objective']} · {schedule if item['enabled'] else 'paused'}"
                    )
            return (
                "Here’s what I’m keeping an eye on for you.\n" + "\n".join(lines)
                if lines
                else "I don’t have any private watches yet."
            )

        chat.request(watches, reply)
    elif isinstance(data, str):
        reply(data)
    else:
        topic = data["p_body"]
        frequency = next(key for key, value in RATES.items() if value == data["minutes"])

        def create():
            def rpc(action, params):
                return chat.service.rpc(
                    "personal_work",
                    dict(
                        p_workspace=chat.workspace,
                        p_bud=chat.bud["id"],
                        p_action=action,
                        p_data=params,
                    ),
                )

            def matching(result):
                return next(
                    (
                        m
                        for m in result["missions"]
                        if m["mine"]
                        and not m["shared"]
                        and m["source"] == data["source"]
                        and m["objective"] == topic
                    ),
                    None,
                )

            existing = matching(rpc("activity", {}))
            if existing:
                if not existing["enabled"]:
                    return "That watch is paused. You can resume it in Missions."
                if existing["minutes"] != data["minutes"]:
                    result = rpc("reschedule", dict(p_id=existing["id"], minutes=data["minutes"]))
                    existing = matching(result)
            else:
                if data["source"] == "Public web":
                    data["destinations"] = public_destinations(topic)
                existing = matching(rpc("create", dict(data, specialist=chat.turn_mode)))
            if not existing or not existing["enabled"] or existing["minutes"] != data["minutes"]:
                return "I couldn’t confirm that watch. Check Missions before trying again."
            if data["source"] == "Public web" and re.search(
                r"\b(accelerators?|incubators?|programs?|fellowships?)\b", topic, re.I
            ):
                return (
                    f"I’ll check {frequency}. If I spot a new program, "
                    "I’ll drop the link here."
                )
            what = "that page" if data["source"] == "Public page" else "the web"
            return f"I’ll check {what} {frequency} and message you here when something changes."

        chat.request(create, reply)
    return True
