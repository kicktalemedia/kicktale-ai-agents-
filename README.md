# KICKTALE AI Agents

Universal, research-first story discovery and storytelling automation for KICKTALE.

**Tagline:** Every Story Has a Secret.

## Research pipeline (v10.5.0)

1. Discover recent stories across seven editorial categories.
2. Cluster coverage about the same event and filter category false positives.
3. Resolve Google News links through HTTP redirects and publisher article URLs exposed in wrapper-page metadata, links, or decodable URL payloads. Google-owned CDN/image hosts and media assets are rejected; unresolved links remain explicitly unresolved.
4. Search for additional reporting about the strongest candidates and inspect accessible publisher article text.
5. Classify claims conservatively: CORROBORATED requires at least two distinct publisher domains, including a primary/institutional source; secondary-only support is REPORTED; weak evidence is UNVERIFIED.
6. Accept an original event date only when an exact ISO date and verbatim supporting quote are present in inspected article text. RSS publication dates are never treated as event dates.
7. Match YouTube videos using story-specific terms as well as general topic overlap; reject generic category-only matches.
8. Check minimum research availability before selection: at least two relevant articles, two identifiable publisher domains, and evidence quality that is not Weak.
9. Rank eligible candidates by AI editorial/storytelling potential. Research depth is displayed as context; it does not replace story quality.
10. YouTube views, popularity and engagement do not influence story ranking. YouTube results may remain visible as optional audience context only.
11. Unknown event dates, unresolved publisher links, or incomplete automated verification are clearly flagged for manual review; they are not silently treated as verified.
12. Require human approval and manual fact review before production or publishing.

### Important limitations

- The independent verification stage samples up to six strongest editorial candidates per run to control request and model costs. Other candidates are explicitly marked as not attempted.
- Google News does not expose a direct publisher URL for every article. Redirects and wrapper-page metadata are inspected, but opaque or blocked links can remain unresolved.
- Some publisher pages block automated access, omit full text, or expose incomplete information. Those candidates remain insufficient rather than being upgraded on snippets alone.
- A domain ending in .gov, .edu or .int is only a source-type signal; it does not automatically make every claim true.
- The verification model is an evidence-assessment aid, not a guarantee of truth. Human review remains mandatory.
- YouTube views divided by video age are lifetime daily-average proxies, not keyword search volume, real-time view velocity, or predictions.

## Environment variables

Required:
- `GROQ_API_KEY`
- `GROQ_MODEL` (default: `openai/gpt-oss-120b`)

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

## Main endpoints

- `POST /research-trends`
- `POST /verify-story` (legacy football-specific endpoint; do not use for universal KICKTALE stories)
- `POST /select-stories`
- `POST /write-script`
- `POST /plan-visuals`
- `POST /find-stock-assets`

Research request:

```json
{"limit": 6, "days_back": 7}
```

Omit `category` to research all seven categories. Human approval remains required.
