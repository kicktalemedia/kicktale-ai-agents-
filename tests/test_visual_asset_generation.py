import json
import tempfile
import unittest
from pathlib import Path
from production_orchestrator.visual_asset_generation import VisualAssetGenerationError, VisualAssetGenerator


class FakeImageProvider:
    def __init__(self): self.calls=[]
    def generate(self, *, prompt, output_path, aspect_ratio):
        self.calls.append((prompt,aspect_ratio))
        path=Path(output_path); path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(b"fake-generated-image")
        return {"path":str(path),"mime_type":"image/png","model":"fake-image-model"}


def plan():
    return {"visual_style":"cinematic realistic illustration","aspect_ratio":"9:16",
        "storyboard":[{"scene_id":"scene-1","asset_ids":["asset-1"]},{"scene_id":"scene-2","asset_ids":["asset-2"]}],
        "asset_manifest":[
            {"asset_id":"asset-1","source_type":"ai_generated","rights_status":"unknown","generation_prompt":"A storm over a medieval city."},
            {"asset_id":"asset-2","source_type":"ai_generated","rights_status":"unknown","generation_prompt":"A rider holding a letter."}]}


class VisualAssetGeneratorTests(unittest.TestCase):
    def test_generates_each_ai_asset_and_writes_manifest(self):
        provider=FakeImageProvider()
        with tempfile.TemporaryDirectory() as tmp:
            result=VisualAssetGenerator(provider).generate(visual_plan=plan(),output_dir=tmp)
            self.assertEqual(result["generated_count"],2); self.assertEqual(len(provider.calls),2)
            self.assertTrue(all("single consistent narrator" in call[0] for call in provider.calls))
            self.assertTrue(Path(result["asset_paths"]["asset-1"]).is_file())
            saved=json.loads(Path(result["manifest_path"]).read_text())
            self.assertEqual(saved["status"],"generated_awaiting_asset_intake_and_human_approval")

    def test_supports_multiple_shots_in_one_scene(self):
        visual=plan()
        visual["storyboard"]=[{"scene_id":"scene-1","shots":[
            {"shot_id":"one","asset_id":"asset-1","duration_share":0.5},
            {"shot_id":"two","asset_id":"asset-2","duration_share":0.5}]}]
        provider=FakeImageProvider()
        with tempfile.TemporaryDirectory() as tmp:
            result=VisualAssetGenerator(provider).generate(visual_plan=visual,output_dir=tmp)
            self.assertEqual(result["generated_count"],2)
            self.assertEqual(len(provider.calls),2)
            self.assertEqual(result["assets"]["asset-1"]["scene_ids"],["scene-1"])

    def test_resumes_without_duplicate_generation(self):
        provider=FakeImageProvider()
        with tempfile.TemporaryDirectory() as tmp:
            generator=VisualAssetGenerator(provider)
            first=generator.generate(visual_plan=plan(),output_dir=tmp)
            second=generator.generate(visual_plan=plan(),output_dir=tmp)
            self.assertEqual(len(provider.calls),2); self.assertEqual(first["asset_paths"],second["asset_paths"])

    def test_requires_operator_files_before_generation(self):
        provider=FakeImageProvider(); visual=plan(); visual["asset_manifest"][0]["source_type"]="licensed_stock"
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(VisualAssetGenerationError):
            VisualAssetGenerator(provider).generate(visual_plan=visual,output_dir=tmp)
        self.assertEqual(provider.calls,[])


    def test_downloads_stock_video_with_provenance_and_pending_rights_review(self):
        class FakeStockProvider:
            def __init__(self): self.calls=[]
            def search_and_download(self, *, query, output_path, aspect_ratio, target_duration_seconds=None):
                self.calls.append((query, aspect_ratio, target_duration_seconds))
                path=Path(output_path); path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(b"fake-stock-video")
                return {"path":str(path),"provider":"pexels","source_url":"https://www.pexels.com/video/example/",
                    "creator":"Example Creator","creator_url":"https://www.pexels.com/@example/",
                    "attribution":"Video by Example Creator via Pexels",
                    "license_url":"https://www.pexels.com/license/",
                    "rights_status":"unknown","rights_evidence":"Pexels license reference; human review required."}
        visual=plan()
        visual["asset_manifest"]=[{"asset_id":"asset-1","source_type":"licensed_stock",
            "rights_status":"unknown","search_query":"cinematic medieval city aerial at dusk",
            "target_duration_seconds":6.5,"scene_ids":["scene-1"],"creator":"","attribution":"","restrictions":[],"claim_ids":[]}]
        visual["storyboard"]=[{"scene_id":"scene-1","asset_ids":["asset-1"]}]
        stock=FakeStockProvider()
        with tempfile.TemporaryDirectory() as tmp:
            result=VisualAssetGenerator(stock_provider=stock).generate(visual_plan=visual,output_dir=tmp)
            record=result["assets"]["asset-1"]
            self.assertEqual(result["generated_count"],0)
            self.assertTrue(record["downloaded"])
            self.assertEqual(record["rights_status"],"unknown")
            self.assertTrue(record["human_rights_review_required"])
            self.assertEqual(visual["asset_manifest"][0]["source_url"],"https://www.pexels.com/video/example/")
            self.assertEqual(stock.calls,[("cinematic medieval city aerial at dusk","9:16",6.5)])

    def test_rejects_verified_ai_asset(self):
        visual=plan(); visual["asset_manifest"][0]["rights_status"]="verified"
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(VisualAssetGenerationError):
            VisualAssetGenerator(FakeImageProvider()).generate(visual_plan=visual,output_dir=tmp)

    def test_rejects_unimplemented_ai_video(self):
        visual=plan(); visual["asset_manifest"][0]["source_type"]="ai_generated_video"
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(VisualAssetGenerationError):
            VisualAssetGenerator(FakeImageProvider()).generate(visual_plan=visual,output_dir=tmp)

    def test_rejects_unknown_supplied_asset_ids(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(VisualAssetGenerationError):
            VisualAssetGenerator(FakeImageProvider()).generate(visual_plan=plan(),output_dir=tmp,
                supplied_asset_paths={"extra":"/tmp/x.png"})


if __name__=="__main__": unittest.main()
