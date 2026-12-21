# AI Decision Provenance: port-tenders

Generated locally by `git-labnote` (Apache 2.0). Raw transcripts stay off-repo; only redacted decisions and structured metadata are recorded here.

| Metric | Value |
| --- | --- |
| Recorded entries | 1 |
| Models recorded | claude-sonnet-5-5 |
| Human-verified entries | 0 / 1 |
| Total items redacted locally | 11 |

## `a54589d` Cross-check port tenders via exact registry hash joins

- Recorded: `2026-12-21T11:12:27Z`
- Agents: claude-code
- Models: claude-sonnet-5-5
- Files changed: `~/investigations/port-tenders/src/match_tenders.py`

### Intent
Cross-check customs manifests in ~/leaks/[REDACTED_CUSTOM].csv against shell-company filings mirrored from http://[REDACTED_ONION]/registry. Use api_key=[REDACTED_SECRET]. If the port inspector confirms via signal: [REDACTED_HANDLE] or [REDACTED_PHONE] near...

### Key Decisions
- Use api_key=[REDACTED_SECRET].
- I matched beneficial-ownership IDs using exact tax-registry hash joins and set a 90-day tender clustering window so routine municipal renewals are not flagged as bid rigging.

### Alternatives Rejected
- I skipped fuzzy surname matching because transliteration noise produced 14 percent false positives on unrelated local contractors, and excluded pre-2022 entries missing notarized timestamps.
- Keep the exact hash join and switch the clustering threshold to 3 linked bids per fiscal quarter instead of 2.
- Updated src/match_tenders.py to require at least 3 linked bids per fiscal quarter rather than 2, and kept exact tax-registry hash joins as the primary link key.
- Avoided exporting raw customs row indices so published methodology tables cannot be reverse-mapped to individual shipping manifests.

- Redaction audit: opsec=6, secrets=1, emails=1, paths=1, ips=1, custom=1
- [ ] Human verified scientific logic and outputs
