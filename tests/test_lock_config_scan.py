import json
import os
import time

import pytest

from agent.config import Config, load_config
from agent.lock import FileLock, LockError


# ------------------------------------------------------------------------ lock
def test_lock_acquire_blocks_second_holder_and_releases(tmp_path):
    lock_path = tmp_path / "agent.lock"
    first = FileLock(lock_path, wait_seconds=0.1)
    first.acquire()
    assert lock_path.exists()
    assert json.loads(lock_path.read_text(encoding="utf-8"))["pid"] == os.getpid()
    second = FileLock(lock_path, wait_seconds=0.15)
    with pytest.raises(LockError):
        second.acquire()
    first.release()
    assert not lock_path.exists()
    with FileLock(lock_path, wait_seconds=0.1) as third:
        assert lock_path.exists()
    assert not lock_path.exists()


def test_lock_context_manager_releases_on_exception(tmp_path):
    lock_path = tmp_path / "agent.lock"
    with pytest.raises(RuntimeError):
        with FileLock(lock_path, wait_seconds=0.1):
            raise RuntimeError("boom")
    assert not lock_path.exists()


def test_stale_lock_left_by_dead_process_is_broken(tmp_path):
    lock_path = tmp_path / "agent.lock"
    lock_path.write_text(json.dumps({"pid": 999999, "token": "dead", "created": time.time() - 10}), encoding="utf-8")
    lock = FileLock(lock_path, stale_seconds=3600, wait_seconds=0.1)
    lock.acquire()
    try:
        info = json.loads(lock_path.read_text(encoding="utf-8"))
        assert info["pid"] == os.getpid() and info["token"] != "dead"
    finally:
        lock.release()


def test_old_lock_beyond_stale_seconds_is_broken_even_if_pid_alive(tmp_path):
    lock_path = tmp_path / "agent.lock"
    lock_path.write_text(json.dumps({"pid": os.getpid(), "token": "old", "created": time.time() - 9999}), encoding="utf-8")
    old = time.time() - 9999
    os.utime(lock_path, (old, old))  # staleness is measured from the lock file's mtime
    lock = FileLock(lock_path, stale_seconds=10, wait_seconds=0.1)
    lock.acquire()
    lock.release()


def test_release_does_not_delete_someone_elses_lock(tmp_path):
    lock_path = tmp_path / "agent.lock"
    lock = FileLock(lock_path, wait_seconds=0.1)
    lock.acquire()
    lock_path.write_text(json.dumps({"pid": 12345, "token": "other", "created": time.time()}), encoding="utf-8")
    lock.release()
    assert lock_path.exists(), "a holder must only remove its own lock token"
    lock_path.unlink()


# ---------------------------------------------------------------------- config
def test_load_config_reads_settings_and_env(tmp_path, clean_env):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.json").write_text((__import__("pathlib").Path(__file__).parent.parent / "config" / "settings.json").read_text(encoding="utf-8"), encoding="utf-8")
    clean_env.setenv("GEMINI_API_KEY", "  test-key-value  ")
    clean_env.setenv("BUFFER_API_KEY", "buf-key")
    clean_env.setenv("ALLOW_OFFLINE_STORY", "yes")
    cfg = load_config(tmp_path)
    assert isinstance(cfg, Config)
    assert cfg.gemini_api_key == "test-key-value"
    assert cfg.buffer_api_key == "buf-key"
    assert cfg.allow_offline_story is True
    assert cfg.timezone_name == "Asia/Jerusalem"
    assert cfg.style_id == "chibi_absurd_pov"
    assert cfg.narrator_provider == "elevenlabs"
    assert cfg.narrator_voice == "Cx1u6YPIa1SPiAbYj3gJ"
    assert cfg.elevenlabs_voice_id == "Cx1u6YPIa1SPiAbYj3gJ"
    assert cfg.narrator_fallback_voice == "en-GB-RyanNeural"
    assert cfg.edge_narrator_voice == "en-GB-RyanNeural"
    assert cfg.narrator_rate == "+6%"
    assert cfg.elevenlabs_model == "eleven_multilingual_v2"
    assert cfg.gemini_model == "gemini-3.5-flash"
    assert cfg.state_dir == tmp_path / "state"
    assert cfg.work_dir == tmp_path / "work"
    assert cfg.out_dir == tmp_path / "out"
    assert cfg.video["width"] == 1080 and cfg.video["height"] == 1920
    assert cfg.get("schedule.slots") == ["04:00", "14:00"]
    assert cfg.get("nope.missing", "fallback") == "fallback"
    status = cfg.secret_status()
    assert status["GEMINI_API_KEY"] is True and status["BUFFER_API_KEY"] is True and status["GITHUB_TOKEN"] is False
    assert status["ELEVENLABS_API_KEY"] is False
    assert all(isinstance(v, bool) for v in status.values())


