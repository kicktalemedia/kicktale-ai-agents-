# KICKTALE Studio control dashboard

## What this first dashboard slice does

- Creates and lists local production jobs using the existing workflow state engine.
- Displays the current stage, stage history, shortlist artifacts, script artifacts, and a rendered MP4 when the pipeline has written one.
- Provides exact-version script approval/revision controls.
- Provides final release approval controls using the release fingerprint already enforced by the workflow engine.
- Keeps publishing disabled until real platform OAuth/API adapters and verified upload handling exist.

## Run locally

Install the optional review dependencies and start the dashboard:

\`\`\`powershell
.\\.venv-piper\\Scripts\\python.exe -m pip install -e ".[review]"
.\\.venv-piper\\Scripts\\python.exe -m streamlit run src/production_orchestrator/control_dashboard.py
\`\`\`

By default, jobs are stored in \`artifacts/jobs\`. Override with \`KICKTALE_DATA_DIR\`.
Artifacts are resolved under the repository root by default.

## Important current limitations

This is the dashboard/control-surface foundation, not the complete automated product. The
10-story YouTube research collector, candidate-selection UI, one-click stage execution,
persistent production database/worker queue, visual review integration, and YouTube/Meta/TikTok
upload connectors still need to be connected. The current engine uses a development JSON store;
do not expose it to multiple users or concurrent workers.

No external API is called by opening the dashboard. Provider/API credentials and any paid
usage must be configured and explicitly enabled before live research or generation.
