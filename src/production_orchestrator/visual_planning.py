"""Evidence- and rights-aware multi-shot Visual Planning agent."""
from __future__ import annotations
from typing import Any
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError

VISUAL_TYPES = {"archival", "licensed_stock", "ai_generated", "ai_generated_image", "original_graphic", "map", "chart", "typography", "user_supplied", "motion_graphic"}
RIGHTS = {"not_applicable", "verified", "permission_required", "unknown", "restricted"}


class VisualPlanningAgent:
    """Builds shot-level storyboards and asset manifests; never downloads media."""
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
            "reviewed_script": script, "selected_candidate": candidate,
            "channel_config": channel_config or {},
            "fact_checked_claim_ledger": [
                {"claim_id": cid, "exact_claim": claim_map[cid], "verdict": verdicts[cid]}
                for cid in sorted(allowed)
            ],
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
                "include_generation_prompts_for_ai_assets": True,
                "for_licensed_stock_assets_include_a_specific_search_query": True,
                "stock_search_queries_must_describe_the_actual_shot_not_generic_topic_keywords": True,
                "normally_create_two_to_four_ordered_shots_per_scene": True,
                "use_one_shot_only_when_a_deliberate_static_visual_is_best": True,
                "each_shot_must_reference_one_asset_id": True,
                "each_shot_duration_share_must_be_positive_and_scene_shares_must_sum_to_one": True,
                "duration_shares_are_proportions_not_seconds_and_will_be_scaled_to_recorded_voiceover": True,
                "choose_source_type_per_shot_based_on_story_needs_not_a_fixed_template": True,
                "supported_camera_motion_values": ["none", "slow_zoom"],
                "ai_generated_video_is_not_available_yet_and_must_not_be_claimed_as_generated": True,
                "archival_stock_and_user_supplied_media_require_real_source_and_rights_evidence": True,
                "prefer_distinct_visual_coverage_and_purposeful_shot_progression_rather_than_repetitive_zooms": True,
            },
            "required_storyboard_shape": {
                "scene_id": "exact script scene ID",
                "narration": "exact approved narration, unchanged",
                "claim_ids": ["exact script claim IDs"],
                "shots": [{
                    "shot_id": "unique global shot ID",
                    "asset_id": "one asset manifest ID",
                    "duration_share": 0.5,
                    "visual_concept": "what the viewer sees",
                    "visual_type": "matching asset source type",
                    "shot_composition": "framing and subject placement",
                    "camera_motion": "none or slow_zoom (slow_zoom applies to still images only)",
                    "transition_in": "hard_cut or a supported transition",
                    "claim_ids": ["only claims visually represented"]
                }],
                "asset_manifest_optional_fields": {
                    "search_query": "required for licensed_stock assets; a concise, concrete Pexels search phrase"
                }
            }
        }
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
        required = ("visual_style", "aspect_ratio", "storyboard", "asset_manifest",
                    "continuity_notes", "unresolved_asset_needs", "visual_risk_notes")
        missing = [k for k in required if k not in data]
        if missing:
            raise AgentRuntimeError("Visual plan missing: " + ", ".join(missing))
        for key in ("visual_style", "aspect_ratio"):
            if not isinstance(data[key], str) or not data[key].strip():
                raise AgentRuntimeError(f"{key} must be a non-empty string.")
        for key in ("continuity_notes", "unresolved_asset_needs", "visual_risk_notes"):
            if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]):
                raise AgentRuntimeError(f"{key} must be an array of strings.")
        scenes, assets = script["scenes"], data["asset_manifest"]
        storyboard = data["storyboard"]
        if not isinstance(storyboard, list) or not isinstance(assets, list) or len(storyboard) != len(scenes):
            raise AgentRuntimeError("Storyboard and asset_manifest must be arrays with one storyboard scene per script scene.")

        by_id = {}
        for asset in assets:
            if not isinstance(asset, dict):
                raise AgentRuntimeError("Every asset manifest entry must be an object.")
            keys = ("asset_id", "asset_type", "scene_ids", "source_type", "rights_status",
                    "creator", "attribution", "restrictions", "claim_ids")
            if any(k not in asset for k in keys):
                raise AgentRuntimeError("Asset manifest entry is missing required fields.")
            aid = asset["asset_id"]
            if not isinstance(aid, str) or not aid.strip() or aid in by_id:
                raise AgentRuntimeError("Asset IDs must be non-empty and unique.")
            by_id[aid] = asset
            if asset["source_type"] not in VISUAL_TYPES or asset["rights_status"] not in RIGHTS:
                raise AgentRuntimeError("Asset source type or rights status is invalid.")
            for key in ("scene_ids", "restrictions", "claim_ids"):
                if not isinstance(asset[key], list) or not all(isinstance(x, str) for x in asset[key]):
                    raise AgentRuntimeError(f"Asset {key} must be an array of strings.")
            if not set(asset["claim_ids"]).issubset(allowed_claims):
                raise AgentRuntimeError("Asset references a claim not cleared by Fact Checking.")
            if not isinstance(asset["creator"], str) or not isinstance(asset["attribution"], str):
                raise AgentRuntimeError("Unknown creator/attribution must be empty strings, not invented.")
            if asset["source_type"] in {"ai_generated", "ai_generated_image"}:
                if not isinstance(asset.get("generation_prompt"), str) or not asset["generation_prompt"].strip():
                    raise AgentRuntimeError("AI-generated assets require a generation_prompt.")
                if asset["rights_status"] == "verified":
                    raise AgentRuntimeError("AI-generated asset rights must not be assumed verified without terms review.")
            if asset["source_type"] in {"archival", "licensed_stock", "user_supplied"} and asset["rights_status"] == "verified":
                if not isinstance(asset.get("source_url"), str) or not asset["source_url"].startswith(("https://", "http://")):
                    raise AgentRuntimeError("Verified external media requires its actual source_url.")

        seen_shots = set()
        used_assets = set()
        for index, scene_plan in enumerate(storyboard):
            original = scenes[index]
            if not isinstance(scene_plan, dict):
                raise AgentRuntimeError("Every storyboard entry must be an object.")
            if scene_plan.get("scene_id") != original.get("scene_id"):
                raise AgentRuntimeError("Storyboard scenes must match script IDs and order exactly.")
            if scene_plan.get("narration") != original.get("narration"):
                raise AgentRuntimeError("Visual Planning must preserve approved narration exactly.")
            if scene_plan.get("claim_ids") != original.get("claim_ids"):
                raise AgentRuntimeError("Storyboard must preserve exact scene claim IDs.")
            shots = scene_plan.get("shots")
            if shots is None:
                # Backward compatibility for older one-asset-per-scene plans.
                ids = scene_plan.get("asset_ids")
                if not isinstance(ids, list) or len(ids) != 1 or ids[0] not in by_id:
                    raise AgentRuntimeError("Legacy storyboard scenes must reference exactly one known asset.")
                aid = ids[0]
                if original["scene_id"] not in by_id[aid]["scene_ids"]:
                    raise AgentRuntimeError("Legacy scene asset is not assigned to its storyboard scene.")
                used_assets.add(aid)
                continue
            if not isinstance(shots, list) or not shots:
                raise AgentRuntimeError("Every scene must contain at least one shot.")
            shares = 0.0
            for shot in shots:
                if not isinstance(shot, dict):
                    raise AgentRuntimeError("Every storyboard shot must be an object.")
                sid, aid, share = shot.get("shot_id"), shot.get("asset_id"), shot.get("duration_share")
                if not isinstance(sid, str) or not sid.strip() or sid in seen_shots:
                    raise AgentRuntimeError("Shot IDs must be non-empty and globally unique.")
                seen_shots.add(sid)
                if not isinstance(aid, str) or aid not in by_id:
                    raise AgentRuntimeError(f"Shot {sid} references an asset missing from asset_manifest.")
                used_assets.add(aid)
                if isinstance(share, bool) or not isinstance(share, (int, float)) or share <= 0:
                    raise AgentRuntimeError(f"Shot {sid} needs a positive duration_share.")
                shares += share
                for key in ("visual_concept", "visual_type", "shot_composition", "camera_motion", "transition_in"):
                    if not isinstance(shot.get(key), str) or not shot[key].strip():
                        raise AgentRuntimeError(f"Shot {sid} {key} must be non-empty.")
                if shot["visual_type"] not in VISUAL_TYPES:
                    raise AgentRuntimeError("Storyboard shot visual_type is invalid.")
                if shot["camera_motion"] not in {"none", "slow_zoom"}:
                    raise AgentRuntimeError("Shot camera_motion must be none or slow_zoom.")
                if shot["transition_in"] != "hard_cut":
                    raise AgentRuntimeError("The multi-shot renderer currently supports hard_cut transitions only.")
                refs = shot.get("claim_ids")
                scene_claims = set(original.get("claim_ids", []))
                if (not isinstance(refs, list) or not all(isinstance(x, str) for x in refs)
                        or not set(refs).issubset(allowed_claims)
                        or not set(refs).issubset(scene_claims)):
                    raise AgentRuntimeError("Shot claim_ids must be fact-checked and belong to its script scene.")
                asset = by_id[aid]
                if original["scene_id"] not in asset["scene_ids"]:
                    raise AgentRuntimeError("Shot asset is not assigned to its storyboard scene.")
                if not set(refs).issubset(set(asset["claim_ids"])):
                    raise AgentRuntimeError("Shot claim_ids must be included in the referenced asset claim_ids.")
                if shot["visual_type"] != asset["source_type"]:
                    raise AgentRuntimeError("Shot visual_type must match its referenced asset source_type.")
                if asset["source_type"] == "ai_generated_video":
                    raise AgentRuntimeError("AI video generation is not implemented; use operator-supplied video instead.")
            if abs(shares - 1.0) > 0.001:
                raise AgentRuntimeError(f"Shot duration_share values for scene {scene_plan['scene_id']} must sum to 1.0.")

        scene_ids = {s.get("scene_id") for s in scenes}
        if any(not set(a["scene_ids"]).issubset(scene_ids) for a in assets):
            raise AgentRuntimeError("Asset manifest references an unknown script scene.")
        if used_assets != set(by_id):
            raise AgentRuntimeError("Every asset manifest entry must be referenced by at least one storyboard shot.")
