"""Evidence- and rights-aware Visual Planning agent."""
from __future__ import annotations
from typing import Any
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError

VISUAL_TYPES = {"archival", "licensed_stock", "ai_generated", "original_graphic", "map", "chart", "typography", "user_supplied"}
RIGHTS = {"not_applicable", "verified", "permission_required", "unknown", "restricted"}

class VisualPlanningAgent:
    """Builds a storyboard and asset manifest; does not generate or download media."""
    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def plan(self, handoff: dict[str, Any], script: dict[str, Any], candidate: dict[str, Any], *, channel_config=None):
        if not isinstance(script, dict) or not isinstance(script.get("scenes"), list) or not script["scenes"]:
            raise AgentRuntimeError("Visual Planning requires the reviewed script and its scenes.")
        if not isinstance(candidate, dict):
            raise AgentRuntimeError("Visual Planning requires the selected research candidate.")
        claims = candidate.get("research_dossier", {}).get("claim_candidates", [])
        results = candidate.get("fact_check_report", {}).get("claim_results", [])
        claim_map = {c.get("claim_id"): c.get("claim") for c in claims if isinstance(c, dict)}
        verdicts = {r.get("claim_id"): r.get("verdict") for r in results if isinstance(r, dict)}
        if not claim_map or set(claim_map) != set(verdicts):
            raise AgentRuntimeError("Visual Planning requires complete fact-check coverage.")
        allowed = {cid for cid, verdict in verdicts.items() if verdict in {"supported", "qualified"}}
        for scene in script["scenes"]:
            refs = scene.get("claim_ids", [])
            if not isinstance(refs, list) or not set(refs).issubset(allowed):
                raise AgentRuntimeError("Reviewed script contains a claim not cleared by Fact Checking.")
            if scene.get("factual_content") and not refs:
                raise AgentRuntimeError("Factual script scenes must retain claim references.")
        context = {
            "reviewed_script": script, "selected_candidate": candidate, "channel_config": channel_config or {},
            "fact_checked_claim_ledger": [{"claim_id": cid, "exact_claim": claim_map[cid], "verdict": verdicts[cid]} for cid in sorted(allowed)],
            "visual_planning_rules": {
                "narrator_first": True,
                "one_consistent_narrator_voice_for_the_entire_story": True,
                "visuals_illustrate_the_narration_not_replace_it": True,
                "no_character_dialogue_or_separate_character_voice_by_default": True,
                "do_not_create_character_casts_or_character_sheets_unless_explicitly_required_by_the_story": True,
                "show_people_only_when_the_narration_or_story_requires_them": True,
                "one_storyboard_scene_per_script_scene_in_same_order": True,
                "preserve_script_narration_exactly": True,
                "every_factual_visual_must_reference_script_claim_ids": True,
                "never_present_ai_reconstruction_as_authentic_archival": True,
                "never_invent_asset_urls_creators_or_license_evidence": True,
                "unknown_rights_must_be_flagged_not_assumed_cleared": True,
                "include_generation_prompts_for_ai_assets": True}}
        result = self.runtime.run("visual-planning", handoff, context)
        if result["status"] != "ready":
            return result
        output = result.get("structured_output")
        if not isinstance(output, dict):
            raise AgentRuntimeError("Visual Planning must return structured_output.")
        self._validate(output, script, allowed)
        result["structured_output"] = output
        return result

    @staticmethod
    def _validate(data, script, allowed_claims):
        required = ("visual_style", "aspect_ratio", "storyboard", "asset_manifest", "continuity_notes", "unresolved_asset_needs", "visual_risk_notes")
        missing = [k for k in required if k not in data]
        if missing: raise AgentRuntimeError("Visual plan missing: " + ", ".join(missing))
        for key in ("visual_style", "aspect_ratio"):
            if not isinstance(data[key], str) or not data[key].strip(): raise AgentRuntimeError(f"{key} must be a non-empty string.")
        for key in ("continuity_notes", "unresolved_asset_needs", "visual_risk_notes"):
            if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]): raise AgentRuntimeError(f"{key} must be an array of strings.")
        shots, assets = data["storyboard"], data["asset_manifest"]
        if not isinstance(shots, list) or not isinstance(assets, list): raise AgentRuntimeError("storyboard and asset_manifest must be arrays.")
        scenes = script["scenes"]
        if len(shots) != len(scenes): raise AgentRuntimeError("Visual storyboard must contain exactly one entry per script scene.")
        asset_ids = set()
        for asset in assets:
            if not isinstance(asset, dict): raise AgentRuntimeError("Every asset manifest entry must be an object.")
            keys = ("asset_id","asset_type","scene_ids","source_type","rights_status","creator","attribution","restrictions","claim_ids")
            if any(k not in asset for k in keys): raise AgentRuntimeError("Asset manifest entry is missing required fields.")
            aid = asset["asset_id"]
            if not isinstance(aid,str) or not aid.strip() or aid in asset_ids: raise AgentRuntimeError("Asset IDs must be non-empty and unique.")
            asset_ids.add(aid)
            if asset["source_type"] not in VISUAL_TYPES or asset["rights_status"] not in RIGHTS: raise AgentRuntimeError("Asset source type or rights status is invalid.")
            for k in ("scene_ids","restrictions","claim_ids"):
                if not isinstance(asset[k],list) or not all(isinstance(x,str) for x in asset[k]): raise AgentRuntimeError(f"Asset {k} must be an array of strings.")
            if not set(asset["claim_ids"]).issubset(allowed_claims): raise AgentRuntimeError("Asset references a claim not cleared by Fact Checking.")
            if not isinstance(asset["creator"],str) or not isinstance(asset["attribution"],str): raise AgentRuntimeError("Unknown creator/attribution must be empty strings, not invented.")
            if asset["source_type"] == "ai_generated":
                if not isinstance(asset.get("generation_prompt"),str) or not asset["generation_prompt"].strip(): raise AgentRuntimeError("AI-generated assets require a generation_prompt.")
                if asset["rights_status"] == "verified": raise AgentRuntimeError("AI-generated asset rights must not be assumed verified without terms review.")
            if asset["source_type"] in {"archival","licensed_stock","user_supplied"} and asset["rights_status"] == "verified":
                if not isinstance(asset.get("source_url"),str) or not asset["source_url"].startswith(("https://","http://")): raise AgentRuntimeError("Verified external media requires its actual source_url.")
        for i, shot in enumerate(shots):
            if not isinstance(shot,dict): raise AgentRuntimeError("Every storyboard entry must be an object.")
            keys=("scene_id","start_seconds","end_seconds","narration","visual_concept","visual_type","shot_composition","camera_motion","transition","on_screen_text","claim_ids","asset_ids")
            if any(k not in shot for k in keys): raise AgentRuntimeError("Storyboard entry is missing required fields.")
            original=scenes[i]
            if shot["scene_id"] != original.get("scene_id"): raise AgentRuntimeError("Storyboard scenes must match script IDs and order exactly.")
            if shot["narration"] != original.get("narration"): raise AgentRuntimeError("Visual Planning must preserve approved narration exactly.")
            if shot["claim_ids"] != original.get("claim_ids"): raise AgentRuntimeError("Storyboard must preserve exact scene claim IDs.")
            if isinstance(shot["start_seconds"],bool) or not isinstance(shot["start_seconds"],(int,float)) or shot["start_seconds"]<0: raise AgentRuntimeError("Storyboard start_seconds must be non-negative.")
            if isinstance(shot["end_seconds"],bool) or not isinstance(shot["end_seconds"],(int,float)) or shot["end_seconds"]<=shot["start_seconds"]: raise AgentRuntimeError("Storyboard end_seconds must exceed start_seconds.")
            for k in ("visual_concept","visual_type","shot_composition","camera_motion","transition"):
                if not isinstance(shot[k],str) or not shot[k].strip(): raise AgentRuntimeError(f"Storyboard {k} must be non-empty.")
            if shot["visual_type"] not in VISUAL_TYPES: raise AgentRuntimeError("Storyboard visual_type is invalid.")
            for k in ("on_screen_text","claim_ids","asset_ids"):
                if not isinstance(shot[k],list) or not all(isinstance(x,str) for x in shot[k]): raise AgentRuntimeError(f"Storyboard {k} must be an array of strings.")
            if not set(shot["claim_ids"]).issubset(allowed_claims): raise AgentRuntimeError("Storyboard references an unsupported claim.")
            if not set(shot["asset_ids"]).issubset(asset_ids): raise AgentRuntimeError("Storyboard references an asset missing from asset_manifest.")
            if shot["visual_type"]=="ai_generated" and not any(a["asset_id"] in shot["asset_ids"] and a["source_type"]=="ai_generated" for a in assets):
                raise AgentRuntimeError("AI-generated storyboard visuals require a matching AI asset prompt.")
        scene_ids={s.get("scene_id") for s in scenes}
        if any(not set(a["scene_ids"]).issubset(scene_ids) for a in assets): raise AgentRuntimeError("Asset manifest references an unknown script scene.")
