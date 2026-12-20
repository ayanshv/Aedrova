"""Bud-only public search and provider activity. No account or chat text in public queries."""

import re
import threading
from urllib.parse import urlsplit

import httpx
from PySide6.QtCore import QRunnable

from aedrova.desktop.bud_conversation import safe_url
from aedrova.desktop.builds import Signals
from aedrova.desktop.open_search import ENDPOINT, discover_web
from aedrova.desktop.search_reply import research_reply
from aedrova.security.credentials import credential_rules

PREFIX = "Research public sources · "
SITES = (
    ("GitHub", "https://api.github.com/search/repositories"),
    ("OpenAlex", "https://api.openalex.org/works"),
    ("Hacker News", "https://hn.algolia.com/api/v1/search_by_date"),
)


def public_topic(topic):
    return (
        0 < len(topic.strip()) <= 160
        and not credential_rules(topic.encode())
        and not re.search(r"(?i)https?://|@|[\r\n]|(?:password|secret|token)\s*[:=]", topic)
    )


def search_request(text):
    match = re.fullmatch(
        r"(?:hey[, ]+)?(?:(?:can|could|would) you |please )?"
        r"(?:search (?:the (?:web|internet) )?for|look up|find online)\s+(.+)",
        text.strip(),
        re.I,
    )
    return match[1].strip().rstrip("?") if match else None


def search(client, name, endpoint, topic):
    if name == "GitHub":
        params = {"q": topic, "sort": "stars", "per_page": 2}
    elif name == "OpenAlex":
        params = {"search": topic, "per_page": 2, "select": "id,title,publication_date"}
    else:
        params = {"query": topic, "tags": "story", "hitsPerPage": 2}
    with client.stream("GET", endpoint, params=params) as response:
        response.raise_for_status()
        import json

        raw = bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw) > 1_000_000:
                raise ValueError("Response too large")
        data = json.loads(raw)
    if name == "GitHub":
        return [
            (r["full_name"], r["created_at"], "https://github.com/" + r["full_name"])
            for r in data["items"][:2]
            if re.fullmatch(r"[\w.-]+/[\w.-]+", r["full_name"], re.ASCII)
        ]
    if name == "OpenAlex":
        return [
            (r["title"], r["publication_date"], r["id"])
            for r in data["results"][:2]
            if re.fullmatch(r"https://openalex.org/W\d+", r["id"])
        ]
    return [
        (
            r["title"],
            r["created_at"],
            "https://news.ycombinator.com/item?id=" + str(int(r["objectID"])),
        )
        for r in data["hits"][:2]
    ]


def finding(title, date, url):
    if not title or not safe_url(url) or credential_rules(str(title).encode()):
        return ""
    title = re.sub(r"[^\w .,!?+:/’'–-]", " ", str(title))[:115].strip()
    day = str(date)[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        day = "Undated"
    return f"- [{title}]({url}) · {day}" if title else ""


class PublicSearch(QRunnable):
    def __init__(self, topic, mode="general"):
        super().__init__()
        self.signals = Signals()
        self.cancelled = threading.Event()
        self.runner = self
        self.topic = topic
        self.mode = mode

    def cancel(self):
        self.cancelled.set()

    def run(self):
        sections = []
        result = {"error": True, "text": "Public search unavailable. Retry or change the topic."}
        try:
            if not public_topic(self.topic):
                return
            self.signals.started_reading.emit()
            with httpx.Client(timeout=7, follow_redirects=False, trust_env=False) as client:
                event = dict(id=ENDPOINT, name="Web search")
                self.signals.live.emit(dict(event, status="Searching"))
                try:
                    rows = discover_web(client, self.topic)
                    links = [
                        (label, url, "")
                        for title, url in rows
                        if safe_url(url)
                        and not credential_rules(title.encode())
                        and (label := re.sub(r"[^\w .,!?+:/’'–-]", " ", title).strip())
                    ]
                except (httpx.HTTPError, ValueError):
                    links = []
                if self.cancelled.is_set():
                    return
                self.signals.live.emit(dict(event, status="Completed" if links else "Unavailable"))
                if links:
                    result = {"text": research_reply(self.topic, links)}
                    self.signals.reply.emit(result["text"])
                    return
                primary = {
                    "designer": "GitHub",
                    "engineering": "GitHub",
                    "acquisition": "Hacker News",
                    "fundraising": "Hacker News",
                    "product": "Hacker News",
                    "research": "OpenAlex",
                }.get(self.mode)
                for name, endpoint in sorted(SITES, key=lambda pair: pair[0] != primary):
                    if self.cancelled.is_set():
                        return
                    event = dict(id=endpoint, name=name + " · " + urlsplit(endpoint).hostname)
                    self.signals.live.emit(dict(event, status="Searching"))
                    try:
                        rows = search(client, name, endpoint, self.topic)
                        links = [link for row in rows if (link := finding(*row))]
                    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                        self.signals.live.emit(dict(event, status="Unavailable"))
                        continue
                    if self.cancelled.is_set():
                        return
                    self.signals.live.emit(dict(event, status="Completed"))
                    sections.append(
                        "**" + name + "**\n" + ("\n".join(links) or "No public results.")
                    )
                    result = {"text": "\n\n".join(sections)}
                    self.signals.reply.emit(result["text"])
        finally:
            self.signals.finished.emit(result)


class WebStream:
    """Adapt managed streaming observations without handing raw events to the GUI."""

    def __init__(self, reply, live):
        self.reply = reply
        self.live = live
        self.seen = set()

    def __call__(self, text):
        self.reply(text)

    def observe_web(self, event):
        kind = event.get("type")
        item = event.get("item") or {}
        if not isinstance(item, dict):
            return
        if kind in (
            "response.web_search_call.in_progress",
            "response.web_search_call.searching",
            "response.web_search_call.completed",
        ):
            ident = event.get("item_id") or "search"
            if isinstance(ident, str):
                self.live(
                    dict(
                        id=ident,
                        name="Web search",
                        status="Completed" if kind.endswith("completed") else "Searching",
                    )
                )
        if kind == "response.output_text.annotation.added":
            self.reference(event.get("annotation"), "Cited")
        if kind == "response.output_item.done" and item.get("type") == "web_search_call":
            action = item.get("action") or {}
            if isinstance(action, dict) and action.get("type") == "open_page":
                self.reference(
                    action, "Opened" if item.get("status") == "completed" else "Unavailable"
                )
        if kind == "response.completed":
            for output in (event.get("response") or {}).get("output", []) or []:
                if isinstance(output, dict):
                    for part in output.get("content") or []:
                        if isinstance(part, dict):
                            for citation in part.get("annotations") or []:
                                self.reference(citation, "Cited")

    def reference(self, data, status):
        if not isinstance(data, dict):
            return
        url = safe_url(data.get("url"))
        if not url or url in self.seen or len(self.seen) >= 24:
            return
        self.seen.add(url)
        title = " ".join(str(data.get("title") or "").split())[:90]
        self.live(
            dict(
                id=url,
                url=url,
                name=urlsplit(url).hostname,
                status=status,
                title="" if credential_rules(title.encode()) else title,
            )
        )
