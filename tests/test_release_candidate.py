import tempfile
import unittest
from pathlib import Path

from production_orchestrator.engine import JsonJobStore, Orchestrator, WorkflowError
from production_orchestrator.pipeline import EarlyPipelineRunner


class ReleaseCandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orchestrator = Orchestrator(JsonJobStore(self.tmp.name))
        self.orchestrator.create_job("job_release_01", "content", {})
        self.root = Path(self.tmp.name)
        paths = {}
        for name in ("video.mp4", "captions.srt", "thumbnail.jpg", "package.json"):
            path = self.root / name
            path.write_bytes((name + "-content").encode())
            paths[name] = str(path)
        job = self.orchestrator.get_job("job_release_01")
        job["current_stage"] = "FINAL_HUMAN_APPROVAL"
        job["pipeline_outputs"] = {
            "VIDEO_EDIT": {"video_path": paths["video.mp4"], "captions_path": paths["captions.srt"]},
            "PACKAGING": {"thumbnail_path": paths["thumbnail.jpg"],
                "publishing_package_path": paths["package.json"]}
        }
        self.orchestrator.store.save(job)

    def tearDown(self):
        self.tmp.cleanup()

    def test_prepares_exact_four_artifacts_without_approving(self):
        runner = EarlyPipelineRunner(self.orchestrator, object())
        result = runner.prepare_release_candidate("job_release_01")
        self.assertEqual(len(result["release_artifacts"]), 4)
        self.assertTrue(result["awaiting_human_approval"])
        self.assertIsNone(self.orchestrator.get_job("job_release_01")["approval"])

    def test_requires_final_approval_stage(self):
        job = self.orchestrator.get_job("job_release_01")
        job["current_stage"] = "PACKAGING"
        self.orchestrator.store.save(job)
        runner = EarlyPipelineRunner(self.orchestrator, object())
        with self.assertRaises(WorkflowError):
            runner.prepare_release_candidate("job_release_01")

    def test_missing_file_blocks_release_candidate(self):
        job = self.orchestrator.get_job("job_release_01")
        job["pipeline_outputs"]["PACKAGING"]["thumbnail_path"] = str(self.root / "missing.jpg")
        self.orchestrator.store.save(job)
        runner = EarlyPipelineRunner(self.orchestrator, object())
        with self.assertRaises(WorkflowError):
            runner.prepare_release_candidate("job_release_01")


if __name__ == "__main__":
    unittest.main()
