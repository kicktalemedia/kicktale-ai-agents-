# Research Agent

The Research agent transforms a defined research brief and a supplied evidence set into a structured dossier for independent fact checking.

## Current capability

- Validates source metadata and unique source identifiers.
- Runs the version-controlled `skills/research/SKILL.md` through the provider-neutral AgentRuntime.
- Validates that every supplied source is preserved in the register.
- Rejects claims and chronology entries that cite unknown sources.
- Records claim type, provisional confidence, evidence notes, disagreement, limitations and research gaps.
- Returns `needs_input` when the model reports that evidence is insufficient.

## Important boundary

This is a synthesis and validation agent, not yet a live web crawler. It analyzes source material passed to `ResearchAgent.research(..., source_material=[...])`. Live search, browser extraction, archive retrieval and PDF parsing are separate integrations still to be connected. The agent must never imply it searched the web when it did not.

## Test

```bash
python -m unittest tests.test_research -v
```

The test suite uses a fake provider and makes no network calls or paid API requests.
