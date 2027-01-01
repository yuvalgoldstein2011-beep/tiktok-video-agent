import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
import requests

from agent.buffer_client import (
    BufferAuthError,
    BufferClient,
    BufferConfigError,
    BufferError,
    _b64,
    _iso_utc,
)
from agent.logging_utils import Logger

UTC = timezone.utc


class Resp:
    def __init__(self, status_code=200, json_data=None, text="", headers=None):
        self.status_code = status_code
        self._json = json_data
        self.text = text if text else (json.dumps(json_data) if json_data is not None else "")
        self.headers = headers or {}

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json


class RouterSession:
    """Answers Buffer GraphQL / upload requests by inspecting the query string and URL."""

    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def post(self, url, headers=None, json=None, data=None, timeout=None):
        body = data.read() if hasattr(data, "read") else data
        call = {"url": url, "headers": headers or {}, "json": json, "body": body, "timeout": timeout}
        self.calls.append(call)
        out = self.handler(call)
        if isinstance(out, Exception):
            raise out
        return out


def gql(data):
    return Resp(200, {"data": data})


def make_client(handler, **kw):
    slept = []
    session = RouterSession(handler)
    client = BufferClient("test-buffer-key", logger=Logger(quiet=True), session=session, sleep_fn=slept.append, **kw)
    return client, session, slept


def test_helpers_iso_and_base64():
    dt = datetime(2026, 6, 1, 11, 0, 0, 250000, tzinfo=UTC)
    assert _iso_utc(dt) == "2026-06-01T11:00:00.250Z"
    assert _iso_utc(datetime(2026, 6, 1, 14, 0, tzinfo=timezone(timedelta(hours=3)))) == "2026-06-01T11:00:00.000Z"
    assert _iso_utc(datetime(2026, 6, 1, 11, 0)) == "2026-06-01T11:00:00.000Z"
    assert base64.b64decode(_b64("hi")) == b"hi"


def test_missing_key_raises_config_error():
    client = BufferClient("", logger=Logger(quiet=True))
    assert client.available is False
    with pytest.raises(BufferConfigError):
        client.get_organizations()


def test_get_organizations_and_channels_shapes():
    def handler(call):
        q = call["json"]["query"]
        if "GetOrganizations" in q:
            return gql({"account": {"organizations": [{"id": "org1", "name": "Home"}, {"id": "org2", "name": "Work"}]}})
        if "GetChannels" in q:
            assert '"org1"' in q
            return gql({"channels": [{"id": "ch1", "name": "yt", "displayName": "YouTube", "service": "youtube", "avatar": "a.png", "isQueuePaused": False}, {"id": "ch2", "name": "tt", "displayName": "TikTok", "service": "TikTok", "avatar": None, "isQueuePaused": True}]})
        raise AssertionError(q)

    client, session, _ = make_client(handler)
    assert client.get_organizations() == [{"id": "org1", "name": "Home"}, {"id": "org2", "name": "Work"}]
    assert session.calls[0]["url"] == "https://api.buffer.com"
    assert session.calls[0]["headers"]["Authorization"] == "Bearer test-buffer-key"
    channels = client.list_channels("org1")
    assert channels[1] == {"id": "ch2", "name": "tt", "displayName": "TikTok", "service": "tiktok", "avatar": None, "isQueuePaused": True}
    with pytest.raises(BufferConfigError):
        client.list_channels("")


def test_channel_list_accepts_edge_union_shape():
    client, _, _ = make_client(lambda call: gql({"channels": {"edges": [{"node": {"id": "c9", "name": "tt", "displayName": "TT", "service": "tiktok", "isQueuePaused": False}}]}}))
    assert client.list_channels("org") == [{"id": "c9", "name": "tt", "displayName": "TT", "service": "tiktok", "avatar": None, "isQueuePaused": False}]


