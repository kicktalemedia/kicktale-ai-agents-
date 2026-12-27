# AI Story & Video Production System

A research-first, modular multi-agent workflow for accurate, engaging videos and Shorts. The content niche, language, audience, platform, duration, and visual style are configurable.

## End-to-end workflow

Topic Discovery → Trend & Opportunity Analysis → Research → Fact Checking → Story Selection → Story Editing → Scriptwriting → Visual Planning → Voiceover → Video Editing → Quality Control → Thumbnail & Packaging → Human Approval → Publishing → Performance Learning.

The Orchestrator coordinates all stages, tracks versions, enforces quality gates, and routes learning back into future production. Story selection and editorial review may reject an idea rather than force production.

## Dedicated agent skills

- skills/topic-discovery/SKILL.md — generate distinctive, researchable story candidates.
- skills/trend-opportunity/SKILL.md — evaluate audience demand, freshness, competition, and opportunity evidence using traceable observations.
- skills/research/SKILL.md — collect primary/specialist sources, chronology, and research dossiers.
- skills/fact-checking/SKILL.md — audit atomic claims and preserve source traceability.
- skills/story-scriptwriting/SKILL.md — write evidence-faithful, engaging scripts.
- skills/story-editor/SKILL.md — assess story strength, narrative structure, counterarguments, and editorial risks.
- skills/visual-planning/SKILL.md — plan scenes, visual assets, prompts, footage, and rights.
- skills/voiceover/SKILL.md — generate and quality-check narration independently.
- skills/video-production/SKILL.md — edit, caption, render, and technically verify videos.
- skills/quality-control/SKILL.md — independently review factual, editorial, visual, audio, and technical quality.
- skills/packaging/SKILL.md — create titles, thumbnail briefs, descriptions, and metadata as one coherent package.
- skills/publishing/SKILL.md — publish only after exact-version human approval.
- skills/performance-learning/SKILL.md — analyze real performance and audience feedback; create testable improvements.
- skills/orchestrator/SKILL.md — coordinate agents, handoffs, retries, versions, and approval gates.

## Shared contracts

Machine-readable JSON Schemas are in contracts/schemas/. They define jobs, artifacts, claims, sources, handoffs, and version-specific human approvals. See contracts/README.md and docs/AGENT_CONTRACTS.md.

## AI provider evaluation

See [AI Provider Evaluation](docs/AI_PROVIDER_EVALUATION.md) for API price references, model shortlist, and a fair scriptwriting benchmark. No paid provider is activated by default.

## First executable agent

The Topic Discovery agent now has a structured output contract and runtime validation. It requires a channel niche, audience, and language; it does not invent trend data or source checks. See [Topic Discovery skill](skills/topic-discovery/SKILL.md), [agent implementation](src/production_orchestrator/topic_discovery.py), and [output schema](contracts/schemas/topic_discovery.schema.json).

## First two executable agents

Topic Discovery and Trend & Opportunity Analysis have Python implementations with structured output validation and automated tests. Trend analysis only evaluates evidence passed into it; live search connectors and automated collection are not yet connected. See [Trend & Opportunity agent](src/production_orchestrator/trend_opportunity.py), [skill](skills/trend-opportunity/SKILL.md), and [output schema](contracts/schemas/trend_opportunity.schema.json).

## Orchestrator MVP

A provider-neutral Python workflow state engine is available in src/production_orchestrator/. It creates and stores local development job records, enforces stage order, computes a release fingerprint, and prevents publishing without exact-version human approval.

Run locally:

    python -m pip install -e ".[dev]"
    python -m unittest discover -s tests -v

The JSON file store is for single-process development only. It is not a production multi-worker database.

## Core principles

- Never invent facts, quotations, sources, footage provenance, analytics, or research results.
- Distinguish established facts, disputed claims, interpretation, legend, and fiction.
- Prefer primary and specialist sources; corroborate important claims independently.
- Keep claim-to-source traceability and asset rights records.
- AI confidence scores are not proof.
- Use rights-cleared, licensed, public-domain, or permissioned media.
- Never publish or schedule without explicit human approval for that exact release version and package.
- Report failed tools and unresolved gaps; never silently bypass a quality gate.
- Treat engagement metrics as feedback, not permission to sensationalize or mislead.

## Scope and formats

Support short vertical and longer videos; do not assume Shorts-only. Language, audience, duration, platform, and style are set per channel. Quality is more important than volume; a daily target never justifies lowering standards.

## Current implementation status

Implemented: project/agent specifications, shared contract schemas, provider-neutral orchestration state engine, Topic Discovery agent, and evidence-grounded Trend & Opportunity agent with unit tests.

Not yet implemented: live LLM agent adapters, research/search integrations, TTS provider integration, media generation/rendering pipeline, analytics ingestion, production database/worker queue, and live publishing. These require separate implementation, credentials, tests, and explicit authorization.
