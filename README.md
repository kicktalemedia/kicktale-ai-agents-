# AI Story & Video Production System

A research-first, modular multi-agent workflow for accurate, engaging videos and Shorts. Niche, language, audience, platform, duration and visual style are configurable.

## End-to-end workflow
Topic Discovery → Trend & Opportunity Analysis → Research → Fact Checking → Story Selection → Story Editing → Scriptwriting → Visual Planning → Voiceover → Video Editing → Quality Control → Thumbnail & Packaging → Human Approval → Publishing → Performance Learning.

The Orchestrator coordinates stages, tracks versions, enforces quality gates and routes learning into future production.

## Dedicated agent skills
- Topic Discovery: `skills/topic-discovery/SKILL.md`
- Trend & Opportunity: `skills/trend-opportunity/SKILL.md`
- Research: `skills/research/SKILL.md`
- Fact Checking: `skills/fact-checking/SKILL.md`
- Story Selection: `skills/story-selection/SKILL.md`
- Story Editing and Scriptwriting: `skills/story-editor/SKILL.md`, `skills/story-scriptwriting/SKILL.md`
- Visual Planning: `skills/visual-planning/SKILL.md`
- Voiceover: `skills/voiceover/SKILL.md`
- Video Production: `skills/video-production/SKILL.md`
- Quality Control: `skills/quality-control/SKILL.md`
- Packaging: `skills/packaging/SKILL.md`
- Publishing: `skills/publishing/SKILL.md`
- Performance Learning: `skills/performance-learning/SKILL.md`
- Orchestration: `skills/orchestrator/SKILL.md`

## Executable agents
Topic Discovery, Trend & Opportunity, Research, Fact Checking and Story Selection have Python implementations with structured validation and tests. Trend and Research/Fact Checking currently evaluate supplied observations/evidence; live trend collection, web search and browser extraction are not yet connected.
- [Research agent](src/production_orchestrator/research.py)
- [Fact Checking agent](src/production_orchestrator/fact_checking.py)
- [Fact Checking design](docs/FACT_CHECKING_AGENT.md)
- [Story Selection agent](src/production_orchestrator/story_selection.py)
- [Story Selection design](docs/STORY_SELECTION_AGENT.md)

## Contracts and architecture
JSON Schemas are in `contracts/schemas/`. The provider-neutral Orchestrator tracks stages, versions and release fingerprints and requires exact-version human approval before publishing. See `docs/ORCHESTRATOR_DESIGN.md`, `docs/AGENT_CONTRACTS.md`, and `docs/AI_PROVIDER_EVALUATION.md`.

## Development
```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
```
The JSON job store is single-process development storage, not a production database.

## Safety and editorial principles
- Never invent facts, quotations, sources, footage provenance, metrics or research results.
- Distinguish fact, disputed claim, interpretation, legend and fiction.
- Prefer relevant primary and specialist sources; corroborate important claims independently.
- Keep claim-to-source traceability and asset-rights records.
- AI confidence is not proof.
- Use rights-cleared, licensed, public-domain or permissioned media.
- Never publish without explicit human approval for the exact release version and package.
- Preserve uncertainty; do not sensationalize beyond evidence.

## Scope
Support short vertical and longer videos. Language, audience, duration, platform and style are configured per channel. Quality outranks quantity.

## Current status
Implemented: shared contracts, provider-neutral Orchestrator, agent runtime, optional Anthropic adapter, Topic Discovery, Trend & Opportunity, Research, Fact Checking and Story Selection.
Not yet implemented: live research/search integrations, configured live model execution, TTS, media generation/rendering, analytics ingestion, production database/worker queue and publishing integrations. Credentials and spending require separate explicit authorization.
