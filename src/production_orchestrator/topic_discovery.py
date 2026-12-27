"""Validated Topic Discovery agent built on the shared AgentRuntime."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError

SCORE_DIMENSIONS = (
    "curiosity", "distinctiveness", "evidence_availability",
    "narrative_potential", "visual_potential", "audience_fit", "feasibility",
)
VALID_TREND_STATES = {"complete", "pending", "not_applicable"}


class TopicDiscoveryAgent:
    """Runs the topic-discovery skill and validates its structured shortlist."""

    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def discover(
        self,
        handoff: dict[str, Any],
        channel_config: dict[str, Any],
        *,
        recent_topics: list[str] | None = None,
        performance_learnings: dict[str, Any] | None = None,
        research_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(channel_config, dict):
            raise AgentRuntimeError("channel_config must be an object.")
        missing = [
            field for field in ("niche", "audience", "language")
            if not isinstance(channel_config.get(field), str) or not channel_config[field].strip()
        ]
        if missing:
            raise AgentRuntimeError(
                "Topic discovery requires channel configuration fields: " + ", ".join(missing)
            )
        context = {
            "channel_config": channel_config,
            "recent_topics": recent_topics or [],
            "performance_learnings": performance_learnings or {},
            "research_context": research_context or {},
            "today_utc": datetime.now(timezone.utc).date().isoformat(),
        }
        result = self.runtime.run("topic-discovery", handoff, context)
        if result["status"] in {"blocked", "needs_input", "failed"}:
            return result
        structured = result.get("structured_output")
        if not isinstance(structured, dict):
            raise AgentRuntimeError("Topic Discovery result must include structured_output.")
        self._validate_shortlist(structured)
        result["structured_output"] = structured
        return result

    @staticmethod
    def _validate_shortlist(data: dict[str, Any]) -> None:
        try:
            date.fromisoformat(data.get("checked_at"))
        except (TypeError, ValueError) as exc:
            raise AgentRuntimeError("checked_at must be an ISO date (YYYY-MM-DD).") from exc

        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not 3 <= len(candidates) <= 5:
            raise AgentRuntimeError("Topic Discovery must return between 3 and 5 candidates.")

        ids: set[str] = set()
        for candidate in candidates:
            if not isinstance(candidate, dict):
                raise AgentRuntimeError("Every candidate must be an object.")
            for field in ("candidate_id", "topic", "angle", "audience_promise", "hook_concept"):
                if not isinstance(candidate.get(field), str) or not candidate[field].strip():
                    raise AgentRuntimeError(f"Candidate field {field} must be a non-empty string.")
            if candidate["candidate_id"] in ids:
                raise AgentRuntimeError("Candidate IDs must be unique.")
            ids.add(candidate["candidate_id"])

            for field in (
                "demand_signals", "evidence_leads", "counterpoints",
                "visual_opportunities", "format_fit", "risk_notes",
            ):
                if not isinstance(candidate.get(field), list) or not all(
                    isinstance(item, str) for item in candidate[field]
                ):
                    raise AgentRuntimeError(f"Candidate field {field} must be an array of strings.")

            scores = candidate.get("scores")
            if not isinstance(scores, dict) or set(scores) != set(SCORE_DIMENSIONS):
                raise AgentRuntimeError("Candidate scores must contain exactly the seven required dimensions.")
            for dimension in SCORE_DIMENSIONS:
                score = scores[dimension]
                if (
                    not isinstance(score, dict)
                    or type(score.get("value")) is not int
                    or not 1 <= score["value"] <= 5
                ):
                    raise AgentRuntimeError(f"Score {dimension} must have an integer value from 1 to 5.")
                if not isinstance(score.get("rationale"), str) or not score["rationale"].strip():
                    raise AgentRuntimeError(f"Score {dimension} requires a rationale.")

        recommended = data.get("recommended_candidate_id")
        if recommended is not None and recommended not in ids:
            raise AgentRuntimeError("recommended_candidate_id must reference a returned candidate.")
        if data.get("trend_validation") not in VALID_TREND_STATES:
            raise AgentRuntimeError("trend_validation must be complete, pending, or not_applicable.")
