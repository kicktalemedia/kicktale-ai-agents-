import json
import tempfile
import unittest
from pathlib import Path
from production_orchestrator.asset_intake import AssetIntakeError, AssetIntakeManager

def plan(source_type="ai_generated", rights_status="unknown"):
    asset = {"asset_id":"asset-1","asset_type":"image","scene_ids":["scene-1"],
        "source_type":source_type,"rights_status":rights_status,"creator":"","attribution":"",
        "restrictions":[],"claim_ids":[]}
    if source_type in {"ai_generated", "ai_generated_image", "ai_generated_video"}:
        asset["generation_prompt"] = "A clearly illustrative cinematic reconstruction."
    if source_type == "licensed_stock":
        asset.update({"source_url":"https://stock.example/item/1",
            "rights_evidence":"Commercial license receipt ref LIC-001"})
    return {"storyboard":[{"scene_id":"scene-1","asset_ids":["asset-1"]}],
        "asset_manifest":[asset]}

class AssetIntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.file=self.root/"scene.png"
        self.file.write_bytes(b"test image bytes")
        self.manager=AssetIntakeManager()
    def tearDown(self): self.tmp.cleanup()
    def inspect(self, visual=None):
        return self.manager.inspect(visual_plan=visual or plan(),
            asset_paths={"asset-1":self.file}, output_dir=self.root/"intake")
    def approval(self, manifest, **changes):
        data={"sha256":manifest["assets"][0]["sha256"],"approved":True,
            "reviewer":"channel-owner","rights_reviewed":True,
            "rights_basis":"Reviewed the source and applicable usage terms."}
        data.update(changes)
        return {"asset-1":data}
    def test_inspects_and_records_hash(self):
        m=self.inspect()
        self.assertEqual(m["status"],"awaiting_approval")
        self.assertEqual(len(m["assets"][0]["sha256"]),64)
        saved=json.loads(Path(m["manifest_path"]).read_text())
        self.assertEqual(saved["assets"][0]["asset_id"],"asset-1")
    def test_requires_hash_bound_human_approval(self):
        m=self.inspect()
        approved=self.manager.approve(m,approvals=self.approval(m))
        self.assertEqual(approved["status"],"approved")
        self.assertEqual(approved["approved_asset_ids"],["asset-1"])
    def test_rejects_changed_asset_after_inspection(self):
        m=self.inspect()
        self.file.write_bytes(b"changed")
        with self.assertRaises(AssetIntakeError):
            self.manager.approve(m,approvals=self.approval(m))
    def test_rejects_wrong_approval_hash(self):
        m=self.inspect()
        with self.assertRaises(AssetIntakeError):
            self.manager.approve(m,approvals=self.approval(m,sha256="0"*64))
    def test_requires_rights_review(self):
        m=self.inspect()
        with self.assertRaises(AssetIntakeError):
            self.manager.approve(m,approvals=self.approval(m,rights_reviewed=False))

    def test_inspects_multiple_assets_used_by_one_multishot_scene(self):
        second = self.root / "second.png"
        second.write_bytes(b"second image bytes")
        visual = {
            "storyboard": [{
                "scene_id": "scene-1",
                "shots": [
                    {"shot_id": "shot-1", "asset_id": "asset-1"},
                    {"shot_id": "shot-2", "asset_id": "asset-2"},
                ],
            }],
            "asset_manifest": [
                {"asset_id": "asset-1", "asset_type": "image", "scene_ids": ["scene-1"],
                 "source_type": "ai_generated_image", "rights_status": "unknown",
                 "generation_prompt": "Cinematic illustrative still."},
                {"asset_id": "asset-2", "asset_type": "video", "scene_ids": ["scene-1"],
                 "source_type": "ai_generated_video", "rights_status": "unknown",
                 "generation_prompt": "Short cinematic motion clip."},
            ],
        }
        manifest = self.manager.inspect(
            visual_plan=visual,
            asset_paths={"asset-1": self.file, "asset-2": second},
            output_dir=self.root / "multi-intake",
        )
        self.assertEqual(manifest["asset_count"], 2)
        self.assertEqual(
            {item["source_type"] for item in manifest["assets"]},
            {"ai_generated_image", "ai_generated_video"},
        )
        self.assertEqual(
            {tuple(item["scene_ids"]) for item in manifest["assets"]},
            {("scene-1",)},
        )

    def test_user_supplied_asset_can_use_documented_local_permission(self):
        visual = plan("user_supplied", "verified")
        visual["asset_manifest"][0]["rights_evidence"] = "Owner created this file and grants channel use."
        manifest = self.inspect(visual)
        self.assertEqual(manifest["assets"][0]["source_type"], "user_supplied")

    def test_accepts_stock_asset_with_unknown_rights_for_human_review(self):
        visual = plan("licensed_stock", "unknown")
        manifest = self.inspect(visual)
        self.assertEqual(manifest["status"], "awaiting_approval")
        self.assertEqual(manifest["assets"][0]["rights_status"], "unknown")
        approved = self.manager.approve(manifest, approvals=self.approval(manifest))
        self.assertEqual(approved["status"], "approved")

    def test_rejects_external_asset_without_rights_evidence(self):
        visual=plan("licensed_stock","verified")
        visual["asset_manifest"][0].pop("rights_evidence")
        with self.assertRaises(AssetIntakeError): self.inspect(visual)
    def test_rejects_restricted_asset(self):
        with self.assertRaises(AssetIntakeError): self.inspect(plan("ai_generated","restricted"))
    def test_rejects_scene_mapping_mismatch(self):
        visual=plan()
        visual["asset_manifest"][0]["scene_ids"]=["different"]
        with self.assertRaises(AssetIntakeError): self.inspect(visual)

if __name__=="__main__": unittest.main()
