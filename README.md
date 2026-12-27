# AI Story & Video Production System

A research-first, modular multi-agent workflow for accurate, engaging videos and Shorts. Niche, language, audience, platform, duration and visual style are configurable.

## End-to-end workflow
Topic Discovery → Trend & Opportunity Analysis → Research → Fact Checking → Story Selection → Story Editing → Scriptwriting → Visual Planning → Voiceover → Video Editing → Quality Control → Thumbnail & Packaging → Human Approval → Publishing → Performance Learning.

The Orchestrator coordinates stages, tracks versions, enforces quality gates and routes evidence-based performance lessons into future production.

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
Topic Discovery, Trend & Opportunity, Research, Fact Checking, Story Selection, Story Editing, Scriptwriting and Visual Planning have Python implementations with structured validation and tests. The pipeline stops at SCRIPT_REVIEW for exact-version human approval; the dedicated approval action records the reviewer and script fingerprint, and visual planning cannot run without it. Research supports optional Tavily source discovery; search results are leads, not independent verification.
- [Research agent](src/production_orchestrator/research.py)
- [Tavily source discovery adapter](src/production_orchestrator/research_sources/tavily.py)
- [Provider factory](src/production_orchestrator/providers/factory.py)
- [Performance Learning agent](src/production_orchestrator/performance_learning.py)
- [Asset intake and approval](src/production_orchestrator/asset_intake.py)
- [Fact Checking agent](src/production_orchestrator/fact_checking.py)
- [Story Selection agent](src/production_orchestrator/story_selection.py)

## AI provider setup
The runtime defaults to Gemini (free tier available for selected models and eligible accounts). Groq is an optional free-tier alternative; Anthropic remains optional. Free quotas are limited and change, so check current terms. The system never silently switches providers and never makes a request during import or setup.
- [Free-tier provider setup and limits](docs/FREE_AI_PROVIDER_STACK.md)
- [Gemini adapter](src/production_orchestrator/providers/gemini.py)
- [Groq adapter](src/production_orchestrator/providers/groq.py)
- [Anthropic adapter](src/production_orchestrator/providers/anthropic.py)

## Orchestrated execution
- [Pipeline runner](src/production_orchestrator/pipeline.py)
- [Pipeline architecture](docs/ORCHESTRATED_AGENT_PIPELINE.md)

## Visual Planning
- [Visual Planning agent](src/production_orchestrator/visual_planning.py)
- [Visual Planning design](docs/VISUAL_PLANNING_AGENT.md)

## Story Editing and Scriptwriting
- [Story Editor agent](src/production_orchestrator/story_editor.py)
- [Scriptwriting agent](src/production_orchestrator/scriptwriting.py)
- [Agent design and quality gates](docs/STORY_EDITING_AND_SCRIPTWRITING.md)

## Contracts and architecture
JSON Schemas are in `contracts/schemas/`. The Orchestrator tracks versions and release fingerprints and requires exact-version human approval before publishing. See `docs/ORCHESTRATOR_DESIGN.md` and `docs/AGENT_CONTRACTS.md`.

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
Implemented: provider-neutral runtime, Gemini/Groq/Anthropic adapters, research retrieval adapter, and first production agents through Visual Planning. API requests remain opt-in and require credentials. A free tier is limited and does not make image generation, TTS, video rendering or publishing universally free.

## Voiceover providers
Scene-level narration supports local Piper and optional ElevenLabs cloud TTS. Select explicitly with `VOICE_PROVIDER`; do not commit API keys. See [ElevenLabs setup](docs/ELEVENLABS_VOICEOVER_PROVIDER.md) and [voiceover production](docs/LOCAL_VOICEOVER_PRODUCTION.md).

## Local FFmpeg Video Editing
The optional local FFmpeg renderer assembles scene visuals and approved narration into an MP4 master. See [Local FFmpeg Video Editing](docs/LOCAL_FFMPEG_VIDEO_EDITING.md). Asset sourcing remains a manual input, but exact file hashes, provenance, rights evidence, and per-asset human approval are validated before rendering.

## Technical Quality Control
A deterministic QC stage validates the MP4, audio stream, script fingerprint, dimensions, and scene captions. Passing automated checks never replaces human review. See [Technical Quality Control](docs/TECHNICAL_QUALITY_CONTROL.md).

## Thumbnail and Publishing Packaging
After QC, the packaging agent creates title options, platform-specific metadata, thumbnail briefs, a publishing package, and a frame-based thumbnail. Configure the target platforms first. See [Thumbnail and Publishing Packaging](docs/THUMBNAIL_AND_PUBLISHING_PACKAGING.md).

## Exact Release Approval
The final release candidate hashes the rendered video, captions, thumbnail, and publishing package. The fingerprint is then reviewed and approved by a human before publishing. See [Exact Release Candidate Preparation](docs/EXACT_RELEASE_CANDIDATE.md).


## Automated Visual Asset Generation
The pipeline can generate assets marked `ai_generated` using Gemini image generation. Non-AI assets remain operator-supplied; every generated or supplied asset still passes the exact-hash human approval and rights-review gate. See [Automated Visual Asset Generation](docs/AUTOMATED_VISUAL_ASSET_GENERATION.md).
