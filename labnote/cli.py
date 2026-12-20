"""Command-line interface for git-labnote."""

from __future__ import annotations

import argparse
import json
import stat
import sys
from pathlib import Path

from labnote import __version__
from labnote.adapters import discover_claude_sessions, discover_codex_sessions, load_session
from labnote.export import (
    PROVENANCE_REL,
    ROCRATE_REL,
    load_records,
    merge_record,
    render_citation_cff,
    render_disclosure,
    render_provenance_md,
    render_ro_crate,
    save_records,
)
from labnote.extract import distill_sessions
from labnote.redact import load_ignore_patterns, scan_leaks

_DEFAULT_IGNORE = """# Custom regex patterns to redact from PROVENANCE.md and ro-crate-metadata.json.
# One Python regular expression per line. Blank lines and # comments are ignored.
# Example:
# INTERNAL_DATASET_[0-9]+
"""

_HOOK_SCRIPT = """#!/bin/sh
# Non-blocking git-labnote post-commit hook
if command -v labnote >/dev/null 2>&1; then
  labnote capture --repo "$(git rev-parse --show-toplevel)" >/dev/null 2>&1 || true
else
  echo "git-labnote reminder: run 'labnote capture' to record AI decision provenance."
fi
exit 0
"""


def _validate_ro_crate(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"missing {ROCRATE_REL}"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"invalid JSON in {ROCRATE_REL}: {exc}"]

    if data.get("@context") != "https://w3id.org/ro/crate/1.1/context":
        errors.append("RO-Crate @context must be https://w3id.org/ro/crate/1.1/context")
    graph = data.get("@graph")
    if not isinstance(graph, list):
        errors.append("RO-Crate @graph must be a list")
        return errors

    by_id = {item.get("@id"): item for item in graph if isinstance(item, dict)}
    descriptor = by_id.get("ro-crate-metadata.json")
    if not descriptor or descriptor.get("@type") != "CreativeWork":
        errors.append("missing CreativeWork descriptor 'ro-crate-metadata.json' in @graph")
    elif descriptor.get("about", {}).get("@id") != "./":
        errors.append("descriptor 'about.@id' must point to './'")

    root = by_id.get("./")
    if not root or root.get("@type") != "Dataset":
        errors.append("missing root Dataset './' in @graph")
    return errors