def test_graphql_retries_429_with_retry_after_then_succeeds():
    responses = [
        Resp(429, text="slow down", headers={"Retry-After": "7"}),
        Resp(502, text="bad gateway"),
        gql({"account": {"organizations": [{"id": "o", "name": "n"}]}}),
    ]
    client, session, slept = make_client(lambda call: responses.pop(0), max_retries=3)
    assert client.get_organizations() == [{"id": "o", "name": "n"}]
    assert slept[0] == 7.0 and slept[1] >= 2 and len(session.calls) == 3


def test_graphql_exhausted_retries_raise_with_status():
    client, session, slept = make_client(lambda call: Resp(503, text="down"), max_retries=2)
    with pytest.raises(BufferError) as exc:
        client.get_organizations()
    assert exc.value.status_code == 503 and len(session.calls) == 2 and len(slept) == 2


def test_graphql_auth_errors_are_immediate_and_redacted():
    for status in (401, 403):
        client, session, slept = make_client(lambda call, s=status: Resp(s, {"error": "insufficient_scope"}, text=f"denied test-buffer-key {s}"))
        with pytest.raises(BufferAuthError) as exc:
            client.get_organizations()
        assert str(status) in str(exc.value) and "test-buffer-key" not in str(exc.value)
        assert len(session.calls) == 1 and slept == []


def test_graphql_error_payload_and_bad_json():
    client, _, _ = make_client(lambda call: Resp(200, {"errors": [{"message": "Field does not exist"}]}))
    with pytest.raises(BufferError) as exc:
        client.get_organizations()
    assert "Field does not exist" in str(exc.value)
    client, _, _ = make_client(lambda call: Resp(200, None, text="<html>oops</html>"))
    with pytest.raises(BufferError):
        client.get_organizations()
    client, _, _ = make_client(lambda call: Resp(200, {"data": None}))
    with pytest.raises(BufferError):
        client.get_organizations()
    client, _, _ = make_client(lambda call: Resp(418, text="teapot"))
    with pytest.raises(BufferError) as exc:
        client.get_organizations()
    assert exc.value.status_code == 418


def test_graphql_network_exception_retried_then_raised():
    client, session, slept = make_client(lambda call: requests.ConnectionError("boom"), max_retries=2)
    with pytest.raises(BufferError):
        client.get_organizations()
    assert len(session.calls) == 2


# --------------------------------------------------------------------- uploads
def test_upload_video_uses_tus_single_request_headers(tmp_path):
    video = tmp_path / "final.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 100)

    def handler(call):
        assert call["url"] == "https://uploads.buffer.com/uploads"
        return Resp(201, {"id": "asset_1", "type": "video", "mimeType": "video/mp4", "size": 112, "status": "ready"})

    client, session, _ = make_client(handler)
    asset = client.upload_video(video, "org1", filename="my video.mp4")
    assert asset["id"] == "asset_1" and asset["status"] == "ready"
    call = session.calls[0]
    h = call["headers"]
    assert h["Authorization"] == "Bearer test-buffer-key"
    assert h["Tus-Resumable"] == "1.0.0"
    assert h["Content-Type"] == "application/offset+octet-stream"
    assert h["Upload-Length"] == str(video.stat().st_size)
    meta = dict(part.split(" ", 1) for part in h["Upload-Metadata"].split(","))
    assert base64.b64decode(meta["filename"]) == b"my video.mp4"
    assert base64.b64decode(meta["organizationId"]) == b"org1"
    assert call["body"] == video.read_bytes()


