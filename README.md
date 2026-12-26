# KICKTALE AI Agents

Universal, research-first story discovery and storytelling automation for KICKTALE.

**Tagline:** Every Story Has a Secret.

## Research pipeline (v10.9.0)

1. Discover recent stories across seven editorial categories.
2. Cluster coverage about the same event and filter category false positives.
3. Resolve Google News links through HTTP redirects and publisher article URLs exposed in wrapper-page metadata, links, or decodable URL payloads. Google-owned CDN/image hosts and media assets are rejected; unresolved links remain explicitly unresolved.
4. Search for additional reporting about the strongest candidates and inspect accessible publisher article text.
5. Classify claims conservatively: CORROBORATED requires at least two distinct publisher domains, including a primary/institutional source; secondary-only support is REPORTED; weak evidence is UNVERIFIED.
6. Accept an original event date only when an exact ISO date and verbatim supporting quote are present in inspected article text. RSS publication dates are never treated as event dates.
7. Match YouTube videos using story-specific terms as well as general topic overlap; reject generic category-only matches.
8. Evaluate each candidate on three weighted dimensions: 40% AI storytelling interest, 35% YouTube audience potential, and 25% research availability.
9. Audience potential uses relevant recent YouTube view performance and available likes/comments engagement. Missing YouTube data receives a neutral fallback instead of disqualifying a story.
10. Research availability considers relevant article coverage, publisher diversity, and available evidence/verification confidence. It contributes to the score but is not a hard minimum eligibility gate.
11. Select the single highest-scoring story from the available candidates. The selected story is a recommendation, not a fact-checked guarantee.
12. Unknown event dates, unresolved publisher links, weak evidence, and incomplete automated verification are displayed as advisories for manual review.
13. Require human approval and manual fact review before production or publishing.

### Important limitations

- The independent verification stage samples up to six strongest editorial candidates per run to control request and model costs. Other candidates are explicitly marked as not attempted.
- Google News does not expose a direct publisher URL for every article. Redirects and wrapper-page metadata are inspected, but opaque or blocked links can remain unresolved.
- Some publisher pages block automated access, omit full text, or expose incomplete information. Those candidates remain insufficient rather than being upgraded on snippets alone.
- A domain ending in .gov, .edu or .int is only a source-type signal; it does not automatically make every claim true.
- The verification model is an evidence-assessment aid, not a guarantee of truth. Human review remains mandatory.
- YouTube views divided by video age are lifetime daily-average proxies, not keyword search volume, real-time view velocity, or predictions. Public like/comment counts may be unavailable for some videos.

## Environment variables

Required:
- `GROQ_API_KEY`
- `GROQ_MODEL` (default: `openai/gpt-oss-120b`)
- `ELEVENLABS_API_KEY` — ElevenLabs API key with Text to Speech access.

Optional voice configuration:
- `ELEVENLABS_MODEL_ID` (default: `eleven_multilingual_v2`).

Required for YouTube demand research:
- `YOUTUBE_API_KEY` — Google Cloud API key with YouTube Data API v3 enabled.

Optional:
- `PIXABAY_API_KEY`

## Run locally

```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Render deployment

- Build: `pip install -r requirements.txt`
- Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Configure `GROQ_API_KEY` and `YOUTUBE_API_KEY` in Render Environment.
- Health: `/health`
- API docs: `/docs`

## Specialist agents and endpoints

- `POST /research-trends` — discover, compare, and select a leading story.
- `POST /verify-story` — assess supplied claims against supplied sources.
- `POST /select-stories` — universal editorial selection using 40% storytelling interest, 35% audience potential, and 25% research availability.
- `POST /write-script` — create Shorts and long-form scripts.
- `POST /plan-visuals` — create evidence-aware scene-by-scene visual direction.
- `POST /find-stock-assets` — search general-purpose Pixabay images and video; no football-only filtering.
- `POST /prepare-voiceover` — prepare narration segments, delivery directions, and pronunciation review notes.
- `GET /elevenlabs/voices` — list voices available to the configured ElevenLabs account.
- `POST /generate-voiceover` — synthesize supplied narration through ElevenLabs and return a downloadable audio stream (MP3 by default). Requires an account voice ID and API credits.
- `POST /plan-video-production` — create a timeline/editing manifest from scripts, visual plans, and asset candidates. It does not render a video.
- `POST /quality-check` — run deterministic checks, with optional Groq editorial review. Publishing is never authorized by this endpoint.

## Media production workflow

1. Obtain a selected story and its evidence warnings from research.
2. Generate Shorts and long-form scripts with `/write-script`.
3. Send the relevant scenes to `/plan-visuals`.
4. Search stock options with `/find-stock-assets`.
5. Prepare narration with `/prepare-voiceover`.
6. Choose an account voice using `/elevenlabs/voices`, then generate audio with `/generate-voiceover`.
6. Build the edit timeline with `/plan-video-production`.
7. Run `/quality-check` with the script, visual plan, and production plan.
8. Review sources, licences, audio, and final export manually. Human approval is mandatory.

### Media agent boundaries

The voiceover preparation endpoint creates a recording/TTS brief. The separate ElevenLabs generation endpoint creates audio and streams it back to the caller; this initial integration does not persist audio files to durable cloud storage. The video production endpoint creates an editing manifest but does not render or export a video. Actual audio synthesis and video rendering require separate media providers or editing software. Stock search results are not licence clearance; always review the original source terms.

Research request:

```json
{"limit": 6, "days_back": 7}
```

Omit `category` to research all seven categories. Human approval remains required.


## Groq rate-limit reliability (v10.7.0)

- Read Groq's documented `Retry-After` and `x-ratelimit-*` headers from rate-limit responses.
- Prefer the provider's retry delay; when the token allowance is exhausted and no `Retry-After` is present, use the token reset duration.
- Detect an exhausted daily request quota and stop retrying immediately.
- Limit automatic waits to two minutes and stop with a clear HTTP 429 response for longer waits rather than holding a Render request open.
- Log available request/token quota telemetry from successful raw API responses, without logging API keys or prompt contents.
- Preserve the existing three-retry ceiling and exponential fallback when provider timing headers are unavailable.
- This improves backoff and diagnostics; it cannot increase the Groq account's actual quota or guarantee that a run completes under a restrictive plan.


## Universal scriptwriting

The `POST /write-script` endpoint accepts a selected story and its available evidence, then generates both:
- A YouTube Short script targeting approximately 55 seconds.
- A YouTube long-form script targeting approximately 10 minutes.

Both scripts include narration, scene/chapter timing, visual descriptions, captions, visual asset types, editorial warnings, and human-review flags. One Groq completion generates both formats to avoid an unnecessary second model call.

The scriptwriter is category-neutral and supports all seven KICKTALE categories. It must not invent facts, quotations, dates, motives, statistics, or events. Reported, rumoured, and unverified material is attributed and flagged. Human approval remains mandatory before production.
