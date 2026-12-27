# Exact-Version Human Script Review

Script review is a mandatory human gate between Scriptwriting and Visual Planning. It cannot be bypassed by marking the stage complete as an ordinary agent result.

## Review flow

1. The pipeline creates a validated script and stops at `SCRIPT_REVIEW`.
2. Retrieve the exact script from `job["pipeline_outputs"]["SCRIPT"]["structured_output"]`.
3. Compute its SHA-256 fingerprint using canonical JSON (sorted keys, compact separators, UTF-8).
4. The reviewer approves or rejects that exact fingerprint through `Orchestrator.approve_script(...)`.
5. Approval stores the reviewed script, reviewer, decision, comments, timestamp, and fingerprint, then advances to `VISUAL_PLAN`.
6. Rejection returns the job to `SCRIPT`. The pipeline's `revise_script(...)` method can create a new draft using the review comments. The new draft must be reviewed again.

## Safety properties

- A stale or incorrect fingerprint is rejected.
- Visual Planning checks the recorded approval against the exact approved script content.
- Passing a different script into Visual Planning is rejected.
- Editing the approved script invalidates the approval check.
- Script review cannot be disabled in the orchestrator configuration.
- Final release approval remains a separate, mandatory gate over the rendered video, captions, thumbnail, and publishing package.

This is a workflow-level control, not identity verification. The application that exposes review actions must authenticate the human reviewer and protect access to job state.
