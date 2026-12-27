"""AI-assisted publishing package generation with strict output validation."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError


class PackagingAgent:
    """Creates accurate platform metadata and thumbnail briefs for a QC-passed video."""

    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def package(self, handoff: dict[str, Any], *, approved_script: dict[str, Any],
                visual_plan: dict[str, Any], video_edit: dict[str, Any],
                qc_report: dict[str, Any], channel_config: dict[str, Any],
                platforms: list[str], output_dir: str | Path) -> dict[str, Any]:
        if qc_report.get("status") != "ready" or qc_report.get("human_review_required") is not True:
            raise AgentRuntimeError("Packaging requires a technically QC-passed render.")
        if not isinstance(platforms, list) or not platforms or not all(isinstance(x, str) and x.strip() for x in platforms):
            raise AgentRuntimeError("At least one target platform must be configured.")
        if not Path(video_edit.get("video_path", "")).is_file():
            raise AgentRuntimeError("The rendered video file is missing.")
        context = {
            "approved_script": approved_script,
            "visual_style_and_storyboard": visual_plan,
            "rendered_video_metadata": {k: video_edit.get(k) for k in ("duration_seconds", "width", "height", "codec", "script_sha256")},
            "technical_qc_report": qc_report,
            "channel_config": channel_config,
            "target_platforms": platforms,
            "rules": [
                "Only promise what the approved video actually delivers.",
                "Do not invent names, dates, quotations, statistics, sources, rights, or performance predictions.",
                "Provide 3-5 distinct title options and 2-3 distinct thumbnail briefs.",
                "Return exactly one platform package per requested platform, preserving platform names.",
                "Avoid fake urgency, misleading imagery, keyword stuffing, and unsupported claims.",
                "Use concise natural language and mobile-readable thumbnail text."
            ]
        }
        result = self.runtime.run("packaging", handoff, context)
        if result.get("status") != "ready":
            return result
        output = result.get("structured_output")
        self._validate(output, platforms)
        destination = Path(output_dir).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
        package_path = destination / "publishing_package.json"
        package_path.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
        result["structured_output"] = output
        result["publishing_package_path"] = str(package_path)
        return result

    @staticmethod
    def _validate(data: dict[str, Any], platforms: list[str]) -> None:
        if not isinstance(data, dict):
            raise AgentRuntimeError("Packaging output must be an object.")
        required = ("title_options", "recommended_title", "thumbnail_briefs",
                    "platform_packages", "source_and_asset_credits", "disclosures",
                    "rationale", "risks")
        missing = [key for key in required if key not in data]
        if missing:
            raise AgentRuntimeError("Packaging output missing: " + ", ".join(missing))
        titles = data["title_options"]
        if not isinstance(titles, list) or not 3 <= len(titles) <= 5 or not all(isinstance(x, str) and x.strip() for x in titles):
            raise AgentRuntimeError("Provide 3-5 non-empty title options.")
        if data["recommended_title"] not in titles:
            raise AgentRuntimeError("Recommended title must exactly match one title option.")
        briefs = data["thumbnail_briefs"]
        if not isinstance(briefs, list) or not 2 <= len(briefs) <= 3:
            raise AgentRuntimeError("Provide 2-3 thumbnail briefs.")
        brief_ids = set()
        for brief in briefs:
            keys = ("brief_id", "concept", "focal_subject", "composition", "text_overlay", "risk_notes")
            if not isinstance(brief, dict) or any(k not in brief for k in keys):
                raise AgentRuntimeError("Each thumbnail brief must include all required fields.")
            if not isinstance(brief["brief_id"], str) or not brief["brief_id"] or brief["brief_id"] in brief_ids:
                raise AgentRuntimeError("Thumbnail brief IDs must be unique and non-empty.")
            brief_ids.add(brief["brief_id"])
            for key in keys[:-1]:
                if not isinstance(brief[key], str):
                    raise AgentRuntimeError(f"Thumbnail brief {key} must be a string.")
            if not isinstance(brief["risk_notes"], list) or not all(isinstance(x, str) for x in brief["risk_notes"]):
                raise AgentRuntimeError("Thumbnail risk_notes must be an array of strings.")
            if len(brief["text_overlay"].split()) > 7:
                raise AgentRuntimeError("Thumbnail text overlay must be no more than seven words.")
        packages = data["platform_packages"]
        if not isinstance(packages, list) or len(packages) != len(platforms):
            raise AgentRuntimeError("Return exactly one package for each requested platform.")
        found = []
        for package in packages:
            keys = ("platform", "title", "description", "hashtags", "tags", "call_to_action", "disclosure_notes")
            if not isinstance(package, dict) or any(k not in package for k in keys):
                raise AgentRuntimeError("Platform package is missing required fields.")
            if not isinstance(package["platform"], str) or package["platform"] in found:
                raise AgentRuntimeError("Platform names must be unique.")
            found.append(package["platform"])
            for key in ("title", "description", "call_to_action"):
                if not isinstance(package[key], str):
                    raise AgentRuntimeError(f"Platform {key} must be a string.")
            for key in ("hashtags", "tags", "disclosure_notes"):
                if not isinstance(package[key], list) or not all(isinstance(x, str) for x in package[key]):
                    raise AgentRuntimeError(f"Platform {key} must be an array of strings.")
        if set(found) != set(platforms):
            raise AgentRuntimeError("Platform packages do not match the requested platforms.")
        for key in ("source_and_asset_credits", "disclosures", "risks"):
            if not isinstance(data[key], list) or not all(isinstance(x, str) for x in data[key]):
                raise AgentRuntimeError(f"{key} must be an array of strings.")
        if not isinstance(data["rationale"], str) or not data["rationale"].strip():
            raise AgentRuntimeError("Packaging rationale must be non-empty.")
