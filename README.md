# KICKTALE AI Agents

Universal, research-first story discovery and automated YouTube Shorts production for KICKTALE.

**Tagline:** Every Story Has a Secret.

## Story research pipeline

1. Discover recent stories across seven editorial categories.
2. Cluster coverage about the same event and filter category false positives.
3. Resolve Google News links where possible and inspect accessible publisher article text.
4. Classify claims conservatively; the verification model is an evidence-assessment aid, not a guarantee of truth.
5. Match relevant YouTube videos and evaluate storytelling interest, audience potential, and research availability.
6. The dedicated Story Selector Agent receives the ranked candidates and verification summaries, then selects exactly one candidate using the 40% storytelling, 35% audience, and 25% research framework. Its selected candidate reference is checked against the original research results; a failed or invalid selection never falls back silently to the Research Agent ranking.
7. Show evidence warnings and require human approval and manual fact review before production.

## YouTube Shorts production (v11.1.0)

KICKTALE's production renderer creates vertical Shorts only:
- MP4, 1080x1920, 9:16, 30 fps.
- Approved narration synthesized through ElevenLabs.
- Scene-by-scene Pixabay stock footage or images when supplied and licence-reviewed.
- Burned-in, high-contrast scene captions.
- Optional background music supplied as base64, with explicit licence confirmation.
- Original text graphics are used when no stock asset is supplied.
- Finished MP4 is streamed to the caller; it is not stored permanently and is never published automatically.

### Rendering endpoint

POST /render-approved-short

The request accepts:
- headline
- script: the /write-script response or its nested scripts object, containing shorts.full_narration and shorts.scenes.
- visual_plan: optional visual plan.
- stock_assets: optional /find-stock-assets response results or a flattened list of asset records.
- human_approved: must be true.
- assets_licence_confirmed: must be true when stock assets are supplied, after reviewing the source licence.
- voice_id: optional ElevenLabs voice ID; defaults to the provisional KICKTALE George voice.
- background_music_base64: optional base64-encoded music file (maximum 5 MB).
- music_licence_confirmed: must be true when background music is supplied.

The renderer downloads only HTTPS assets from Pixabay domains and follows only Pixabay redirects. It limits each asset to 12 MB, total stock downloads to 64 MB, and processing to four minutes. It does not fetch arbitrary user-supplied URLs. Narration is limited to 10,000 characters and the final Short to 70 seconds.

The response is an MP4 attachment named kicktale-short.mp4. Response headers expose render version, duration, scene count, warning count, and confirm that publishing is not authorized.

### Production endpoints

- POST /research-trends — discover, compare, and select a leading story.
- POST /verify-story — assess supplied claims against supplied sources.
- POST /select-stories — universal editorial selection.
- POST /write-script — create a Shorts script (the renderer consumes the Shorts section).
- POST /plan-visuals — create evidence-aware scene-by-scene visual direction.
- POST /find-stock-assets — search Pixabay images and video. Search results are not licence clearance.
- GET /elevenlabs/voices — list account voices.
- POST /generate-voiceover — synthesize one narration and stream the audio.
- POST /generate-approved-voiceovers — legacy paired Shorts/long-form audio ZIP workflow; not required by the Shorts renderer.
- POST /plan-video-production — create an editing manifest; does not render.
- POST /render-approved-short — render one approved Short to MP4 using FFmpeg.
- POST /quality-check — deterministic checks with optional AI editorial review.

## Environment variables

AI provider (at least one key is required):
- GEMINI_API_KEY — primary provider when configured.
- GEMINI_MODEL (default: gemini-3.8-flash).
- GROQ_API_KEY — automatic fallback when Gemini is unavailable or a Gemini request fails.
- GROQ_MODEL (default: openai/gpt-oss-120b), used for Groq fallback.
- ELEVENLABS_API_KEY with Text to Speech access.
- YOUTUBE_API_KEY for YouTube demand research.

Optional:
- PIXABAY_API_KEY
- ELEVENLABS_MODEL_ID

## Run locally

    pip install -r requirements.txt
    uvicorn main:app --host 0.0.0.0 --port 8000

## Render deployment

- Build: pip install -r requirements.txt
- Start: uvicorn main:app --host 0.0.0.0 --port $PORT
- Configure API keys in Render Environment.
- Health: /health
- API docs: /docs

## Safety and production boundaries

- Human approval is required before rendering.
- Stock asset licence confirmation is required when stock assets are supplied. Search results alone do not establish licence rights.
- Music licence confirmation is required when music is supplied.
- The renderer never publishes or uploads to social platforms.
- The renderer uses temporary local files and streams the MP4 response; it does not provide durable cloud storage.
- Missing stock assets produce original text graphics and a warning rather than invented footage.
- Research and verification models can make mistakes. Review the underlying evidence, script, visuals, and rights before publishing.
