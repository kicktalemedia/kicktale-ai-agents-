# Live Research and Model Runtime

## What is connected

The repository now has an optional live source-discovery adapter and an environment-based model runtime factory.

- Model provider: Anthropic Messages API through the existing provider adapter.
- Source discovery: Tavily Search API through `TavilySearchProvider`.
- Research: `ResearchAgent.research_from_web()` discovers source leads, then passes those exact records through the same Research validation used for supplied sources.
- One-shot execution: `python -m production_orchestrator.run_research`.

No API request occurs during import, provider construction, test execution or runtime factory construction. Calls happen only when the CLI is run with the explicit `--confirm-api-calls` flag.

## Configuration (PowerShell)

Set keys in the current terminal session; never commit them:

```powershell
$env:AI_PROVIDER = "anthropic"
$env:ANTHROPIC_API_KEY = "YOUR_ANTHROPIC_API_KEY"
$env:ANTHROPIC_MODEL = "claude-haiku-5-5"
$env:TAVILY_API_KEY = "YOUR_TAVILY_API_KEY"
```

The model and search keys are separate. A model call can incur Anthropic charges; web discovery can incur Tavily usage. Check each provider's current plan, quotas and pricing before running. A consumer Claude subscription does not automatically include API credit.

## Prepare input files

Handoff JSON:

```json
{
  "handoff_id": "research-001",
  "job_id": "job-001",
  "content_id": "content-001",
  "stage": "RESEARCH",
  "instructions": "Build a balanced evidence dossier for the supplied research brief."
}
```

Brief JSON:

```json
{
  "research_question": "What is known about [topic]?",
  "topic": "[topic]",
  "angle": "Evidence-led explanatory account",
  "search_queries": [
    "[topic] primary source",
    "[topic] independent reporting"
  ]
}
```

## Run only when ready to authorize API calls

From the repository root:

```powershell
python -m pip install -e ".[dev]"
python -m production_orchestrator.run_research --handoff handoff.json --brief brief.json --web-search --max-results 5 --confirm-api-calls
```

Omit `--web-search` to analyze a pre-collected source array supplied with `--sources sources.json`. The confirmation flag is mandatory for either mode because the model call may be billable.

## Research safeguards

- Tavily results are discovery leads, not fact-check results.
- Search rank/relevance is not credibility, factual confidence or truth.
- Source type is conservatively set to `other` unless independently classified.
- Independence is marked `unassessed`; multiple results must not be treated as independent corroboration until their origins/ownership are reviewed.
- If only a snippet is returned, the source record explicitly marks it as incomplete.
- The Research agent preserves supplied source IDs and cannot cite sources it did not receive.
- Fact Checking remains a separate stage. Research output is not verification.
- Search and model API errors fail closed; response bodies and credentials are not printed.

## Current limitations

This is a first live retrieval path, not a full browser/research platform. It does not yet crawl linked pages, inspect PDFs/video, search specialist databases, verify publisher ownership, archive pages, or independently corroborate sources. Tavily and Anthropic credentials are not included in the repository, and no live call has been made by tests or this implementation work.
