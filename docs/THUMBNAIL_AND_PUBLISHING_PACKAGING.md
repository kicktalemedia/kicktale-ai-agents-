# Thumbnail and Publishing Packaging

Packaging runs after technical QC. The AI packaging agent proposes 3-5 titles, 2-3 thumbnail briefs, and one metadata package per configured platform. It must not invent facts, credits, rights, or performance predictions.

A local FFmpeg thumbnail utility extracts a poster frame from the rendered video. It can optionally add short text using a local font file; without a font it creates a clean frame thumbnail. The frame is taken from the finished video, not a fabricated documentary photograph.

The stage requires a configured `platforms` list in channel configuration (or an explicit list passed to the pipeline). No platform is assumed automatically. Human approval is still required for the final title, thumbnail, description, and release bundle.

The package is saved as `publishing_package.json`; the thumbnail is saved as `thumbnail.jpg`. These files, the rendered MP4, and captions are the release candidates. Any later change invalidates the exact release approval.
