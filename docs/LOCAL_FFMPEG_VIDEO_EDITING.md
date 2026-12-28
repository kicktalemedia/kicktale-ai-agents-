# Local FFmpeg Video Editing

This renderer assembles the human-approved script, storyboard, scene-level WAV narration, and approved local visual assets into an MP4 master.

## Cinematic render options

The renderer now supports optional scene fades and audio beds while preserving the existing asset and script approval gates.

```python
result = runner.run_video_editing(
    job_id,
    asset_approvals=approvals,
    transition="cross_dissolve",     # or "fade" or "hard_cut"
    transition_seconds=0.25,
    camera_motion="slow_zoom",      # or "none"; still images only
    burn_captions=True,              # embed captions in the MP4
    caption_font_size=22,
    caption_margin_vertical=150,
    background_music_path="assets/music-bed.wav",
    music_volume=0.14,               # 0.0 to 1.0
    sound_effects=[
        {"path": "assets/impact.wav", "at_seconds": 8.5, "volume": 0.65}
    ],
)
```

Cross-dissolves overlap the visuals while narration audio remains in scene order without being overlapped. Their duration must be positive and no more than half the shortest scene. Fade transitions remain fade-to/from-black.\n\nMusic and sound effects must be supplied as local files. The renderer does not search for or download them. Sound effects use absolute timeline offsets. Music is mixed below the narration and fades near the end.

## Requirements
- FFmpeg and FFprobe installed locally and available on PATH.
- A completed visual plan and voiceover manifest for the exact approved script.
- One local image or video file per storyboard scene.
- Every asset inspected, rights-reviewed, and approved against its exact SHA-256 before rendering.

## Rights requirements
- Archival and licensed-stock assets require a real source URL, verified rights status, and rights evidence.
- User-supplied assets require verified owner/permission status and a rights-evidence note; a public URL is not required for a local file supplied by the owner.
- AI-generated assets require the original generation prompt and a human rights review. Their rights are never automatically labelled verified.
- Restricted or permission-required assets are blocked.

The rights-review acknowledgement records the operator's review; it is not a legal determination by the software. Reviewer identity must be authenticated by the application exposing this workflow.

## Current limitations
- Cross-dissolves are available as an optional visual transition; fade mode remains fade-to/from-black.
- Still images can use a restrained 4% center zoom; video clips are not given artificial camera movement.
- ElevenLabs timestamped generation supplies character-level timing, grouped into short mobile-readable phrase captions. Providers without alignment retain scene-level caption timing.
- The SRT sidecar is always exported. Set burn_captions=True to embed captions into the MP4; this requires an FFmpeg build with the subtitles/libass filter.
- Exactly one visual asset per scene; no layered compositions or generated motion.
- Human review is still required for visual accuracy, pacing, audio quality, and rights before release.
- Passing technical QC does not replace human review and final release approval.
