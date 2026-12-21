"""Offline decision distillation and git context helpers."""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from labnote.adapters import AgentSession
from labnote.redact import redact_text

_DECISION_RE = re.compile(
    r"(?i)\b(decided|choose|chose|chosen|use|using|used|switched|selected|set|kept|"
    r"calibrated|normalized|filtered|threshold|tolerance|window|schema|license|"
    r"parameter|method|algorithm|regression|median|mean|outlier|baseline|default)\b"
)

_REJECTED_RE = re.compile(
    r"(?i)\b(skip|skipped|avoid|avoided|reject|rejected|dropped|drop|instead of|"
    r"rather than|ruled out|did not use|didn't use|do not use|don't use|exclude|"
    r"excluded|replaced|deprecated|not using|never)\b"
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass
class DecisionEntry:
    id: str
    commit_sha: str
    commit_subject: str
    recorded_at: str
    agents: list[str]
    models: list[str]
    files_changed: list[str]
    intent_summary: str
    key_decisions: list[str]
    alternatives_rejected: list[str]
    redaction_counts: dict[str, int] = field(default_factory=dict)
    human_verified: bool = False
    verification_notes: str = ""
    session_ids: list[str] = field(default_factory=list)
    started_at: str | None = None
    ended_at: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> DecisionEntry:
        return cls(
            id=str(data["id"]),
            commit_sha=str(data.get("commit_sha", "uncommitted")),
            commit_subject=str(data.get("commit_subject", "")),
            recorded_at=str(data.get("recorded_at", "")),
            agents=list(data.get("agents", [])),
            models=list(data.get("models", [])),
            files_changed=list(data.get("files_changed", [])),
            intent_summary=str(data.get("intent_summary", "")),
            key_decisions=list(data.get("key_decisions", [])),
            alternatives_rejected=list(data.get("alternatives_rejected", [])),
            redaction_counts=dict(data.get("redaction_counts", {})),
            human_verified=bool(data.get("human_verified", False)),
            verification_notes=str(data.get("verification_notes", "")),
            session_ids=list(data.get("session_ids", [])),
            started_at=data.get("started_at"),
            ended_at=data.get("ended_at"),
        )


def _run_git(repo_root: Path, args: list[str]) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def git_context(repo_root: Path, rev: str = "HEAD") -> dict[str, object]:
    """Read commit metadata and changed files safely, even before the first commit."""
    sha = _run_git(repo_root, ["rev-parse", "--short", rev]) or "uncommitted"
    subject = _run_git(repo_root, ["log", "-1", "--format=%s", rev]) or ""
    files_raw = None
    if sha != "uncommitted":
        files_raw = _run_git(repo_root, ["diff-tree", "--no-commit-id", "--name-only", "-r", rev])
    if not files_raw:
        files_raw = _run_git(repo_root, ["diff", "--cached", "--name-only"])
    files = [line.strip() for line in (files_raw or "").splitlines() if line.strip()]
    return {
        "commit_sha": sha,
        "commit_subject": subject,
        "files_changed": files,
    }


def _unique_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip()
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out


def _normalize_file_path(
    raw: str,
    repo_root: Path,
    extra_patterns: list[str] | None,
    profile: str = "default",
) -> str:
    candidate = raw.strip()
    try:
        resolved_root = repo_root.resolve()
        p = Path(candidate)
        if p.is_absolute():
            try:
                return str(p.resolve().relative_to(resolved_root))
            except ValueError:
                pass
    except OSError:
        pass
    redacted, _ = redact_text(candidate, extra_patterns, profile=profile)
    return redacted


def _split_candidates(text: str) -> list[str]:
    cleaned_lines: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("```"):
            continue
        s = re.sub(r"^[-*•]\s+", "", s)
        s = re.sub(r"^\d+[.)]\s+", "", s)
        cleaned_lines.append(s)
    joined = "\n".join(cleaned_lines)
    parts = [_p.strip() for _p in _SENTENCE_SPLIT_RE.split(joined) if _p.strip()]
    return [p for p in parts if 20 <= len(p) <= 280]


def _merge_counts(target: dict[str, int], delta: dict[str, int]) -> None:
    for key, val in delta.items():
        target[key] = target.get(key, 0) + val


def _filter_sessions_for_files(
    sessions: list[AgentSession],
    git_files: list[str],
    repo_root: Path,
) -> list[AgentSession]:
    if not git_files:
        return sessions
    git_set = set(git_files)
    matched: list[AgentSession] = []
    for sess in sessions:
        normalized = {_normalize_file_path(f, repo_root, None) for f in sess.files_touched}
        if normalized & git_set:
            matched.append(sess)
    return matched if matched else sessions


def distill_sessions(
    sessions: list[AgentSession],
    repo_root: Path,
    extra_patterns: list[str] | None = None,
    explicit_sessions: bool = False,
    verify_human_note: str | None = None,
    profile: str = "default",
) -> DecisionEntry:
    """Scrub sessions locally and distill one structured DecisionEntry."""
    ctx = git_context(repo_root)
    commit_sha = str(ctx["commit_sha"])
    commit_subject = str(ctx["commit_subject"])
    git_files = list(ctx["files_changed"])  # type: ignore[arg-type]

    selected = (
        sessions
        if explicit_sessions
        else _filter_sessions_for_files(sessions, git_files, repo_root)
    )

    counts = {"secrets": 0, "emails": 0, "paths": 0, "ips": 0, "custom": 0}
    if profile == "shield":
        counts["opsec"] = 0
    agents: list[str] = []
    models: list[str] = []
    session_ids: list[str] = []
    touched_files: list[str] = []
    user_prompts: list[str] = []
    key_decisions: list[str] = []
    alternatives_rejected: list[str] = []
    starts: list[str] = []
    ends: list[str] = []

    for sess in selected:
        agents.append(sess.agent)
        models.extend(sess.models)
        session_ids.append(sess.session_id)
        if sess.started_at:
            starts.append(sess.started_at)
        if sess.ended_at:
            ends.append(sess.ended_at)
        for fp in sess.files_touched:
            touched_files.append(_normalize_file_path(fp, repo_root, extra_patterns, profile=profile))

        for turn in sess.turns:
            if turn.model:
                models.append(turn.model)
            if not turn.text:
                continue
            safe_text, delta = redact_text(turn.text, extra_patterns, profile=profile)
            _merge_counts(counts, delta)

            if turn.role == "user":
                compact = re.sub(r"\s+", " ", safe_text).strip()
                if compact:
                    user_prompts.append(compact)

            for sentence in _split_candidates(safe_text):
                if _REJECTED_RE.search(sentence):
                    alternatives_rejected.append(sentence)
                elif _DECISION_RE.search(sentence):
                    key_decisions.append(sentence)

    all_files = _unique_preserve(
        [
            _normalize_file_path(f, repo_root, extra_patterns, profile=profile)
            for f in (git_files + touched_files)
            if not f.startswith(".labnote")
            and f not in ("PROVENANCE.md", "ro-crate-metadata.json")
        ]
    )

    if user_prompts:
        intent_raw = user_prompts[0]
        if len(intent_raw) > 260:
            intent_raw = intent_raw[:257].rstrip() + "..."
        intent_summary = intent_raw
    elif commit_subject:
        intent_summary, delta = redact_text(commit_subject, extra_patterns, profile=profile)
        _merge_counts(counts, delta)
    else:
        intent_summary = "AI-assisted session recorded without explicit prompt text."

    safe_subject, subj_delta = redact_text(commit_subject, extra_patterns, profile=profile)
    _merge_counts(counts, subj_delta)

    safe_note = ""
    if verify_human_note:
        safe_note, note_delta = redact_text(verify_human_note, extra_patterns, profile=profile)
        _merge_counts(counts, note_delta)

    digest_input = f"{commit_sha}|{'|'.join(sorted(session_ids))}|{intent_summary}"
    entry_id = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:12]

    return DecisionEntry(
        id=entry_id,
        commit_sha=commit_sha,
        commit_subject=safe_subject,
        recorded_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        agents=_unique_preserve(agents),
        models=_unique_preserve(models),
        files_changed=all_files,
        intent_summary=intent_summary,
        key_decisions=_unique_preserve(key_decisions)[:8],
        alternatives_rejected=_unique_preserve(alternatives_rejected)[:6],
        redaction_counts=counts,
        human_verified=verify_human_note is not None,
        verification_notes=safe_note,
        session_ids=_unique_preserve(session_ids),
        started_at=min(starts) if starts else None,
        ended_at=max(ends) if ends else None,
    )
