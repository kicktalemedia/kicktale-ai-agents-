# Multi-source cinematic video production

## Status

Implementation status: shot-level contracts, a Visual Planning Agent that proposes two-to-four story-dependent shots per scene, voiceover-scaled shot duration shares, multi-shot AI image asset generation, asset intake, and an offline-tested FFmpeg multi-shot renderer are implemented on this branch. Stock-video search and AI video provider integrations remain proposals and are not implemented.

## Goal

Move KICKTALE beyond the current one-visual-per-scene workflow. A scene may contain a sequence of distinct shots and media types, selected to support the narration. The output remains narrator-led, cinematic, story-dependent, and human-approved.

## Target visual vocabulary

A storyboard shot may use one of these source modes:

- `archival`: authentic historical/news footage, only when provenance and usage rights are established.
- `licensed_stock`: stock footage or images with documented usage terms.
- `ai_generated_video`: generated motion clip from text or a reference image.
- `ai_generated_image`: generated still, optionally animated by an image-to-video provider.
- `user_supplied`: operator-provided image or video with documented permission.
- `original_graphic`, `map`, `chart`, `typography`: generated locally from structured content.
- `motion_graphic`: simple programmatic animation such as a route, timeline, diagram, or statistic.

Do not treat a source category as proof of availability, factual accuracy, or licensing.

## Target data model

Keep the existing script-scene boundary and exact narration unchanged. Replace the current one-asset-per-scene assumption with an ordered shot list.

Each storyboard scene should contain:

- `scene_id`, `start_seconds`, `end_seconds`, exact `narration`, and `claim_ids`.
- `shots`: ordered shot objects, each with a stable `shot_id`, `visual_type`, `source_type`, `asset_id`, `start_seconds`, `duration_seconds`, `visual_concept`, `shot_composition`, `camera_motion`, and `transition_in`.
- Optional `on_screen_text` and `motion_graphic_spec` for locally rendered overlays.

Asset manifest entries should identify media kind (image/video/graphic), source/provider, source URL or generation prompt, model/provider metadata when applicable, local file, rights status/evidence, claim IDs, and exact SHA-256 after intake.

All timestamps must be relative to the final video timeline or explicitly documented as scene-relative; do not mix the two. The compiler should calculate a deterministic global timeline from ordered scene and shot durations.

## Selection policy

The Visual Planning Agent should choose the most useful visual treatment per shot, not a fixed percentage or fixed number of each media type.

1. Use genuine archival footage only when the exact event/context is supported and the source is traceable.
2. Use licensed stock for generic environments, atmosphere, establishing shots, and non-specific actions.
3. Use AI-generated video for scenes that need bespoke movement and cannot be served by suitable real footage.
4. Use image-to-video when a designed still has the right composition and only controlled motion is needed.
5. Use original graphics/maps/charts for information that is clearer as an explanation than as photorealistic footage.
6. Use a still with restrained camera movement only when motion adds little or generation/search would add cost without improving the story.
7. Never insert unrelated footage just to fill a gap. Flag unresolved shots and request operator input or a revised visual plan.

The mix is story-dependent. There are no mandatory media percentages.

## Provider architecture

Introduce provider-neutral interfaces for:

- Stock-video search: search by query, duration, orientation, and optional source constraints; return candidate metadata and source pages, not silently downloaded/licensed media.
- Image-to-video: accept a source image, motion prompt, duration, aspect ratio, and provider options; return a generated clip and provider job metadata.
- Text-to-video: accept a shot prompt, duration, aspect ratio, and provider options; return a generated clip and provider job metadata.

Provider construction must not make network requests. Calls must be explicit, opt-in, observable, retry-safe, and cost-aware. Secrets are environment variables and never committed. No provider is the default until a small visual-quality, cost, vertical-format, availability, and commercial-terms evaluation is complete.

### Candidate evaluation

- fal provides a unified API catalogue with multiple image-to-video models and published per-second prices. It is a candidate integration, not a chosen provider.
- Kling image-to-video via fal is a candidate for controlled cinematic motion.
- Veo via fal is a candidate for higher-quality motion and multiple generation modes.
- Pexels offers a video API and is a candidate for stock-footage discovery. Search results still require source-level rights and suitability review.

