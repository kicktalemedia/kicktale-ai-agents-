# Story Editing and Scriptwriting Agents

The pipeline continues from Story Selection through two additional executable agents:

1. **Story Editor** turns the selected evidence-eligible candidate into an editorial thesis and claim-mapped beat sheet.
2. **Scriptwriting** turns the GO brief into scene-based narration with claim IDs on every factual scene.

## Quality gates
- Story Selection must choose an `eligible` candidate; conditional selection stops.
- Story Editor must return `GO`; `REVISE` remains at STORY_EDIT and `REJECT` blocks the job.
- Every Story Editor beat maps only to claims present in the exact fact-check report.
- Scriptwriting requires a GO brief and complete claim coverage.
- Every factual script scene must reference supported/qualified fact-check claim IDs. Other claim IDs are rejected by Python validation.
- The script draft is saved as a stage output and the Orchestrator advances to `SCRIPT_REVIEW`.
- Human script review is not performed by the AI writer and is not auto-approved.

## Current boundary
The automated runner covers Discovery through Scriptwriting. It stops at SCRIPT_REVIEW for human review. Visual Planning, Voiceover, Video Editing, QC, Packaging, exact-release approval and publishing remain later stages.

The runtime uses the configured model provider. No provider call occurs during import or construction; calling the pipeline with real agents may incur model API charges. Use fake providers for tests.
