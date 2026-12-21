"""Deterministic local privacy and secret redaction."""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{16,}\b"),
    re.compile(
        r"(?i)\b(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password|passwd)"
        r"(\s*[:=]\s*[\"']?)([^\s\"',;]{6,})([\"']?)"
    ),
)

EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")

HOME_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"/Users/[A-Za-z0-9._\-]+"),
    re.compile(r"/home/[A-Za-z0-9._\-]+"),
    re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._\-]+"),
)

IPV4_PATTERN = re.compile(r"(?<![.\d])(\d{1,3}(?:\.\d{1,3}){3})(?![.\d])")

IPV6_CANDIDATE_PATTERN = re.compile(r"(?<![0-9A-Fa-f:])([0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7})(?![0-9A-Fa-f:])")

# Shield profile (OPSEC / source-protection) deterministic patterns.
ONION_PATTERN = re.compile(r"\b[a-z2-7]{16,56}\.onion\b")
PGP_GROUPED_PATTERN = re.compile(r"\b(?:[0-9A-F]{4} ){9}[0-9A-F]{4}\b")
PGP_LABELED_PATTERN = re.compile(r"(?i)\b(pgp|gpg|fingerprint|key\s*id)(\s*[:=#]\s*)(?:0x)?([0-9A-Fa-f]{8,40})\b")
MATRIX_HANDLE_PATTERN = re.compile(r"@[A-Za-z0-9._=\-/]+:[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
MESSENGER_LABELED_PATTERN = re.compile(
    r"(?i)\b(signal|telegram|matrix|session|wickr|threema)(\s*[:=]\s*)(@?[A-Za-z0-9._+\-]{3,66})\b"
)
PHONE_E164_PATTERN = re.compile(r"(?<!\w)\+[1-9]\d{0,2}[\s.\-]?\(?\d{2,4}\)?[\s.\-]?\d{3,4}[\s.\-]?\d{3,4}\b")
GPS_COORDS_PATTERN = re.compile(
    r"(?<![.\d\-])-?(?:[1-8]?\d\.\d{4,7}|90\.0{4,7})\s*,\s*-?(?:1[0-7]\d\.\d{4,7}|[1-9]?\d\.\d{4,7}|180\.0{4,7})(?!\d)"
)
PRIVATE_KEY_HEADER_PATTERN = re.compile(
    r"-----BEGIN (?:OPENSSH|RSA|EC|DSA|PGP) PRIVATE KEY(?: BLOCK)?-----"
)

VALID_PROFILES = ("default", "shield")

_SAFE_IPS = {"127.0.0.1", "0.0.0.0", "255.255.255.255"}


def _is_redactable_ipv6(candidate: str) -> bool:
    if "::" not in candidate and candidate.count(":") < 7:
        return False
    if candidate.startswith("http") or candidate in ("::1", "::"):
        return False
    try:
        ip = ipaddress.IPv6Address(candidate)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_unspecified:
        return False
    return True


def load_ignore_patterns(repo_root: Path) -> list[str]:
    """Load custom redaction regex patterns from .labnoteignore if present."""
    ignore_path = repo_root / ".labnoteignore"
    if not ignore_path.is_file():
        return []
    patterns: list[str] = []
    for raw_line in ignore_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        patterns.append(line)
    return patterns


def _is_redactable_ipv4(candidate: str) -> bool:
    if candidate in _SAFE_IPS:
        return False
    try:
        ip = ipaddress.IPv4Address(candidate)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_unspecified:
        return False
    return True


def redact_text(
    text: str,
    extra_patterns: list[str] | None = None,
    profile: str = "default",
) -> tuple[str, dict[str, int]]:
    """Redact secrets, emails, home paths, IPv4 addresses, custom patterns, and (under shield) OPSEC identifiers.

    Returns ``(redacted_text, counts_by_category)``.
    """
    if profile not in VALID_PROFILES:
        raise ValueError(f"Unknown redaction profile {profile!r}; expected one of {VALID_PROFILES}")
    counts = {
        "secrets": 0,
        "emails": 0,
        "paths": 0,
        "ips": 0,
        "custom": 0,
    }
    if profile == "shield":
        counts["opsec"] = 0
    if not text:
        return text, counts

    result = text

    if profile == "shield":
        def _bump_opsec(replacement: str):
            def _sub(match: re.Match[str]) -> str:
                counts["opsec"] += 1
                return replacement
            return _sub

        result = PRIVATE_KEY_HEADER_PATTERN.sub(_bump_opsec("[REDACTED_PRIVATE_KEY]"), result)
        result = ONION_PATTERN.sub(_bump_opsec("[REDACTED_ONION]"), result)
        result = PGP_GROUPED_PATTERN.sub(_bump_opsec("[REDACTED_PGP]"), result)

        def _sub_pgp_labeled(match: re.Match[str]) -> str:
            counts["opsec"] += 1
            return f"{match.group(1)}{match.group(2)}[REDACTED_PGP]"

        result = PGP_LABELED_PATTERN.sub(_sub_pgp_labeled, result)
        result = MATRIX_HANDLE_PATTERN.sub(_bump_opsec("[REDACTED_HANDLE]"), result)

        def _sub_messenger(match: re.Match[str]) -> str:
            if match.group(3).startswith("[REDACTED"):
                return match.group(0)
            counts["opsec"] += 1
            return f"{match.group(1)}{match.group(2)}[REDACTED_HANDLE]"

        result = MESSENGER_LABELED_PATTERN.sub(_sub_messenger, result)
        result = PHONE_E164_PATTERN.sub(_bump_opsec("[REDACTED_PHONE]"), result)
        result = GPS_COORDS_PATTERN.sub(_bump_opsec("[REDACTED_COORDS]"), result)

        def _sub_ipv6(match: re.Match[str]) -> str:
            candidate = match.group(1)
            if not _is_redactable_ipv6(candidate):
                return candidate
            counts["ips"] += 1
            return "[REDACTED_IP]"

        result = IPV6_CANDIDATE_PATTERN.sub(_sub_ipv6, result)

    for idx, pattern in enumerate(SECRET_PATTERNS):
        if idx == len(SECRET_PATTERNS) - 1:
            def _sub_kv(match: re.Match[str]) -> str:
                val = match.group(3)
                if val.startswith("[REDACTED"):
                    return match.group(0)
                counts["secrets"] += 1
                return f"{match.group(1)}{match.group(2)}[REDACTED_SECRET]{match.group(4)}"

            result = pattern.sub(_sub_kv, result)
        else:
            def _sub_secret(match: re.Match[str]) -> str:
                counts["secrets"] += 1
                if match.group(0).lower().startswith("bearer "):
                    return "Bearer [REDACTED_SECRET]"
                return "[REDACTED_SECRET]"

            result = pattern.sub(_sub_secret, result)

    def _sub_email(match: re.Match[str]) -> str:
        counts["emails"] += 1
        return "[REDACTED_EMAIL]"

    result = EMAIL_PATTERN.sub(_sub_email, result)

    for pattern in HOME_PATH_PATTERNS:
        def _sub_path(match: re.Match[str]) -> str:
            counts["paths"] += 1
            return "~"

        result = pattern.sub(_sub_path, result)

    def _sub_ip(match: re.Match[str]) -> str:
        candidate = match.group(1)
        if not _is_redactable_ipv4(candidate):
            return candidate
        counts["ips"] += 1
        return "[REDACTED_IP]"

    result = IPV4_PATTERN.sub(_sub_ip, result)

    for raw_pattern in extra_patterns or []:
        compiled = re.compile(raw_pattern)

        def _sub_custom(match: re.Match[str]) -> str:
            counts["custom"] += 1
            return "[REDACTED_CUSTOM]"

        result = compiled.sub(_sub_custom, result)

    return result, counts


def scan_leaks(
    text: str,
    extra_patterns: list[str] | None = None,
    profile: str = "default",
) -> list[str]:
    """Return human-readable leak descriptions found in already-redacted text."""
    if profile not in VALID_PROFILES:
        raise ValueError(f"Unknown redaction profile {profile!r}; expected one of {VALID_PROFILES}")
    findings: list[str] = []
    if profile == "shield":
        if PRIVATE_KEY_HEADER_PATTERN.search(text):
            findings.append("private key block header detected")
        for match in ONION_PATTERN.finditer(text):
            findings.append(f"Tor onion address detected ({match.group(0)})")
        if PGP_GROUPED_PATTERN.search(text) or PGP_LABELED_PATTERN.search(text):
            findings.append("PGP fingerprint or key ID detected")
        for match in MATRIX_HANDLE_PATTERN.finditer(text):
            findings.append(f"Matrix handle detected ({match.group(0)})")
        for match in MESSENGER_LABELED_PATTERN.finditer(text):
            if not match.group(3).startswith("[REDACTED"):
                findings.append(f"messenger handle detected ({match.group(1)})")
        for match in PHONE_E164_PATTERN.finditer(text):
            findings.append("international phone number detected")
        for match in GPS_COORDS_PATTERN.finditer(text):
            findings.append("high-precision GPS coordinates detected")
        for match in IPV6_CANDIDATE_PATTERN.finditer(text):
            if _is_redactable_ipv6(match.group(1)):
                findings.append(f"IPv6 address detected ({match.group(1)})")

    for idx, pattern in enumerate(SECRET_PATTERNS):
        for match in pattern.finditer(text):
            if idx == len(SECRET_PATTERNS) - 1:
                if match.group(3).startswith("[REDACTED"):
                    continue
                findings.append(f"secret assignment detected ({match.group(1)})")
            else:
                if "[REDACTED" in match.group(0):
                    continue
                findings.append("secret token detected")

    for match in EMAIL_PATTERN.finditer(text):
        findings.append(f"email address detected ({match.group(0)})")

    for pattern in HOME_PATH_PATTERNS:
        for match in pattern.finditer(text):
            findings.append(f"local home path detected ({match.group(0)})")

    for match in IPV4_PATTERN.finditer(text):
        candidate = match.group(1)
        if _is_redactable_ipv4(candidate):
            findings.append(f"IPv4 address detected ({candidate})")

    for raw_pattern in extra_patterns or []:
        if re.search(raw_pattern, text):
            findings.append(f"custom ignore pattern matched ({raw_pattern})")

    return findings
