# KICKTALE Creator Studio

A static dashboard for the KICKTALE AI Agents API. It is hosted separately from the FastAPI backend and can also be downloaded with the repository.

## Deploy as a Render Static Site

1. Create a new **Static Site** in Render.
2. Connect this repository: `kicktalemedia/kicktale-ai-agents-`.
3. Select branch `main` after the dashboard changes are merged.
4. Set the **Root Directory** to blank (repository root).
5. Set **Build Command** to blank.
6. Set **Publish Directory** to `dashboard`.
7. Create the service. Render will provide the public dashboard URL.

## Configure the backend

In the existing Render API service, add these environment variables:

- `DASHBOARD_ACCESS_KEY`: a long, unique secret generated for dashboard access. Do not commit or share it.
- `DASHBOARD_ORIGINS`: the exact Static Site origin, for example `https://your-dashboard-name.onrender.com` (no trailing slash).

Save the changes and wait for the API service to redeploy. The dashboard API endpoints require the access key; health and API documentation remain public. Enter the same access key in the dashboard Settings page. The key is stored only in that browser's local storage and sent as a request header.

## Download and run locally

Download the repository ZIP from GitHub, extract it, and open `dashboard/index.html` in a browser. For browser restrictions, a local static server is recommended:

```bash
python -m http.server 8080 --directory dashboard
```

Then open `http://localhost:8080`. Add `http://localhost:8080` to `DASHBOARD_ORIGINS` (comma-separated with the Render dashboard origin) if you also want local browser access to the API.

## Current capabilities

- Backend health check and connection settings.
- Run story research and display the returned selection response.
- Generate a Shorts script.
- Generate visual plans and search stock assets.
- Run script quality control.
- Submit a human-approved Shorts render and download the returned MP4.

The dashboard does not store projects or media permanently, publish to social platforms, or replace human review. The Render API streams finished MP4 files to the browser; save each file locally.
