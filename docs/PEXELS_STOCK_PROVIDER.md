# Smarter Pexels stock-video selection

KICKTALE can search up to 20 Pexels video results for each planned stock shot and rank usable MP4 files before downloading one.

## How candidate ranking works

The selector evaluates available video files using:
- Keyword overlap between the shot-specific search query and Pexels result tags/description.
- Aspect-ratio fit for the requested 9:16, 16:9, or 1:1 output (the closest output shape takes priority over keyword overlap).
- Difference from an optional target shot duration.
- HD/SD quality and pixel resolution.
- Pexels search position as a relevance fallback when metadata is sparse.

The selected candidate's video ID, source page, creator, duration, resolution, and selection diagnostics are retained in the visual-generation manifest. The target duration can be supplied on a stock asset as `target_duration_seconds`; otherwise duration does not affect ranking.

This is deterministic metadata-based ranking, not AI visual understanding. KICKTALE does not inspect the actual frames or guarantee that a clip depicts every detail of the shot. A human should preview the selected clip before approving it.

## Configuration and rights review

Set the API key locally; never commit it:

```powershell
$env:PEXELS_API_KEY = "YOUR_PEXELS_API_KEY"
```

Inject `PexelsStockVideoProvider.from_env()` as `stock_asset_provider` in the pipeline runner. No API request is made until visual asset generation explicitly calls the provider.

Downloaded assets remain `rights_status: unknown`. The source, creator, attribution, and Pexels license reference are recorded, but a reviewer must check the current license and intended use and approve the exact file hash before rendering.

## Current limits

- MP4 stock video only; no AI video generation, music, or sound effects.
- Ranking uses search metadata and technical properties, not frame-by-frame visual analysis.
- The pipeline downloads one selected candidate; a human preview/alternate-selection interface is not yet implemented.
- Automated tests mock Pexels responses and do not require an API key or make live downloads.
