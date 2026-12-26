# KICKTALE Creator Studio

React + Vite frontend for the KICKTALE FastAPI service.

## Local development
```bash
npm install
npm run dev
```

Set the API URL in the dashboard's connection settings (default: https://kicktale-ai-researcher.onrender.com).

## Render Static Site
- Root directory: `frontend`
- Build command: `npm install && npm run build`
- Publish directory: `dist`

The frontend currently connects the research and scriptwriting stages. Later production stages are presented in the interface but should only be enabled after their API handoffs and response schemas are tested.
