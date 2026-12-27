"""Evidence-bound Story Editing agent."""
from __future__ import annotations
from typing import Any
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError

SAFE_VERDICTS = {"supported", "qualified"}


class StoryEditorAgent:
    """Turns one eligible researched candidate into an evidence-mapped story brief."""
    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def edit(self, handoff: dict[str, Any], candidate: dict[str, Any], *, channel_config=None):
        if not isinstance(candidate, dict):
            raise AgentRuntimeError("Story Editor requires one selected candidate.")
        dossier, report = candidate.get("research_dossier"), candidate.get("fact_check_report")
        if not isinstance(dossier, dict) or not isinstance(report, dict):
            raise AgentRuntimeError("Story Editor requires the research dossier and fact-check report.")
        claims, results = dossier.get("claim_candidates"), report.get("claim_results")
        if not isinstance(claims, list) or not claims or not isinstance(results, list):
            raise AgentRuntimeError("Story Editor requires researched claims and fact-check results.")
        expected = {c.get("claim_id"): c.get("claim") for c in claims if isinstance(c, dict)}
        actual = {r.get("claim_id"): r.get("claim_text") for r in results if isinstance(r, dict)}
        if not expected or actual != expected:
            raise AgentRuntimeError("Research and fact-check claim IDs and exact wording must match.")
        verdicts = {r["claim_id"]: r.get("verdict") for r in results}
        unsafe = [cid for cid, verdict in verdicts.items() if verdict not in SAFE_VERDICTS]
        if unsafe:
            raise AgentRuntimeError("Story Editor cannot proceed with claims outside supported/qualified status: " + ", ".join(unsafe))
        context = {"selected_candidate": candidate, "channel_config": channel_config or {},
                   "editorial_rules": {"no_fabricated_dialogue_scenes_motives_or_quotes": True,
                   "every_factual_beat_must_map_to_claim_ids": True,
                   "preserve_qualifications_and_counterevidence": True,
                   "recommendation_must_be_GO_REVISE_or_REJECT": True}}
        result = self.runtime.run("story-editor", handoff, context)
        if result["status"] != "ready":
            return result
        output = result.get("structured_output")
        if not isinstance(output, dict):
            raise AgentRuntimeError("Story Editor must return structured_output.")
        self._validate(output, set(expected), verdicts)
        result["structured_output"] = output
        return result

    @staticmethod
    def _validate(data, claim_ids, verdicts):
        required = ("decision", "editorial_assessment", "story_thesis", "audience_promise",
                    "beat_sheet", "evidence_to_beat_map", "counterarguments",
                    "exclusions_and_qualifications", "emotional_arc", "visual_opportunities",
                    "pacing_risks", "limitations")
        missing = [k for k in required if k not in data]
        if missing: raise AgentRuntimeError("Story Editor output missing: " + ", ".join(missing))
        if data["decision"] not in {"GO", "REVISE", "REJECT"}:
            raise AgentRuntimeError("Story Editor decision must be GO, REVISE or REJECT.")
        for key in ("editorial_assessment", "story_thesis", "audience_promise", "emotional_arc"):
            if not isinstance(data[key], str) or not data[key].strip():
                raise AgentRuntimeError(f"{key} must be a non-empty string.")
        for key in ("counterarguments", "exclusions_and_qualifications", "visual_opportunities", "pacing_risks", "limitations"):
            if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]):
                raise AgentRuntimeError(f"{key} must be an array of strings.")
        beats = data["beat_sheet"]
        if not isinstance(beats, list) or not beats:
            raise AgentRuntimeError("GO requires a non-empty beat_sheet.")
        seen = set()
        for beat in beats:
            if not isinstance(beat, dict): raise AgentRuntimeError("Every beat must be an object.")
            for key in ("beat_id", "purpose", "summary", "claim_ids"):
                if key not in beat: raise AgentRuntimeError(f"Beat requires {key}.")
            bid = beat["beat_id"]
            if not isinstance(bid, str) or not bid.strip() or bid in seen:
                raise AgentRuntimeError("Beat IDs must be non-empty and unique.")
            seen.add(bid)
            if any(not isinstance(beat[k], str) or not beat[k].strip() for k in ("purpose", "summary")):
                raise AgentRuntimeError("Beat purpose and summary must be non-empty.")
            if not isinstance(beat["claim_ids"], list) or not set(beat["claim_ids"]).issubset(claim_ids):
                raise AgentRuntimeError("Beat references a claim outside the fact-checked claim set.")
        mapping = data["evidence_to_beat_map"]
        if not isinstance(mapping, list): raise AgentRuntimeError("evidence_to_beat_map must be an array.")
        for item in mapping:
            if not isinstance(item, dict) or item.get("beat_id") not in seen:
                raise AgentRuntimeError("Evidence map references an unknown beat.")
            if not isinstance(item.get("claim_ids"), list) or not set(item["claim_ids"]).issubset(claim_ids):
                raise AgentRuntimeError("Evidence map references an unknown claim.")
        if data["decision"] == "GO" and not {cid for beat in beats for cid in beat["claim_ids"]}:
            raise AgentRuntimeError("A GO story must map at least one beat to fact-checked claims.")
        if data["decision"] == "GO" and any(v not in SAFE_VERDICTS for v in verdicts.values()):
            raise AgentRuntimeError("A GO story cannot contain unresolved fact-check verdicts.")
