# Technical Quality Control

The QC stage performs deterministic checks on the rendered MP4 and captions:

- Video and caption files exist and are non-empty.
- The render references the exact approved-script SHA-256 fingerprint.
- FFprobe detects video and audio streams and a positive duration.
- Video dimensions and aspect ratio match the planned format.
- Caption count and exact text match the approved script scenes.
- Caption timing is ordered, valid, and fits within the video duration.
- SHA-256 hashes are recorded for the video and caption files.

Run it after Video Editing:

```python
from production_orchestrator.quality_control import QualityControlAgent

qc = QualityControlAgent()
report = qc.inspect(
    approved_script=approved_script,
    visual_plan=visual_plan["structured_output"],
    video_edit=video_edit_result,
    output_dir="artifacts/qc",
)
```

A failed technical check blocks progression. Passing means only that the automated checks passed. It does not establish factual accuracy of visuals, commercial rights, natural narration, good pacing, or audience quality. A human must watch and listen to the complete video before packaging and final approval.
