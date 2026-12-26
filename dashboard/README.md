# KICKTALE Creator Studio

A responsive, mobile-first web app for the KICKTALE Shorts workflow. It is a separate Render Static Site connected to the existing FastAPI backend.

## Deploy on Render

1. Merge this Creator Studio pull request into `main`.
2. In Render, choose **New + → Static Site**.
3. Connect repository `kicktalemedia/kicktale-ai-agents-`.
4. Select branch `main`.
5. Set **Root Directory** to `dashboard`.
6. Leave **Build Command** empty.
7. Set **Publish Directory** to `.`.
8. Create the Static Site. Render will assign an HTTPS URL.

The app is a static HTML/CSS/JavaScript site. No Node build step is required.

## Configure the existing API service

In the existing Render web service `kicktale-ai-researcher`, add:

- `DASHBOARD_ACCESS_KEY`: a long, unique random secret. Generate it privately; do not commit it or paste it into chat.
- `DASHBOARD_ORIGINS`: the exact HTTPS origin of the deployed Static Site, for example `https://kicktale-creator-studio.onrender.com` (no trailing slash).

Save the environment changes and wait for the API to redeploy. The API uses CORS for the configured dashboard origin and requires the access key on agent endpoints when `DASHBOARD_ACCESS_KEY` is set. `/`, `/health`, and API documentation endpoints remain public.

Open the dashboard URL, go to **Settings**, enter the API base URL `https://kicktale-ai-researcher.onrender.com` and the same access key, then choose **Save connection** or **Test API**.

If you deploy a different Static Site URL later, update `DASHBOARD_ORIGINS` and redeploy the API.

## Mobile use

Open the HTTPS Render URL in your phone browser. On supported browsers, use **Add to Home Screen** / **Install app** to launch it like an app. The layout adapts to phone, tablet and desktop screens.

## Local preview

From the repository root:

```bash
python -m http.server 8080 --directory dashboard
```

Open `http://localhost:8080`. If using the API from localhost, include `http://localhost:8080` in the comma-separated `DASHBOARD_ORIGINS` value and redeploy the API.

## Workflow and data

- Research calls `POST /research-trends`; the backend runs its dedicated Story Selector Agent and returns one selected story plus ranked candidates.
- Script generation calls `POST /write-script`. The UI uses the Shorts output and lets you edit narration before approval.
- Visual planning calls `POST /plan-visuals`; stock search calls `POST /find-stock-assets`.
- Quality review calls `POST /quality-check`. Optional AI review consumes Groq quota; deterministic review does not.
- Rendering calls `POST /render-approved-short`, generating ElevenLabs narration and a vertical MP4 with FFmpeg. Human approval is required. The MP4 is streamed to the browser for download.
- Stock search results are not licence verification. Review each source and current licence terms independently.
- The dashboard does not publish to social platforms or store projects/media in a cloud database. Project state is saved in the current browser's local storage. Use Export project backup to move work between devices.
- The renderer currently uses stock assets and its own fallback visuals; the accepted `visual_plan` is not yet used to generate images automatically.