Pricing and model availability change. Re-check official terms, supported 9:16 output, duration limits, retention, and commercial-use terms immediately before implementation or activation.

## Rendering architecture

The current rendering path has two stages:

1. **Timeline compiler**: validate approved scenes/shots, media types, durations, overlaps, narration alignment, and asset references; produce a deterministic edit decision list.
2. **FFmpeg renderer**: render each shot to the target format, apply crop/scale, restrained movement where appropriate, transitions, overlays, and audio; concatenate shots while preserving narration timing.

A video clip should be trimmed to its planned duration; it must not be silently looped to cover a longer scene. A still may hold for its planned duration and use subtle motion. If the planned duration cannot be met without looping or stretching, fail with a clear error or require a revised plan.

The first implementation should support sequential shots and hard cuts/fades. Add cross-shot overlaps only after timeline/audio synchronization tests prove the behavior. Keep narration continuous and in the approved scene order. Music and SFX remain separate, rights-reviewed audio assets.

## Rights, safety, and approval gates

- Every asset, including generated video and downloaded stock, must pass intake and exact SHA-256 human approval.
- External media needs a real source URL and recorded rights evidence. A search result or public URL is not a license.
- AI-generated media requires the exact generation prompt, provider/model metadata, and human review. Never label an AI reconstruction as genuine archival footage.
- Do not invent creator, attribution, license, source, or provenance fields.
- Any unknown, restricted, or permission-required asset blocks rendering.
- Keep claim-to-visual mapping. Historical reconstructions must not depict unsupported specifics as documentary fact.
- Final human review remains mandatory before release.

## Incremental delivery plan

### Phase 1 — Contracts and timeline foundation (implemented on this branch)
- Shot-level storyboard and asset-manifest contracts with backwards-compatible handling for existing one-asset scenes.
- Deterministic timeline compiler and validation tests.

### Phase 2 — Multi-shot FFmpeg renderer (implemented on this branch)
- Sequential mixed image/video shots with one continuous scene narration track.
- Video clip trimming, final-frame hold for short clips, image holds, vertical aspect-ratio handling, and hard cuts.
- Synthetic offline FFmpeg integration tests; no provider calls.
- Per-shot camera motion supports `none` and `slow_zoom` on still images; source video retains its own motion.
- The legacy one-asset renderer remains available. The pipeline routes shot-level plans to the new method.

### Phase 2.5 — Automated multi-shot visual planning (implemented on this branch)
- Visual Planning Agent returns ordered shot lists while preserving exact approved narration and claim references.
- Each shot references one manifest asset; scene timing uses duration shares scaled to the actual TTS duration.
- AI image generation accepts assets referenced by multiple shots; non-AI media remains operator-supplied.
- AI video generation remains explicitly unavailable.

### Phase 3 — Media discovery (not implemented)
- Add a Pexels video-search adapter behind an explicit opt-in.
- Save candidate source metadata and require operator selection and rights evidence before download/intake.

### Phase 4 — AI video providers (not implemented)
- Add provider-neutral text-to-video and image-to-video interfaces.
- Implement one provider only after evaluation and explicit user selection.
- Mock all tests; live generation remains opt-in and may incur charges.

### Phase 5 — Story-level visual quality
- Add visual diversity/pacing checks, shot-level continuity notes, and unresolved-shot reporting.
- Evaluate a complete sample Short for pacing, visual accuracy, caption legibility, audio continuity, and rights.

## Acceptance criteria

- Existing image-only jobs continue to render unchanged.
- One scene can contain multiple ordered shots with different source types.
- Narration and claim references remain exact and unchanged.
- Video shots are trimmed, never silently looped.
- Every used asset has an exact hash and human approval before render.
- External rights evidence and AI provenance remain traceable.
- Offline tests use synthetic assets and do not call paid APIs.
- A live provider is never called during import, setup, tests, or default execution.
- The final output is vertical 9:16 for Shorts when configured, with correct audio/captions and a human-reviewable edit manifest.
