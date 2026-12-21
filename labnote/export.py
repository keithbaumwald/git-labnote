"""State persistence and rendering for PROVENANCE.md, RO-Crate 1.1 JSON-LD, and disclosures."""

from __future__ import annotations

import json
import re
from pathlib import Path

from labnote.extract import DecisionEntry

RECORDS_REL = Path(".labnote") / "records.json"
PROVENANCE_REL = Path("PROVENANCE.md")
ROCRATE_REL = Path("ro-crate-metadata.json")


def load_records(repo_root: Path) -> list[DecisionEntry]:
    path = repo_root / RECORDS_REL
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return []
    return [DecisionEntry.from_dict(item) for item in raw]


def save_records(repo_root: Path, records: list[DecisionEntry]) -> Path:
    path = repo_root / RECORDS_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([r.to_dict() for r in records], indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def merge_record(records: list[DecisionEntry], entry: DecisionEntry) -> list[DecisionEntry]:
    """Append a new record or update an existing record without erasing prior human sign-off."""
    out: list[DecisionEntry] = []
    replaced = False
    for existing in records:
        if existing.id == entry.id:
            if existing.human_verified and not entry.human_verified:
                entry.human_verified = True
                entry.verification_notes = existing.verification_notes
            out.append(entry)
            replaced = True
        else:
            out.append(existing)
    if not replaced:
        out.append(entry)
    return out


def _total_redactions(counts: dict[str, int]) -> int:
    return sum(int(v) for v in counts.values())


def _safe_slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-") or "unknown"


def render_provenance_md(records: list[DecisionEntry], repo_name: str) -> str:
    all_models = sorted({m for r in records for m in r.models})
    verified_count = sum(1 for r in records if r.human_verified)
    total_red = sum(_total_redactions(r.redaction_counts) for r in records)

    lines = [
        f"# AI Decision Provenance: {repo_name}",
        "",
        "Generated locally by `git-labnote` (Apache 2.0). Raw transcripts stay off-repo; only redacted decisions and structured metadata are recorded here.",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Recorded entries | {len(records)} |",
        f"| Models recorded | {', '.join(all_models) if all_models else 'none recorded'} |",
        f"| Human-verified entries | {verified_count} / {len(records)} |",
        f"| Total items redacted locally | {total_red} |",
        "",
    ]

    for r in records:
        heading = f"## `{r.commit_sha}`"
        if r.commit_subject:
            heading += f" {r.commit_subject}"
        lines.append(heading)
        lines.append("")
        lines.append(f"- Recorded: `{r.recorded_at}`")
        lines.append(f"- Agents: {', '.join(r.agents) if r.agents else 'unknown'}")
        lines.append(f"- Models: {', '.join(r.models) if r.models else 'unspecified'}")
        if r.files_changed:
            files_str = ", ".join(f"`{f}`" for f in r.files_changed)
            lines.append(f"- Files changed: {files_str}")
        else:
            lines.append("- Files changed: none detected")
        lines.append("")
        lines.append("### Intent")
        lines.append(r.intent_summary)
        lines.append("")
        lines.append("### Key Decisions")
        if r.key_decisions:
            for item in r.key_decisions:
                lines.append(f"- {item}")
        else:
            lines.append("- None extracted automatically. Add manual notes before archiving.")
        lines.append("")
        lines.append("### Alternatives Rejected")
        if r.alternatives_rejected:
            for item in r.alternatives_rejected:
                lines.append(f"- {item}")
        else:
            lines.append("- None recorded.")
        lines.append("")
        rc = r.redaction_counts
        parts = []
        if "opsec" in rc:
            parts.append(f"opsec={rc.get('opsec', 0)}")
        parts.extend(
            [
                f"secrets={rc.get('secrets', 0)}",
                f"emails={rc.get('emails', 0)}",
                f"paths={rc.get('paths', 0)}",
                f"ips={rc.get('ips', 0)}",
                f"custom={rc.get('custom', 0)}",
            ]
        )
        red_summary = ", ".join(parts)
        lines.append(f"- Redaction audit: {red_summary}")
        if r.human_verified:
            note_suffix = f" ({r.verification_notes})" if r.verification_notes else ""
            lines.append(f"- [x] Human verified scientific logic and outputs{note_suffix}")
        else:
            lines.append("- [ ] Human verified scientific logic and outputs")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_ro_crate(
    records: list[DecisionEntry],
    repo_name: str,
    repo_url: str = "",
) -> dict:
    """Build a valid RO-Crate 1.1 JSON-LD metadata document."""
    software_entities: dict[str, dict] = {}
    file_entities: dict[str, dict] = {}
    action_entities: list[dict] = []

    for r in records:
        instruments: list[dict] = []
        combos: list[tuple[str, str]] = []
        if r.models:
            for agent in (r.agents or ["ai-agent"]):
                for model in r.models:
                    combos.append((agent, model))
        else:
            for agent in (r.agents or ["ai-agent"]):
                combos.append((agent, "unspecified"))

        for agent, model in combos:
            sw_id = f"#agent-{_safe_slug(agent)}-{_safe_slug(model)}"
            if sw_id not in software_entities:
                software_entities[sw_id] = {
                    "@id": sw_id,
                    "@type": "SoftwareApplication",
                    "name": f"{agent} ({model})" if model != "unspecified" else agent,
                    "softwareVersion": model,
                }
            instruments.append({"@id": sw_id})

        results: list[dict] = []
        for fp in r.files_changed:
            if fp not in file_entities:
                file_entities[fp] = {
                    "@id": fp,
                    "@type": ["File", "SoftwareSourceCode"],
                    "name": fp,
                }
            results.append({"@id": fp})

        action_id = f"#decision-{r.id}"
        action: dict = {
            "@id": action_id,
            "@type": "CreateAction",
            "name": f"AI-assisted change {r.commit_sha}",
            "description": r.intent_summary,
            "startTime": r.started_at or r.recorded_at,
            "endTime": r.ended_at or r.recorded_at,
            "actionStatus": (
                "http://schema.org/CompletedActionStatus"
                if r.human_verified
                else "http://schema.org/PotentialActionStatus"
            ),
            "instrument": instruments,
            "object": {
                "@id": f"#intent-{r.id}",
            },
            "result": results,
            "additionalProperty": [
                {
                    "@type": "PropertyValue",
                    "name": "humanVerified",
                    "value": r.human_verified,
                },
                {
                    "@type": "PropertyValue",
                    "name": "keyDecisions",
                    "value": r.key_decisions,
                },
                {
                    "@type": "PropertyValue",
                    "name": "alternativesRejected",
                    "value": r.alternatives_rejected,
                },
                {
                    "@type": "PropertyValue",
                    "name": "redactionCounts",
                    "value": json.dumps(r.redaction_counts, sort_keys=True),
                },
            ],
        }
        if r.verification_notes:
            action["disambiguatingDescription"] = r.verification_notes
        action_entities.append(action)

        action_entities.append(
            {
                "@id": f"#intent-{r.id}",
                "@type": "CreativeWork",
                "name": f"Redacted prompt intent for {r.commit_sha}",
                "text": r.intent_summary,
            }
        )

    has_part = [{"@id": "PROVENANCE.md"}] + [{"@id": fp} for fp in sorted(file_entities)]
    mentions = [{"@id": a["@id"]} for a in action_entities if a["@type"] == "CreateAction"]

    root_dataset: dict = {
        "@id": "./",
        "@type": "Dataset",
        "name": repo_name,
        "description": f"Research software repository with AI decision provenance for {repo_name}.",
        "hasPart": has_part,
        "mentions": mentions,
    }
    if repo_url:
        root_dataset["url"] = repo_url

    graph = [
        {
            "@id": "ro-crate-metadata.json",
            "@type": "CreativeWork",
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"},
            "about": {"@id": "./"},
        },
        root_dataset,
        {
            "@id": "PROVENANCE.md",
            "@type": "File",
            "name": "AI Decision Provenance Lab Notebook",
            "encodingFormat": "text/markdown",
        },
    ]
    graph.extend(file_entities[k] for k in sorted(file_entities))
    graph.extend(software_entities[k] for k in sorted(software_entities))
    graph.extend(action_entities)

    return {
        "@context": "https://w3id.org/ro/crate/1.1/context",
        "@graph": graph,
    }


def render_citation_cff(
    records: list[DecisionEntry],
    repo_name: str,
    repo_url: str = "",
    author_given: str = "",
    author_family: str = "",
) -> str:
    """Render a CITATION.cff 1.2.0 file carrying FAIR4RS AI-provenance metadata."""
    agents = sorted({a for r in records for a in r.agents})
    models = sorted({m for r in records for m in r.models})
    verified = sum(1 for r in records if r.human_verified)
    total = len(records)

    lines = [
        "cff-version: 1.2.0",
        "type: software",
        f'title: "{repo_name}"',
        (
            'message: "If you use this software, please cite it using this metadata. '
            'AI-assisted development decisions, model versions, and redaction audits '
            'are recorded in PROVENANCE.md and ro-crate-metadata.json (RO-Crate 1.1) '
            'for FAIR4RS provenance."'
        ),
        'license: Apache-2.0',
    ]
    if repo_url:
        lines.append(f'repository-code: "{repo_url}"')
    if author_given or author_family:
        lines.append("authors:")
        if author_family:
            lines.append(f'  - family-names: "{author_family}"')
        if author_given:
            lines.append(f'    given-names: "{author_given}"')
    lines.extend(
        [
            "keywords:",
            "  - research-software",
            "  - FAIR4RS",
            "  - RO-Crate",
            "  - provenance",
            "  - ai-assisted-development",
            "abstract: >-",
            (
                f"  Research software repository tracked with git-labnote across {total} "
                f"recorded AI-assisted session(s) ({', '.join(agents) if agents else 'ai-agent'}; "
                f"models: {', '.join(models) if models else 'unspecified'}). "
                f"Human verification recorded on {verified} of {total} entries."
            ),
        ]
    )
    return "\n".join(lines) + "\n"


def render_disclosure(records: list[DecisionEntry], repo_name: str) -> str:
    """Render a journal-ready AI disclosure paragraph, JOSS/rOpenSci checklist, and CITATION.cff snippet."""
    agents = sorted({a for r in records for a in r.agents})
    models = sorted({m for r in records for m in r.models})
    verified = sum(1 for r in records if r.human_verified)
    total = len(records)

    agents_text = ", ".join(agents) if agents else "AI coding assistants"
    models_text = ", ".join(models) if models else "unspecified model versions"
    total_red = sum(_total_redactions(r.redaction_counts) for r in records)
    all_verified = total > 0 and verified == total

    paragraph = (
        f"AI-assistance disclosure for {repo_name}: Software development used "
        f"{agents_text} ({models_text}) across {total} recorded session(s). "
        f"Key methodological decisions, rejected alternatives, and file mappings "
        f"are documented in PROVENANCE.md and ro-crate-metadata.json (RO-Crate 1.1), "
        f"generated locally with git-labnote after deterministic redaction of "
        f"{total_red} sensitive token(s), email(s), path(s), or address(es). "
        f"Human authors have marked {verified} of {total} recorded entries as verified "
        f"for scientific logic and outputs."
    )

    checklist = "\n".join(
        [
            "JOSS / rOpenSci reviewer checklist (FAIR4RS provenance):",
            f"  [{'x' if total > 0 else ' '}] PROVENANCE.md records intent, key decisions, rejected alternatives, and model versions ({total} entry/entries)",
            f"  [{'x' if total > 0 else ' '}] ro-crate-metadata.json exports RO-Crate 1.1 JSON-LD (CreateAction, SoftwareApplication, SoftwareSourceCode)",
            "  [ ] CITATION.cff generated via `labnote cff --write` and reviewed for author ORCIDs",
            f"  [x] Deterministic local redaction audit completed ({total_red} sensitive item(s) scrubbed; verify with `labnote verify`)",
            f"  [{'x' if all_verified else ' '}] Human authors verified scientific logic and outputs ({verified}/{total} entries signed off)",
        ]
    )

    cff_block = "\n".join(
        [
            "CITATION.cff note snippet:",
            "  cff-version: 1.2.0",
            f'  title: "{repo_name}"',
            '  message: "AI-assisted development decisions are recorded in PROVENANCE.md and ro-crate-metadata.json (FAIR4RS)."',
        ]
    )
    return paragraph + "\n\n" + checklist + "\n\n" + cff_block + "\n"
