"""Official Buffer API client (GraphQL at api.buffer.com + tus uploads at uploads.buffer.com).

Endpoints and payload shapes follow https://developers.buffer.com:
  * auth: `Authorization: Bearer <BUFFER_API_KEY>` (key needs assets:read + assets:write + posts:write)
  * upload: single-request tus POST https://uploads.buffer.com/uploads (<= 100 MB)
  * schedule: createPost(schedulingType: automatic, mode: customScheduled, dueAt, assets:[{video:{id, metadata:{thumbnailOffset}}}])
  * confirm: posts query, filtered by channel
"""
from __future__ import annotations

import base64
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

from .logging_utils import Logger, redact


class BufferError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class BufferAuthError(BufferError):
    pass


class BufferConfigError(BufferError):
    pass


MAX_SINGLE_UPLOAD_BYTES = 100 * 1024 * 1024


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _b64(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


class BufferClient:
    def __init__(
        self,
        api_key: str,
        api_url: str = "https://api.buffer.com",
        uploads_url: str = "https://uploads.buffer.com",
        max_retries: int = 3,
        logger: Logger | None = None,
        session: Any | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        timeout: float = 60.0,
        upload_timeout: float = 600.0,
    ):
        self.api_key = (api_key or "").strip()
        self.api_url = api_url.rstrip("/")
        self.uploads_url = uploads_url.rstrip("/")
        self.max_retries = max(1, int(max_retries))
        self.logger = logger or Logger(quiet=True)
        self.session = session or requests.Session()
        self._sleep = sleep_fn
        self.timeout = timeout
        self.upload_timeout = upload_timeout

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _require_key(self) -> None:
        if not self.api_key:
            raise BufferConfigError("BUFFER_API_KEY is not configured. Create a key at https://publish.buffer.com/settings/api")

    @staticmethod
    def _retry_after(resp: Any, fallback: float) -> float:
        raw = (getattr(resp, "headers", {}) or {}).get("Retry-After")
        try:
            return max(0.0, min(120.0, float(raw))) if raw is not None else fallback
        except (TypeError, ValueError):
            return fallback

    # ------------------------------------------------------------- GraphQL
    def _graphql(self, query: str, variables: dict[str, Any] | None = None, operation: str = "query") -> dict[str, Any]:
        self._require_key()
        payload: dict[str, Any] = {"query": query}
        if variables:
            payload["variables"] = variables
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self.session.post(self.api_url, headers=headers, json=payload, timeout=self.timeout)
            except requests.RequestException as exc:
                last_error = BufferError(f"Buffer API network error during {operation}: {type(exc).__name__}")
                self._sleep(min(2**attempt, 15))
                continue
            status = resp.status_code
            if status == 429 or status >= 500:
                delay = self._retry_after(resp, min(2**attempt, 20))
                last_error = BufferError(f"Buffer API {operation} failed with HTTP {status}", status_code=status)
                self.logger.warning("buffer_retry", operation=operation, status=status, attempt=attempt, delay=delay)
                self._sleep(delay)
                continue
            if status in (401, 403):
                raise BufferAuthError(
                    f"Buffer API rejected the API key during {operation} (HTTP {status}). Check BUFFER_API_KEY and its scopes (assets:read, assets:write, posts:write).",
                    status_code=status,
                )
            if status != 200:
                raise BufferError(f"Buffer API {operation} returned HTTP {status}: {redact(resp.text[:300], [self.api_key])}", status_code=status)
            try:
                body = resp.json()
            except ValueError as exc:
                raise BufferError(f"Buffer API {operation} returned invalid JSON", status_code=status) from exc
            if body.get("errors"):
                messages = "; ".join(str(e.get("message", e)) for e in body["errors"] if isinstance(e, dict)) or str(body["errors"])
                raise BufferError(f"Buffer API {operation} GraphQL error: {redact(messages[:400], [self.api_key])}")
            data = body.get("data")
            if not isinstance(data, dict):
                raise BufferError(f"Buffer API {operation} returned no data")
            return data
        raise last_error or BufferError(f"Buffer API {operation} failed after retries")

    # ------------------------------------------------------------- queries
    def get_organizations(self) -> list[dict[str, Any]]:
        data = self._graphql(
            "query GetOrganizations { account { organizations { id name } } }",
            operation="GetOrganizations",
        )
        orgs = ((data.get("account") or {}).get("organizations")) or []
        return [{"id": str(o.get("id", "")), "name": str(o.get("name", ""))} for o in orgs if isinstance(o, dict)]

    def list_channels(self, organization_id: str) -> list[dict[str, Any]]:
        if not organization_id:
            raise BufferConfigError("organizationId is required to list Buffer channels")
        query = (
            "query GetChannels { channels(input: { organizationId: "
            + json.dumps(organization_id)
            + " }) { id name displayName service avatar isQueuePaused } }"
        )
        data = self._graphql(query, operation="GetChannels")
        raw = data.get("channels")
        if isinstance(raw, dict):  # tolerate a union/edge style response
            raw = raw.get("channels") or raw.get("edges") or []
        channels: list[dict[str, Any]] = []
        for ch in raw or []:
            if isinstance(ch, dict):
                item = dict(ch)
                if "node" in ch and isinstance(ch["node"], dict):
                    item = dict(ch["node"])
                channels.append(
                    {
                        "id": str(item.get("id", "")),
                        "name": str(item.get("name", "")),
                        "displayName": str(item.get("displayName", "")),
                        "service": str(item.get("service", "")).lower(),
                        "avatar": item.get("avatar"),
                        "isQueuePaused": bool(item.get("isQueuePaused", False)),
                    }
                )
        return channels

    def get_assets(self, organization_id: str, asset_ids: list[str]) -> list[dict[str, Any]]:
        ids = ", ".join(json.dumps(str(i)) for i in asset_ids)
        query = (
            "query GetAssets { assets(input: { organizationId: "
            + json.dumps(organization_id)
            + f", ids: [{ids}] }}) {{ edges {{ node {{ id status type }} }} }}"
        )
        data = self._graphql(query, operation="GetAssets")
        edges = ((data.get("assets") or {}).get("edges")) or []
        return [dict(e["node"]) for e in edges if isinstance(e, dict) and isinstance(e.get("node"), dict)]

    def get_recent_posts(self, organization_id: str, channel_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        filt = f", filter: {{ channelIds: [{json.dumps(channel_id)}] }}" if channel_id else ""
        query = (
            "query GetPosts { posts(input: { organizationId: "
            + json.dumps(organization_id)
            + ", sort: [{ field: dueAt, direction: desc }]"
            + filt
            + " }) { edges { node { id text channelId dueAt status schedulingType shareMode sentAt } } } }"
        )
        data = self._graphql(query, operation="GetPosts")
        edges = ((data.get("posts") or {}).get("edges")) or []
        return [dict(e["node"]) for e in edges if isinstance(e, dict) and isinstance(e.get("node"), dict)][:limit]

    # ------------------------------------------------------------- uploads
    def upload_video(self, file_path: str | Path, organization_id: str, filename: str | None = None) -> dict[str, Any]:
        """Upload a video in one tus request (<=100 MB) and return the asset ({id, status, ...})."""
        self._require_key()
        path = Path(file_path)
        if not path.exists():
            raise BufferError(f"Video file not found for upload: {path}")
        size = path.stat().st_size
        if size <= 0:
            raise BufferError("Video file is empty")
        if size > MAX_SINGLE_UPLOAD_BYTES:
            raise BufferError(f"Video is {size / 1024 / 1024:.1f} MB, above Buffer's 100 MB single-request limit")
        if not organization_id:
            raise BufferConfigError("A Buffer organizationId is required to upload media")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Tus-Resumable": "1.0.0",
            "Content-Type": "application/offset+octet-stream",
            "Upload-Length": str(size),
            "Upload-Metadata": f"filename {_b64(filename or path.name)},organizationId {_b64(organization_id)}",
        }
        url = f"{self.uploads_url}/uploads"
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                with path.open("rb") as fh:
                    resp = self.session.post(url, headers=headers, data=fh, timeout=self.upload_timeout)
            except requests.RequestException as exc:
                last_error = BufferError(f"Buffer upload network error: {type(exc).__name__}")
                self._sleep(min(2**attempt, 15))
                continue
            status = resp.status_code
            if status == 429 or status >= 500:
                delay = self._retry_after(resp, min(2**attempt, 20))
                last_error = BufferError(f"Buffer upload failed with HTTP {status}: {redact(resp.text[:200], [self.api_key])}", status_code=status)
                self.logger.warning("buffer_upload_retry", status=status, attempt=attempt, delay=delay)
                self._sleep(delay)
                continue
            if status in (401, 403):
                detail = redact(resp.text[:300], [self.api_key])
                raise BufferAuthError(f"Buffer upload was rejected (HTTP {status}). The key needs the assets:write scope and access to the organization. {detail}", status_code=status)
            if status not in (200, 201):
                raise BufferError(f"Buffer upload failed (HTTP {status}): {redact(resp.text[:300], [self.api_key])}", status_code=status)
            try:
                asset = resp.json()
            except ValueError as exc:
                raise BufferError("Buffer upload returned invalid JSON", status_code=status) from exc
            if not isinstance(asset, dict) or not asset.get("id"):
                raise BufferError("Buffer upload response did not include an asset id")
            self.logger.info("buffer_uploaded", asset_id=asset.get("id"), status=asset.get("status"), bytes=size)
            return asset
        raise last_error or BufferError("Buffer upload failed after retries")

    def wait_for_asset(self, organization_id: str, asset_id: str, timeout: float = 180.0) -> dict[str, Any]:
        """Poll the assets query with exponential backoff until the asset is ready."""
        waited = 0.0
        delay = 5.0
        last: dict[str, Any] | None = None
        while waited <= timeout:
            found = self.get_assets(organization_id, [asset_id])
            last = found[0] if found else None
            status = (last or {}).get("status")
            if status == "ready":
                return last or {"id": asset_id, "status": "ready"}
            if status == "failed":
                raise BufferError(f"Buffer asset {asset_id} failed processing; upload the video again")
            if waited + delay > timeout and waited > 0:
                break
            self._sleep(delay)
            waited += delay
            delay = min(delay * 2, 60.0)
        raise BufferError(f"Buffer asset {asset_id} was not ready after {timeout:.0f}s (last status: {(last or {}).get('status')})")

    # ------------------------------------------------------------ creation
    def create_post(
        self,
        text: str,
        channel_id: str,
        due_at: datetime,
        asset_id: str,
        thumbnail_offset_ms: int = 2500,
        scheduling_type: str = "automatic",
    ) -> dict[str, Any]:
        if scheduling_type not in ("automatic", "notification"):
            raise BufferConfigError(f"Unsupported schedulingType: {scheduling_type}")
        if not channel_id:
            raise BufferConfigError("channelId is required to create a Buffer post")
        if not text.strip():
            raise BufferConfigError("Post text is empty")
        due = _iso_utc(due_at)
        query = (
            "mutation CreatePost { createPost(input: { text: "
            + json.dumps(text, ensure_ascii=False)
            + ", channelId: "
            + json.dumps(channel_id)
            + f", schedulingType: {scheduling_type}, mode: customScheduled, dueAt: {json.dumps(due)}"
            + ", assets: [{ video: { id: "
            + json.dumps(asset_id)
            + f", metadata: {{ thumbnailOffset: {int(thumbnail_offset_ms)} }} }} }}] }}) {{"
            " ... on PostActionSuccess { post { id text channelId dueAt status schedulingType shareMode createdAt assets { id mimeType } } }"
            " ... on MutationError { message } } }"
        )
        data = self._graphql(query, operation="CreatePost")
        payload = data.get("createPost") or {}
        if "post" in payload and isinstance(payload["post"], dict):
            post = dict(payload["post"])
            if not post.get("id"):
                raise BufferError("Buffer createPost returned a post without an id")
            return post
        message = payload.get("message") or "unknown MutationError"
        raise BufferError(f"Buffer refused to schedule the post: {message}")

    def verify_post(self, post_id: str, organization_id: str, channel_id: str | None = None) -> dict[str, Any] | None:
        for node in self.get_recent_posts(organization_id, channel_id):
            if str(node.get("id")) == str(post_id):
                return node
        return None

    # ------------------------------------------------------------- resolve
    def resolve_channel(self, preferred_channel_id: str = "", organization_id: str = "", service: str = "tiktok") -> dict[str, Any]:
        """Find the TikTok channel + its organization, honouring an explicit id when given.

        `preferred_channel_id` is matched against channel ids first. If it does not match any id but
        equals a channel's display name / handle (e.g. a name was saved in BUFFER_CHANNEL_ID), that
        channel is used and the result reports resolved_by="name" instead of failing publishing.
        """
        orgs = self.get_organizations()
        if not orgs:
            raise BufferConfigError("No Buffer organizations found for this API key")
        if organization_id:
            orgs = [o for o in orgs if str(o["id"]) == str(organization_id)] or [{"id": organization_id, "name": organization_id}]
        available: list[dict[str, Any]] = []
        wanted = str(preferred_channel_id).strip().lower()
        name_hit: dict[str, Any] | None = None
        for org in orgs:
            channels = self.list_channels(org["id"])
            available.extend([{**c, "organization_id": org["id"]} for c in channels])
            if preferred_channel_id:
                for ch in channels:
                    if str(ch["id"]) == str(preferred_channel_id):
                        return {"channel": ch, "organization_id": org["id"], "organization_name": org.get("name", ""), "resolved_by": "id"}
                for ch in channels:
                    names = {str(ch.get("name", "")).strip().lower(), str(ch.get("displayName", "")).strip().lower()}
                    names.discard("")
                    if wanted and wanted in names and name_hit is None:
                        name_hit = {"channel": ch, "organization_id": org["id"], "organization_name": org.get("name", ""), "resolved_by": "name"}
            else:
                for ch in channels:
                    if ch["service"] == service:
                        return {"channel": ch, "organization_id": org["id"], "organization_name": org.get("name", ""), "resolved_by": "service"}
        if name_hit is not None:
            return name_hit
        if preferred_channel_id:
            raise BufferConfigError(f"BUFFER_CHANNEL_ID {preferred_channel_id} was not found in the Buffer account")
        services = sorted({c["service"] for c in available})
        raise BufferConfigError(f"No connected '{service}' channel found in Buffer (connected services: {', '.join(services) or 'none'})")

    def schedule_video(
        self,
        video_path: str | Path,
        text: str,
        due_at: datetime,
        organization_id: str = "",
        channel_id: str = "",
        thumbnail_offset_ms: int = 2500,
        poll_timeout: float = 180.0,
    ) -> dict[str, Any]:
        """Upload -> wait ready -> create scheduled post -> confirm. Returns everything needed for history."""
        resolved = self.resolve_channel(preferred_channel_id=channel_id, organization_id=organization_id)
        channel = resolved["channel"]
        org_id = resolved["organization_id"]
        if resolved.get("resolved_by") == "name":
            self.logger.warning(
                "buffer_channel_resolved_by_name",
                channel_id=str(channel["id"]),
                hint="BUFFER_CHANNEL_ID matches a channel name; set it to the channel id to avoid ambiguity",
            )
        asset = self.upload_video(video_path, org_id)
        asset_id = str(asset["id"])
        if asset.get("status") != "ready":
            asset = {**asset, **self.wait_for_asset(org_id, asset_id, timeout=poll_timeout)}
        post = self.create_post(text=text, channel_id=channel["id"], due_at=due_at, asset_id=asset_id, thumbnail_offset_ms=thumbnail_offset_ms)
        verified: dict[str, Any] | None = None
        try:
            verified = self.verify_post(str(post["id"]), org_id, channel["id"])
        except BufferError as exc:
            self.logger.warning("buffer_verify_unavailable", error=str(exc)[:200])
        return {
            "post_id": str(post["id"]),
            "asset_id": asset_id,
            "channel_id": str(channel["id"]),
            "channel_name": channel.get("displayName") or channel.get("name") or "",
            "channel_resolved_by": resolved.get("resolved_by"),
            "organization_id": org_id,
            "due_at_utc": _iso_utc(due_at),
            "post": post,
            "asset": {"id": asset_id, "status": asset.get("status"), "type": asset.get("type"), "video": asset.get("video")},
            "verified": verified,
            "verified_in_posts": verified is not None,
        }
