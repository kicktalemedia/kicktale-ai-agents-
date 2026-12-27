# Visual Asset Intake and Approval

Visual Planning proposes assets; it does not create or download them. Asset Intake is the controlled handoff from a storyboard to the renderer.

## Workflow
1. Supply a local file for every asset ID in the visual plan.
2. Call `runner.inspect_visual_assets(job_id, asset_paths=...)`.
3. Review provenance, rights status, scene mapping, file size, and exact SHA-256 values.
4. Record one approval per asset using the exact hash returned by inspection.
5. Include reviewer, approval decision, explicit rights-review acknowledgement, and a short rights basis.
6. Call `runner.run_video_editing(job_id, asset_approvals=...)`. The intake component re-hashes every file immediately before rendering.

## Rights policy
- Archival and licensed-stock assets require a real source URL, verified rights status, and a rights-evidence note or document reference.
- User-supplied assets require verified rights status and a rights-evidence note identifying the owner or permission basis.
- AI-generated assets require their generation prompt and a human rights review. They are never automatically labelled rights-verified.
- Original graphics, maps, charts, and typography must have a reviewed rights status.
- Restricted or permission-required assets are blocked.
- Approval applies to the exact file hash. Replacing or editing a file requires inspection and approval again.

The rights-review acknowledgement records the operator's review; it is not a legal determination by the software. The system does not fetch, generate, or independently verify assets. Reviewer identity must be authenticated by the application exposing this workflow. This first implementation is a local asset intake and approval gate, not an automated media marketplace.