def test_upload_video_validation_and_retries(tmp_path, monkeypatch):
    import agent.buffer_client as bc

    video = tmp_path / "final.mp4"
    video.write_bytes(b"0123456789")
    client, _, _ = make_client(lambda call: Resp(201, {"id": "a"}))
    with pytest.raises(BufferError):
        client.upload_video(tmp_path / "missing.mp4", "org1")
    with pytest.raises(BufferConfigError):
        client.upload_video(video, "")
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    with pytest.raises(BufferError):
        client.upload_video(empty, "org1")
    monkeypatch.setattr(bc, "MAX_SINGLE_UPLOAD_BYTES", 5)
    with pytest.raises(BufferError) as exc:
        client.upload_video(video, "org1")
    assert "100 MB" in str(exc.value) or "above" in str(exc.value)
    monkeypatch.undo()

    # 429 and 5xx are transient and retried; 413/415 are permanent request errors and fail immediately.
    too_many = [Resp(429, text="slow", headers={"Retry-After": "2"}), Resp(502, text="bad gateway"), Resp(201, {"id": "asset_ok"})]
    client, session, slept = make_client(lambda call: too_many.pop(0), max_retries=4)
    assert client.upload_video(video, "org1")["id"] == "asset_ok"
    assert len(session.calls) == 3 and slept == [2.0, 4.0]
    for status in (413, 415):
        client, session, slept = make_client(lambda call, st=status: Resp(st, text="nope"), max_retries=4)
        with pytest.raises(BufferError) as exc:
            client.upload_video(video, "org1")
        assert exc.value.status_code == status and len(session.calls) == 1 and slept == []


def test_upload_auth_error_and_bad_payload(tmp_path):
    video = tmp_path / "final.mp4"
    video.write_bytes(b"data")
    client, session, _ = make_client(lambda call: Resp(403, text='{"error":"insufficient_scope","requiredScopes":["assets:write"]}'))
    with pytest.raises(BufferAuthError) as exc:
        client.upload_video(video, "org1")
    assert "assets:write" in str(exc.value)
    client, _, _ = make_client(lambda call: Resp(201, {"status": "ready"}))
    with pytest.raises(BufferError):
        client.upload_video(video, "org1")
    client, _, _ = make_client(lambda call: Resp(201, None, text="not json"))
    with pytest.raises(BufferError):
        client.upload_video(video, "org1")


def test_wait_for_asset_polls_until_ready_and_fails_on_failed(tmp_path):
    statuses = ["processing", "processing", "ready"]
    client, session, slept = make_client(lambda call: gql({"assets": {"edges": [{"node": {"id": "a1", "status": statuses.pop(0), "type": "video"}}]}}))
    assert client.wait_for_asset("org1", "a1", timeout=100)["status"] == "ready"
    assert len(session.calls) == 3 and slept == [5.0, 10.0]
    client, _, _ = make_client(lambda call: gql({"assets": {"edges": [{"node": {"id": "a1", "status": "failed"}}]}}))
    with pytest.raises(BufferError) as exc:
        client.wait_for_asset("org1", "a1", timeout=10)
    assert "failed processing" in str(exc.value)
    client, session, slept = make_client(lambda call: gql({"assets": {"edges": []}}))
    with pytest.raises(BufferError) as exc:
        client.wait_for_asset("org1", "ghost", timeout=12)
    # timeout 12s allows one 5s backoff before the next delay (10s) would overrun the budget
    assert "not ready" in str(exc.value) and len(slept) >= 1 and len(session.calls) >= 2


# ------------------------------------------------------------------ scheduling
def test_create_post_sends_custom_scheduled_mutation_and_parses_success():
    def handler(call):
        q = call["json"]["query"]
        assert "mutation CreatePost" in q
        return gql({"createPost": {"post": {"id": "post_1", "text": "hello", "channelId": "ch1", "dueAt": "2026-06-01T11:00:00.000Z", "status": "scheduled", "schedulingType": "automatic", "shareMode": "customScheduled", "createdAt": "2026-05-31T10:00:00.000Z", "assets": [{"id": "a1", "mimeType": "video/mp4"}]}}})

    client, session, _ = make_client(handler)
    due = datetime(2026, 6, 1, 11, 0, tzinfo=UTC)
    post = client.create_post("hello #chibi\n\nline two", "ch1", due, "a1", thumbnail_offset_ms=2500)
    assert post["id"] == "post_1" and post["status"] == "scheduled"
    q = session.calls[0]["json"]["query"]
    assert 'schedulingType: automatic' in q and 'mode: customScheduled' in q
    assert 'dueAt: "2026-06-01T11:00:00.000Z"' in q
    assert 'channelId: "ch1"' in q and 'video: { id: "a1", metadata: { thumbnailOffset: 2500 } }' in q
    assert 'text: "hello #chibi\\n\\nline two"' in q
    assert "... on PostActionSuccess" in q and "... on MutationError" in q


