"""Evidence-grounded Trend & Opportunity Analysis agent."""
from __future__ import annotations
from datetime import date, datetime, timezone
from typing import Any
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError

SCORE_DIMENSIONS = ("demand", "freshness", "differentiation", "audience_fit", "narrative_potential", "production_feasibility")
TREND_STATES = {"supported", "mixed", "weak", "not_assessed"}
DECISIONS = {"pursue", "monitor", "re_angle", "reject", "insufficient_evidence"}

class TrendOpportunityAgent:
    """Runs trend analysis over supplied observations; never invents live metrics."""
    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def analyze(self, handoff: dict[str, Any], channel_config: dict[str, Any],
                candidates: list[dict[str, Any]], *,
                trend_evidence: list[dict[str, Any]] | None = None,
                competitor_evidence: list[dict[str, Any]] | None = None,
                audience_feedback: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        if not isinstance(channel_config, dict):
            raise AgentRuntimeError("channel_config must be an object.")
        missing = [f for f in ("niche", "audience", "language")
                   if not isinstance(channel_config.get(f), str) or not channel_config[f].strip()]
        if missing:
            raise AgentRuntimeError("Trend analysis requires channel configuration fields: " + ", ".join(missing))
        if not isinstance(candidates, list) or not candidates:
            raise AgentRuntimeError("At least one Topic Discovery candidate is required.")
        evidence = {
            "trend_evidence": trend_evidence or [],
            "competitor_evidence": competitor_evidence or [],
            "audience_feedback": audience_feedback or [],
        }
        for key, items in evidence.items():
            self._validate_evidence(items, key)
        context = {
            "channel_config": channel_config, "candidates": candidates,
            "evidence": evidence,
            "today_utc": datetime.now(timezone.utc).date().isoformat(),
        }
        result = self.runtime.run("trend-opportunity", handoff, context)
        if result["status"] in {"blocked", "needs_input", "failed"}:
            return result
        structured = result.get("structured_output")
        if not isinstance(structured, dict):
            raise AgentRuntimeError("Trend analysis must include structured_output.")
        self._validate_analysis(structured, candidates, evidence)
        result["structured_output"] = structured
        return result

    @staticmethod
    def _validate_evidence(items: list[dict[str, Any]], field: str) -> None:
        if not isinstance(items, list):
            raise AgentRuntimeError(f"{field} must be an array.")
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                raise AgentRuntimeError(f"Every {field} entry must be an object.")
            for key in ("signal_id", "source_name", "observed_at", "signal_type"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise AgentRuntimeError(f"{field} entries require non-empty {key}.")
            if item["signal_id"] in seen:
                raise AgentRuntimeError(f"{field} signal_id values must be unique.")
            seen.add(item["signal_id"])
            try:
                datetime.fromisoformat(item["observed_at"].replace("Z", "+00:00"))
            except ValueError as exc:
                raise AgentRuntimeError(f"{field} observed_at must be an ISO timestamp.") from exc
            url = item.get("source_url")
            if url is not None and (not isinstance(url, str) or not url.startswith(("https://", "http://"))):
                raise AgentRuntimeError(f"{field} source_url must be HTTP(S) when supplied.")

    @staticmethod
    def _validate_analysis(data: dict[str, Any], candidates: list[dict[str, Any]],
                           evidence: dict[str, list[dict[str, Any]]]) -> None:
        try:
            date.fromisoformat(data.get("checked_at"))
        except (TypeError, ValueError) as exc:
            raise AgentRuntimeError("checked_at must be an ISO date (YYYY-MM-DD).") from exc
        coverage = data.get("evidence_coverage")
        if not isinstance(coverage, dict) or coverage.get("status") not in {"complete", "partial", "none"}:
            raise AgentRuntimeError("evidence_coverage requires status complete, partial, or none.")
        for key in ("gaps", "signals_reviewed"):
            if not isinstance(coverage.get(key), list) or not all(isinstance(x, str) for x in coverage[key]):
                raise AgentRuntimeError(f"evidence_coverage.{key} must be an array of strings.")
        candidate_ids = {c.get("candidate_id") for c in candidates if isinstance(c, dict)}
        assessments = data.get("assessments")
        if not isinstance(assessments, list) or len(assessments) != len(candidate_ids):
            raise AgentRuntimeError("There must be exactly one assessment per candidate.")
        supplied = {item["signal_id"] for group in evidence.values() for item in group}
        demand_signals = {item["signal_id"] for key in ("trend_evidence", "audience_feedback") for item in evidence[key]}
        freshness_signals = {item["signal_id"] for item in evidence["trend_evidence"]}
        seen = set()
        for item in assessments:
            if not isinstance(item, dict):
                raise AgentRuntimeError("Each assessment must be an object.")
            cid = item.get("candidate_id")
            if cid not in candidate_ids or cid in seen:
                raise AgentRuntimeError("Assessment candidate IDs must be unique and match input candidates.")
            seen.add(cid)
            if item.get("trend_status") not in TREND_STATES or item.get("opportunity_status") not in DECISIONS:
                raise AgentRuntimeError("Invalid trend or opportunity status.")
            for key in ("evidence_ids", "counter_signals", "risks", "next_actions"):
                if not isinstance(item.get(key), list) or not all(isinstance(x, str) for x in item[key]):
                    raise AgentRuntimeError(f"Assessment {key} must be an array of strings.")
            if not set(item["evidence_ids"]).issubset(supplied):
                raise AgentRuntimeError("Assessment references evidence IDs that were not supplied.")
            scores = item.get("scores")
            if not isinstance(scores, dict) or set(scores) != set(SCORE_DIMENSIONS):
                raise AgentRuntimeError("Assessment scores must contain exactly six required dimensions.")
            for dim in SCORE_DIMENSIONS:
                score = scores[dim]
                if not isinstance(score, dict) or type(score.get("value")) is not int or not 1 <= score["value"] <= 5:
                    raise AgentRuntimeError(f"Score {dim} must be an integer from 1 to 5.")
                if not isinstance(score.get("rationale"), str) or not score["rationale"].strip():
                    raise AgentRuntimeError(f"Score {dim} requires a rationale.")
                refs = score.get("evidence_ids")
                if not isinstance(refs, list) or not all(isinstance(x, str) for x in refs) or not set(refs).issubset(supplied):
                    raise AgentRuntimeError(f"Score {dim} references invalid evidence IDs.")
                if dim in {"demand", "freshness"} and not supplied and score["value"] > 2:
                    raise AgentRuntimeError(f"Score {dim} cannot exceed 2 without supplied evidence.")
        rec = data.get("recommendation")
        if not isinstance(rec, dict) or rec.get("decision") not in DECISIONS:
            raise AgentRuntimeError("recommendation must include a valid decision.")
        if rec.get("candidate_id") is not None and rec["candidate_id"] not in candidate_ids:
            raise AgentRuntimeError("Recommendation candidate_id must match an input candidate.")
        if not isinstance(rec.get("rationale"), str) or not rec["rationale"].strip():
            raise AgentRuntimeError("Recommendation rationale is required.")
        if not isinstance(data.get("limitations"), list) or not all(isinstance(x, str) for x in data["limitations"]):
            raise AgentRuntimeError("limitations must be an array of strings.")
