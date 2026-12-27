"""Evidence-gated Story Selection agent.

The model may compare editorial strengths, but Python enforces evidence and
fact-check gates before a candidate can be selected.
"""
from __future__ import annotations

from typing import Any

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError

SCORE_DIMENSIONS = {
    "evidence_strength", "originality", "narrative_potential",
    "freshness", "production_feasibility", "visual_potential",
}
OPTIONAL_SCORE_DIMENSIONS = {"audience_fit"}
BLOCKING_VERDICTS = {"false", "disputed"}
VALID_DECISIONS = {"select", "reject_all", "needs_more_research"}
VALID_STATUSES = {"eligible", "conditional", "rejected", "needs_research"}


class StorySelectionAgent:
    """Selects the strongest supportable story, or declines to select one."""

    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def select(
        self,
        handoff: dict[str, Any],
        candidates: list[dict[str, Any]],
        *,
        channel_config: dict[str, Any] | None = None,
        editorial_constraints: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(candidates, list) or not candidates:
            raise AgentRuntimeError("At least one story candidate is required.")
        if not isinstance(channel_config or {}, dict):
            raise AgentRuntimeError("channel_config must be an object.")
        if not isinstance(editorial_constraints or {}, dict):
            raise AgentRuntimeError("editorial_constraints must be an object.")

        self._validate_candidates(candidates)
        context = {
            "candidates": candidates,
            "channel_config": channel_config or {},
            "editorial_constraints": editorial_constraints or {},
            "selection_policy": {
                "evidence_and_fact_check_are_hard_gates": True,
                "allow_reject_all": True,
                "allow_needs_more_research": True,
                "do_not_assume_unconfigured_audience_or_niche": True,
                "scores_are_editorial_judgements_not_measured_facts": True,
            },
        }
        result = self.runtime.run("story-selection", handoff, context)
        if result["status"] in {"blocked", "needs_input", "failed"}:
            return result
        report = result.get("structured_output")
        if not isinstance(report, dict):
            raise AgentRuntimeError("Story Selection must include structured_output.")
        self._validate_selection(report, candidates, channel_config or {})
        result["structured_output"] = report
        return result

    @staticmethod
    def _validate_candidates(candidates: list[dict[str, Any]]) -> None:
        seen: set[str] = set()
        for candidate in candidates:
            if not isinstance(candidate, dict):
                raise AgentRuntimeError("Every candidate must be an object.")
            for field in ("candidate_id", "topic", "angle", "research_dossier", "fact_check_report"):
                if field not in candidate:
                    raise AgentRuntimeError(f"Candidate requires {field}.")
            for field in ("candidate_id", "topic", "angle"):
                if not isinstance(candidate[field], str) or not candidate[field].strip():
                    raise AgentRuntimeError(f"Candidate {field} must be a non-empty string.")
            cid = candidate["candidate_id"]
            if cid in seen:
                raise AgentRuntimeError("Candidate IDs must be unique.")
            seen.add(cid)
            dossier = candidate["research_dossier"]
            report = candidate["fact_check_report"]
            if not isinstance(dossier, dict) or not isinstance(report, dict):
                raise AgentRuntimeError("Each candidate requires a research dossier and fact-check report.")
            sources = dossier.get("source_register")
            claims = dossier.get("claim_candidates")
            results = report.get("claim_results")
            if not isinstance(sources, list) or not sources:
                raise AgentRuntimeError(f"Candidate {cid} has no source register; more research is required.")
            source_ids: set[str] = set()
            for source in sources:
                if not isinstance(source, dict) or not isinstance(source.get("source_id"), str):
                    raise AgentRuntimeError(f"Candidate {cid} has an invalid source register.")
                if source["source_id"] in source_ids:
                    raise AgentRuntimeError(f"Candidate {cid} has duplicate source IDs.")
                source_ids.add(source["source_id"])
            if not isinstance(claims, list) or not claims:
                raise AgentRuntimeError(f"Candidate {cid} has no researched claims to fact-check.")
            if not isinstance(results, list):
                raise AgentRuntimeError(f"Candidate {cid} has no valid fact-check claim results.")
            expected: dict[str, str] = {}
            for claim in claims:
                if not isinstance(claim, dict) or not isinstance(claim.get("claim_id"), str) or not isinstance(claim.get("claim"), str):
                    raise AgentRuntimeError(f"Candidate {cid} has an invalid research claim.")
                if claim["claim_id"] in expected:
                    raise AgentRuntimeError(f"Candidate {cid} has duplicate research claim IDs.")
                expected[claim["claim_id"]] = claim["claim"]
            actual: dict[str, str] = {}
            for item in results:
                if not isinstance(item, dict) or not isinstance(item.get("claim_id"), str):
                    raise AgentRuntimeError(f"Candidate {cid} has an invalid fact-check result.")
                if item["claim_id"] in actual:
                    raise AgentRuntimeError(f"Candidate {cid} has duplicate fact-check results.")
                actual[item["claim_id"]] = item.get("claim_text")
                for key in ("supporting_source_ids", "contradicting_source_ids"):
                    refs = item.get(key, [])
                    if not isinstance(refs, list) or not set(refs).issubset(source_ids):
                        raise AgentRuntimeError(f"Candidate {cid} fact-check references a source not in its dossier.")
            if actual != expected:
                raise AgentRuntimeError(f"Candidate {cid} fact-check results must exactly cover the researched claims and wording.")
            if report.get("audit_scope") is None or not isinstance(report.get("blockers"), list):
                raise AgentRuntimeError(f"Candidate {cid} fact-check report is missing scope or blockers.")

    @staticmethod
    def _candidate_gate(candidate: dict[str, Any]) -> tuple[str, list[str]]:
        report = candidate["fact_check_report"]
        reasons: list[str] = []
        blockers = report.get("blockers", [])
        if blockers:
            reasons.extend(str(x) for x in blockers)
        for claim in report["claim_results"]:
            verdict = claim.get("verdict")
            severity = claim.get("severity")
            action = claim.get("recommended_action")
            if verdict in BLOCKING_VERDICTS:
                reasons.append(f"{claim['claim_id']} has {verdict} verdict.")
            if verdict in {"unsupported", "unverifiable", "not_checked"} and severity in {"critical", "major"}:
                reasons.append(f"{claim['claim_id']} is {verdict} at {severity} severity.")
            if severity in {"critical", "major"} and action in {"remove", "replace", "escalate", "pending"}:
                reasons.append(f"{claim['claim_id']} requires unresolved {action} action.")
        if reasons:
            return "rejected", reasons
        if any(
            claim.get("verdict") in {"unsupported", "unverifiable", "not_checked", "qualified"}
            for claim in report["claim_results"]
        ):
            return "conditional", ["Some claims require qualification or further evidence."]
        return "eligible", []

    @classmethod
    def _validate_selection(
        cls, data: dict[str, Any], candidates: list[dict[str, Any]], channel_config: dict[str, Any]
    ) -> None:
        for field in ("decision", "selected_candidate_id", "assessments", "selection_rationale", "decision_reasons", "limitations"):
            if field not in data:
                raise AgentRuntimeError(f"Story selection report requires {field}.")
        if data["decision"] not in VALID_DECISIONS:
            raise AgentRuntimeError("Story selection decision is invalid.")
        if not isinstance(data["selection_rationale"], str) or not data["selection_rationale"].strip():
            raise AgentRuntimeError("selection_rationale must be non-empty.")
        for field in ("decision_reasons", "limitations"):
            if not isinstance(data[field], list) or not all(isinstance(x, str) for x in data[field]):
                raise AgentRuntimeError(f"{field} must be an array of strings.")
        ids = {c["candidate_id"] for c in candidates}
        assessments = data["assessments"]
        if not isinstance(assessments, list) or len(assessments) != len(candidates):
            raise AgentRuntimeError("There must be exactly one assessment for every candidate.")
        by_id = {c["candidate_id"]: c for c in candidates}
        seen: set[str] = set()
        allowed_score_dims = SCORE_DIMENSIONS | (OPTIONAL_SCORE_DIMENSIONS if channel_config.get("audience") else set())
        for item in assessments:
            if not isinstance(item, dict):
                raise AgentRuntimeError("Each assessment must be an object.")
            cid = item.get("candidate_id")
            if cid not in ids or cid in seen:
                raise AgentRuntimeError("Assessment IDs must uniquely match input candidates.")
            seen.add(cid)
            if item.get("eligibility") not in VALID_STATUSES:
                raise AgentRuntimeError("Assessment eligibility is invalid.")
            gate, gate_reasons = cls._candidate_gate(by_id[cid])
            if gate == "rejected" and item["eligibility"] in {"eligible", "conditional"}:
                raise AgentRuntimeError(f"Candidate {cid} cannot pass the fact-check gate: {'; '.join(gate_reasons)}")
            if gate == "conditional" and item["eligibility"] == "eligible":
                raise AgentRuntimeError(f"Candidate {cid} cannot be marked eligible while claims need qualification.")
            for field in ("strengths", "weaknesses", "risks", "required_actions", "evidence_source_ids"):
                if not isinstance(item.get(field), list) or not all(isinstance(x, str) for x in item[field]):
                    raise AgentRuntimeError(f"Assessment {field} must be an array of strings.")
            source_ids = {s["source_id"] for s in by_id[cid]["research_dossier"]["source_register"]}
            if not set(item["evidence_source_ids"]).issubset(source_ids):
                raise AgentRuntimeError("Assessment may reference only sources in that candidate's dossier.")
            scores = item.get("scores")
            if not isinstance(scores, dict) or set(scores) != allowed_score_dims:
                raise AgentRuntimeError("Assessment scores do not match configured scoring dimensions.")
            for dim, score in scores.items():
                if not isinstance(score, dict) or type(score.get("value")) is not int or not 1 <= score["value"] <= 5:
                    raise AgentRuntimeError(f"Score {dim} must be an integer from 1 to 5.")
                if not isinstance(score.get("rationale"), str) or not score["rationale"].strip():
                    raise AgentRuntimeError(f"Score {dim} requires a rationale.")
        selected = data["selected_candidate_id"]
        if data["decision"] == "select":
            if selected not in ids:
                raise AgentRuntimeError("A select decision must name an input candidate.")
            chosen = next(x for x in assessments if x["candidate_id"] == selected)
            if chosen["eligibility"] not in {"eligible", "conditional"}:
                raise AgentRuntimeError("A rejected or research-incomplete candidate cannot be selected.")
            if chosen["eligibility"] == "conditional" and not chosen["required_actions"]:
                raise AgentRuntimeError("Conditional selection must include required actions.")
        elif selected is not None:
            raise AgentRuntimeError("reject_all and needs_more_research decisions must not select a candidate.")
        if data["decision"] == "reject_all" and any(x["eligibility"] in {"eligible", "conditional"} for x in assessments):
            raise AgentRuntimeError("reject_all is invalid while a candidate remains selectable.")
        if data["decision"] == "needs_more_research" and not any(x["eligibility"] == "needs_research" for x in assessments):
            raise AgentRuntimeError("needs_more_research requires at least one research-incomplete assessment.")
