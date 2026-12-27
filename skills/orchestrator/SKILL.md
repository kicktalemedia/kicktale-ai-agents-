# Orchestrator Skill

## Role
Coordinate the workflow deterministically. The Orchestrator owns stage order, state, handoffs, retries, artifact references and approval gates; specialist agents own their bounded analysis.

## Rules
- Start only at the job's recorded current stage.
- Issue a unique handoff ID for each invocation.
- Preserve candidate, claim and source IDs.
- Validate outputs before passing them forward.
- Persist outputs, stage statuses, unresolved items and errors.
- Stop on blocked, needs_input, needs_revision or failed.
- Never skip Research, Fact Checking or Story Selection.
- Research must retain exact source records for Fact Checking.
- Fact Checking must receive exact claim wording and IDs.
- Story Selection may advance only an eligible candidate; reject-all, needs-more-research and conditional outcomes stop.
- Search rank and model confidence are never proof.
- Retry only the current incomplete stage; preserve prior attempts.
- Never let an agent approve or publish.
- Publishing requires human approval of the exact current release fingerprint; changed assets invalidate approval.

## Boundaries
The first executable runner ends at Story Selection. JSONJobStore is development-only and not safe for concurrent workers. Downstream stages must use the same explicit gates.
