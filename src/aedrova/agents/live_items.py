"""Bounded public app-server item snapshots. Never consume reasoning events."""

import logging
import time

from aedrova.security.credentials import credential_rules


class LiveItems:
    def __init__(self, publish):
        self.publish = publish
        self.started = time.monotonic()
        self.tools = {}
        self.last_tool = None
        self.first_text = True
        self.hidden = set()
        self.finished = set()
        self.buffers = {}
        self.kinds = {}  # items whose latest text has not been shown yet
        self.next_emit = {}

    def accept(self, method, params):
        item = params.get("item") or {}
        key = item.get("id") or params.get("itemId")
        if not key:
            return True
        if key in self.finished:
            return False
        now = time.monotonic()
        log = logging.getLogger(__name__)
        if method == "item/started" and item.get("type") in {
            "commandExecution",
            "fileChange",
            "mcpToolCall",
            "webSearch",
        }:
            if key in self.tools:
                return False
            self.tools[key] = now
            if "workspace-context.jsonl" in str(item.get("command", "")):
                self.hidden.add(key)
            log.debug(
                "Tool start %.3fs, gap %.3fs",
                now - self.started,
                now - (self.last_tool or self.started),
            )
            self.last_tool = now
        if method == "item/completed":
            if key in self.tools:
                log.debug("Tool duration %.3fs", now - self.tools.pop(key))
            self.finished.add(key)
            if key in self.buffers:
                text, kind = self.buffers.pop(key), self.kinds.pop(key, None)
                if kind and not "AEDROVA_".startswith(text.strip()):
                    self.publish((kind, key, text[-4000:]))  # the last words, held back until now
                self.publish(("end", key, ""))
                self.next_emit.pop(key, None)
            return True
        kind = {
            "item/agentMessage/delta": "message",
            "item/commandExecution/outputDelta": "terminal",
        }.get(method)
        if not kind or not self.publish or key in self.hidden:
            return True
        delta = params.get("delta")
        if not isinstance(delta, str) or not delta:
            return False
        text = self.buffers.get(key, "") + delta
        if len(text) > 32000 or "AEDROVA_" in text or credential_rules(text.encode()):
            self.hidden.add(key)
            self.buffers.pop(key, None)
            self.publish(("end", key, ""))
            return False
        self.buffers[key] = text
        if kind == "message" and self.first_text:
            self.first_text = False
            log.debug("First build text delta %.3fs", now - self.started)
        if now >= self.next_emit.get(key, 0) and not "AEDROVA_".startswith(text.strip()):
            self.publish((kind, key, text[-4000:]))
            self.next_emit[key] = now + 0.05
            self.kinds.pop(key, None)
        else:
            self.kinds[key] = kind
        return True
