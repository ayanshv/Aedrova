"""User-token-only access. The desktop can opt in to secure refresh-token storage."""

import base64
import hashlib
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import local
from urllib.parse import urlparse

import httpx
from supabase_auth.errors import AuthApiError, AuthRetryableError, AuthSessionMissingError

from supabase import ClientOptions, create_client

# The production project answers on its own address and on its custom domain.
PRODUCTION_SUPABASE_HOSTS = {"cpelagtufyocepnqcqqd.supabase.co", "auth.aedrova.com"}


class ReadInterrupted(Exception):
    """A read-only background batch yielded to queued interactive work."""


@dataclass(frozen=True)
class Connection:
    url: str
    public_key: str = field(repr=False)

    def __post_init__(self):
        parsed = urlparse(self.url)
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (parsed.scheme != "https" and not (local and parsed.scheme == "http")) or (
            not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
        ):
            raise ValueError("Use the HTTPS project URL, or a localhost development URL.")
        key = self.public_key
        if re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]{10,}", key):
            return
        try:
            payload = key.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
            if claims.get("role") == "anon":
                return
        except (ValueError, IndexError, UnicodeDecodeError, AttributeError):
            pass
        raise ValueError(
            "Use a publishable or legacy anon key. Secret/service-role keys are forbidden."
        )

    @classmethod
    def from_environment(cls):
        url, key = os.getenv("AEDROVA_SUPABASE_URL"), os.getenv("AEDROVA_SUPABASE_PUBLISHABLE_KEY")
        if bool(url) != bool(key):
            raise ValueError("Both public connection settings are required.")
        return cls(url.rstrip("/"), key) if url and key else None

    @classmethod
    def from_bundle(cls):
        path = Path(__file__).parents[1] / "desktop" / "assets" / "public-config.json"
        if not path.exists():
            return None
        config = json.loads(path.read_text(encoding="utf-8"))
        return cls(config["supabase_url"], config["supabase_publishable_key"])

    @classmethod
    def for_application(cls):

        if getattr(sys, "frozen", False):
            return cls.from_bundle()
        return cls.from_environment() or cls.from_bundle()


