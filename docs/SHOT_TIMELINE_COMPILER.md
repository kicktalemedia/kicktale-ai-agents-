# Shot-level storyboard and timeline compiler

## Status

Phase 1 foundation. This adds a deterministic, side-effect-free compiler and tests. It does **not** yet render multiple shots, search stock footage, or generate AI video.

## New storyboard shape

A scene keeps its approved narration and claim references, and may contain an ordered \`shots\` list:

\`\`\`json
{
  "scene_id": "scene-1",
  "narration": "The exact approved narration remains unchanged.",
  "claim_ids": ["claim-1"],
  "shots": [
    {
      "shot_id": "scene-1-shot-1",
      "asset_id": "asset-wide",
      "duration_seconds": 2.4,
      "visual_type": "establishing",
      "visual_concept": "A wide establishing view of the location",
      "shot_composition": "Vertical wide shot",
      "camera_motion": "slow_push_in",
      "transition_in": "hard_cut"
    },
    {
      "shot_id": "scene-1-shot-2",
      "asset_id": "asset-detail",
      "duration_seconds": 3.1,
      "visual_type": "detail",
      "visual_concept": "Close detail that supports the narration",
      "shot_composition": "Tight close-up",
      "camera_motion": "none",
      "transition_in": "hard_cut"
    }
  ]
}
\`\`\`

The shot durations in a scene must add up to its voiceover duration (within 0.08 seconds by default). This avoids ambiguous scene-relative versus global timestamps.

## Deterministic output

\`compile_timeline(visual_plan=..., voiceover_manifest=...)\` returns ordered shot entries with \`start_seconds\` and \`end_seconds\` on one **global video timeline**. The compiler uses storyboard order, then shot order. It does not reorder or infer editorial intent.

Legacy compatibility: a scene with one \`asset_ids\` entry and no \`shots\` list compiles to one shot spanning the voiceover duration. Legacy AI assets still require their asset ID in \`approved_asset_ids\`; external sources still require verified rights status.

## Validation and safety

- Scene and shot IDs must be unique and ordered scene IDs must match the voiceover manifest.
- Every shot must reference a manifest asset.
- Durations must be positive and match the scene voiceover.
- Restricted or permission-required assets are blocked.
- Archival, licensed-stock and user-supplied assets require verified rights status.
- AI-generated image/video assets require explicit human asset approval.
- No network, provider, filesystem, or FFmpeg operation occurs during compilation.

## Current boundary

The existing FFmpeg renderer remains unchanged and still accepts one visual asset per scene. Multi-shot rendering, video trimming, stock discovery, and text/image-to-video providers are later phases. This compiler is a tested contract foundation, not a claim that those capabilities are already available.
