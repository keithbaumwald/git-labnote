# AI Decision Provenance: panel-se-replication

Generated locally by `git-labnote` (Apache 2.0). Raw transcripts stay off-repo; only redacted decisions and structured metadata are recorded here.

| Metric | Value |
| --- | --- |
| Recorded entries | 1 |
| Models recorded | gemini-4-neon |
| Human-verified entries | 0 / 1 |
| Total items redacted locally | 4 |

## `d2eedd8` Replicate panel regression with two-way clustered SEs

- Recorded: `2026-12-20T17:58:16Z`
- Agents: cursor
- Models: gemini-4-neon
- Files changed: none detected

### Intent
Replicate the corporate investment panel regression from ~\econ\panel.parquet (bucket key [REDACTED_SECRET] on mirror [REDACTED_IP]). Contact [REDACTED_EMAIL] before altering the balanced-panel rule.

### Key Decisions
- Replicate the corporate investment panel regression from ~\econ\panel.parquet (bucket key [REDACTED_SECRET] on mirror [REDACTED_IP]).
- I switched the estimator to firm and year fixed effects with two-way clustered standard errors (firm and year) to account for serial correlation and cross-sectional shocks.
- Selected firm-and-year clustered standard errors as the default specification and set the pre-2005 exclusion rule in stata/estimate.do.

### Alternatives Rejected
- I rejected pooled OLS because firm-level unobserved heterogeneity biases the leverage coefficient, and dropped pre-2005 observations after the structural break in accounting standards.
- Keep the two-way clustering and avoid winsorizing leverage above the 99th percentile until we report the unclipped sensitivity check.
- Avoided winsorizing leverage at the 99th percentile for the main table and kept the unclipped sample for the baseline sensitivity check.

- Redaction audit: secrets=1, emails=1, paths=1, ips=1, custom=0
- [ ] Human verified scientific logic and outputs
