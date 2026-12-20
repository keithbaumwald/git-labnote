"""Session parsers for Claude Code, Codex CLI, generic JSON, and Markdown transcripts."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_FILE_EDIT_TOOLS = {
    "Edit",
    "Write",
    "MultiEdit",
    "NotebookEdit",
    "apply_patch",
    "write_file",
    "edit_file",
    "create_file",
}


@dataclass
class AgentTurn:
    timestamp: str
    role: str
    text: str
    model: str | None = None
    tool_calls: list[str] = field(default_factory=list)
    files_touched: list[str] = field(default_factory=list)


@dataclass
class AgentSession:
    session_id: str
    agent: str
    source_path: str
    cwd: str | None = None
    git_branch: str | None = None
    models: list[str] = field(default_factory=list)
    started_at: str | None = None
    ended_at: str | None = None
    turns: list[AgentTurn] = field(default_factory=list)
    files_touched: list[str] = field(default_factory=list)


def _unique_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _update_bounds(session: AgentSession, ts: str | None) -> None:
    if not ts:
        return
    if session.started_at is None or ts < session.started_at:
        session.started_at = ts
    if session.ended_at is None or ts > session.ended_at:
        session.ended_at = ts


def _extract_patch_paths(text: str) -> list[str]:
    paths: list[str] = []
    for line in text.splitlines():
        for prefix in ("*** Update File: ", "*** Add File: ", "*** Delete File: ", "+++ b/"):
            if line.startswith(prefix):
                candidate = line[len(prefix):].strip()
                if candidate and candidate != "/dev/null":
                    paths.append(candidate)
    return paths


def parse_claude_code(path: Path) -> AgentSession:
    """Parse a Claude Code JSONL session log."""
    session = AgentSession(
        session_id=path.stem,
        agent="claude-code",
        source_path=str(path),
    )
    models: list[str] = []
    files: list[str] = []

    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            obj: dict[str, Any] = json.loads(raw_line)
        except json.JSONDecodeError:
            continue

        if obj.get("sessionId"):
            session.session_id = str(obj["sessionId"])
        if obj.get("cwd") and not session.cwd:
            session.cwd = str(obj["cwd"])
        if obj.get("gitBranch") and not session.git_branch:
            session.git_branch = str(obj["gitBranch"])

        rec_type = obj.get("type")
        if rec_type not in ("user", "assistant"):
            continue
        if obj.get("isSidechain"):
            continue

        message = obj.get("message")
        if not isinstance(message, dict):
            continue

        role = str(message.get("role") or rec_type)
        model = message.get("model")
        if isinstance(model, str) and model and model != "<synthetic>":
            models.append(model)
        else:
            model = None

        ts = str(obj.get("timestamp") or "")
        _update_bounds(session, ts)

        content = message.get("content")
        text_parts: list[str] = []
        tool_calls: list[str] = []
        turn_files: list[str] = []

        if isinstance(content, str):
            text_parts.append(content)
        elif isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "text":
                    t = block.get("text")
                    if isinstance(t, str) and t.strip():
                        text_parts.append(t.strip())
                elif btype == "tool_use":
                    name = str(block.get("name") or "")
                    if name:
                        tool_calls.append(name)
                    inp = block.get("input")
                    if isinstance(inp, dict) and name in _FILE_EDIT_TOOLS:
                        fp = inp.get("file_path") or inp.get("path") or inp.get("notebook_path")
                        if isinstance(fp, str) and fp.strip():
                            turn_files.append(fp.strip())

        if not text_parts and not tool_calls:
            continue

        files.extend(turn_files)
        session.turns.append(
            AgentTurn(
                timestamp=ts,
                role=role,
                text="\n".join(text_parts).strip(),
                model=model,
                tool_calls=_unique_preserve(tool_calls),
                files_touched=_unique_preserve(turn_files),
            )
        )

    session.models = _unique_preserve(models)
    session.files_touched = _unique_preserve(files)
    return session


def parse_codex(path: Path) -> AgentSession:
    """Parse an OpenAI Codex CLI JSONL session log."""
    session = AgentSession(
        session_id=path.stem,
        agent="codex-cli",
        source_path=str(path),
    )
    models: list[str] = []
    files: list[str] = []
    current_model: str | None = None

    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            obj: dict[str, Any] = json.loads(raw_line)
        except json.JSONDecodeError:
            continue

        rec_type = obj.get("type")
        ts = str(obj.get("timestamp") or "")
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}

        if rec_type == "session_meta":
            if payload.get("id"):
                session.session_id = str(payload["id"])
            if payload.get("cwd"):
                session.cwd = str(payload["cwd"])
            if payload.get("model"):
                current_model = str(payload["model"])
                models.append(current_model)
            git_info = payload.get("git")
            if isinstance(git_info, dict) and git_info.get("branch"):
                session.git_branch = str(git_info["branch"])
            _update_bounds(session, str(payload.get("timestamp") or ts))
            continue

        if rec_type == "turn_context":
            if payload.get("model"):
                current_model = str(payload["model"])
                models.append(current_model)
            if payload.get("cwd") and not session.cwd:
                session.cwd = str(payload["cwd"])
            continue

        if rec_type == "response_item":
            _update_bounds(session, ts)
            ptype = payload.get("type")
            if ptype == "message":
                role = str(payload.get("role") or "assistant")
                if role not in ("user", "assistant"):
                    continue
                text_parts: list[str] = []
                for item in payload.get("content") or []:
                    if isinstance(item, dict) and item.get("type") in ("input_text", "output_text", "text"):
                        txt = item.get("text")
                        if isinstance(txt, str) and txt.strip():
                            text_parts.append(txt.strip())
                if text_parts:
                    session.turns.append(
                        AgentTurn(
                            timestamp=ts,
                            role=role,
                            text="\n".join(text_parts),
                            model=current_model if role == "assistant" else None,
                        )
                    )
            elif ptype in ("function_call", "custom_tool_call"):
                tool_name = str(payload.get("name") or "")
                args_raw = payload.get("arguments") or payload.get("input") or ""
                if not isinstance(args_raw, str):
                    args_raw = json.dumps(args_raw)
                turn_files = _extract_patch_paths(args_raw)
                if not turn_files and args_raw.startswith("{"):
                    try:
                        parsed_args = json.loads(args_raw)
                        if isinstance(parsed_args, dict):
                            for key in ("file_path", "path", "patch"):
                                val = parsed_args.get(key)
                                if isinstance(val, str):
                                    if key == "patch":
                                        turn_files.extend(_extract_patch_paths(val))
                                    elif val.strip():
                                        turn_files.append(val.strip())
                    except json.JSONDecodeError:
                        pass
                files.extend(turn_files)
                if tool_name or turn_files:
                    session.turns.append(
                        AgentTurn(
                            timestamp=ts,
                            role="assistant",
                            text="",
                            model=current_model,
                            tool_calls=[tool_name] if tool_name else [],
                            files_touched=_unique_preserve(turn_files),
                        )
                    )
            continue

        if rec_type == "event_msg":
            _update_bounds(session, ts)
            etype = payload.get("type")
            if etype == "user_message" and isinstance(payload.get("message"), str):
                session.turns.append(
                    AgentTurn(timestamp=ts, role="user", text=payload["message"].strip())
                )
            elif etype == "agent_message" and isinstance(payload.get("message"), str):
                session.turns.append(
                    AgentTurn(
                        timestamp=ts,
                        role="assistant",
                        text=payload["message"].strip(),
                        model=current_model,
                    )
                )

    session.models = _unique_preserve(models)
    session.files_touched = _unique_preserve(files)
    return session


_MD_ROLE_RE = re.compile(
    r"^(?:#{1,4}\s+|\*\*)(user|assistant|human|cursor|copilot|gemini|claude)(?:\*\*:?|:)?\s*$",
    re.IGNORECASE,
)


def _normalize_role(label: str) -> str:
    low = label.lower().strip()
    if low in ("user", "human"):
        return "user"
    return "assistant"


def parse_generic(path: Path) -> AgentSession:
    """Parse a generic JSON transcript or Cursor/Markdown chat export."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    stripped = raw.lstrip()

    if path.suffix.lower() == ".json" or stripped.startswith("{"):
        data = json.loads(raw)
        agent = str(data.get("agent") or "generic-json")
        default_model = data.get("model")
        models: list[str] = [str(default_model)] if default_model else []
        files: list[str] = list(data.get("files_touched") or [])
        session = AgentSession(
            session_id=str(data.get("session_id") or path.stem),
            agent=agent,
            source_path=str(path),
            cwd=data.get("cwd"),
            git_branch=data.get("git_branch"),
        )
        for item in data.get("turns") or []:
            if not isinstance(item, dict):
                continue
            role = _normalize_role(str(item.get("role") or "user"))
            model = item.get("model") or (default_model if role == "assistant" else None)
            if isinstance(model, str) and model:
                models.append(model)
            ts = str(item.get("timestamp") or "")
            _update_bounds(session, ts)
            turn_files = [str(f) for f in (item.get("files_touched") or [])]
            files.extend(turn_files)
            session.turns.append(
                AgentTurn(
                    timestamp=ts,
                    role=role,
                    text=str(item.get("text") or item.get("content") or "").strip(),
                    model=str(model) if model else None,
                    tool_calls=[str(t) for t in (item.get("tool_calls") or [])],
                    files_touched=_unique_preserve(turn_files),
                )
            )
        session.models = _unique_preserve(models)
        session.files_touched = _unique_preserve(files)
        return session

    # Markdown / Cursor chat export
    session = AgentSession(
        session_id=path.stem,
        agent="markdown-export",
        source_path=str(path),
    )
    current_role: str | None = None
    buffer: list[str] = []
    detected_models: list[str] = []

    def _flush() -> None:
        if current_role and buffer:
            body = "\n".join(buffer).strip()
            if body:
                session.turns.append(
                    AgentTurn(
                        timestamp="",
                        role=current_role,
                        text=body,
                        model=detected_models[-1] if current_role == "assistant" and detected_models else None,
                    )
                )

    for line in raw.splitlines():
        model_match = re.search(r"(?i)^model\s*:\s*([A-Za-z0-9._\-/]+)\s*$", line.strip())
        if model_match and current_role is None:
            detected_models.append(model_match.group(1))
            continue
        role_match = _MD_ROLE_RE.match(line.strip())
        if role_match:
            _flush()
            current_role = _normalize_role(role_match.group(1))
            buffer = []
            label = role_match.group(1).lower()
            if label in ("cursor", "copilot", "gemini", "claude") and session.agent == "markdown-export":
                session.agent = label
            continue
        if current_role is not None:
            buffer.append(line)
    _flush()

    session.models = _unique_preserve(detected_models)
    return session


