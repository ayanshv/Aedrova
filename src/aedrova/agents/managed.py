"""Short-lived build credentials. Shared model-provider keys never reach this module."""

import json
import os
import re
import sys
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from aedrova.agents import open_runs


def validate_origin(value):
    parsed = urlparse(value)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (parsed.scheme != "https" and not (local and parsed.scheme == "http")) or (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("Managed access requires a secure Aedrova server address.")
    return value.rstrip("/")


def application_origin():
    path = Path(__file__).parents[1] / "desktop/assets/public-config.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    bundled = config.get("managed_origin", "")
    value = (
        bundled if getattr(sys, "frozen", False) else os.getenv("AEDROVA_MANAGED_ORIGIN", bundled)
    )
    return validate_origin(value) if value else ""


def connector_origin():
    """Independent Bud endpoint; AI and meeting traffic retain their existing origin."""
    path = Path(__file__).parents[1] / "desktop/assets/public-config.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    value = config.get("connector_origin", "")
    if not getattr(sys, "frozen", False):
        value = os.getenv("AEDROVA_CONNECTOR_ORIGIN", value)
    return validate_origin(value) if value else application_origin()


def ai_access_mode():
    """Build authentication is an explicit product mode, independent of meetings.

    Missing modes in older server-connected builds stay included (fail closed).
    Frozen apps ignore environment overrides so gateway failures never fall back.
    """
    path = Path(__file__).parents[1] / "desktop/assets/public-config.json"
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    mode = config.get("ai_access_mode", "included" if application_origin() else "local")
    if not getattr(sys, "frozen", False):
        mode = os.getenv("AEDROVA_AI_ACCESS_MODE", mode)
    if mode not in {"included", "local"}:
        raise ValueError("Invalid AI access mode. Rebuild with local or included access.")
    return mode


def application_ai_origin():
    if ai_access_mode() == "local":
        return ""
    origin = application_origin()
    if not origin:
        raise ValueError("Included AI needs the configured Aedrova service. Contact the owner.")
    return origin


@dataclass(frozen=True)
class BuildAccess:
    id: str
    provider: str
    model: str
    base_url: str
    token: str = field(repr=False)
    limits: dict = field(default_factory=dict)
    capabilities: dict = field(default_factory=dict)


SLOT_WAIT_SECONDS = 90.0  # how long a request waits for the workspace's busy slot
SLOT_POLL_SECONDS = 3.0  # the longest pause between checks
# A slot is usually busy only while the previous reply gives its run back, which takes one
# request. Check again soon, then back off to SLOT_POLL_SECONDS.
SLOT_FIRST_POLLS = (0.25, 0.5, 1.0, 2.0)

_REAL_CLIENT = httpx.Client
_shared = {}
_shared_lock = threading.Lock()


def _client(timeout):
    """One pooled connection per process for the real transport, so each request to the
    service skips a fresh TCP and TLS handshake. Tests that swap the client class get theirs.
    httpx.Client is safe to share between threads."""
    if httpx.Client is not _REAL_CLIENT:
        return httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False)
    with _shared_lock:
        client = _shared.get("client")
        if client is None or client.is_closed:
            client = _shared["client"] = httpx.Client(
                follow_redirects=False,
                trust_env=False,
                limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=60),
            )
    return nullcontext(client)


CLOSE_RETRY_SECONDS = 1.5
BUSY_SLOT = "Another AI request in this workspace is still finishing."


class ServiceRefused(RuntimeError):
    """The service answered with a status other than 200; `status` says which."""

    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


