# Shared Data Contracts

These versioned JSON contracts are the canonical interfaces between agents. Agents exchange artifact references and structured metadata rather than relying on chat history alone.

## Contract files
- schemas/job.schema.json — durable workflow state and configuration snapshot.
- schemas/artifact.schema.json — versioned artifact metadata and provenance.
- schemas/claim.schema.json — atomic factual claims and audit status.
- schemas/source.schema.json — source provenance and evidence location.
- schemas/handoff.schema.json — typed agent-to-agent request/response envelope.
- schemas/approval.schema.json — human approval tied to an exact release fingerprint.
- schemas/topic_discovery.schema.json — structured 3–5 candidate shortlist and seven-dimension editorial scorecard.
- schemas/trend_opportunity.schema.json — evidence-linked trend assessments, opportunity decisions, and limitations.

## Rules
1. Use ISO 8601 UTC timestamps.
2. Give every job, artifact, claim, source, and handoff a stable ID.
3. Artifact versions are immutable. A changed file creates a new artifact version.
4. Store content outside the job record; the record holds artifact IDs, hashes, MIME types, and locations.
5. Keep claim-to-source links through script lines, captions, graphics, and final render timestamps where possible.
6. Confidence describes strength of an audit, not the probability a claim is true.
7. Human approval applies only to the exact release fingerprint. Any change to the video, captions, thumbnail, title, description, or platform invalidates it.
8. Never put API keys, passwords, OAuth tokens, or private credentials in these records.
9. Validate every handoff against its schema before invoking the receiving agent.
10. Unknown fields should be preserved where practical for forward compatibility, but required fields and enums must be enforced.

## Artifact type vocabulary
Suggested types: topic_brief, opportunity_report, research_dossier, source_register, claim_ledger, fact_check_report, story_brief, script, visual_plan, asset_manifest, voiceover, edit_project, captions, rendered_video, qc_report, publishing_package, approval_record, performance_report.

## Status vocabulary
- ready: output is complete enough for the next stage.
- needs_revision: output exists but needs changes.
- blocked: a critical dependency, policy, evidence, rights, or tool issue prevents progress.
- needs_input: a decision or missing user-provided input is required.

Do not translate a blocked status into ready merely to keep automation moving.