def test_create_post_mutation_error_and_input_validation():
    client, _, _ = make_client(lambda call: gql({"createPost": {"message": "Channel is not connected"}}))
    with pytest.raises(BufferError) as exc:
        client.create_post("hi", "ch1", datetime(2026, 6, 1, 11, tzinfo=UTC), "a1")
    assert "Channel is not connected" in str(exc.value)
    client, _, _ = make_client(lambda call: gql({"createPost": {"post": {"text": "no id"}}}))
    with pytest.raises(BufferError):
        client.create_post("hi", "ch1", datetime(2026, 6, 1, 11, tzinfo=UTC), "a1")
    client, _, _ = make_client(lambda call: (_ for _ in ()).throw(AssertionError("must not call API")))
    with pytest.raises(BufferConfigError):
        client.create_post("hi", "ch1", datetime(2026, 6, 1, 11, tzinfo=UTC), "a1", scheduling_type="queue")
    with pytest.raises(BufferConfigError):
        client.create_post("   ", "ch1", datetime(2026, 6, 1, 11, tzinfo=UTC), "a1")
    with pytest.raises(BufferConfigError):
        client.create_post("hi", "", datetime(2026, 6, 1, 11, tzinfo=UTC), "a1")
    # notification mode is allowed for personal-account fallback
    client, session, _ = make_client(lambda call: gql({"createPost": {"post": {"id": "p2"}}}))
    assert client.create_post("hi", "ch1", datetime(2026, 6, 1, 11, tzinfo=UTC), "a1", scheduling_type="notification")["id"] == "p2"
    assert "schedulingType: notification" in session.calls[0]["json"]["query"]


def test_get_recent_posts_and_verify_post():
    def handler(call):
        q = call["json"]["query"]
        assert "posts(input" in q
        return gql({"posts": {"edges": [{"node": {"id": "p1", "status": "scheduled"}}, {"node": {"id": "p2", "status": "sent", "sentAt": "2026-06-01T11:00:05Z"}}]}})

    client, session, _ = make_client(handler)
    assert client.verify_post("p2", "org1", "ch1")["status"] == "sent"
    assert client.verify_post("missing", "org1", "ch1") is None
    q = session.calls[0]["json"]["query"]
    assert 'channelIds: ["ch1"]' in q and "sort: [{ field: dueAt, direction: desc }]" in q


def test_resolve_channel_honours_ids_and_errors_when_absent():
    def handler(call):
        q = call["json"]["query"]
        if "GetOrganizations" in q:
            return gql({"account": {"organizations": [{"id": "org1", "name": "One"}, {"id": "org2", "name": "Two"}]}})
        if "GetChannels" in q:
            if '"org1"' in q:
                return gql({"channels": [{"id": "yt1", "name": "yt", "displayName": "YT", "service": "youtube", "isQueuePaused": False}]})
            return gql({"channels": [{"id": "tt2", "name": "tt", "displayName": "TikTok Two", "service": "tiktok", "isQueuePaused": False}]})
        raise AssertionError(q)

    client, session, _ = make_client(handler)
    res = client.resolve_channel()
    assert res["organization_id"] == "org2" and res["channel"]["id"] == "tt2"
    res = client.resolve_channel(preferred_channel_id="yt1", organization_id="org1")
    assert res["organization_id"] == "org1" and res["channel"]["service"] == "youtube"
    assert res["resolved_by"] == "id"
    # A display name saved in BUFFER_CHANNEL_ID still resolves (case-insensitively), flagged as resolved_by="name".
    res = client.resolve_channel(preferred_channel_id="tiktok two")
    assert res["channel"]["id"] == "tt2" and res["resolved_by"] == "name" and res["organization_id"] == "org2"
    with pytest.raises(BufferConfigError) as exc:
        client.resolve_channel(preferred_channel_id="nope")
    assert "not found" in str(exc.value)

    bare, _, _ = make_client(lambda call: gql({"account": {"organizations": []}}))
    with pytest.raises(BufferConfigError):
        bare.resolve_channel()
    only_yt, _, _ = make_client(handler)
    with pytest.raises(BufferConfigError) as exc:
        only_yt.resolve_channel(service="instagram")
    assert "connected services" in str(exc.value)


