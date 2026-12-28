# Automated Visual Asset Generation

KICKTALE can generate storyboard assets marked `ai_generated` using Gemini image generation. The generation step creates local image files and a manifest; it does **not** approve assets, establish legal rights, or publish media.

## Configuration

The image adapter reuses the existing `GEMINI_API_KEY` secret and defaults to model `gemini-3.1-flash-image`.

Optional environment variables:

- `GEMINI_IMAGE_MODEL` (default `gemini-3.1-flash-image`)
- `GEMINI_IMAGE_SIZE` (default `1K`; allowed `1K`, `2K`, `4K`)
- `GEMINI_IMAGE_TIMEOUT_SECONDS` (default `180`)

No API request occurs when the provider or generator is constructed. Each missing AI asset causes one image-generation request when `generate_visual_assets` is explicitly called. Image generation may incur charges or use limited quota; check current Google AI Studio pricing and rate limits before enabling it. Tests mock all requests and use no credits.

## Pipeline use

After the approved script has passed Visual Planning and the job reaches `VIDEO_EDIT` (voiceover is complete), call:

```python
from production_orchestrator.providers.gemini_image import GeminiImageProvider
from production_orchestrator.pipeline import EarlyPipelineRunner

runner = EarlyPipelineRunner(
    orchestrator,
    runtime,
    visual_asset_provider=GeminiImageProvider.from_env(),
)
result = runner.generate_visual_assets(
    job_id,
    output_dir="artifacts/generated_assets",
    supplied_asset_paths={
        # Required only for planned non-AI assets:
        # "archive-asset-01": "assets/archive-asset-01.jpg",
    },
)
```

The result contains `asset_paths` keyed by the visual-plan asset IDs. Pass those paths to `runner.inspect_visual_assets(job_id, asset_paths=result["asset_paths"])`. Then review provenance and rights, and approve each exact file hash using the existing asset-intake process. Only after that should the video renderer run.

## Guardrails and current limitations

- Only assets explicitly marked `ai_generated` are generated. Archival, licensed-stock, user-supplied, maps, charts and original graphics must be supplied separately.
- The current multi-shot branch supports ordered shots within a scene. Each shot references one asset ID; the generator resolves all referenced shot assets and the renderer compiles their durations against the recorded narration. Legacy one-asset-per-scene storyboards remain supported.
- The generator uses each asset's own visual prompt and the plan's global style/aspect ratio. It follows narrator-first direction: one narrator tells the story, while images silently illustrate the narration. It does not create character dialogue, character voices, cast lists or character sheets by default. People are included only when the story requires them; no character is mandatory in every scene. Visual identity consistency across independently generated images is not guaranteed.
- AI assets keep their rights status unverified and require human rights review. The generated image must not be represented as authentic archival footage.
- A generation manifest records the model, file hash, prompt hash, scenes and review requirement. A retry reuses a file only when both its prompt hash and content hash still match, avoiding duplicate requests.
- This is still-image generation, not stock-footage search or AI text-to-video/image-to-video generation. Existing supplied video clips can be used by the multi-shot renderer, but KICKTALE does not yet discover, license, or generate those clips automatically.
