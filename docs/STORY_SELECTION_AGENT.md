# Story Selection Agent

## Purpose
Story Selection compares completed research and fact-check packages and chooses one story only when the evidence and editorial case justify it. It may reject all candidates or request more research.

## Inputs
Each candidate contains:
- candidate_id, topic and angle
- research_dossier.source_register and research_dossier.claim_candidates
- fact_check_report.audit_scope, blockers and claim_results
- optional trend/audience/production context

The Python boundary validates unique candidate and source IDs, exact claim ID/text coverage between Research and Fact Checking, and that every fact-check source reference belongs to that candidate's dossier.

## Evidence gates
A candidate is rejected by the current gate if the fact-check report has blockers, any claim is false or disputed, or a critical/major claim is unsupported, unverifiable or not checked, or has an unresolved remove/replace/escalate/pending action. Qualified or non-critical unresolved claims make the candidate conditional. The agent cannot override these rules through persuasive prose or a high score.

## Editorial comparison
The skill asks the model to assess evidence strength, originality, narrative potential, freshness, production feasibility and visual potential. Audience fit is scored only if an audience is configured. Every 1–5 score needs a rationale; scores are not converted into a misleading aggregate or prediction.

## Outcomes
- select: one eligible or conditional candidate, with rationale and any mandatory actions
- reject_all: no candidate is currently suitable
- needs_more_research: missing evidence/review prevents a defensible decision

A conditional choice is not a green light for a script to repeat unresolved claims. Downstream Story Editing receives constraints and must preserve fact-check qualifications. Script and final-render claims still need appropriate review.

## Limitations
The agent compares only the dossiers and context supplied to it. It does not independently browse, verify external sources, measure demand, inspect rights, contact people or determine legal safety. The model's comparative scores are editorial judgements. Human editorial review remains necessary.
