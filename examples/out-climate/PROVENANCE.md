# AI Decision Provenance: boreal-temp-anomalies

Generated locally by `git-labnote` (Apache 2.0). Raw transcripts stay off-repo; only redacted decisions and structured metadata are recorded here.

| Metric | Value |
| --- | --- |
| Recorded entries | 1 |
| Models recorded | claude-sonnet-5-5 |
| Human-verified entries | 0 / 1 |
| Total items redacted locally | 5 |

## `82273be` Compute 1991-2020 ERA5 temperature anomalies

- Recorded: `2026-12-20T17:58:15Z`
- Agents: claude-code
- Models: claude-sonnet-5-5
- Files changed: `~/projects/boreal-temp/src/anomalies.py`, `~/projects/boreal-temp/src/config.py`

### Intent
Help me compute 1991-2020 monthly temperature anomalies from ERA5 station CSVs using ~/data/raw_stations.csv. Authenticate downloads with api_key=[REDACTED_SECRET] and contact [REDACTED_EMAIL] if mirror [REDACTED_IP] times out.

### Key Decisions
- Help me compute 1991-2020 monthly temperature anomalies from ERA5 station CSVs using ~/data/raw_stations.csv.
- I will use a 30-year 1991-2020 baseline window and compute anomalies via a robust median seasonal cycle so sensor spikes do not skew monthly averages.

### Alternatives Rejected
- I skipped linear gap interpolation because three Arctic stations have gaps longer than 14 days, and avoided dropping stations with fewer than 25 years of data until we inspect coverage.
- Please set the outlier threshold to 4.0 MAD instead of 3.0 standard deviations, and also skip plotting until tests pass.
- Updated the filter to use a 4.0 MAD outlier threshold rather than 3.0 standard deviations.
- Recorded the baseline parameter in src/config.py and excluded station plotting from this commit.

- Redaction audit: secrets=2, emails=1, paths=1, ips=1, custom=0
- [ ] Human verified scientific logic and outputs