def test_narrator_provider_and_elevenlabs_overrides(tmp_path, clean_env):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.json").write_text((__import__("pathlib").Path(__file__).parent.parent / "config" / "settings.json").read_text(encoding="utf-8"), encoding="utf-8")
    clean_env.setenv("ELEVENLABS_API_KEY", "  el-key  ")
    clean_env.setenv("ELEVENLABS_VOICE_ID", "VoiceIdFromEnv123456")
    cfg = load_config(tmp_path)
    assert cfg.elevenlabs_api_key == "el-key"
    assert cfg.secret_status()["ELEVENLABS_API_KEY"] is True
    assert cfg.narrator_voice == "VoiceIdFromEnv123456"
    assert cfg.elevenlabs_voice_id == "VoiceIdFromEnv123456"
    # An explicit Edge narrator voice disables the ElevenLabs request path.
    clean_env.setenv("TTS_NARRATOR_VOICE", "en-GB-SoniaNeural")
    cfg2 = load_config(tmp_path)
    assert cfg2.narrator_voice == "en-GB-SoniaNeural"
    assert cfg2.elevenlabs_voice_id is None
    assert cfg2.edge_narrator_voice == "en-GB-SoniaNeural"
    # Provider override to edge forces the free fallback even with a valid ElevenLabs voice ID.
    clean_env.delenv("TTS_NARRATOR_VOICE", raising=False)
    clean_env.setenv("TTS_NARRATOR_PROVIDER", "edge")
    cfg3 = load_config(tmp_path)
    assert cfg3.narrator_provider == "edge"
    assert cfg3.elevenlabs_voice_id is None
    assert cfg3.edge_narrator_voice == "en-GB-RyanNeural"
    # Invalid voice values fall back to the reserved Edge narrator voice.
    clean_env.setenv("TTS_NARRATOR_PROVIDER", "elevenlabs")
    clean_env.setenv("TTS_NARRATOR_VOICE", "not a voice")
    cfg4 = load_config(tmp_path)
    assert cfg4.narrator_voice == "en-GB-RyanNeural"
    assert cfg4.elevenlabs_voice_id is None


def test_env_overrides_and_dotenv_do_not_override_real_env(tmp_path, clean_env):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.json").write_text((__import__("pathlib").Path(__file__).parent.parent / "config" / "settings.json").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / ".env").write_text("# comment\nGEMINI_API_KEY=from-dotenv\nTTS_NARRATOR_VOICE=en-GB-SoniaNeural\nBAD LINE\n", encoding="utf-8")
    cfg = load_config(tmp_path)
    assert cfg.gemini_api_key == "from-dotenv"
    assert cfg.narrator_voice == "en-GB-SoniaNeural"
    clean_env.setenv("GEMINI_API_KEY", "from-env")
    clean_env.setenv("GEMINI_MODEL", "gemini-test-model")
    cfg2 = load_config(tmp_path)
    assert cfg2.gemini_api_key == "from-env"
    assert cfg2.gemini_model == "gemini-test-model"


def test_style_catalog_loads(tmp_path, make_config):
    cfg = make_config()
    catalog = cfg.style_catalog
    assert isinstance(catalog, dict) and catalog.get("story_formula")


