"""Claim-traceable Scriptwriting agent."""
from __future__ import annotations
from typing import Any
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError


class ScriptwritingAgent:
    """Writes narration while preserving claim IDs and editorial caveats."""
    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def write(self, handoff: dict[str, Any], editorial_brief: dict[str, Any],
              candidate: dict[str, Any], *, channel_config=None):
        if not isinstance(editorial_brief, dict) or editorial_brief.get("decision") != "GO":
            raise AgentRuntimeError("Scriptwriting requires a GO decision from Story Editing.")
        dossier, report = candidate.get("research_dossier", {}), candidate.get("fact_check_report", {})
        claim_map = {c["claim_id"]: c["claim"] for c in dossier.get("claim_candidates", [])}
        fact_results = {r["claim_id"]: r for r in report.get("claim_results", [])}
        if not claim_map or set(claim_map) != set(fact_results):
            raise AgentRuntimeError("Scriptwriting requires complete fact-check coverage of the research claims.")
        allowed = {cid for cid, item in fact_results.items() if item.get("verdict") in {"supported", "qualified"}}
        context = {"editorial_brief": editorial_brief, "selected_candidate": candidate,
                   "channel_config": channel_config or {},
                   "verified_claim_ledger": [{"claim_id": cid, "exact_claim": claim_map[cid],
                     "verdict": fact_results[cid].get("verdict"), "safe_wording": fact_results[cid].get("safe_wording"),
                     "recommended_action": fact_results[cid].get("recommended_action")} for cid in sorted(allowed)],
                   "script_rules": {"every_material_factual_scene_must_include_claim_ids": True,
                     "claim_ids_must_be_from_verified_claim_ledger": True,
                     "qualified_claims_must_keep_qualification": True,
                     "no_invented_dialogue_thoughts_scenes_or_quotes": True, "write_for_speech_not_essay": True}}
        result = self.runtime.run("story-scriptwriting", handoff, context)
        if result["status"] != "ready": return result
        output = result.get("structured_output")
        if not isinstance(output, dict): raise AgentRuntimeError("Scriptwriting must return structured_output.")
        self._validate(output, allowed, channel_config or {})
        result["structured_output"] = output
        return result

    @staticmethod
    def _validate(data, allowed, channel):
        required = ("working_title", "title_alternatives", "format", "audience_promise", "hook",
                    "scenes", "pronunciation_notes", "ending_payoff", "source_and_caveat_appendix",
                    "estimated_duration_seconds", "evaluation", "limitations")
        missing = [k for k in required if k not in data]
        if missing: raise AgentRuntimeError("Script output missing: " + ", ".join(missing))
        for key in ("working_title", "format", "audience_promise", "hook", "ending_payoff"):
            if not isinstance(data[key], str) or not data[key].strip(): raise AgentRuntimeError(f"{key} must be a non-empty string.")
        for key in ("title_alternatives", "pronunciation_notes", "source_and_caveat_appendix", "limitations"):
            if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]):
                raise AgentRuntimeError(f"{key} must be an array of strings.")
        scenes = data["scenes"]
        if not isinstance(scenes, list) or not scenes: raise AgentRuntimeError("Script must contain at least one scene.")
        seen, words = set(), 0
        for scene in scenes:
            if not isinstance(scene, dict): raise AgentRuntimeError("Each script scene must be an object.")
            for key in ("scene_id", "purpose", "narration", "factual_content", "claim_ids"):
                if key not in scene: raise AgentRuntimeError(f"Script scene requires {key}.")
            sid = scene["scene_id"]
            if not isinstance(sid, str) or not sid.strip() or sid in seen: raise AgentRuntimeError("Scene IDs must be non-empty and unique.")
            seen.add(sid)
            if not isinstance(scene["purpose"], str) or not scene["purpose"].strip(): raise AgentRuntimeError("Scene purpose must be non-empty.")
            if not isinstance(scene["narration"], str) or not scene["narration"].strip(): raise AgentRuntimeError("Scene narration must be non-empty.")
            if type(scene["factual_content"]) is not bool: raise AgentRuntimeError("factual_content must be boolean.")
            refs = scene["claim_ids"]
            if not isinstance(refs, list) or not set(refs).issubset(allowed): raise AgentRuntimeError("Script scene references a claim not cleared by Fact Checking.")
            if scene["factual_content"] and not refs: raise AgentRuntimeError("Every factual scene must cite at least one fact-checked claim ID.")
            words += len(scene["narration"].split())
        duration = data["estimated_duration_seconds"]
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration <= 0:
            raise AgentRuntimeError("estimated_duration_seconds must be a positive number.")
        if words == 0: raise AgentRuntimeError("Script narration is empty.")
        dims = {"truthfulness", "hook_clarity", "narrative_coherence", "emotional_relevance",
                "natural_speech", "pacing", "originality", "payoff", "comprehension"}
        evaluation = data["evaluation"]
        if not isinstance(evaluation, dict) or set(evaluation) != dims:
            raise AgentRuntimeError("Script evaluation must score all nine required dimensions.")
        for name, item in evaluation.items():
            if not isinstance(item, dict) or type(item.get("score")) is not int or not 1 <= item["score"] <= 5:
                raise AgentRuntimeError(f"Evaluation {name} must have an integer score from 1 to 5.")
            if not isinstance(item.get("rationale"), str) or not item["rationale"].strip():
                raise AgentRuntimeError(f"Evaluation {name} requires a rationale.")
        target = channel.get("target_duration_seconds")
        if target is not None:
            if isinstance(target, bool) or not isinstance(target, (int, float)) or target <= 0:
                raise AgentRuntimeError("Configured target_duration_seconds must be positive.")
            if not target * 0.5 <= duration <= target * 1.5:
                raise AgentRuntimeError("Estimated script duration is far outside the configured target; revise before review.")
