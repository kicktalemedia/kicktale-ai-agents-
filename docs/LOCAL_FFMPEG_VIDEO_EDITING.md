# Local FFmpeg Video Editing

This renderer assembles the approved script, visual storyboard, scene-level WAV narration, and resolved local visual assets into an MP4 master.

## Requirements

- FFmpeg and FFprobe installed locally and available on PATH.
- A completed visual plan.
- A voiceover manifest generated from the exact approved script.
- One local image or video file per storyboard scene.
- A local file for every asset in the visual plan.
- Exact-hash human approval for every asset before rendering.
- Archival/licensed-stock assets require a real source URL, verified rights status, and rights evidence; user-supplied assets require a documented owner/permission basis.
- AI-generated assets must include the original generation prompt and a human rights review; their rights are never auto-marked as verified.

## Usage

```python
from production_orchestrator.video_editing import FFmpegVideoEditor

editor = FFmpegVideoEditor()
result = editor.render(
    approved_script=approved_script,
    visual_plan=visual_plan["structured_output"],
    voiceover_manifest=voiceover_manifest,
    asset_paths={"asset-001": "assets/scene-001.png"},
)
# Inspect first, then approve the exact SHA-256 returned for each asset.
runner.inspect_visual_assets(job_id, asset_paths=asset_paths)
runner.run_video_editing(job_id, asset_approvals={"asset-001": {
    "sha256": "<exact SHA-256 from inspection>", "approved": True,
    "reviewer": "channel-owner", "rights_reviewed": True,
    "rights_basis": "Reviewed the asset source and applicable terms."
}}
    output_dir="artifacts/video",
)
```

The output directory receives `rendered_video.mp4` and `captions.srt`. The renderer uses the storyboard aspect ratio (9:16, 16:9, 1:1, or 4:5), H.264 video, AAC audio, and a hard cut between scenes. It pads audio to the scene duration and extends a scene if its narration is longer than the planned visual duration.

## Current limitations

- Exactly one local visual asset per scene; no layered compositions or generated motion.
- Hard cuts only; transitions, animated camera moves, overlays, music, and sound effects are not implemented yet.
- Captions are scene-level blocks, not word-synchronized subtitles.
- The renderer does not download or generate assets. Asset sourcing/generation remains a separate production task.
- A successful render is not release approval. Human QC and final release approval remain mandatory.
