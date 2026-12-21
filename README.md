# git-labnote

Local-first AI decision and prompt provenance lab notebook for research software repositories.

Live demo and interactive walkthrough: [git-labnote.org](https://git-labnote.org) | [5-page proposal PDF](https://git-labnote.org/proposal.pdf).

When an AI coding agent writes analysis code, the prompts, chosen methods, and rejected alternatives vanish as soon as the chat window closes. `git-labnote` turns local agent session transcripts into three clean, privacy-scrubbed artifacts inside your repository:

- `PROVENANCE.md`: a short, human-editable lab notebook with intent, key decisions, rejected alternatives, model versions, and human-verification checkboxes.
- `ro-crate-metadata.json`: valid RO-Crate 1.1 JSON-LD linking `CreateAction`, `SoftwareApplication`, and `SoftwareSourceCode` entities for Zenodo archiving.
- `labnote disclosure`: a ready-to-paste journal methods disclosure paragraph and `CITATION.cff` snippet.

Raw transcripts never leave your machine. Every prompt and summary passes through a deterministic local redactor (API keys, bearer tokens, emails, local home paths, non-loopback IPv4 addresses, and custom regexes in `.labnoteignore`) before anything is written to disk.

## 30-second quickstart

Pure Python 3.10+ standard library, zero runtime dependencies.

```bash
python3 -m labnote.cli init --repo . --hook
python3 -m labnote.cli capture --repo .
python3 -m labnote.cli verify --repo .
python3 -m labnote.cli cff --repo . --write
python3 -m labnote.cli disclosure --repo .
```

Or run explicitly against a transcript (Claude Code `.jsonl`, Codex CLI `.jsonl`, generic `.json`, or Cursor/Markdown export `.md`):

```bash
python3 -m labnote.cli capture --session examples/sample_claude_session.jsonl --repo examples/out
python3 -m labnote.cli verify --repo examples/out
python3 -m labnote.cli disclosure --repo examples/out
```

See generated examples across three disciplines: [climate (Claude Code)](examples/out-climate/), [bioinformatics (Codex CLI)](examples/out-bio/), and [economics (Cursor)](examples/out-econ/).

## Extensions: git-labnote Shield (OPSEC & source protection)

Live demo: [git-labnote.org/shield](https://git-labnote.org/shield).

For investigative journalism, OSINT, and human-rights data repositories, `--profile shield` extends the deterministic local redactor to scrub Tor `.onion` addresses, PGP fingerprints, Signal/Matrix/Telegram handles, E.164 phone numbers, high-precision GPS coordinates, SSH/PEM private key headers, and non-loopback IPv6 addresses, installs a blocking `pre-commit` leak gate (rejecting raw `.specstory`, `.claude`, and `.cursor` folders), and adds `labnote audit-logs` to inventory or purge residual local transcripts:

```bash
python3 -m labnote.cli init --repo . --profile shield --pre-commit
python3 -m labnote.cli capture --repo . --session examples/sample_press_osint.jsonl
python3 -m labnote.cli verify --repo .
python3 -m labnote.cli audit-logs --repo .
```

## How it compares

| Tool | What it captures | Scientific metadata | Raw transcript exposure |
| --- | --- | --- | --- |
| `git-ai` | Line-level AI vs human attribution via `git notes` | No RO-Crate or decision notebook | Low |
| `SpecStory` | Full chat transcripts in `.specstory/history/` | No RO-Crate, no human sign-off | High (dead ends, paths, tokens) |
| `git-labnote` | Distilled decisions, rejected options, model versions, human sign-off | RO-Crate 1.1 JSON-LD + journal disclosure | None (local redaction + CI leak gate) |

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

- Software: Apache License 2.0 (`LICENSE`).
- Documentation and generated example artifacts: CC BY 4.0.
