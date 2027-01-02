#!/usr/bin/env python3
"""Secret scan for the repository (run before every push and in CI).

Checks every text file that could be committed for credential-looking strings:
  * GitHub tokens (github_pat_..., ghp_..., gho_...), Google API keys (AIza...), AWS keys,
    OpenAI-style keys, Slack tokens, PEM private key blocks, literal Bearer tokens
  * generic `api_key = "..."`, `password: ...`, `secret=...` assignments with real-looking values
  * dangerous files that must never be committed: `.env`, `*.pem`, `*.p12`, `id_rsa`
  * optionally, the literal values of secret-looking environment variables (so a key pasted
    into a file is caught even when its format is unknown)

Placeholders such as `your_key_here`, `changeme`, `<...>` or `${...}` are allowed (see .env.example).

Usage:
    python scripts/secret_scan.py [--root PATH] [--json] [--no-env]
Exit code 0 = clean, 1 = findings.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "work",
    "out",
    "preview",
    ".remotion",
    "build",
    "dist",
    "coverage",
}
SKIP_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".bmp",
    ".mp4", ".mov", ".webm", ".mkv", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac",
    ".woff", ".woff2", ".ttf", ".otf", ".eot", ".pdf", ".zip", ".gz", ".tgz", ".7z",
    ".pyc", ".so", ".dll", ".exe", ".bin", ".db", ".sqlite",
}
MAX_FILE_BYTES = 2_000_000

# Things that look like secret assignments but are clearly placeholders.
PLACEHOLDER_RE = re.compile(
    r"(?i)(your[_\-]?|placeholder|changeme|change[_\-]?me|replace[_\-]?me|example|sample|dummy|fake|redacted|"
    r"xxx+|\*\*\*|<[^>]*>|\$\{[^}]*\}|%\(|todo|insert|required|optional|missing|not[_\-]?set|none\b|null\b)"
)

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("github_fine_grained_pat", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b")),
    ("aws_access_key_id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("openai_like_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{24,}\b")),
    ("elevenlabs_api_key", re.compile(r"\bsk_[0-9a-fA-F]{32,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("literal_bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-\.]{24,}")),
]

GENERIC_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_\-]?key|apikey|secret[_\-]?key|client[_\-]?secret|access[_\-]?token|auth[_\-]?token|refresh[_\-]?token|"
    r"password|passwd|pwd)\b\s*[:=]\s*['\"]?([A-Za-z0-9_\-\.+/=]{12,})['\"]?"
)

FORBIDDEN_FILE_NAMES = {".env", ".env.local", ".env.production", ".env.development", "id_rsa", "id_ed25519", ".npmrc", ".pypirc"}
FORBIDDEN_EXTENSIONS = {".pem", ".p12", ".pfx", ".key", ".jks", ".keystore"}
ENV_PLACEHOLDER_NAMES = {".env.example", ".env.sample", ".env.template"}


@dataclass
class Finding:
    path: str
    line: int
    rule: str
    snippet: str


def _mask(value: str) -> str:
    value = value.strip().strip("'\"")
    if len(value) <= 8:
        return "***"
    return value[:4] + "..." + value[-2:]


def _is_placeholder(value: str) -> bool:
    v = value.strip().strip("'\"")
    if not v or PLACEHOLDER_RE.search(v):
        return True
    # URL / import paths / identifiers that are not credentials
    if v.startswith(("http://", "https://", "/", "./", "~/", "@")):
        return True
    if not re.search(r"[0-9]", v):
        return True  # real secrets almost always mix letters and digits
    if re.fullmatch(r"[0-9a-f]{40,64}", v) and not re.search(r"[A-Z]", v):
        return True  # sha1/sha256 digests (integrity hashes, fingerprints)
    return False


ALLOWLIST_RE = re.compile(r"secret-scan:\s*ignore", re.IGNORECASE)


def scan_text(text: str, path: str = "<text>", env_secrets: dict[str, str] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if ALLOWLIST_RE.search(line):
            continue  # explicit inline allowlist (used only for scanner self-test fixtures)
        stripped = line.strip()
        if stripped.startswith(("#", "//", "<!--")) and "BEGIN" not in line:
            # Comments are still scanned for vendor-specific token shapes (people paste keys in comments).
            pass
        hit = False
        for rule, pattern in SECRET_PATTERNS:
            m = pattern.search(line)
            if m:
                findings.append(Finding(path, lineno, rule, _mask(m.group(0))))
                hit = True
        if not hit:
            m = GENERIC_ASSIGNMENT.search(line)
            if m and not _is_placeholder(m.group(2)):
                findings.append(Finding(path, lineno, "generic_secret_assignment", _mask(m.group(0))))
        for name, value in (env_secrets or {}).items():
            if value and len(value) >= 12 and value in line:
                findings.append(Finding(path, lineno, f"env_value:{name}", _mask(value)))
    return findings


def scan_file(path: Path, root: Path, env_secrets: dict[str, str] | None = None) -> list[Finding]:
    try:
        rel = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        rel = path.as_posix()
    name = path.name.lower()
    if name in FORBIDDEN_FILE_NAMES and name not in ENV_PLACEHOLDER_NAMES:
        return [Finding(rel, 0, "forbidden_secret_file", f"'{path.name}' must never be committed")]
    if path.suffix.lower() in FORBIDDEN_EXTENSIONS:
        return [Finding(rel, 0, "forbidden_secret_file", f"'{path.name}' looks like a key/certificate file")]
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return []
        raw = path.read_bytes()
    except OSError:
        return []
    if b"\x00" in raw[:4096]:
        return []
    text = raw.decode("utf-8", errors="replace")
    return scan_text(text, rel, env_secrets)


def iter_files(root: Path, skip_dirs: set[str] | None = None):
    skip = SKIP_DIRS | (skip_dirs or set())
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in skip)
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if p.suffix.lower() in SKIP_EXTENSIONS:
                continue
            yield p


def scan_repo(root: Path, skip_dirs: set[str] | None = None, env_secrets: dict[str, str] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    for p in iter_files(root, skip_dirs):
        findings.extend(scan_file(p, root, env_secrets))
    return findings


def environment_secrets(environ: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ if environ is None else environ
    out: dict[str, str] = {}
    for k, v in env.items():
        if re.search(r"(?i)(KEY|TOKEN|SECRET|PASSWORD|PASSWD)$", k) and v and len(v) >= 12:
            out[k] = v
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Scan the repository for committed secrets")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-env", action="store_true", help="do not compare against current environment values")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    env_secrets = {} if args.no_env else environment_secrets()
    # GitHub Actions sets GITHUB_TOKEN as a masked env var; it would match lots of text only if leaked.
    findings = scan_repo(root, env_secrets=env_secrets)
    if args.json:
        print(json.dumps({"root": str(root), "clean": not findings, "findings": [asdict(f) for f in findings]}, indent=1))
    else:
        if findings:
            print(f"SECRET SCAN FAILED: {len(findings)} finding(s)")
            for f in findings:
                loc = f"{f.path}:{f.line}" if f.line else f.path
                print(f"  [{f.rule}] {loc}  {f.snippet}")
        else:
            files = sum(1 for _ in iter_files(root))
            print(f"Secret scan clean: {files} files scanned, 0 findings.")
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
