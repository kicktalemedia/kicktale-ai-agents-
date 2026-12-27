# Local FFmpeg Video Editing

This renderer assembles the human-approved script, storyboard, scene-level WAV narration, and approved local visual assets into an MP4 master.

## Requirements
- FFmpeg and FFprobe installed locally and available on PATH.
- A completed visual plan and voiceover manifest for the exact approved script.
- One local image or video file per storyboard scene.
- Every asset inspected, rights-reviewed, and approved against its exact SHA-256 before rendering.

## Workflow

```python
# The runner is created with your Orchestrator and runtime.
asset_paths = {"asset-001": "assets/scene-001.png"}

# First call inspects files and returns hashes. It does not render.
inspection = runner.inspect_visual_assets(job_id, asset_paths=asset_paths)

# Copy the exact SHA-256 from inspection for every asset.
approvals = {
    "asset-001": {
        "sha256": "<exact SHA-256 from inspection>",
        "approved": True,
        "reviewer": "channel-owner",
        "rights_reviewed": True,
        "rights_basis": "Reviewed the asset source and applicable usage terms."
    }
}

# This call verifies the approvals and re-hashes files before rendering.
result = runner.run_video_editing(job_id, asset_approvals=approvals)
```

## Rights requirements
- Archival and licensed-stock assets require a real source URL, verified rights status, and rights evidence.
- User-supplied assets require verified owner/permission status and a rights-evidence note; a public URL is not required for a local file supplied by the owner.
- AI-generated assets require the original generation prompt and a human rights review. Their rights are never automatically labelled verified.
- Restricted or permission-required assets are blocked.

The rights-review acknowledgement records the operator's review; it is not a legal determination by the software. Reviewer identity must be authenticated by the application exposing this workflow.

## Current limitations
- Asset files must be supplied locally; this component does not generate or download them.
- Exactly one visual asset per scene; no layered compositions or generated motion.
- Hard cuts only; transitions, animated camera moves, overlays, music, and sound effects are not implemented.
- Captions are scene-level blocks, not word-synchronized subtitles.
- Passing technical QC and preparing a release candidate do not replace human review and final release approval.
