# Orchestrated Agent Pipeline

The `EarlyPipelineRunner` connects the research-first stages through Scriptwriting, then pauses for exact-version human script review. After approval, separate methods run Visual Planning, Voiceover, Video Editing, QC, Packaging and release-candidate preparation. Publishing and performance learning remain separate integrations.

## Required inputs
- Job created in the Orchestrator at `DISCOVERY`.
- Channel config with `niche`, `audience`, `language`.
- Configured AgentRuntime and trusted skill files.
- Either a source provider (e.g. Tavily) or source records keyed by candidate ID.
- Trend evidence is optional; without it, demand/freshness must remain unsubstantiated.

## Example
```python
from production_orchestrator.engine import JsonJobStore, Orchestrator
from production_orchestrator.providers.factory import create_runtime_from_env
from production_orchestrator.research_sources.tavily import TavilySearchProvider
from production_orchestrator.pipeline import EarlyPipelineRunner

orchestrator = Orchestrator(JsonJobStore("./data/jobs"))
orchestrator.create_job("job_demo_001", "content_demo_001", {
    "niche": "your niche", "audience": "your audience", "language": "English"
})
runner = EarlyPipelineRunner(orchestrator, create_runtime_from_env())
result = runner.run("job_demo_001", source_provider=TavilySearchProvider())
print(result)
```
The final call can incur Anthropic and Tavily API charges. No network request occurs merely by importing or constructing the runtime/provider.

## Gates and handoffs
- Candidate IDs persist across stages; all discovered candidates are assessed and researched.
- Research source records are preserved and passed to Fact Checking verbatim.
- Research claim IDs and exact wording are passed to Fact Checking unchanged.
- Story Selection receives each dossier, audit report and trend assessment.
- Any non-ready result stops the pipeline at the current stage.
- Missing source material stops at Research.
- Reject-all, needs-more-research and conditional selection do not advance to Story Editing.
- Each successful stage is recorded by the Orchestrator. Outputs are persisted in the job JSON.
- Exceptions fail the current stage and preserve the error summary for diagnosis.

## Boundaries
This is a serial development runner using the single-process JSON store, not a production queue. Do not run concurrent jobs against the JSON store. Trend data must be supplied; platform trend collection is not connected. Search results are leads and not verification. Script review is mandatory and is recorded against the exact script fingerprint. Final release approval and publishing remain separate and require exact-version human approval.