def _cmd_init(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    repo_root.mkdir(parents=True, exist_ok=True)
    cfg_path = repo_root / ".labnote.json"
    if not cfg_path.exists():
        cfg = {
            "version": __version__,
            "repo_name": repo_root.name,
            "repo_url": args.repo_url or "",
            "provenance_file": str(PROVENANCE_REL),
            "ro_crate_file": str(ROCRATE_REL),
        }
        cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    ignore_path = repo_root / ".labnoteignore"
    if not ignore_path.exists():
        ignore_path.write_text(_DEFAULT_IGNORE, encoding="utf-8")

    hook_note = ""
    if args.hook:
        hooks_dir = repo_root / ".git" / "hooks"
        if hooks_dir.is_dir():
            hook_path = hooks_dir / "post-commit"
            if hook_path.exists() and "git-labnote" not in hook_path.read_text(encoding="utf-8", errors="replace"):
                print(f"Skipping existing non-labnote hook at {hook_path}", file=sys.stderr)
            else:
                hook_path.write_text(_HOOK_SCRIPT, encoding="utf-8")
                hook_path.chmod(hook_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                hook_note = f" Installed post-commit hook at {hook_path}."
        else:
            print("No .git/hooks directory found; skipped --hook.", file=sys.stderr)

    print(f"Initialized git-labnote in {repo_root}.{hook_note}")
    return 0


def _load_repo_meta(repo_root: Path) -> tuple[str, str]:
    cfg_path = repo_root / ".labnote.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            return str(cfg.get("repo_name") or repo_root.name), str(cfg.get("repo_url") or "")
        except json.JSONDecodeError:
            pass
    return repo_root.name, ""


def _cmd_capture(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    repo_root.mkdir(parents=True, exist_ok=True)
    extra_patterns = load_ignore_patterns(repo_root)

    explicit = bool(args.session)
    if explicit:
        session_paths = [Path(p).resolve() for p in args.session]
    else:
        session_paths = discover_claude_sessions(repo_root) + discover_codex_sessions(repo_root)

    if not session_paths:
        print(
            "No AI coding sessions found for this repo. Pass --session <path> to capture a transcript.",
            file=sys.stderr,
        )
        return 1

    sessions = [load_session(p) for p in session_paths]
    entry = distill_sessions(
        sessions=sessions,
        repo_root=repo_root,
        extra_patterns=extra_patterns,
        explicit_sessions=explicit,
        verify_human_note=args.verify_human,
    )

    records = merge_record(load_records(repo_root), entry)
    save_records(repo_root, records)

    repo_name, repo_url = _load_repo_meta(repo_root)
    prov_path = repo_root / PROVENANCE_REL
    crate_path = repo_root / ROCRATE_REL
    prov_path.write_text(render_provenance_md(records, repo_name), encoding="utf-8")
    crate_path.write_text(json.dumps(render_ro_crate(records, repo_name, repo_url), indent=2) + "\n", encoding="utf-8")

    red_total = sum(entry.redaction_counts.values())
    print(
        f"Captured entry {entry.id} ({entry.commit_sha}): "
        f"{len(entry.key_decisions)} decisions, {len(entry.alternatives_rejected)} rejected, "
        f"{red_total} redacted."
    )
    print(f"Wrote {prov_path} and {crate_path}")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    extra_patterns = load_ignore_patterns(repo_root)
    prov_path = repo_root / PROVENANCE_REL
    crate_path = repo_root / ROCRATE_REL

    errors: list[str] = []
    if not prov_path.is_file():
        errors.append(f"missing {PROVENANCE_REL}")
    errors.extend(_validate_ro_crate(crate_path))

    leak_hits: list[str] = []
    for target in (prov_path, crate_path):
        if target.is_file():
            content = target.read_text(encoding="utf-8", errors="replace")
            for hit in scan_leaks(content, extra_patterns):
                leak_hits.append(f"{target.name}: {hit}")

    records = load_records(repo_root)
    verified = sum(1 for r in records if r.human_verified)

    if errors or leak_hits:
        for err in errors:
            print(f"FAIL schema: {err}", file=sys.stderr)
        for hit in leak_hits:
            print(f"FAIL leak: {hit}", file=sys.stderr)
        return 1

    print(
        f"OK: valid RO-Crate 1.1 metadata, 0 leaks across {PROVENANCE_REL} and {ROCRATE_REL}, "
        f"{verified}/{len(records)} entries human-verified."
    )
    return 0


def _cmd_disclosure(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    records = load_records(repo_root)
    repo_name, _ = _load_repo_meta(repo_root)
    sys.stdout.write(render_disclosure(records, repo_name))
    return 0


def _cmd_cff(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).resolve()
    records = load_records(repo_root)
    repo_name, repo_url = _load_repo_meta(repo_root)
    text = render_citation_cff(
        records=records,
        repo_name=repo_name,
        repo_url=repo_url,
        author_given=args.author_given or "",
        author_family=args.author_family or "",
    )
    if args.write:
        out_path = repo_root / "CITATION.cff"
        out_path.write_text(text, encoding="utf-8")
        print(f"Wrote {out_path}")
    else:
        sys.stdout.write(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="labnote",
        description="Local-first AI decision and prompt provenance lab notebook for research software.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize .labnote.json, .labnoteignore, and optional git hook.")
    p_init.add_argument("--repo", default=".", help="Repository path (default: current directory).")
    p_init.add_argument("--repo-url", default="", help="Optional canonical repository URL for RO-Crate.")
    p_init.add_argument("--hook", action="store_true", help="Install a non-blocking post-commit git hook.")
    p_init.set_defaults(func=_cmd_init)

    p_cap = sub.add_parser("capture", help="Capture and redact AI session decisions into PROVENANCE.md and RO-Crate.")
    p_cap.add_argument("--repo", default=".", help="Repository path (default: current directory).")
    p_cap.add_argument("--session", action="append", default=[], help="Explicit session transcript path (repeatable).")
    p_cap.add_argument("--verify-human", default=None, help="Optional note marking this entry as human-verified.")
    p_cap.set_defaults(func=_cmd_capture)

    p_ver = sub.add_parser("verify", help="Validate RO-Crate 1.1 structure and scan for privacy/secret leaks.")
    p_ver.add_argument("--repo", default=".", help="Repository path (default: current directory).")
    p_ver.set_defaults(func=_cmd_verify)

    p_dis = sub.add_parser("disclosure", help="Print journal-ready AI disclosure paragraph, JOSS/rOpenSci checklist, and CITATION.cff snippet.")
    p_dis.add_argument("--repo", default=".", help="Repository path (default: current directory).")
    p_dis.set_defaults(func=_cmd_disclosure)

    p_cff = sub.add_parser("cff", help="Generate a CITATION.cff 1.2.0 file with FAIR4RS AI-provenance metadata.")
    p_cff.add_argument("--repo", default=".", help="Repository path (default: current directory).")
    p_cff.add_argument("--write", action="store_true", help="Write CITATION.cff inside the repository root.")
    p_cff.add_argument("--author-given", default="", help="Optional author given name.")
    p_cff.add_argument("--author-family", default="", help="Optional author family name.")
    p_cff.set_defaults(func=_cmd_cff)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
