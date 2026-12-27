# Exact Release Candidate Preparation

After the packaging stage, the orchestrator waits at `FINAL_HUMAN_APPROVAL`. Call `EarlyPipelineRunner.prepare_release_candidate(job_id)` to:

1. Locate the rendered MP4, captions, thumbnail, and publishing package.
2. Verify each file exists and is non-empty.
3. Compute a SHA-256 hash for each file.
4. Register exactly one artifact of each required type with the orchestrator.
5. Produce a release fingerprint over the complete bundle.

This step does not approve or publish anything. A human must review the exact files and approve the returned release fingerprint using the orchestrator's approval method. If any file changes, prepare the candidate again; the changed fingerprint invalidates the earlier approval.
