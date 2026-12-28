# KICKTALE stock-footage preview and selection

A local Streamlit review screen lets an operator preview several Pexels clips for a shot and explicitly choose one before downloading. Search does not download any video. Only the selected candidate is downloaded.

## Install the optional review UI

From the repository root in PowerShell:

```powershell
..venv-piperScriptspython.exe -m pip install -e ".[review]"
$env:PEXELS_API_KEY = "YOUR_PEXELS_API_KEY"
streamlit run src/production_orchestrator/stock_review_app.py
```

The app opens in your browser. Enter a shot-specific search query, choose the output ratio and target duration, then click **Search Pexels**. Preview the candidate clips, select one, and click **Download selected clip**.

The downloaded MP4 and a `.selection.json` sidecar are saved in the chosen output folder (default: `artifacts/stock-review`). The sidecar records the selected video ID, creator, source page, attribution, license reference, selection diagnostics, and alternative candidate details. It does not include the API key.

## Programmatic API

- `search_candidates(query=..., aspect_ratio=..., target_duration_seconds=..., limit=...)` returns ranked preview metadata and makes no video download.
- `download_candidate(candidate=..., query=..., output_path=...)` downloads only the candidate passed by the reviewer.
- Existing `search_and_download(...)` remains available for compatibility and automatically downloads the top-ranked result; use the review app when human visual selection is required.

## Rights and limitations

- The downloaded asset remains `rights_status: unknown`. The reviewer must check the current Pexels license and intended use, then complete KICKTALE's existing exact-file-hash asset-intake approval before rendering.
- Ranking uses metadata and technical fit. The human reviewer must watch the preview; KICKTALE does not claim AI-level visual understanding.
- This is a local operator tool, not yet a hosted multi-user dashboard or integrated per-shot pipeline approval page.
- Tests use mocked Pexels responses. No live API call or real stock download is required for tests.