class ManagedClient:
    def __init__(self, origin, access_token):
        self.origin = validate_origin(origin)
        self._access_token = access_token
        self._run_id = ""

    def request(self, path, body=None, *, timeout=20, method=None):
        """GET without a body, POST with one, unless `method` (PATCH or DELETE) says otherwise."""
        try:
            with _client(timeout) as client:
                response = client.request(
                    method or ("GET" if body is None else "POST"),
                    self.origin + path,
                    headers={"Authorization": "Bearer " + self._access_token},
                    json=body,
                    timeout=timeout,
                )
            data = response.json()
        except httpx.TimeoutException as exc:
            raise RuntimeError(
                "Aedrova’s AI service is taking longer to wake up. Please retry in a moment. "
                "No local provider fallback was started."
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise RuntimeError(
                "Could not reach Aedrova’s included AI service. No local provider "
                "fallback was started. Check your connection and retry."
            ) from exc
        if response.status_code != 200:
            message = data.get("error") if isinstance(data, dict) else None
            if isinstance(message, str) and self._access_token not in message:
                if message == "Choose a plan on the website before using included AI.":
                    raise ServiceRefused(
                        "This Space’s included AI is not active yet. Its owner or admin can open "
                        "Settings → Your team’s plan & AI access → Activate included AI, "
                        "then retry.",
                        response.status_code,
                    )
                if message == "This workspace is at its concurrent build limit.":
                    raise ServiceRefused(
                        "Another AI request in this workspace is still finishing. "
                        "Wait a moment and ask again.",
                        response.status_code,
                    )
                if message == "Included AI access is not configured yet.":
                    raise ServiceRefused(
                        "Your team’s AI service hasn’t been enabled yet. "
                        "Ask your workspace owner to finish AI setup. Your chats still work.",
                        response.status_code,
                    )
                raise ServiceRefused(message[:350], response.status_code)
            raise ServiceRefused(
                "Aedrova could not authorize this workspace’s included AI.", response.status_code
            )
        return data

    def balance(self, workspace):
        from urllib.parse import quote

        return self.request("/api/balance/" + quote(workspace, safe=""))

    def activate_free(self, workspace):
        """Explicit owner action; the service enforces eligibility and all budgets."""
        from urllib.parse import quote

        return self.request("/api/free/" + quote(workspace, safe=""), {})

    def request_run(self, body, cancelled=None):
        """Start a run, waiting quietly while the workspace's slot or the service is busy."""
        deadline = time.monotonic() + SLOT_WAIT_SECONDS
        pauses = list(SLOT_FIRST_POLLS)
        reclaimed = False
        while True:
            try:
                return self.request("/api/runs", body, timeout=90)
            except ServiceRefused as refused:
                waiting = str(refused).startswith(BUSY_SLOT) or refused.status >= 500
                if not reclaimed and str(refused).startswith(BUSY_SLOT):
                    reclaimed = True
                    if self.close_abandoned():
                        continue
                if not waiting or time.monotonic() >= deadline:
                    raise
            if cancelled is not None and cancelled.is_set():
                raise ServiceRefused("The request was stopped.", 499)
            time.sleep(min(pauses.pop(0), SLOT_POLL_SECONDS) if pauses else SLOT_POLL_SECONDS)

    def models(self, workspace):
        data = self.request("/api/ai/models/" + quote(workspace, safe=""))
        return data if isinstance(data, dict) else {}

    def begin(
        self,
        workspace,
        provider,
        request_id,
        cancelled=None,
        *,
        workflow="reply",
        model=None,
        task_kind="general",
        effort=None,
    ):
        body = {
            "workspace": workspace,
            "provider": provider,
            "request_id": request_id,
            **({"effort": effort} if effort else {}),
            **({"workflow": workflow} if workflow != "reply" else {}),
            **(
                {"model": model or "auto", "task_kind": task_kind}
                if model or task_kind != "general"
                else {}
            ),
        }
        try:
            result = self.request_run(body, cancelled)
        except ServiceRefused as refused:
            # A service from before "context" existed refuses the field: ask the way it knows.
            if task_kind != "context" or refused.status not in (400, 422):
                raise
            result = self.request_run({**body, "task_kind": "research"}, cancelled)
        effective_provider = (
            result.get("provider", provider) if isinstance(result, dict) else provider
        )
        if effective_provider not in ("codex", "claude_code") or (
            effective_provider != provider and model not in (None, "auto")
        ):
            raise RuntimeError("Included AI returned an unexpected provider.")
        suffix = "/gateway/" + effective_provider + ("/v1" if effective_provider == "codex" else "")
        if (
            not isinstance(result, dict)
            or result.get("base_url") != self.origin + suffix
            or not re.fullmatch(r"[A-Za-z0-9._:-]{1,100}", str(result.get("model", "")))
            or not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", str(result.get("id", "")))
            or not re.fullmatch(r"[A-Za-z0-9_-]{32,150}", str(result.get("token", "")))
        ):
            raise RuntimeError(
                "Included AI returned invalid build access. No provider was started."
            )
        self._run_id = result["id"]
        open_runs.remember(self.origin, self._run_id)
        if model not in (None, "auto", result["model"]):
            raise RuntimeError("The service returned a different model. No provider was started.")
        limits = result.get("limits", {})
        if not isinstance(limits, dict) or any(
            type(v) is not int or not 0 < v <= 1_000_000_000 for v in limits.values()
        ):
            raise RuntimeError("Included AI returned invalid execution limits.")
        capabilities = result.get("model_capabilities", {})
        if not isinstance(capabilities, dict):
            raise RuntimeError("Included AI returned invalid model capabilities.")
        return BuildAccess(
            result["id"],
            effective_provider,
            result["model"],
            result["base_url"],
            result["token"],
            limits,
            capabilities,
        )

    def close_abandoned(self):
        """Close runs a quit or crashed app left open here. True when any slot came free."""
        freed = False
        for run_id in open_runs.abandoned(self.origin):
            try:
                self.request("/api/runs/" + run_id + "/close", {})
                freed = True
            except ServiceRefused:
                pass  # not this account's, or already gone
            except RuntimeError:
                continue  # unreachable: try again next time
            open_runs.forget(run_id)
        return freed

    def close(self):
        """Give the workspace's slot back; a slot left open blocks the next request."""
        try:
            if self._run_id:
                for attempt in range(3):
                    try:
                        self.request("/api/runs/" + self._run_id + "/close", {})
                        break
                    except RuntimeError:
                        if attempt == 2:
                            raise
                        time.sleep(CLOSE_RETRY_SECONDS)
                open_runs.forget(self._run_id)
        finally:
            self._run_id = ""
            self._access_token = ""
