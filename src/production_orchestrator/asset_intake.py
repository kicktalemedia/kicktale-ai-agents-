"""Local visual-asset intake, provenance checks, and exact-file human approval."""
from __future__ import annotations
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

class AssetIntakeError(RuntimeError):
    """Raised when a planned visual asset is missing, unsafe, or not approved."""

SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".mp4", ".mov", ".mkv", ".webm", ".m4v"}
EXTERNAL_TYPES = {"archival", "licensed_stock", "user_supplied"}
LOCAL_ORIGINAL_TYPES = {"original_graphic", "map", "chart", "typography"}

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

class AssetIntakeManager:
    """Builds a local asset manifest and binds human approval to exact file hashes.

    This component does not download or generate media. It verifies files supplied
    by an operator and records the provenance and rights evidence they provide.
    """
    def inspect(self, *, visual_plan: dict[str, Any], asset_paths: dict[str, str | Path],
                output_dir: str | Path) -> dict[str, Any]:
        if not isinstance(visual_plan, dict):
            raise AssetIntakeError("A visual plan object is required.")
        planned_assets, storyboard = visual_plan.get("asset_manifest"), visual_plan.get("storyboard")
        if not isinstance(planned_assets, list) or not planned_assets:
            raise AssetIntakeError("The visual plan has no asset manifest.")
        if not isinstance(storyboard, list) or not storyboard:
            raise AssetIntakeError("The visual plan has no storyboard.")
        if not isinstance(asset_paths, dict):
            raise AssetIntakeError("asset_paths must map every asset ID to a local file.")
        assets_by_id = {}
        for asset in planned_assets:
            if not isinstance(asset, dict):
                raise AssetIntakeError("Every planned asset must be an object.")
            asset_id = asset.get("asset_id")
            if not isinstance(asset_id, str) or not asset_id.strip() or asset_id in assets_by_id:
                raise AssetIntakeError("Planned asset IDs must be unique and non-empty.")
            assets_by_id[asset_id] = asset
        used_by_asset = {asset_id: set() for asset_id in assets_by_id}
        seen_scene_ids = set()
        for scene in storyboard:
            if not isinstance(scene, dict):
                raise AssetIntakeError("Every storyboard scene must be an object.")
            scene_id = scene.get("scene_id")
            if not isinstance(scene_id, str) or not scene_id.strip():
                raise AssetIntakeError("Every storyboard scene requires a scene_id.")
            if scene_id in seen_scene_ids:
                raise AssetIntakeError(f"Duplicate storyboard scene ID: {scene_id}.")
            seen_scene_ids.add(scene_id)
            shots = scene.get("shots")
            if shots is not None:
                if not isinstance(shots, list) or not shots:
                    raise AssetIntakeError(f"Scene {scene_id} must contain at least one shot.")
                referenced_ids = []
                for shot in shots:
                    if not isinstance(shot, dict):
                        raise AssetIntakeError(f"Every shot in scene {scene_id} must be an object.")
                    asset_id = shot.get("asset_id")
                    if not isinstance(asset_id, str) or not asset_id:
                        raise AssetIntakeError(f"Every shot in scene {scene_id} requires an asset_id.")
                    referenced_ids.append(asset_id)
            else:
                ids = scene.get("asset_ids")
                if not isinstance(ids, list) or len(ids) != 1 or not isinstance(ids[0], str):
                    raise AssetIntakeError("Legacy scenes must reference exactly one visual asset.")
                referenced_ids = ids
            for asset_id in referenced_ids:
                if asset_id not in assets_by_id:
                    raise AssetIntakeError(f"Scene {scene_id} references unknown asset {asset_id}.")
                used_by_asset[asset_id].add(scene_id)
        if set(asset_paths) != set(assets_by_id):
            missing, extra = sorted(set(assets_by_id) - set(asset_paths)), sorted(set(asset_paths) - set(assets_by_id))
            raise AssetIntakeError(f"Asset path mapping mismatch; missing={missing}, extra={extra}.")
        records = []
        for asset_id, asset in assets_by_id.items():
            source_type, rights_status = asset.get("source_type"), asset.get("rights_status")
            if rights_status in {"restricted", "permission_required"}:
                raise AssetIntakeError(f"Asset {asset_id} is restricted or requires permission.")
            if rights_status not in {"not_applicable", "verified", "permission_required", "unknown", "restricted"}:
                raise AssetIntakeError(f"Asset {asset_id} has an unsupported rights status.")
            if source_type in {"archival", "licensed_stock"}:
                if rights_status not in {"verified", "unknown"}:
                    raise AssetIntakeError(f"External asset {asset_id} must have verified or review-pending rights status.")
                url = asset.get("source_url")
                if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                    raise AssetIntakeError(f"External asset {asset_id} requires its real source_url.")
                evidence = asset.get("rights_evidence")
                if not isinstance(evidence, str) or not evidence.strip():
                    raise AssetIntakeError(f"External asset {asset_id} requires a rights_evidence note or document reference.")
            elif source_type == "user_supplied":
                if rights_status != "verified":
                    raise AssetIntakeError(f"User-supplied asset {asset_id} requires a verified owner/permission basis.")
                evidence = asset.get("rights_evidence")
                if not isinstance(evidence, str) or not evidence.strip():
                    raise AssetIntakeError(f"User-supplied asset {asset_id} requires a rights_evidence note.")
            elif source_type in {"ai_generated", "ai_generated_image", "ai_generated_video"}:
                if rights_status == "verified":
                    raise AssetIntakeError(f"AI asset {asset_id} cannot be auto-marked as rights verified.")
                prompt = asset.get("generation_prompt")
                if not isinstance(prompt, str) or not prompt.strip():
                    raise AssetIntakeError(f"AI asset {asset_id} is missing its generation prompt.")
            elif source_type in LOCAL_ORIGINAL_TYPES:
                if rights_status not in {"not_applicable", "verified"}:
                    raise AssetIntakeError(f"Original asset {asset_id} needs a reviewed rights status.")
            else:
                raise AssetIntakeError(f"Unsupported visual source type for asset {asset_id}.")
            raw_path = asset_paths[asset_id]
            if not isinstance(raw_path, (str, Path)) or not str(raw_path).strip():
                raise AssetIntakeError(f"Asset {asset_id} requires a local file path.")
            path = Path(raw_path).expanduser().resolve()
            if not path.is_file():
                raise AssetIntakeError(f"Local file not found for asset {asset_id}.")
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                raise AssetIntakeError(f"Unsupported file type for asset {asset_id}: {path.suffix}.")
            size = path.stat().st_size
            if size <= 0:
                raise AssetIntakeError(f"Asset {asset_id} is empty.")
            scene_ids = sorted(used_by_asset[asset_id])
            if not scene_ids:
                raise AssetIntakeError(f"Asset {asset_id} is not used by any storyboard scene.")
            declared_scenes = asset.get("scene_ids")
            if not isinstance(declared_scenes, list) or set(scene_ids) != set(declared_scenes):
                raise AssetIntakeError(f"Asset {asset_id} scene_ids do not match storyboard usage.")
            records.append({
                "asset_id": asset_id, "asset_type": asset.get("asset_type", ""),
                "source_type": source_type, "local_path": str(path), "file_name": path.name,
                "extension": path.suffix.lower(), "size_bytes": size, "sha256": _sha256(path),
                "scene_ids": scene_ids, "creator": asset.get("creator", ""),
                "attribution": asset.get("attribution", ""), "source_url": asset.get("source_url", ""),
                "rights_status": rights_status, "rights_evidence": asset.get("rights_evidence", ""),
                "restrictions": asset.get("restrictions", []), "claim_ids": asset.get("claim_ids", []),
                "generation_prompt": asset.get("generation_prompt", ""), "approval": None,
            })
        destination = Path(output_dir).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
        manifest = {
            "status": "awaiting_approval", "created_at": datetime.now(timezone.utc).isoformat(),
            "asset_count": len(records), "assets": records,
            "asset_paths": {item["asset_id"]: item["local_path"] for item in records},
            "approved_asset_ids": [],
            "approval_policy": "Every asset requires approval bound to its exact SHA-256 and a recorded rights review.",
        }
        manifest_path = destination / "asset_intake_manifest.json"
        manifest["manifest_path"] = str(manifest_path)
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return manifest

    def validate_approved(self, manifest: dict[str, Any]) -> dict[str, Any]:
        """Re-check every approved file before a render retry."""
        if not isinstance(manifest, dict) or manifest.get("status") != "approved":
            raise AssetIntakeError("The asset manifest has not been approved.")
        assets = manifest.get("assets")
        if not isinstance(assets, list) or not assets:
            raise AssetIntakeError("The approved asset manifest is empty.")
        expected_ids = set()
        for asset in assets:
            if not isinstance(asset, dict):
                raise AssetIntakeError("Approved asset records must be objects.")
            asset_id = asset.get("asset_id")
            expected_ids.add(asset_id)
            approval = asset.get("approval")
            if not isinstance(approval, dict) or approval.get("approved") is not True:
                raise AssetIntakeError(f"Asset {asset_id} has no valid human approval.")
            if approval.get("sha256") != asset.get("sha256") or approval.get("rights_reviewed") is not True:
                raise AssetIntakeError(f"Asset {asset_id} approval record is incomplete or stale.")
            path = Path(asset.get("local_path", ""))
            if not path.is_file() or _sha256(path) != asset.get("sha256"):
                raise AssetIntakeError(f"Asset {asset_id} changed after approval; inspect and approve it again.")
        if set(manifest.get("approved_asset_ids", [])) != expected_ids:
            raise AssetIntakeError("Approved asset ID list does not match the approved asset records.")
        return manifest

    def approve(self, manifest: dict[str, Any], *, approvals: dict[str, dict[str, Any]]) -> dict[str, Any]:
        if not isinstance(manifest, dict) or manifest.get("status") != "awaiting_approval":
            raise AssetIntakeError("Only an inspected manifest awaiting approval can be approved.")
        assets = manifest.get("assets")
        if not isinstance(assets, list) or not assets:
            raise AssetIntakeError("The inspected asset manifest is empty.")
        if not isinstance(approvals, dict):
            raise AssetIntakeError("Asset approvals must be an object keyed by asset ID.")
        ids = {a.get("asset_id") for a in assets if isinstance(a, dict)}
        if set(approvals) != ids:
            raise AssetIntakeError("Provide one approval decision for every inspected asset and no others.")
        approved_ids, now = [], datetime.now(timezone.utc).isoformat()
        for asset in assets:
            asset_id, decision = asset["asset_id"], approvals[asset["asset_id"]]
            if not isinstance(decision, dict):
                raise AssetIntakeError(f"Approval for {asset_id} must be an object.")
            if decision.get("sha256") != asset.get("sha256"):
                raise AssetIntakeError(f"Approval for {asset_id} does not match the inspected file hash.")
            reviewer = decision.get("reviewer")
            if not isinstance(reviewer, str) or not reviewer.strip():
                raise AssetIntakeError(f"Approval for {asset_id} requires a reviewer identifier.")
            if decision.get("approved") is not True:
                raise AssetIntakeError(f"Asset {asset_id} was not approved; rendering is blocked.")
            if decision.get("rights_reviewed") is not True:
                raise AssetIntakeError(f"Rights review is required for asset {asset_id}.")
            basis = decision.get("rights_basis")
            if not isinstance(basis, str) or not basis.strip():
                raise AssetIntakeError(f"Record the rights-review basis for asset {asset_id}.")
            path = Path(asset["local_path"])
            if not path.is_file() or _sha256(path) != asset["sha256"]:
                raise AssetIntakeError(f"Asset {asset_id} changed after inspection; inspect it again.")
            asset["approval"] = {
                "approved": True, "reviewer": reviewer.strip(), "approved_at": now,
                "sha256": asset["sha256"], "rights_reviewed": True,
                "rights_basis": basis.strip(), "comments": str(decision.get("comments", "")),
            }
            approved_ids.append(asset_id)
        updated = dict(manifest)
        updated["assets"], updated["approved_asset_ids"] = assets, sorted(approved_ids)
        updated["status"], updated["approved_at"] = "approved", now
        path = updated.get("manifest_path")
        if isinstance(path, str) and path.strip():
            Path(path).write_text(json.dumps(updated, indent=2, ensure_ascii=False), encoding="utf-8")
        return updated
