import tempfile
import unittest
from pathlib import Path
from production_orchestrator.engine import JsonJobStore, Orchestrator, WorkflowError
from production_orchestrator.pipeline import EarlyPipelineRunner

class FakeEditor:
    def __init__(self, fail_first=False):
        self.call = None
        self.fail_first = fail_first
        self.calls = 0
    def render(self, **kwargs):
        self.call = kwargs
        self.calls += 1
        if self.fail_first and self.calls == 1:
            raise RuntimeError("simulated render failure")
        return {"status": "ready", "summary": "Rendered in test.", "video_path": "test.mp4"}

class PipelineAssetIntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.orchestrator = Orchestrator(JsonJobStore(self.root / "jobs"))
        self.orchestrator.create_job("job_assets_01", "content", {})
        self.asset = self.root / "scene.png"
        self.asset.write_bytes(b"illustrative image bytes")
        self.editor = FakeEditor()
        job = self.orchestrator.get_job("job_assets_01")
        job["current_stage"] = "VIDEO_EDIT"
        job["pipeline_outputs"] = {
            "APPROVED_SCRIPT": {"working_title": "Approved", "scenes": [
                {"scene_id": "scene-1", "narration": "Approved narration."}]},
            "VISUAL_PLAN": {"structured_output": {
                "storyboard": [{"scene_id": "scene-1", "asset_ids": ["asset-1"]}],
                "asset_manifest": [{
                    "asset_id": "asset-1", "asset_type": "image", "scene_ids": ["scene-1"],
                    "source_type": "ai_generated", "rights_status": "unknown",
                    "creator": "", "attribution": "", "restrictions": [], "claim_ids": [],
                    "generation_prompt": "Illustrative reconstruction."
                }]}},
            "VOICEOVER": {"status": "ready", "scene_audio": []}}
        self.orchestrator.store.save(job)
        self.runner = EarlyPipelineRunner(self.orchestrator, object(), video_editor=self.editor)

    def tearDown(self): self.tmp.cleanup()

    def test_inspection_pauses_until_exact_asset_approval(self):
        first = self.runner.run_video_editing("job_assets_01", asset_paths={"asset-1": self.asset})
        self.assertEqual(first["status"], "awaiting_approval")
        self.assertEqual(self.orchestrator.get_job("job_assets_01")["current_stage"], "VIDEO_EDIT")
        self.assertIsNone(self.editor.call)
        manifest = self.orchestrator.get_job("job_assets_01")["pipeline_outputs"]["ASSET_INTAKE"]
        approvals = {"asset-1": {
            "sha256": manifest["assets"][0]["sha256"], "approved": True, "reviewer": "owner",
            "rights_reviewed": True, "rights_basis": "Reviewed generated asset usage terms."}}
        result = self.runner.run_video_editing("job_assets_01", asset_approvals=approvals)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(self.editor.call["approved_asset_ids"], {"asset-1"})
        self.assertEqual(self.editor.call["asset_paths"]["asset-1"], str(self.asset.resolve()))
        self.assertEqual(self.orchestrator.get_job("job_assets_01")["current_stage"], "QC")

    def test_bare_approved_ids_are_not_accepted(self):
        self.runner.inspect_visual_assets("job_assets_01", asset_paths={"asset-1": self.asset})
        result = self.runner.run_video_editing("job_assets_01", approved_asset_ids={"asset-1"})
        self.assertEqual(result["status"], "failed")
        self.assertIsNone(self.editor.call)

    def test_modified_file_is_blocked_after_inspection(self):
        self.runner.inspect_visual_assets("job_assets_01", asset_paths={"asset-1": self.asset})
        manifest = self.orchestrator.get_job("job_assets_01")["pipeline_outputs"]["ASSET_INTAKE"]
        self.asset.write_bytes(b"changed after review")
        approvals = {"asset-1": {
            "sha256": manifest["assets"][0]["sha256"], "approved": True,
            "reviewer": "owner", "rights_reviewed": True, "rights_basis": "Reviewed."}}
        result = self.runner.run_video_editing("job_assets_01", asset_approvals=approvals)
        self.assertEqual(result["status"], "failed")
        self.assertIsNone(self.editor.call)


    def test_approved_assets_can_be_retried_after_transient_render_failure(self):
        self.editor.fail_first = True
        self.runner.inspect_visual_assets("job_assets_01", asset_paths={"asset-1": self.asset})
        manifest = self.orchestrator.get_job("job_assets_01")["pipeline_outputs"]["ASSET_INTAKE"]
        approvals = {"asset-1": {
            "sha256": manifest["assets"][0]["sha256"], "approved": True,
            "reviewer": "owner", "rights_reviewed": True, "rights_basis": "Reviewed."}}
        first = self.runner.run_video_editing("job_assets_01", asset_approvals=approvals)
        self.assertEqual(first["status"], "failed")
        self.assertEqual(self.orchestrator.get_job("job_assets_01")["pipeline_outputs"]["ASSET_INTAKE"]["status"], "approved")
        second = self.runner.run_video_editing("job_assets_01")
        self.assertEqual(second["status"], "ready")
        self.assertEqual(self.editor.calls, 2)

    def test_asset_inspection_requires_video_edit_stage(self):
        job = self.orchestrator.get_job("job_assets_01")
        job["current_stage"] = "VOICEOVER"
        self.orchestrator.store.save(job)
        with self.assertRaises(WorkflowError):
            self.runner.inspect_visual_assets("job_assets_01", asset_paths={"asset-1": self.asset})

if __name__ == "__main__": unittest.main()
