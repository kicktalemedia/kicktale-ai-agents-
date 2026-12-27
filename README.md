# AI Story & Video Production System

A research-first, modular multi-agent workflow for accurate, engaging videos and Shorts. The content niche, language, audience, platform, duration, and visual style are configurable.

## End-to-end workflow

Topic Discovery → Trend & Opportunity Analysis → Research → Fact Checking → Story Selection → Story Editing → Scriptwriting → Visual Planning → Voiceover → Video Editing → Quality Control → Thumbnail & Packaging → Human Approval → Publishing → Performance Learning.

The Orchestrator coordinates all stages, tracks versions, enforces quality gates, and routes learning back into future production. Story selection and editorial review may reject an idea rather than force production.

## Dedicated agent skills

- `skills/topic-discovery/SKILL.md` — generate distinctive, researchable story candidates.
- `skills/trend-opportunity/SKILL.md` — evaluate audience demand, freshness, competition, and opportunity evidence.
- `skills/research/SKILL.md` — collect primary/specialist sources, chronology, and research dossiers.
- `skills/fact-checking/SKILL.md` — audit atomic claims and preserve source traceability.
- `skills/story-scriptwriting/SKILL.md` — write evidence-faithful, engaging scripts.
- `skills/story-editor/SKILL.md` — assess story strength, narrative structure, counterarguments, and editorial risks.
- `skills/visual-planning/SKILL.md` — plan scenes, visual assets, prompts, footage, and rights.
- `skills/voiceover/SKILL.md` — generate and quality-check narration independently.
- `skills/video-production/SKILL.md` — edit, caption, render, and technically verify videos.
- `skills/quality-control/SKILL.md` — independently review factual, editorial, visual, audio, and technical quality.
- `skills/packaging/SKILL.md` — create titles, thumbnail briefs, descriptions, and metadata as one coherent package.
- `skills/publishing/SKILL.md` — publish only after exact-version human approval.
- `skills/performance-learning/SKILL.md` — analyze real performance and audience feedback; create testable improvements.
- `skills/orchestrator/SKILL.md` — coordinate agents, handoffs, retries, versions, and approval gates.

## Core architecture

- Modular agent boundaries and shared artifact/version contracts.
- Evidence ledger linking script claims to source records.
- Asset manifest recording provenance, license, and permitted use.
- Durable job records, event logs, retry policy, and explicit failure states.
- Independent quality gates and a human approval checkpoint.
- A performance learning loop that feeds evidence-backed lessons into future topic, story, script, and packaging decisions.

## Non-negotiable principles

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

## Status

This repository contains project specifications and agent skills. It does not yet claim a complete runnable backend, connected APIs, working media pipeline, analytics integration, or auto-publishing implementation. Those require separate implementation, credentials, tests, and explicit authorization.
