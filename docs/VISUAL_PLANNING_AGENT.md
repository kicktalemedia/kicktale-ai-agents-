# Visual Planning Agent and reviewed-script handoff

The Visual Planning Agent turns a human-reviewed script into a scene-by-scene storyboard and asset manifest. It creates plans and prompts only; it does not generate images, search/download footage, validate licenses or render video.

## Gate and invocation
The main pipeline still stops at `SCRIPT_REVIEW`. A human must review the script and mark that stage `ready` through the Orchestrator. This moves the job to `VISUAL_PLAN`. Only then may `EarlyPipelineRunner.run_visual_planning(job_id)` run.

The selected research/fact-check candidate is persisted with pipeline outputs. An optional `approved_script` argument can provide the human-edited approved script; scene IDs and claim IDs remain validated against the evidence ledger.

## Validation
- Exactly one storyboard entry per approved script scene, in the same order.
- Approved narration and scene claim IDs are preserved exactly.
- Claim references must exist in Fact Checking and be supported or qualified.
- Asset IDs are unique; every storyboard reference exists in the manifest.
- AI-generated assets require prompts and are never assumed rights-cleared.
- External media cannot be marked rights-verified without a real source URL.
- Unknown rights, visual risks and unresolved asset needs remain explicit.

After a successful plan the workflow advances to `VOICEOVER`; audio generation is not performed here.
