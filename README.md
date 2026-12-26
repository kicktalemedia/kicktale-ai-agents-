# KICKTALE AI Agents

Universal, YouTube-first story discovery and storytelling automation for KICKTALE.

**Tagline:** Every Story Has a Secret.

## Research pipeline

1. Collect recent stories across seven editorial categories.
2. Use Groq to identify specific, source-backed story candidates.
3. Search YouTube for recent videos about the strongest candidates.
4. Filter YouTube results against the candidate's actual topic; exclude unrelated keyword matches.
5. Require at least two relevant recent videos and use median views-per-day proxies to reduce viral-outlier bias.
6. Match AI-selected candidates back to the cited article titles and summaries; reject unrelated source articles.
7. Apply category-specific exclusions for celebrity gossip, funding notices, promotions and evergreen listicles.
8. Combine demand evidence with news coverage, publisher diversity, freshness and editorial potential.
9. Keep the result as `RESEARCH_INSUFFICIENT` when required evidence is missing.
10. Require independent verification and human approval before production or publishing.

YouTube metrics are public video-performance signals, **not keyword search volume, real-time view velocity, or a guarantee of future views**. Only title-relevant videos count toward demand, and at least two relevant videos are required. The median views-per-day proxy reduces the influence of a single viral outlier. The API sample is capped to control quota use.

Publisher-domain count is a coverage signal, not proof that sources are independent or claims are true. The research agent does not independently fact-check events; unknown event dates and unresolved publisher links keep the research status insufficient.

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
