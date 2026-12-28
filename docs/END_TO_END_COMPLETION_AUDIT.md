# End-to-End Completion Audit

This document tracks the reusable KICKTALE product, not any single sample story.

## Existing foundation (present on `feat/multisource-cinematic-production`)

- Research-first orchestration stages: discovery, opportunity analysis, research, fact checking, story selection, story editing and scriptwriting.
- Exact-version human script review gate.
- Evidence and claim references carried into fact checking and visual planning.
- Provider adapters for Gemini, Groq and Anthropic; Tavily source discovery.
- Piper local narration and optional ElevenLabs narration.
- AI image generation through an explicitly invoked Gemini image provider.
- Asset intake with provenance, rights status, SHA-256 and human approval.
- Shot-level storyboard compiler and multi-shot FFmpeg renderer.
- Technical QC, packaging, thumbnail extraction and exact-release fingerprint approval.
- Performance review from operator-supplied published analytics.

## Not yet a complete production product

| Area | Current reality | Completion needed |
|---|---|---|
| Workflow execution | Serial Python runner and JSON development store | Durable database, resumable jobs, background workers, retries, cancellation and user-facing job state |
| Visual sourcing | AI still-image generation; non-AI assets supplied manually | Stock search adapter, rights/provenance capture, download/intake flow and source review |
| Motion visuals | Existing source video can be rendered; generated video is not integrated | Provider-neutral text/image-to-video contracts, opt-in provider adapters, polling, cost limits and failure recovery |
| Multi-shot audio/editing | Multi-shot renderer has narrower support than legacy renderer | Continuous narration, music/SFX timeline mixing, transitions and burned captions with synchronization tests |
| Review experience | Approval gates exist in the workflow engine | Usable review interface for scripts, assets, revisions and final video |
| Release | Package and exact release approval are implemented | Platform-specific OAuth/upload adapters, resumable uploads, privacy/scheduling controls and publish receipts |
| Analytics | Performance review accepts supplied metrics | Platform analytics connectors and verified metric ingestion |
| Operations | Local development workflow | Deployment, secrets management, storage, monitoring, backups and production database |

## Product-wide acceptance criteria

1. A job accepts a topic or supplied story and channel configuration; no story-specific code or assets are required.
2. Research and fact-checking preserve source-to-claim traceability. Unsupported claims are qualified, removed or sent back for review.
3. The exact script version is approved before visual planning or media production.
4. The visual plan is selected for the story; it may mix generated images, supplied video, cleared stock, archival material and locally generated graphics. It must not force characters or a fixed visual recipe.
5. The narration uses one consistent narrator by default. Visual subjects appear only when the story needs them.
6. Every asset has provenance, rights state and a content hash. Unknown or restricted rights block release.
7. Rendering preserves narration timing and exports a reviewable MP4 plus captions. Unsupported render options fail clearly rather than being silently ignored.
8. Technical QC and a human watch/listen review both pass.
9. The release candidate hashes the exact video, captions, thumbnail and publishing package. Any changed file invalidates approval.
10. Publishing is opt-in per platform and requires credentials, explicit user approval and a recorded platform receipt.
11. Performance learning uses verified platform metrics only.
12. Secrets are never committed; external API calls are explicit and cost-aware. No live provider call occurs in tests.

## Completion rule

A module, interface, or mocked test does not count as a completed live integration. Each feature must have unit tests, integration tests with mocked external services, documented setup, and—where credentials or platform access are required—a clearly labelled operator verification step. KICKTALE must not be described as production-ready until the product-wide acceptance criteria have been verified.
