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

_SAFE_IPS = {"127.0.0.1", "0.0.0.0", "255.255.255.255"}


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
) -> tuple[str, dict[str, int]]:
    """Redact secrets, emails, home paths, IPv4 addresses, and custom patterns.

    Returns ``(redacted_text, counts_by_category)``.
    """
    counts = {
        "secrets": 0,
        "emails": 0,
        "paths": 0,
        "ips": 0,
        "custom": 0,
    }
    if not text:
        return text, counts

    result = text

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


def scan_leaks(text: str, extra_patterns: list[str] | None = None) -> list[str]:
    """Return human-readable leak descriptions found in already-redacted text."""
    findings: list[str] = []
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