class IdentityService:
    def __init__(self, connection, *, client=None, meeting_context_enabled=None):
        self.connection = connection
        self._read_state = local()
        if meeting_context_enabled is None:
            path = Path(__file__).parents[1] / "desktop/assets/public-config.json"
            configuration = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            meeting_context_enabled = configuration.get("meeting_context_enabled", False)

            if (
                not getattr(sys, "frozen", False)
                and os.getenv("AEDROVA_DEPLOYMENT_ENVIRONMENT") == "staging"
                and urlparse(connection.url).hostname not in PRODUCTION_SUPABASE_HOSTS
            ):
                meeting_context_enabled = os.getenv("AEDROVA_MEETING_CONTEXT_ENABLED") == "true"
        self.meeting_context_enabled = meeting_context_enabled is True
        self._transport = (
            httpx.Client(timeout=15, follow_redirects=False) if client is None else None
        )
        self.is_context_clone = False
        self.interactions_available = None
        self.collaboration_available = None
        self.profiles_available = None
        self.client = client or create_client(
            connection.url,
            connection.public_key,
            options=ClientOptions(
                flow_type="pkce",
                persist_session=False,
                auto_refresh_token=False,
                httpx_client=self._transport,
            ),
        )
        self.user = None
        self._session_subscription = None

    def remember_session(self, vault, slot):
        session = self.client.auth.get_session()
        if session is None or not session.refresh_token:
            return False
        if not vault.save(slot, session.refresh_token):
            return False

        def rotated(event, updated):
            if event == "TOKEN_REFRESHED" and updated and updated.refresh_token:
                vault.save(slot, updated.refresh_token)

        self._session_subscription = self.client.auth.on_auth_state_change(rotated)
        return True

    def restore_session(self, vault, slot):
        token = vault.read(slot)
        if not token:
            return None, False
        try:
            result = self.client.auth.refresh_session(token)
        except AuthSessionMissingError:
            vault.discard(slot)
            return None, False
        except AuthApiError as error:
            if error.code not in {
                "refresh_token_not_found",
                "refresh_token_already_used",
                "session_not_found",
                "session_expired",
                "user_not_found",
                "user_banned",
            }:
                raise
            vault.discard(slot)
            return None, False
        if not result.session or not result.user:
            vault.discard(slot)
            return None, False
        self.user = result.user
        return self.user, self.remember_session(vault, slot)

    def fork_for_context(self):
        """Called in the serialized transport worker; never expose tokens to UI/logs."""

        if self.client is None or self.user is None:
            raise PermissionError("Sign in first.")
        session = self.client.auth.get_session()
        if session is None:
            raise PermissionError("Session expired. Sign in again.")
        fork = IdentityService(
            self.connection, meeting_context_enabled=self.meeting_context_enabled
        )
        fork.is_context_clone = True
        try:
            result = fork.client.auth.set_session(session.access_token, "")
            fork.user = result.user
            if fork.user is None or str(fork.user.id) != str(self.user.id):
                raise PermissionError("Session changed. Sign in again.")

            fork._bud_catalog_owner = getattr(self, "_bud_catalog_owner", self)
            return fork
        except Exception:
            fork.close_context()
            raise

    def close_context(self):
        if self.is_context_clone and self._transport:
            self._transport.close()
            self.client = None
            self.user = None

    def google_authorization_url(self, redirect):
        return self.provider_authorization_url("google", redirect)

    def apple_authorization_url(self, redirect):
        return self.provider_authorization_url("apple", redirect)

    def provider_authorization_url(self, provider, redirect):
        if provider not in {"google", "apple"}:
            raise ValueError("Unsupported sign-in provider")
        result = self.client.auth.sign_in_with_oauth(
            {
                "provider": provider,
                "options": {
                    "redirect_to": redirect,
                    "scopes": "email name" if provider == "apple" else "openid email profile",
                },
            }
        )
        return result.url

    def finish_google_sign_in(self, code):
        result = self.client.auth.exchange_code_for_session({"auth_code": code})
        if result.session is None or result.user is None:
            raise PermissionError("Sign-in did not return a session")
        self.user = result.user
        self.require_beta_access()
        return self.user

    def require_beta_access(self):
        """During the invited beta, turn away emails that are not on the list, clearly."""
        try:
            status = self.client.rpc("beta_access_status", {}).execute().data
        except Exception:
            return  # an older database has no gate
        if isinstance(status, dict) and status.get("gate") and not status.get("allowed"):
            email = getattr(self.user, "email", "") or "This email"
            self.sign_out()
            raise PermissionError(
                f"Aedrova is in a private beta, and {email} is not on the list yet. "
                "Ask the team to add you, then sign in again."
            )

    def sign_in(self, email, password):
        result = self.client.auth.sign_in_with_password(
            {"email": email.strip(), "password": password}
        )
        self.user = result.user
        self.require_beta_access()
        return self.user

    def sign_up(self, email, password):
        result = self.client.auth.sign_up({"email": email.strip(), "password": password})
        self.user = result.user if result.session else None
        if self.user:
            self.require_beta_access()
        return self.user

    def verify_email(self, email, code):
        result = self.client.auth.verify_otp(
            {"email": email.strip(), "token": code.strip(), "type": "signup"}
        )
        self.user = result.user
        self.require_beta_access()
        return self.user

    def send_password_reset(self, email):
        self.client.auth.reset_password_for_email(email.strip())

    def reset_password(self, email, code, password):
        result = self.client.auth.verify_otp(
            {"email": email.strip(), "token": code.strip(), "type": "recovery"}
        )
        self.user = result.user
        try:
            self.require_beta_access()
            self.client.auth.update_user({"password": password})
        finally:
            if self.user:
                self.sign_out()

    def update_profile(self, name):
        self._authenticated()
        name = name.strip()
        if not 1 <= len(name) <= 80:
            raise ValueError("Display name must be 1–80 characters.")
        self.user = self.client.auth.update_user({"data": {"full_name": name}}).user
        if self.profiles_available is True:
            self.rpc("save_chat_profile", {"p_data": {"display_name": name}})

    def sign_out(self):
        if self._session_subscription is not None:
            self._session_subscription.unsubscribe()
            self._session_subscription = None
        try:
            self.client.auth.sign_out({"scope": "local"})
        finally:
            self._bud_catalog_cache = {}
            self._bud_catalog_scope = None
            self.user = None
            self.client = None

    def _read_checkpoint(self):
        batch = getattr(self._read_state, "batch", None)
        if batch and batch[1]():
            raise ReadInterrupted()
        if batch and (self.client is None or self.user is None or str(self.user.id) != batch[0]):
            raise PermissionError("The signed-in account changed.")

    @contextmanager
    def background_read(self, interrupted):
        """One fresh Auth validation per interruptible, read-only sync operation.

        No authorization/metadata result is cached between operations. Each DB
        request still carries the user's JWT and executes under server RLS.
        """
        self._read_checkpoint()
        if interrupted():
            raise ReadInterrupted()
        self._authenticated()
        previous = getattr(self._read_state, "batch", None)
        self._read_state.batch = (str(self.user.id), interrupted)
        try:
            yield
            self._read_checkpoint()
        finally:
            self._read_state.batch = previous

    def gather(self, *reads):
        """Run independent reads side by side and return their results in order.

        Each still carries the user's JWT and runs under server RLS. The batch's one
        sign-in check and its interrupt signal follow into the worker threads.
        """
        batch = getattr(self._read_state, "batch", None)

        def run(read):
            previous = getattr(self._read_state, "batch", None)
            self._read_state.batch = batch
            try:
                return read()
            finally:
                self._read_state.batch = previous

        if len(reads) < 2:
            return [read() for read in reads]
        getattr(self.client, "postgrest", None)  # build the shared client once, before threads
        with ThreadPoolExecutor(max_workers=min(8, len(reads))) as pool:
            futures = [pool.submit(run, read) for read in reads]
            return [future.result() for future in futures]

    def _read(self, query):
        self._read_checkpoint()
        value = query.execute().data
        self._read_checkpoint()
        return value

    def _signed_in_locally(self):
        """This device holds a session for the same person. No network."""
        self._read_checkpoint()
        session = self.client.auth.get_session() if self.client and self.user else None
        if session is None:
            raise PermissionError("Session expired. Sign in again.")
        owner = getattr(session, "user", None)
        if owner is not None and str(owner.id) != str(self.user.id):
            raise PermissionError("The signed-in account changed.")

    def _authenticated(self):
        self._read_checkpoint()
        batch = getattr(self._read_state, "batch", None)
        if batch and self.client is not None and self.user is not None:
            if str(self.user.id) != batch[0]:
                raise PermissionError("The signed-in account changed.")
            return
        if self.client is None or self.user is None:
            raise PermissionError("Sign in first.")

        try:
            session = self.client.auth.get_session()
            if session is None:
                raise PermissionError("Session expired. Sign in again.")
            self.user = self.client.auth.get_user().user
            if self.user is None:
                raise PermissionError("Session expired. Sign in again.")
        except (httpx.TransportError, AuthRetryableError):
            raise
        except Exception:
            self.user = None
            raise

    def dots(self, workspace=None):
        self._authenticated()
        try:
            query = (
                self.client.table("workspace_dots").select("*").is_("deleted_at", "null").limit(200)
            )
            if workspace:
                query = query.eq("workspace_id", workspace)
            return {"items": query.execute().data, "setup_required": False}
        except Exception as error:
            if getattr(error, "code", None) == "PGRST205":
                return {"items": [], "setup_required": True}
            raise

    def save_dot(self, parameters):
        self._authenticated()
        return self.client.rpc("save_workspace_dot", parameters).execute().data

    def bud_capacity(self, workspace):
        self._authenticated()
        try:
            return (
                self.client.rpc("workspace_bud_capacity", {"p_workspace": workspace}).execute().data
            )
        except Exception as error:
            if getattr(error, "code", None) == "PGRST202":
                return None
            raise

    def save_bud(self, parameters):
        self._authenticated()
        appearance = parameters.get("p_appearance", "auto")
        if "p_appearance" in parameters:
            try:
                return self.client.rpc("save_workspace_bud_appearance", parameters).execute().data
            except Exception as error:
                if getattr(error, "code", None) == "PGRST202" and appearance != "auto":
                    raise ValueError(
                        "Saving your Bud’s appearance needs the Buds SQL update. "
                        "Run 202610070003_bud_appearance.sql in Supabase, then retry."
                    ) from None
                if getattr(error, "code", None) != "PGRST202":
                    raise
        parameters = {k: v for k, v in parameters.items() if k != "p_appearance"}
        try:
            return self.client.rpc("save_workspace_bud", parameters).execute().data
        except Exception as error:
            if getattr(error, "code", None) == "PGRST202":
                if parameters.get("p_role") or parameters.get("p_instructions"):
                    raise ValueError(
                        "Bud purpose and instructions need the Buds SQL update. "
                        "Ask your workspace owner to run 202610070002_bud_profiles.sql "
                        "in Supabase, then retry."
                    ) from None
                return self.save_dot(
                    {k: v for k, v in parameters.items() if k not in {"p_role", "p_instructions"}}
                )
            raise

    def remove_dot(self, identifier, workspace, version):
        self._authenticated()
        return (
            self.client.rpc(
                "remove_workspace_dot",
                {"p_id": identifier, "p_workspace": workspace, "p_version": version},
            )
            .execute()
            .data
        )

    def ai_teammates(self, workspace=None):
        self._authenticated()
        try:
            query = (
                self.client.table("ai_teammates")
                .select("*")
                .order("updated_at", desc=True)
                .limit(200)
            )
            if workspace:
                query = query.eq("workspace_id", workspace)
            return {"items": query.execute().data, "setup_required": False}
        except Exception as error:
            if getattr(error, "code", None) == "PGRST205":
                return {"items": [], "setup_required": True}
            raise

    def save_ai_teammate(self, parameters):
        self._authenticated()
        return self.client.rpc("save_ai_teammate", parameters).execute().data

    def remove_ai_teammate(self, identifier, version):
        self._authenticated()
        return (
            self.client.rpc("remove_ai_teammate", {"p_id": identifier, "p_version": version})
            .execute()
            .data
        )

    def snapshot(self):
        if getattr(self._read_state, "batch", None):
            return self._snapshot()
        with self.background_read(lambda: False):
            return self._snapshot()

    def _snapshot(self):
        self._authenticated()

        def read(build):
            return lambda: self._read(build())

        def members_of(archived):
            return read(lambda: self.client.rpc("list_my_workspaces", {"p_archived": archived}))

        (
            workspaces,
            archived,
            memberships,
            channels,
            invitations,
            dots,
            profile,
            directory,
            unread,
            preferences,
        ) = self.gather(
            members_of(False),
            members_of(True),
            read(lambda: self.client.rpc("list_members", {})),
            read(
                lambda: (
                    self.client.table("channels")
                    .select("id,workspace_id,name,private,kind,dm_low,dm_high")
                    .order("name")
                )
            ),
            read(
                lambda: self.client.table("workspace_invitations").select(
                    "id,workspace_id,email,role,expires_at,accepted_at,revoked_at"
                )
            ),
            lambda: self.dots()["items"],
            self.my_profile,
            read(lambda: self.client.rpc("team_directory", {})),
            read(lambda: self.client.rpc("unread_counts", {})),
            read(
                lambda: self.client.table("workspace_agent_preferences").select(
                    "workspace_id,nickname,provider"
                )
            ),
        )

        def billing(workspace):
            def run():
                try:
                    return self._read(
                        self.client.rpc("space_billing_context", {"p_workspace": workspace["id"]})
                    )
                except Exception as error:
                    if getattr(error, "code", None) in {"PGRST202", "42501"}:
                        return error
                    raise

            return run

        hierarchy_available = True
        contexts = self.gather(*(billing(workspace) for workspace in workspaces))
        for workspace, context in zip(workspaces, contexts, strict=True):
            if not isinstance(context, Exception):
                workspace.update(context)
            elif context.code == "PGRST202":
                hierarchy_available = False
            else:
                workspace["billing_unavailable"] = True
        return {
            "ai_teammates": [],
            "dots": dots,
            "user_profile": profile,
            "directory": directory,
            "unread": unread,
            "agent_preferences": preferences,
            "space_hierarchy_available": hierarchy_available,
            "workspaces": workspaces,
            "archived_workspaces": archived,
            "members": memberships,
            "channels": channels,
            "invitations": invitations,
        }

    def meeting_activity(self):
        self._authenticated()
        try:
            return self.client.rpc("meeting_activity", {}).execute().data
        except Exception as error:
            if getattr(error, "code", None) == "PGRST202":
                return {"meetings": [], "preferences": [], "setup_required": True}
            raise

    def rpc(self, name, parameters):
        allowed = {
            "personal_bud",
            "personal_work",
            "save_chat_profile",
            "chat_action",
            "start_direct_message",
            "bud_conversation",
            "append_bud_message",
            "set_meeting_announcement_channel",
            "mark_channel_read",
            "reserve_attachment",
            "abandon_attachment",
            "finish_attachment",
            "send_message",
            "unsend_message",
            "set_message_reaction",
            "create_workspace",
            "create_subspace",
            "move_subspace",
            "onboard_workspace",
            "set_agent_preferences",
            "create_channel",
            "create_invitation",
            "create_workspace_join_code",
            "accept_invitation",
            "revoke_invitation",
            "set_member_role",
            "remove_member",
            "set_channel_member",
            "set_workspace_archived",
            "write_slack_history",
            "slack_history",
            "slack_channels",
            "slack_channel_messages",
            "list_slack_imports",
            "remove_slack_import",
        }
        if name not in allowed:
            raise ValueError("Unsupported account operation")
        if name == "send_message":
            # The server checks the token and membership on this very request, so a
            # separate sign-in round trip would only make sending twice as slow.
            self._signed_in_locally()
        else:
            self._authenticated()
        return self.client.rpc(name, parameters).execute().data

    def slack_history(self, workspace, query, limit=20):
        from postgrest.exceptions import APIError

        try:
            return self.rpc(
                "slack_history",
                {
                    "p_workspace": workspace,
                    "p_query": query[:1400],
                    "p_limit": limit,
                },
            )
        except APIError as error:
            if error.code == "PGRST202":
                return []
            raise

    def slack_channels(self, workspace):
        """Channels from published Slack imports; empty until the migration is installed."""
        from postgrest.exceptions import APIError

        try:
            return self.rpc("slack_channels", {"p_workspace": workspace})
        except APIError as error:
            if error.code == "PGRST202":
                return []
            raise

    def slack_channel_messages(self, workspace, channel, before=None, limit=100):
        return self.rpc(
            "slack_channel_messages",
            {"p_workspace": workspace, "p_channel": channel, "p_before": before, "p_limit": limit},
        )

    def message_interactions(self, identifiers):
        self._authenticated()
        if self.interactions_available is False or not identifiers:
            return []
        from postgrest.exceptions import APIError

        try:
            result = self.client.rpc("message_interactions", {"p_ids": identifiers}).execute().data
        except APIError as exc:
            if exc.code != "PGRST202":
                raise

            self.interactions_available = False
            return []
        self.interactions_available = True
        return result or []

    def my_profile(self):
        self._authenticated()
        if self.profiles_available is False:
            return {"setup_required": True}
        from postgrest.exceptions import APIError

        try:
            result = self.client.rpc("my_chat_profile", {}).execute().data
        except APIError as exc:
            if exc.code != "PGRST202":
                raise
            self.profiles_available = False
            return {"setup_required": True}
        self.profiles_available = True
        return result or {}

    def save_language_preference(self, language, translate=True):
        from aedrova.localization import LANGUAGES

        self._authenticated()
        if language not in LANGUAGES or type(translate) is not bool:
            raise ValueError("Choose a supported language.")
        user_id = str(self.user.id)
        result = self.client.auth.update_user(
            {
                "data": {
                    "aedrova_language": language,
                    "aedrova_translate": translate,
                }
            }
        )
        if not self.user or str(self.user.id) != user_id or str(result.user.id) != user_id:
            raise PermissionError("Session changed while saving language preferences.")
        self.user = result.user
        return language

    def save_full_profile(self, data, avatar=None):
        from uuid import uuid4

        self._authenticated()
        path = None
        if avatar is not None:
            if not avatar.startswith(b"\x89PNG\r\n\x1a\n") or not 1 <= len(avatar) <= 2097152:
                raise ValueError("Choose a PNG avatar under 2 MB.")
            path = str(self.user.id) + "/" + str(uuid4()) + ".png"
            self.client.storage.from_("aedrova-avatars").upload(
                path, avatar, {"content-type": "image/png", "upsert": "false"}
            )
            data = {**data, "avatar_path": path}

        return self.rpc("save_chat_profile", {"p_data": data})

    def avatar_bytes(self, path):
        self._authenticated()
        if not re.fullmatch(r"[a-f0-9-]{36}/[a-f0-9-]{36}\.png", path):
            raise ValueError("Invalid avatar path.")
        token = self.client.auth.get_session().access_token
        headers = {"apikey": self.connection.public_key, "Authorization": "Bearer " + token}
        content = bytearray()
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            with client.stream(
                "GET",
                self.connection.url + "/storage/v1/object/authenticated/aedrova-avatars/" + path,
                headers=headers,
            ) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    if len(content) + len(chunk) > 2097152:
                        raise ValueError("Avatar exceeded size limit.")
                    content.extend(chunk)
        return bytes(content)

    def chat_inventory(self, workspace, query="", section="search", channel=None):
        self._authenticated()
        if self.collaboration_available is False:
            return {"setup_required": True}
        from postgrest.exceptions import APIError

        try:
            result = (
                self.client.rpc(
                    "chat_inventory",
                    {
                        "p_workspace": workspace,
                        "p_query": query,
                        "p_section": section,
                        "p_channel": channel,
                    },
                )
                .execute()
                .data
            )
        except APIError as exc:
            if exc.code != "PGRST202":
                raise
            self.collaboration_available = False
            return {"setup_required": True}
        self.collaboration_available = True
        return result

    def notification_feed(self, since=None):
        """The person's recent notifications across the workspaces they can still see.

        Raises APIError with code PGRST202 until the notification migration is applied.
        """
        self._authenticated()
        return self.client.rpc("notification_feed", {"p_since": since}).execute().data or {}

    def record_notification(self, notification):
        """Store a notification raised on this device so the person's other devices see it."""
        self._authenticated()
        allowed = (
            "key",
            "type",
            "title",
            "body",
            "source",
            "workspace_id",
            "destination",
            "priority",
            "read",
            "dismissed",
        )
        data = {k: notification[k] for k in allowed if notification.get(k) is not None}
        self.client.rpc("record_notification", {"p_data": data}).execute()

    def notification_action(self, action, keys):
        self._authenticated()
        if action not in ("read", "dismiss"):
            raise ValueError("Unsupported notification action")
        keys = [str(k) for k in keys][:500]
        if keys:
            self.client.rpc("notification_action", {"p_action": action, "p_keys": keys}).execute()

    def messages(self, channel_id):
        self._authenticated()
        rows = (
            self.client.table("messages")
            .select("id,channel_id,sender_id,body,parent_id,created_at")
            .eq("channel_id", channel_id)
            .order("created_at", desc=True)
            .order("id", desc=True)
            .limit(500)
            .execute()
            .data
        )
        return list(reversed(rows))

    def channel_read_sequence(self, channel_id):
        """Read the signed-in person's cursor through the existing channel read policy."""
        self._authenticated()
        rows = self._read(
            self.client.table("channel_reads")
            .select("last_sequence")
            .eq("channel_id", channel_id)
            .eq("user_id", str(self.user.id))
            .limit(1)
        )
        return rows[0]["last_sequence"] if rows else None

    def message_page(self, channel_id, *, before=None, after=None, parent=None, limit=100):
        self._authenticated()
        return (
            self.client.rpc(
                "message_page",
                {
                    "p_channel": channel_id,
                    "p_before": before,
                    "p_after": after,
                    "p_parent": parent,
                    "p_limit": limit,
                },
            )
            .execute()
            .data
        )

    def context_page(self, channel_id, *, after=0):
        """All roots AND replies, filtered by the signed-in user's existing RLS."""
        self._authenticated()
        return (
            self.client.table("messages")
            .select("id,channel_id,sender_id,body,parent_id,created_at,sequence")
            .eq("channel_id", channel_id)
            .gt("sequence", after)
            .order("sequence")
            .limit(100)
            .execute()
            .data
        )

    def search_context(self, workspace, query):
        self._authenticated()
        return (
            self.client.rpc(
                "search_workspace_context",
                {
                    "p_workspace": workspace,
                    "p_query": query[:1000],
                    "p_limit": 200,
                },
            )
            .execute()
            .data
        )

    def recent_context(self, channel):
        self._authenticated()
        return (
            self.client.rpc(
                "message_page",
                {
                    "p_channel": channel,
                    "p_threads": True,
                    "p_limit": 20,
                },
            )
            .execute()
            .data
        )

    def channel_history(self, channel, limit=400):
        """The newest `limit` messages of one channel, newest page first, paged by sequence."""
        self._authenticated()
        rows, before = [], None
        while len(rows) < limit:
            size = min(200, limit - len(rows))
            page = (
                self.client.rpc(
                    "message_page",
                    {"p_channel": channel, "p_threads": True, "p_before": before, "p_limit": size},
                )
                .execute()
                .data
            )
            rows.extend(page)
            if len(page) < size:
                break
            before = min(row["sequence"] for row in page)
        return rows[:limit]

    def thread_context(self, channel, parent):
        self._authenticated()
        root = (
            self.client.table("messages")
            .select("*")
            .eq("channel_id", channel)
            .eq("id", parent)
            .limit(1)
            .execute()
            .data
        )
        replies = (
            self.client.rpc(
                "message_page",
                {
                    "p_channel": channel,
                    "p_parent": parent,
                    "p_limit": 20,
                },
            )
            .execute()
            .data
        )
        return root + replies

    def recent_decisions(self, channel):
        self._authenticated()
        return (
            self.client.table("context_decisions")
            .select("*")
            .eq("channel_id", channel)
            .order("updated_at", desc=True)
            .limit(50)
            .execute()
            .data
        )

    def meeting_context(self, channel):
        self._authenticated()
        if not self.meeting_context_enabled:
            return []
        rows = (
            self.client.rpc("meeting_text_context", {"p_channel": channel, "p_limit": 50})
            .execute()
            .data
        )
        return [{**row, "body": row.get("review_body") or row["body"]} for row in rows]

    def memory_context(self, workspace):
        return self.memory_list(workspace, active=True)

    def memory_list(self, workspace, query="", *, active=False):
        self._authenticated()
        try:
            return (
                self.client.rpc(
                    "memory_list",
                    {
                        "p_workspace": workspace,
                        "p_query": query[:1000],
                        "p_limit": 200,
                        "p_active": active,
                    },
                )
                .execute()
                .data
            )
        except Exception as error:
            if getattr(error, "code", None) == "PGRST202":
                return {"items": [], "total": 0, "setup_required": True}
            raise

    def memory_source(self, kind, identifier):
        self._authenticated()
        return (
            self.client.rpc(
                "memory_source",
                {
                    "p_kind": kind,
                    "p_id": identifier,
                },
            )
            .execute()
            .data
        )

    def save_memory(self, parameters):
        self._authenticated()
        return self.client.rpc("save_product_memory", parameters).execute().data

    def memory_history(self, identifier):
        self._authenticated()
        return (
            self.client.table("product_memory_history")
            .select("*")
            .eq("memory_id", identifier)
            .order("version", desc=True)
            .limit(100)
            .execute()
            .data
        )

    def build_reviews(self, workspace):
        self._authenticated()
        try:
            rows = (
                self.client.table("build_reviews")
                .select("*")
                .eq("workspace_id", workspace)
                .order("updated_at", desc=True)
                .limit(50)
                .execute()
                .data
            )
            receipts = (
                (
                    self.client.table("build_delivery_receipts")
                    .select("*")
                    .in_("build_id", [r["id"] for r in rows])
                    .order("created_at", desc=True)
                    .limit(100)
                    .execute()
                    .data
                )
                if rows
                else []
            )
            memory = {r["id"]: r for r in self.memory_context(workspace)["items"]}
            for row in rows:
                row["receipts"] = [r for r in receipts if r["build_id"] == row["id"]]
                row["current"] = all(
                    r["id"] in memory
                    and memory[r["id"]]["version"] == r["version"]
                    and memory[r["id"]]["state"] == "approved"
                    and memory[r["id"]]["fresh"]
                    for r in row["evidence"]["requirements"]
                )
            return {"items": rows, "setup_required": False}
        except Exception as error:
            if getattr(error, "code", None) == "PGRST205":
                return {"items": [], "setup_required": True}
            raise

    def save_build_review(self, parameters):
        self._authenticated()
        return self.client.rpc("save_build_review", parameters).execute().data

    def build_review_decisions(self, identifier):
        self._authenticated()
        return (
            self.client.table("build_review_decisions")
            .select("*")
            .eq("build_id", identifier)
            .order("created_at", desc=True)
            .limit(100)
            .execute()
            .data
        )

    def decide_build_review(self, parameters):
        self._authenticated()
        return self.client.rpc("decide_build_review", parameters).execute().data

    def record_build_delivery(self, parameters):
        self._authenticated()
        return self.client.rpc("record_build_delivery", parameters).execute().data

    def agent_reply_history(self, workspace, channel, parent=None):
        self._authenticated()
        try:
            query = (
                self.client.table("my_agent_replies")
                .select("*")
                .eq("workspace_id", workspace)
                .eq("channel_id", channel)
            )
            query = query.eq("parent_id", parent) if parent else query.is_("parent_id", "null")
            return query.order("created_at", desc=True).order("id").limit(200).execute().data
        except Exception as error:
            if getattr(error, "code", None) == "PGRST205":
                return []
            raise

    def save_agent_reply(self, parameters):
        self._authenticated()
        from aedrova.security.credentials import credential_rules

        if credential_rules(parameters["p_body"].encode()):
            raise ValueError("Remove credentials before saving an agent reply.")
        return self.client.rpc("save_agent_reply", parameters).execute().data

    def publish_chat_agent_reply(self, reply):
        self._authenticated()
        self.client.rpc("publish_chat_agent_reply", {"p_reply": reply}).execute()

    def post_bud_introduction(self, workspace, channel, dot, body, avatar):
        """Post a new Bud's one-time introduction; None when the server lacks the function."""
        self._authenticated()
        import uuid

        from aedrova.security.credentials import credential_rules

        if credential_rules(body.encode()):
            raise ValueError("Remove credentials before introducing a Bud.")
        parameters = {
            "p_id": str(uuid.uuid4()),
            "p_workspace": workspace,
            "p_channel": channel,
            "p_dot": dot,
            "p_body": body,
            "p_avatar": avatar,
        }
        try:
            return self.client.rpc("post_bud_introduction", parameters).execute().data
        except Exception as error:
            if getattr(error, "code", None) == "PGRST202":
                return None
            raise

    def report_chat_agent_progress(self, prompt, phase):
        self._authenticated()
        self.client.rpc(
            "report_chat_agent_progress", {"p_prompt": prompt, "p_phase": phase}
        ).execute()

    def chat_agent_progress(self, channel):
        self._authenticated()
        try:
            return (
                self.client.table("chat_agent_progress")
                .select("author_id,parent_id,phase")
                .eq("channel_id", channel)
                .order("expires_at", desc=True)
                .limit(12)
                .execute()
                .data
            )
        except Exception as error:
            if getattr(error, "code", None) == "PGRST205":
                return []
            raise

    def shared_agent_work(self, workspace, *, identifiers=None):
        """Fresh RLS read; no private Bud history or cached connector grants."""
        self._authenticated()
        try:
            query = self.client.table("shared_agent_work").select("*").eq("workspace_id", workspace)
            if identifiers is not None:
                if not identifiers or len(identifiers) > 30:
                    raise ValueError("Select up to 30 shared work records.")
                query = query.in_("id", identifiers)
            rows = query.order("created_at", desc=True).order("id").limit(30).execute().data
            return {"items": rows, "setup_required": False}
        except Exception as error:
            if getattr(error, "code", None) == "PGRST205":
                return {"items": [], "setup_required": True}
            raise

    def save_shared_agent_work(self, parameters):
        self._authenticated()
        from aedrova.security.credentials import credential_rules

        if credential_rules(parameters["p_body"].encode()):
            raise ValueError("Remove credentials before sharing agent work.")
        try:
            return self.client.rpc("save_shared_agent_work", parameters).execute().data
        except Exception as error:
            if getattr(error, "code", None) == "PGRST202":
                return {"setup_required": True}
            raise

    def context_revision(self, channel):
        self._authenticated()
        return self.client.rpc("context_revision", {"p_channel": channel}).execute().data

    def conversation_snapshot(self, workspace):
        """Fresh RLS-backed membership without enumerating channels or their content."""
        self._authenticated()
        return {
            "workspaces": self.client.table("workspaces")
            .select("id")
            .eq("id", workspace)
            .execute()
            .data,
            "members": self.client.table("workspace_members")
            .select("workspace_id,user_id,role")
            .eq("workspace_id", workspace)
            .eq("user_id", str(self.user.id))
            .execute()
            .data,
            "channels": [],
        }

    def context_snapshot(self, workspace, cancelled=lambda: False):
        """Scoped inventory with keyset paging instead of dashboard row ceilings."""
        self._authenticated()
        channels, cursor = [], None
        while True:
            if cancelled():
                raise InterruptedError("Cancelled")
            query = (
                self.client.table("channels")
                .select("id,workspace_id,name,private")
                .eq("workspace_id", workspace)
                .order("id")
                .limit(100)
            )
            if cursor:
                query = query.gt("id", cursor)
            page = query.execute().data
            if not page:
                break
            if cursor and page[-1]["id"] <= cursor:
                raise ValueError("Invalid channel inventory pagination.")
            channels.extend(page)
            cursor = page[-1]["id"]
            if len(channels) > 10000:
                raise ValueError("Workspace exceeds the 10,000-channel context limit.")
        return {
            "workspaces": self.client.table("workspaces")
            .select("id,name")
            .eq("id", workspace)
            .execute()
            .data,
            "members": self.client.table("workspace_members")
            .select("workspace_id,user_id,role")
            .eq("workspace_id", workspace)
            .eq("user_id", str(self.user.id))
            .execute()
            .data,
            "channels": channels,
            "agent_preferences": self.client.table("workspace_agent_preferences")
            .select("workspace_id,nickname,provider")
            .eq("workspace_id", workspace)
            .execute()
            .data,
        }

    def context_decisions(self, channel_id):
        self._authenticated()
        rows, cursor = [], None
        while True:
            query = (
                self.client.table("context_decisions")
                .select("*")
                .eq("channel_id", channel_id)
                .order("message_id")
                .limit(100)
            )
            if cursor:
                query = query.gt("message_id", cursor)
            page = query.execute().data
            if not page:
                return rows
            rows.extend(page)
            cursor = page[-1]["message_id"]
            if len(rows) > 20000:
                raise ValueError("Decision inventory exceeds the supported limit.")

    def set_context_decision(self, message_id, body, confirmed):
        self._authenticated()
        return (
            self.client.rpc(
                "set_context_decision",
                {
                    "p_message": message_id,
                    "p_body": body,
                    "p_confirmed": confirmed,
                },
            )
            .execute()
            .data
        )

    def meeting_note_messages(self, channel):
        """The newest reviewed meeting-notes shares in a channel, found by file name.

        Search only sees the message text ("Shared a file"), not the file, so a question that
        never says "meeting" or "notes" would otherwise miss them.
        """
        self._authenticated()
        shared = (
            self.client.table("attachments")
            .select("message_id")
            .eq("channel_id", channel)
            .eq("filename", "meeting-notes.txt")
            .not_.is_("message_id", "null")
            .limit(100)
            .execute()
            .data
        )
        identifiers = [row["message_id"] for row in shared if row.get("message_id")]
        if not identifiers:
            return []
        rows = (
            self.client.table("messages")
            .select("id,created_at")
            .eq("channel_id", channel)
            .in_("id", identifiers)
            .order("created_at", desc=True)
            .limit(3)
            .execute()
            .data
        )
        return [row["id"] for row in rows]

    def attachments_for(self, message_ids):
        self._authenticated()
        if not message_ids:
            return []
        return (
            self.client.table("attachments")
            .select("id,channel_id,message_id,filename,byte_size,sha256,object_path")
            .in_("message_id", message_ids)
            .execute()
            .data
        )

    def realtime_credentials(self):

        session = self.client.auth.get_session()
        return (
            self.connection.url,
            self.connection.public_key,
            session.access_token,
            str(self.user.id),
        )

    def upload_attachment(
        self, identifier, channel_id, path, parent=None, *, cancelled=None, progress=None
    ):
        from aedrova.agents.managed import application_origin
        from aedrova.identity.media import MediaClient
        from aedrova.identity.transfers import UploadCancelled, UploadReader, read_upload

        cancelled = cancelled or (lambda: False)
        progress = progress or (lambda _: None)
        if cancelled():
            return None
        progress("Checking file…")
        name, data, digest = read_upload(path)
        if cancelled():
            return None
        object_path = self.rpc(
            "reserve_attachment",
            {
                "p_id": identifier,
                "p_channel": channel_id,
                "p_filename": name,
                "p_size": len(data),
                "p_sha256": digest,
            },
        )
        try:
            if cancelled():
                self.rpc("abandon_attachment", {"p_id": identifier})
                return None
            progress("Uploading securely…")
            with UploadReader(data, cancelled, progress) as stream:
                self.client.storage.from_("aedrova-files").upload(
                    object_path,
                    stream,
                    {"content-type": "application/octet-stream", "upsert": "false"},
                )
            if cancelled():
                self.client.storage.from_("aedrova-files").remove([object_path])
                self.rpc("abandon_attachment", {"p_id": identifier})
                return None
            progress("Verifying before sharing…")
            token = self.client.auth.get_session().access_token
            return MediaClient(application_origin(), token).request(
                "/api/files/verify", {"identifier": identifier, "parent": parent}
            )["message"]
        except UploadCancelled:
            try:
                self.client.storage.from_("aedrova-files").remove([object_path])
                self.rpc("abandon_attachment", {"p_id": identifier})
            except Exception:
                pass
            return None
        except Exception:
            raise

    def download_attachment(self, identifier):
        from aedrova.identity.transfers import MAX_BYTES

        self._authenticated()
        records = (
            self.client.table("attachments")
            .select("id,object_path,byte_size,sha256,message_id")
            .eq("id", identifier)
            .execute()
            .data
        )
        if len(records) != 1 or not records[0]["message_id"]:
            raise PermissionError("Attachment unavailable")
        record = records[0]
        if not 1 <= record["byte_size"] <= MAX_BYTES:
            raise ValueError("Invalid attachment size")
        path = record["object_path"]
        if not re.fullmatch(r"[a-f0-9-]{36}/[a-f0-9-]{36}/[a-f0-9-]{36}", path):
            raise ValueError("Invalid object path")
        token = self.client.auth.get_session().access_token
        headers = {"apikey": self.connection.public_key, "Authorization": "Bearer " + token}
        content = bytearray()
        with httpx.Client(timeout=30, follow_redirects=False) as client:
            with client.stream(
                "GET",
                self.connection.url + "/storage/v1/object/authenticated/aedrova-files/" + path,
                headers=headers,
            ) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    if len(content) + len(chunk) > record["byte_size"]:
                        raise ValueError("Attachment exceeded declared size")
                    content.extend(chunk)
        if (
            len(content) != record["byte_size"]
            or hashlib.sha256(content).hexdigest() != record["sha256"]
        ):
            raise ValueError("Attachment integrity check failed")
        return bytes(content)
