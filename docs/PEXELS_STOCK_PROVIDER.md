# Opt-in Pexels stock-video sourcing

KICKTALE can search and download one Pexels stock video for a planned storyboard asset whose source type is `licensed_stock`.

## Configuration

1. Create a Pexels API key from the Pexels developer/API account.
2. Set it in the local shell as an environment variable. Do not commit it to Git.

PowerShell:

```powershell
$env:PEXELS_API_KEY = "YOUR_PEXELS_API_KEY"
```

The provider can also be configured directly with `PexelsStockVideoProvider(api_key=...)`. Constructing the provider does not make a network request.

## Pipeline wiring

Inject the provider explicitly when creating the pipeline runner:

```python
from production_orchestrator.providers.pexels_stock import PexelsStockVideoProvider
from production_orchestrator.pipeline import EarlyPipelineRunner

stock_provider = PexelsStockVideoProvider.from_env()
runner = EarlyPipelineRunner(
    orchestrator,
    runtime,
    voiceover_provider=voiceover_provider,
    stock_asset_provider=stock_provider,
)
```

The visual plan must use `licensed_stock` for the relevant asset and include a shot-specific `search_query`, for example `"vertical aerial view of a coastal fishing village at sunrise"`. KICKTALE uses the plan's aspect ratio to request portrait, landscape, or square results.

## Rights and approval

- Search and download happen only when the configured pipeline explicitly reaches visual asset generation.
- The provider stores the Pexels source page, creator, attribution, license reference, search query, and downloaded file.
- Downloaded assets are deliberately marked `rights_status: unknown`. A public search result is not proof that a specific use is permitted.
- Asset intake places the file in the human review queue. Before rendering, a reviewer must approve the exact file SHA-256 and record the basis for the rights review.
- If the reviewer cannot confirm that the intended use is allowed, do not approve the asset; choose another asset or supply media with clear permission.

The provider currently downloads MP4 video only. It caps downloads at 250 MB by default, validates the download host, and checks the MP4 container signature. It does not generate AI video, music, or sound effects.

## Tests

The provider and pipeline integration tests use mocked Pexels responses and synthetic local files. They do not make network calls or require a real API key.
