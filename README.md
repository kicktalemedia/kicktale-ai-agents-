# KICKTALE AI Agents

Universal, YouTube-first story discovery and storytelling automation for KICKTALE.

**Tagline:** Every Story Has a Secret.

## Research pipeline

1. Collect recent stories across seven editorial categories.
2. Use Groq to identify specific, source-backed story candidates.
3. Search YouTube for recent videos about the strongest candidates.
4. Compare sampled video views, upload dates, channel coverage and a clearly labelled views-per-day proxy.
5. Combine YouTube performance with news corroboration, publisher diversity, freshness and editorial potential.
6. Keep the result as `RESEARCH_INSUFFICIENT` when required evidence is missing.
7. Require independent verification and human approval before production or publishing.

YouTube metrics are public video-performance signals, **not keyword search volume, real-time view velocity, or a guarantee of future views**. The API sample is capped to control quota use.

## Environment variables

Required:
- `GROQ_API_KEY`
- `GROQ_MODEL` (default: `openai/gpt-oss-120b`)

Required to enable YouTube demand research:
- `YOUTUBE_API_KEY` — a Google Cloud API key with YouTube Data API v3 enabled.

Optional:
- `PIXABAY_API_KEY`

If `YOUTUBE_API_KEY` is absent or invalid, the research endpoint reports YouTube demand as unavailable and does not mark a candidate research-complete. Configure the key in Render → service → Environment, then redeploy.

## Run locally

```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Render deployment

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Set `GROQ_API_KEY` and `YOUTUBE_API_KEY` in Render Environment.
- Health check: `/health`
- API docs: `/docs`

## Main endpoints

- `POST /research-trends`
- `POST /verify-story`
- `POST /select-stories`
- `POST /write-script`
- `POST /plan-visuals`
- `POST /find-stock-assets`

Research request example:

```json
{
  "limit": 6,
  "days_back": 7
}
```

Omit `category` to research all seven categories. Human approval remains required.
