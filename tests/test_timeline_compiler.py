import unittest
from production_orchestrator.timeline_compiler import TimelineCompilationError, compile_timeline


def base_plan():
    return {"storyboard": [{"scene_id": "scene-1", "narration": "Approved narration stays exact.",
        "shots": [
            {"shot_id": "shot-1", "asset_id": "image-1", "duration_seconds": 2.0, "visual_type": "establishing"},
            {"shot_id": "shot-2", "asset_id": "video-1", "duration_seconds": 3.0, "visual_type": "action"}]}],
        "asset_manifest": [
            {"asset_id": "image-1", "source_type": "ai_generated_image", "rights_status": "unknown"},
            {"asset_id": "video-1", "source_type": "licensed_stock", "rights_status": "verified"}]}


def voice(duration=5.0):
    return {"scene_audio": [{"scene_id": "scene-1", "duration_seconds": duration}]}


class TimelineCompilerTests(unittest.TestCase):
    def test_compiles_mixed_multi_shot_scene_to_global_timeline(self):
        result = compile_timeline(visual_plan=base_plan(), voiceover_manifest=voice(), approved_asset_ids={"image-1"})
        self.assertEqual(result["shot_count"], 2)
        self.assertEqual(result["shots"][0]["start_seconds"], 0.0)
        self.assertEqual(result["shots"][0]["end_seconds"], 2.0)
        self.assertEqual(result["shots"][1]["start_seconds"], 2.0)
        self.assertEqual(result["shots"][1]["end_seconds"], 5.0)

    def test_scales_duration_shares_to_actual_voiceover(self):
        plan = base_plan()
        plan["storyboard"][0]["shots"] = [
            {"shot_id":"a","asset_id":"image-1","duration_share":0.25},
            {"shot_id":"b","asset_id":"video-1","duration_share":0.75}]
        result = compile_timeline(visual_plan=plan, voiceover_manifest=voice(8.0), approved_asset_ids={"image-1"})
        self.assertEqual(result["shots"][0]["duration_seconds"], 2.0)
        self.assertEqual(result["shots"][1]["duration_seconds"], 6.0)
        self.assertEqual(result["duration_seconds"], 8.0)

    def test_rejects_duration_shares_not_summing_to_one(self):
        plan=base_plan()
        plan["storyboard"][0]["shots"]=[{"shot_id":"a","asset_id":"image-1","duration_share":0.4},
                                        {"shot_id":"b","asset_id":"video-1","duration_share":0.4}]
        with self.assertRaises(TimelineCompilationError):
            compile_timeline(visual_plan=plan, voiceover_manifest=voice(), approved_asset_ids={"image-1"})

    def test_rejects_mixed_duration_modes(self):
        plan=base_plan()
        plan["storyboard"][0]["shots"][0].pop("duration_seconds")
        plan["storyboard"][0]["shots"][0]["duration_share"]=0.5
        with self.assertRaises(TimelineCompilationError):
            compile_timeline(visual_plan=plan, voiceover_manifest=voice(), approved_asset_ids={"image-1"})

    def test_compiles_legacy_single_asset_scene(self):
        plan={"storyboard":[{"scene_id":"scene-1","narration":"Legacy narration.","asset_ids":["asset-1"]}],
              "asset_manifest":[{"asset_id":"asset-1","source_type":"original_graphic","rights_status":"unknown"}]}
        result=compile_timeline(visual_plan=plan,voiceover_manifest=voice(3.25))
        self.assertEqual(result["shots"][0]["duration_seconds"],3.25)

    def test_requires_approval_for_ai_generated_assets(self):
        with self.assertRaises(TimelineCompilationError):
            compile_timeline(visual_plan=base_plan(),voiceover_manifest=voice())

    def test_rejects_external_asset_without_verified_rights(self):
        plan=base_plan(); plan["asset_manifest"][1]["rights_status"]="unknown"
        with self.assertRaises(TimelineCompilationError):
            compile_timeline(visual_plan=plan,voiceover_manifest=voice(),approved_asset_ids={"image-1"})

    def test_allows_unknown_stock_rights_only_after_explicit_approval(self):
        plan = base_plan()
        plan["asset_manifest"][1]["rights_status"] = "unknown"
        with self.assertRaises(TimelineCompilationError):
            compile_timeline(visual_plan=plan, voiceover_manifest=voice(), approved_asset_ids={"image-1"})
        result = compile_timeline(
            visual_plan=plan, voiceover_manifest=voice(),
            approved_asset_ids={"image-1", "video-1"})
        self.assertEqual(result["shot_count"], 2)

    def test_rejects_shot_duration_mismatch(self):
        plan=base_plan(); plan["storyboard"][0]["shots"][1]["duration_seconds"]=2.5
        with self.assertRaises(TimelineCompilationError):
            compile_timeline(visual_plan=plan,voiceover_manifest=voice(),approved_asset_ids={"image-1"})

    def test_rejects_duplicate_shot_ids(self):
        plan=base_plan(); plan["storyboard"][0]["shots"][1]["shot_id"]="shot-1"
        with self.assertRaises(TimelineCompilationError):
            compile_timeline(visual_plan=plan,voiceover_manifest=voice(),approved_asset_ids={"image-1"})

    def test_rejects_unknown_asset_reference(self):
        plan=base_plan(); plan["storyboard"][0]["shots"][1]["asset_id"]="missing"
        with self.assertRaises(TimelineCompilationError):
            compile_timeline(visual_plan=plan,voiceover_manifest=voice(),approved_asset_ids={"image-1"})


if __name__=="__main__": unittest.main()
