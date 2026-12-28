# Shot-level storyboard and timeline compiler

## Status

Phase 1 and the first Phase 2 renderer path are implemented. The deterministic compiler is paired with `FFmpegVideoEditor.render_multishot`, which renders ordered image/video shots and joins scene narration into one continuous audio track. This does **not** search stock footage or generate AI video.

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

Shots may specify either explicit `duration_seconds` (which must add up to the scene voiceover duration within 0.08 seconds) or proportional `duration_share` values (which must sum to 1.0). Shares are scaled to the actual recorded voiceover duration after TTS, so the planner can make editorial timing decisions before narration audio exists. A scene cannot mix the two modes.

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

The existing `render` method remains available for legacy one-asset-per-scene jobs. New shot-level plans are automatically routed by `EarlyPipelineRunner.run_video_editing` to `render_multishot`. It creates a silent segment per shot, trims source video to the planned duration, holds the last frame if a source clip is too short, concatenates visuals with hard cuts, and adds each scene's narration once as a continuous track. Asset intake understands multiple asset IDs within one scene and supports explicit AI image/video asset approvals. The renderer exports an SRT sidecar. Background music, sound effects, burned-in captions, and non-cut shot transitions are not yet supported by `render_multishot`. Stock discovery and text/image-to-video provider integrations remain future phases. This is a tested local rendering capability, not a claim of full production readiness.
