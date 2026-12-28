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

## Review stock footage for a complete story

The Streamlit app now loads a visual-plan JSON and lets you review every storyboard shot whose asset is marked `licensed_stock`.

1. Make sure your visual plan contains a `storyboard` with shot-level `asset_id` references and a matching `asset_manifest`.
2. Set each stock asset's `search_query` to a concrete, shot-specific phrase. If absent, the app uses the shot's visual concept.
3. Start the app with `streamlit run src/production_orchestrator/stock_review_app.py`.
4. Enter the visual-plan JSON path in the sidebar and click **Load visual plan**.
5. Select each shot, search, preview the candidates, and download only the clip you choose.
6. Continue until all stock shots have selected clips.

The app writes the selected file path and provenance into the visual plan. It also creates `stock_asset_paths.json` (asset ID to local file path) and `stock_review_status.json` in the review output folder. The updated visual plan and path manifest can then be supplied to the existing asset-intake workflow. This step does not approve media rights.

The app only reviews assets already marked `licensed_stock`; it does not convert AI-generated, archival, or user-supplied assets into stock footage. If the same stock asset ID is reused by multiple shots, create distinct asset IDs when the shots need different footage.

## Programmatic API

- `search_candidates(query=..., aspect_ratio=..., target_duration_seconds=..., limit=...)` returns ranked preview metadata and makes no video download.
- `download_candidate(candidate=..., query=..., output_path=...)` downloads only the candidate passed by the reviewer.
- Existing `search_and_download(...)` remains available for compatibility and automatically downloads the top-ranked result; use the review app when human visual selection is required.

## Rights and limitations

- The downloaded asset remains `rights_status: unknown`. The reviewer must check the current Pexels license and intended use, then complete KICKTALE's existing exact-file-hash asset-intake approval before rendering.
- Ranking uses metadata and technical fit. The human reviewer must watch the preview; KICKTALE does not claim AI-level visual understanding.
- This is a local operator tool, not yet a hosted multi-user dashboard or integrated per-shot pipeline approval page.
- Tests use mocked Pexels responses. No live API call or real stock download is required for tests.
