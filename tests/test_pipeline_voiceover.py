import tempfile, unittest
from production_orchestrator.engine import JsonJobStore, Orchestrator, WorkflowError
from production_orchestrator.pipeline import EarlyPipelineRunner


class PipelineVoiceoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orchestrator = Orchestrator(JsonJobStore(self.tmp.name))
        self.orchestrator.create_job("job_voiceover_01", "content", {
            "niche": "configured", "audience": "configured", "language": "English"
        })
        job = self.orchestrator.get_job("job_voiceover_01")
        job["current_stage"] = "VOICEOVER"
        job["pipeline_outputs"] = {
            "APPROVED_SCRIPT": {"working_title": "Approved", "scenes": [
                {"scene_id": "scene-1", "narration": "Approved narration."}
            ]},
            "VISUAL_PLAN": {"structured_output": {"storyboard": []}}
        }
        self.orchestrator.store.save(job)

    def tearDown(self):
        self.tmp.cleanup()

    def test_voiceover_requires_provider(self):
        runner = EarlyPipelineRunner(self.orchestrator, object())
        result = runner.run_voiceover("job_voiceover_01")
        self.assertEqual(result["status"], "needs_input")
        self.assertEqual(self.orchestrator.get_job("job_voiceover_01")["current_stage"], "VOICEOVER")

    def test_voiceover_rejects_wrong_stage(self):
        job = self.orchestrator.get_job("job_voiceover_01")
        job["current_stage"] = "VISUAL_PLAN"
        self.orchestrator.store.save(job)
        runner = EarlyPipelineRunner(self.orchestrator, object())
        with self.assertRaises(WorkflowError):
            runner.run_voiceover("job_voiceover_01")


if __name__ == "__main__":
    unittest.main()
