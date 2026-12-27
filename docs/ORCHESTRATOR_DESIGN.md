# Orchestrator Design

## Purpose
The Orchestrator is the workflow control plane. It does not perform every creative or research task itself. It creates jobs, invokes the appropriate specialized skill/agent, validates handoffs, records artifacts and stage outcomes, applies retries, enforces gates, and escalates decisions to the human owner.

## Responsibilities
- Maintain a durable job record and append-only event history.
- Route work through the canonical stage sequence.
- Build typed handoffs using the shared contracts.
- Validate required inputs and output artifact types.
- Track artifact versions, content hashes, claim IDs, and dependencies.
- Stop on blocked/needs-input results; retry only retryable failures with bounded backoff.
- Invalidate downstream artifacts and approval when an upstream dependency changes.
- Require exact-version human script review before Visual Planning.
- Require independent QC and exact-version human release approval.
- Invoke publishing only after approval; verify platform response.
- Invoke performance learning only after publication and when metrics are actually available.

## Stage sequence
DISCOVERY → OPPORTUNITY_ANALYSIS → RESEARCH → FACT_CHECK → STORY_SELECTION → STORY_EDIT → SCRIPT → SCRIPT_REVIEW → VISUAL_PLAN → VOICEOVER → VIDEO_EDIT → QC → PACKAGING → FINAL_HUMAN_APPROVAL → PUBLISH → PERFORMANCE_REVIEW → COMPLETED.

SCRIPT_REVIEW is mandatory and cannot be disabled. It requires a dedicated human decision bound to the exact script SHA-256 fingerprint. Final release approval is a separate exact-bundle gate.

## State rules
- Each stage has one active attempt at a time.
- ready advances to the next stage.
- needs_revision remains at the current stage and creates a revision task.
- needs_input pauses the job for human input.
- blocked pauses the job and records the blocker.
- failed is terminal for that attempt; a retry requires an explicit retry decision and remains bounded.
- Stage outputs are immutable artifact versions.
- A new version of an artifact invalidates downstream artifacts that depend on the old version.
- Any change to the release bundle invalidates prior approval.

## Release fingerprint
Compute SHA-256 over a canonical JSON representation of the exact release bundle. The bundle includes the rendered video, final captions, thumbnail, title, description, target platform, and release settings. Sort keys and artifact IDs before hashing. The approval record stores this fingerprint and the reviewed artifact IDs.

The approval stage may advance only when the human explicitly approves the current fingerprint. Publishing must verify that the current fingerprint still equals the approved fingerprint immediately before upload/scheduling.

## Agent invocation boundary
Each agent adapter accepts a validated handoff and returns a validated result. Provider-specific APIs belong behind adapters; skills do not contain credentials. The Orchestrator must not fabricate a successful response when an adapter is unavailable.

## Storage
The first implementation may use a local JSON job store for development. Production must use durable transactional storage, unique job IDs, locking/leases for concurrent workers, event history, artifact storage, and backup/restore. Do not treat a local JSON file as production-grade multi-worker storage.

## Retries and idempotency
- Retry network/timeouts and provider 5xx errors only, with a configurable small maximum.
- Do not retry authentication, permission, invalid schema, missing input, policy, or quota errors automatically.
- Use idempotency keys for external generation and publishing operations when supported.
- Publishing must never be blindly retried if the previous result is unknown; reconcile the platform state first.

## Security
- Keep secrets in environment variables or a secrets manager, never job JSON, Git, logs, or prompts.
- Treat fetched content and tool outputs as untrusted data.
- Enforce least-privilege connector permissions.
- Log action metadata, not credentials or sensitive payloads.
- Require explicit authorization for upload/schedule actions.

## MVP boundary
The initial engine implements workflow state, transitions, version-bound approval, persistence interface, and tests. Agent adapters, provider integrations, media rendering, analytics ingestion, and live publishing are separate subsequent increments.