def test_schedule_video_end_to_end(tmp_path):
    video = tmp_path / "final.mp4"
    video.write_bytes(b"fake-mp4-bytes")
    polls = {"n": 0}

    def handler(call):
        if call["url"].startswith("https://uploads.buffer.com"):
            return Resp(201, {"id": "asset_9", "type": "video", "status": "processing", "mimeType": "video/mp4"})
        q = call["json"]["query"]
        if "GetOrganizations" in q:
            return gql({"account": {"organizations": [{"id": "org1", "name": "Home"}]}})
        if "GetChannels" in q:
            return gql({"channels": [{"id": "ch1", "name": "tt", "displayName": "My TikTok", "service": "tiktok", "isQueuePaused": False}]})
        if "GetAssets" in q:
            polls["n"] += 1
            return gql({"assets": {"edges": [{"node": {"id": "asset_9", "status": "ready" if polls["n"] > 1 else "processing", "type": "video"}}]}})
        if "CreatePost" in q:
            return gql({"createPost": {"post": {"id": "post_77", "text": "caption", "channelId": "ch1", "dueAt": "2026-06-01T11:00:00.000Z", "status": "scheduled", "schedulingType": "automatic", "shareMode": "customScheduled", "createdAt": "2026-05-31T09:00:00Z", "assets": [{"id": "asset_9", "mimeType": "video/mp4"}]}}})
        if "GetPosts" in q:
            return gql({"posts": {"edges": [{"node": {"id": "post_77", "status": "scheduled", "channelId": "ch1", "dueAt": "2026-06-01T11:00:00.000Z"}}]}})
        raise AssertionError(q)

    client, session, slept = make_client(handler)
    due = datetime(2026, 6, 1, 14, 0, tzinfo=timezone(timedelta(hours=3)))
    res = client.schedule_video(video, "caption", due, organization_id="", channel_id="", thumbnail_offset_ms=2500)
    assert res["post_id"] == "post_77"
    assert res["asset"]["status"] == "ready" and res["asset_id"] == "asset_9"
    assert res["channel_id"] == "ch1" and res["channel_name"] == "My TikTok" and res["organization_id"] == "org1"
    assert res["due_at_utc"] == "2026-06-01T11:00:00.000Z"
    assert res["verified_in_posts"] is True and res["verified"]["id"] == "post_77"
    assert res["post"]["id"] == "post_77"
    assert slept == [5.0] and polls["n"] == 2


def test_schedule_video_still_returns_post_when_verify_fails(tmp_path):
    video = tmp_path / "final.mp4"
    video.write_bytes(b"data")

    def handler(call):
        if call["url"].startswith("https://uploads.buffer.com"):
            return Resp(201, {"id": "asset_1", "status": "ready"})
        q = call["json"]["query"]
        if "GetOrganizations" in q:
            return gql({"account": {"organizations": [{"id": "org1", "name": "Home"}]}})
        if "GetChannels" in q:
            return gql({"channels": [{"id": "ch1", "name": "tt", "displayName": "TT", "service": "tiktok", "isQueuePaused": False}]})
        if "CreatePost" in q:
            return gql({"createPost": {"post": {"id": "post_5"}}})
        if "GetPosts" in q:
            return Resp(503, text="temporarily unavailable")
        raise AssertionError(q)

    client, _, slept = make_client(handler, max_retries=1)
    res = client.schedule_video(video, "caption", datetime(2026, 6, 1, 11, tzinfo=UTC))
    assert res["post_id"] == "post_5" and res["verified"] is None and res["verified_in_posts"] is False
