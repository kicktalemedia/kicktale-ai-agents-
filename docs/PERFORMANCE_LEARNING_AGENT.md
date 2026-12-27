# Performance Learning Agent

The Performance Learning agent analyzes only analytics and aggregated feedback supplied by the user or a connected platform export. It does not scrape private analytics or invent missing metrics.

## Inputs
- A verified published video record.
- An explicit reporting window and named data sources.
- Platform metrics (for example views, impressions, CTR, average view duration, average percentage viewed, watch time, likes, shares, subscribers gained, and retention points).
- Optional comparable-video baseline metrics.
- Optional aggregated audience feedback themes; do not supply commenter handles or personal details.

## Safety and validation
Metric names and numeric ranges are validated. Every supplied metric must appear exactly in the model's metric table, and supplied baseline values must be preserved. Recommendations are hypotheses, not guaranteed improvements. Comments are represented as aggregated themes rather than raw identities.

## Use
Call `EarlyPipelineRunner.run_performance_review(...)` only after a verified publish record exists and the job is at `PERFORMANCE_REVIEW`. The agent writes `performance_review.json` and advances the workflow only when the structured review passes validation.
