import json
import tempfile
import unittest
from pathlib import Path
from production_orchestrator.story_stock_review import StoryStockReviewError, apply_stock_selection, save_story_review, stock_shots

class StoryStockReviewTests(unittest.TestCase):
    def plan(self):
        return {"storyboard": [{"scene_id": "scene_1", "narration": "Narration",
            "shots": [{"shot_id": "shot_1", "asset_id": "stock_1",
                       "visual_concept": "Aerial forest at sunrise", "shot_composition": "Wide aerial"}]}],
            "asset_manifest": [{"asset_id": "stock_1", "source_type": "licensed_stock",
                "search_query": "forest aerial sunrise", "scene_ids": ["scene_1"], "rights_status": "unknown"}]}
    def test_flattens_stock_shots_and_uses_shot_specific_query(self):
        rows = stock_shots(self.plan())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["shot_id"], "shot_1")
        self.assertEqual(rows[0]["search_query"], "forest aerial sunrise")
        self.assertEqual(rows[0]["narration"], "Narration")
    def test_ignores_non_stock_shots(self):
        plan = self.plan()
        plan["asset_manifest"][0]["source_type"] = "ai_generated"
        self.assertEqual(stock_shots(plan), [])
    def test_rejects_shared_stock_asset_referenced_by_multiple_shots(self):
        plan = self.plan()
        plan["storyboard"][0]["shots"].append({"shot_id": "shot_2", "asset_id": "stock_1"})
        with self.assertRaises(StoryStockReviewError):
            stock_shots(plan)
    def test_applies_downloaded_selection_and_keeps_rights_unknown(self):
        plan = self.plan()
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            clip.write_bytes(b"test video bytes")
            apply_stock_selection(plan, asset_id="stock_1", result={
                "path": str(clip), "creator": "Creator", "attribution": "Video by Creator",
                "source_url": "https://www.pexels.com/video/example/", "license_url": "https://www.pexels.com/license/",
                "rights_evidence": "Review required", "provider_video_id": 123, "query": "forest aerial sunrise",
                "duration_seconds": 8, "width": 1080, "height": 1920})
            asset = plan["asset_manifest"][0]
            self.assertEqual(asset["rights_status"], "unknown")
            self.assertEqual(asset["creator"], "Creator")
            self.assertEqual(asset["local_path"], str(clip.resolve()))
            self.assertTrue(asset["stock_selection"]["sha256"])
    def test_saves_updated_plan_and_asset_path_manifest(self):
        plan = self.plan()
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.mp4"
            clip.write_bytes(b"video")
            apply_stock_selection(plan, asset_id="stock_1", result={"path": str(clip)})
            paths = save_story_review(plan, plan_path=Path(tmp) / "visual_plan.json", output_dir=Path(tmp) / "review")
            saved_plan = json.loads(Path(paths["visual_plan"]).read_text(encoding="utf-8"))
            saved_paths = json.loads(Path(paths["asset_paths"]).read_text(encoding="utf-8"))
            status = json.loads(Path(paths["review_status"]).read_text(encoding="utf-8"))
            self.assertEqual(saved_plan["asset_manifest"][0]["rights_status"], "unknown")
            self.assertEqual(saved_paths["stock_1"], str(clip.resolve()))
            self.assertEqual(status["selected_asset_count"], 1)
            self.assertFalse(status["rights_approved"])

if __name__ == "__main__":
    unittest.main()