def load_session(path: Path) -> AgentSession:
    """Auto-detect transcript format and parse into an AgentSession."""
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        sample_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[:15]
        for line in sample_lines:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            rec_type = obj.get("type")
            if rec_type in ("session_meta", "response_item", "event_msg", "turn_context"):
                return parse_codex(path)
            if rec_type in ("user", "assistant", "custom-title", "session-owner", "queue-operation"):
                return parse_claude_code(path)
        return parse_claude_code(path)
    return parse_generic(path)


def discover_claude_sessions(repo_root: Path, home: Path | None = None) -> list[Path]:
    """Find Claude Code JSONL transcripts associated with repo_root."""
    base = (home or Path.home()) / ".claude" / "projects"
    if not base.is_dir():
        return []
    resolved = str(repo_root.resolve())
    slug = resolved.replace("/", "-")
    project_dir = base / slug
    if not project_dir.is_dir():
        return []
    return sorted(project_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)


def discover_codex_sessions(repo_root: Path, home: Path | None = None) -> list[Path]:
    """Find Codex CLI JSONL transcripts whose session_meta.cwd matches repo_root."""
    base = (home or Path.home()) / ".codex" / "sessions"
    if not base.is_dir():
        return []
    target = str(repo_root.resolve())
    matches: list[Path] = []
    for candidate in sorted(base.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            with candidate.open(encoding="utf-8", errors="replace") as fh:
                for _ in range(5):
                    line = fh.readline()
                    if not line:
                        break
                    obj = json.loads(line)
                    if obj.get("type") == "session_meta":
                        cwd = obj.get("payload", {}).get("cwd")
                        if cwd and str(Path(cwd).resolve()) == target:
                            matches.append(candidate)
                        break
        except (OSError, json.JSONDecodeError):
            continue
    return matches
