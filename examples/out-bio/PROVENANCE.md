# AI Decision Provenance: rnaseq-deseq-pipeline

Generated locally by `git-labnote` (Apache 2.0). Raw transcripts stay off-repo; only redacted decisions and structured metadata are recorded here.

| Metric | Value |
| --- | --- |
| Recorded entries | 1 |
| Models recorded | gpt-6-sol |
| Human-verified entries | 0 / 1 |
| Total items redacted locally | 5 |

## `e7f74e7` Normalize RNA-seq counts with DESeq2 median-of-ratios

- Recorded: `2026-12-20T17:58:15Z`
- Agents: codex-cli
- Models: gpt-6-sol
- Files changed: `R/normalize.R`, `R/qc_filter.R`

### Intent
Normalize raw RNA-seq count matrix at ~/seq/counts.tsv for cohort [REDACTED_CUSTOM] using DESeq2 median-of-ratios before differential expression. Fetch metadata with [REDACTED_SECRET] and email [REDACTED_EMAIL] if any sample fails QC.

### Key Decisions
- Normalize raw RNA-seq count matrix at ~/seq/counts.tsv for cohort [REDACTED_CUSTOM] using DESeq2 median-of-ratios before differential expression.
- I used DESeq2 median-of-ratios normalization to keep sequencing-depth scaling invariant to a few highly expressed genes.
- Updated R/normalize.R with the baseline low-count threshold of 10 reads across at least 3 samples.

### Alternatives Rejected
- I rejected raw TPM values because they distort library-size comparisons across conditions, and dropped samples with RIN below 7.0 prior to fitting the dispersion model.
- Keep the RIN 7.0 cutoff and exclude mitochondrial genes from the variance-stabilizing transform.
- Set the sample filter to RIN >= 7.0 and excluded MT- prefixed genes before applying variance-stabilizing transformation rather than filtering after PCA.

- Redaction audit: secrets=1, emails=1, paths=1, ips=0, custom=2
- [ ] Human verified scientific logic and outputs