# ---------------------------------------------------------------- secret scan
def test_secret_scan_detects_real_looking_secrets(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(__import__("pathlib").Path(__file__).parent.parent / "scripts"))
    import secret_scan

    gh_pat = "github" + "_pat_" + "A1b2C3d4E5" * 3
    google = "AI" + "za" + "Sy" + "9x" * 15
    pem = "-----BEGIN " + "RSA PRIVATE KEY-----"
    bearer = "Bearer " + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4"
    aws = "AKIA" + "IOSFODNN7EXAMPLE"
    elevenlabs = "sk_" + "0123456789abcdef" * 3
    bad_file = "\n".join(
        [
            "title = 'clean'",
            f"token = '{gh_pat}'",
            f"key: {google}",
            pem,
            f"Authorization: {bearer}",
            f"aws_key_id = {aws}",
            'API_KEY = "r3alS3cretValu3xyz"',  # secret-scan: ignore (fixture: literal fake secret for the scanner test)
            "password: hunter2hunter2hunter2",  # secret-scan: ignore (fixture)
            f"xi_api_key = {elevenlabs}",
        ]
    )
    findings = secret_scan.scan_text(bad_file, "leak.txt")
    rules = {f.rule for f in findings}
    assert {
        "github_fine_grained_pat",
        "google_api_key",
        "private_key_block",
        "literal_bearer_token",
        "aws_access_key_id",
        "generic_secret_assignment",
        "elevenlabs_api_key",
    } <= rules
    assert all(f.line in (2, 3, 4, 5, 6, 7, 8, 9) for f in findings if f.rule != "private_key_block" and f.rule != "aws_access_key_id")


def test_secret_scan_allows_placeholders_and_normal_code():
    import sys

    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent / "scripts"))
    import secret_scan

    clean = "\n".join(
        [
            "GEMINI_API_KEY=your_gemini_api_key_here",
            "ELEVENLABS_API_KEY=your_elevenlabs_api_key_here",
            "BUFFER_API_KEY=changeme",
            'api_key = os.environ.get("GEMINI_API_KEY", "")',
            "token = '${GITHUB_TOKEN}'",
            'password = "<redacted>"',
            'secret = "placeholder-not-a-real-secret"',
            "# bearer authentication is documented in the README",
            'integrity_hash = "' + "ab12" * 12 + '"',
            'example = "AIza..."',
            'api_key = ""',
        ]
    )
    assert secret_scan.scan_text(clean, "ok.py") == []


def test_secret_scan_flags_forbidden_files_and_env_values(tmp_path):
    import sys

    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent / "scripts"))
    import secret_scan

    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / ".env").write_text("GEMINI_API_KEY=whatever12345\n", encoding="utf-8")
    (tmp_path / "server.pem").write_text("x\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("GEMINI_API_KEY=your_key_here\n", encoding="utf-8")
    (tmp_path / "code.py").write_text("value = 'AbCdEf123456GhIjKlMnOp'\n", encoding="utf-8")
    findings = secret_scan.scan_repo(tmp_path, env_secrets={"MY_CUSTOM_TOKEN": "AbCdEf123456GhIjKlMnOp"})
    rules = {f.rule for f in findings}
    assert "forbidden_secret_file" in rules
    assert "env_value:MY_CUSTOM_TOKEN" in rules
    env_findings = [f for f in findings if f.path == "sub/.env"]
    assert env_findings and env_findings[0].rule == "forbidden_secret_file"
    # .env.example placeholders are fine
    assert not [f for f in findings if f.path == ".env.example"]
    # nothing secret is printed in full
    assert all("AbCdEf123456GhIjKlMnOp" not in f.snippet for f in findings)


def test_repository_tree_is_clean(repo_root, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    import sys

    sys.path.insert(0, str(repo_root / "scripts"))
    import secret_scan

    # Do not compare against the developer's real environment here; CI runs the CLI for that.
    findings = secret_scan.scan_repo(repo_root)
    assert findings == [], [f"{f.path}:{f.line} [{f.rule}] {f.snippet}" for f in findings[:10]]
