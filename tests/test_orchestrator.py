import tempfile
import unittest
import hashlib
import json

from production_orchestrator.engine import JsonJobStore, Orchestrator, WorkflowError


def complete_to_packaging(orchestrator, job_id):
    stages = [
        "DISCOVERY", "OPPORTUNITY_ANALYSIS", "RESEARCH", "FACT_CHECK",
        "STORY_SELECTION", "STORY_EDIT", "SCRIPT",
    ]
    for stage in stages:
        orchestrator.complete_stage(job_id, stage, "ready", output_artifact_ids=[f"{stage.lower()}-v1"])
    script = {"working_title": "Test release", "scenes": [{"scene_id": "s1", "narration": "Test narration."}]}
    job = orchestrator.get_job(job_id)
    job["pipeline_outputs"] = {"SCRIPT": {"structured_output": script}}
    orchestrator.store.save(job)
    fingerprint = hashlib.sha256(json.dumps(script, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
    orchestrator.approve_script(job_id, fingerprint=fingerprint, reviewer="test-reviewer", approved=True)
    for stage in ["VISUAL_PLAN", "VOICEOVER", "VIDEO_EDIT", "QC"]:
        orchestrator.complete_stage(job_id, stage, "ready", output_artifact_ids=[f"{stage.lower()}-v1"])
    return orchestrator.complete_stage(job_id, "PACKAGING", "ready", output_artifact_ids=["package-v1"])


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.orchestrator = Orchestrator(JsonJobStore(self.temp.name))
        self.orchestrator.create_job("job_test_01", "content_01", {"working_language": "English"})

    def tearDown(self):
        self.temp.cleanup()

    def test_cannot_skip_stage(self):
        with self.assertRaises(WorkflowError):
            self.orchestrator.complete_stage("job_test_01", "RESEARCH", "ready")

    def test_blocked_stage_does_not_advance(self):
        job = self.orchestrator.complete_stage("job_test_01", "DISCOVERY", "blocked", notes="Need input")
        self.assertEqual(job["current_stage"], "DISCOVERY")
        self.assertEqual(job["status"], "blocked")

    def test_human_approval_is_required(self):
        complete_to_packaging(self.orchestrator, "job_test_01")
        artifacts = [
            {"artifact_id": "video-v1", "artifact_type": "rendered_video", "sha256": "a" * 64},
            {"artifact_id": "captions-v1", "artifact_type": "captions", "sha256": "b" * 64},
            {"artifact_id": "thumbnail-v1", "artifact_type": "thumbnail", "sha256": "c" * 64},
            {"artifact_id": "package-v1", "artifact_type": "publishing_package", "sha256": "d" * 64},
        ]
        job = self.orchestrator.set_release_candidate("job_test_01", artifacts)
        with self.assertRaises(WorkflowError):
            self.orchestrator.complete_stage("job_test_01", "SCRIPT_REVIEW", "ready")
        with self.assertRaises(WorkflowError):
            self.orchestrator.complete_stage("job_test_01", "FINAL_HUMAN_APPROVAL", "ready")
        with self.assertRaises(WorkflowError):
            self.orchestrator.complete_stage("job_test_01", "PUBLISH", "ready", published_record={"platform_url": "https://example.invalid/video"})
        job = self.orchestrator.approve_release("job_test_01", fingerprint=job["release_fingerprint"], reviewer="owner", approved=True)
        self.assertTrue(self.orchestrator.can_publish(job))

    def test_changed_release_invalidates_approval(self):
        complete_to_packaging(self.orchestrator, "job_test_01")
        artifacts = [
            {"artifact_id": "video-v1", "artifact_type": "rendered_video", "sha256": "a" * 64},
            {"artifact_id": "captions-v1", "artifact_type": "captions", "sha256": "b" * 64},
            {"artifact_id": "thumbnail-v1", "artifact_type": "thumbnail", "sha256": "c" * 64},
            {"artifact_id": "package-v1", "artifact_type": "publishing_package", "sha256": "d" * 64},
        ]
        job = self.orchestrator.set_release_candidate("job_test_01", artifacts)
        self.orchestrator.approve_release("job_test_01", fingerprint=job["release_fingerprint"], reviewer="owner", approved=True)
        artifacts[0] = {**artifacts[0], "artifact_id": "video-v2", "sha256": "e" * 64}
        job = self.orchestrator.set_release_candidate("job_test_01", artifacts)
        self.assertIsNone(job["approval"])
        self.assertEqual(job["current_stage"], "FINAL_HUMAN_APPROVAL")


    def test_approved_release_can_be_published_and_completed(self):
        complete_to_packaging(self.orchestrator, "job_test_01")
        artifacts = [
            {"artifact_id": "video-v1", "artifact_type": "rendered_video", "sha256": "a" * 64},
            {"artifact_id": "captions-v1", "artifact_type": "captions", "sha256": "b" * 64},
            {"artifact_id": "thumbnail-v1", "artifact_type": "thumbnail", "sha256": "c" * 64},
            {"artifact_id": "package-v1", "artifact_type": "publishing_package", "sha256": "d" * 64},
        ]
        job = self.orchestrator.set_release_candidate("job_test_01", artifacts)
        job = self.orchestrator.approve_release(
            "job_test_01", fingerprint=job["release_fingerprint"], reviewer="owner", approved=True
        )
        job = self.orchestrator.complete_stage(
            "job_test_01", "PUBLISH", "ready",
            published_record={"platform_url": "https://youtube.com/watch?v=example", "platform_video_id": "example"},
        )
        self.assertEqual(job["current_stage"], "PERFORMANCE_REVIEW")
        self.assertEqual(job["status"], "published")
        job = self.orchestrator.complete_stage("job_test_01", "PERFORMANCE_REVIEW", "ready")
        self.assertEqual(job["current_stage"], "COMPLETED")
        self.assertEqual(job["status"], "completed")

    def test_release_bundle_rejects_duplicate_artifact_types(self):
        complete_to_packaging(self.orchestrator, "job_test_01")
        artifacts = [
            {"artifact_id": "video-v1", "artifact_type": "rendered_video", "sha256": "a" * 64},
            {"artifact_id": "video-v2", "artifact_type": "rendered_video", "sha256": "e" * 64},
            {"artifact_id": "captions-v1", "artifact_type": "captions", "sha256": "b" * 64},
            {"artifact_id": "thumbnail-v1", "artifact_type": "thumbnail", "sha256": "c" * 64},
            {"artifact_id": "package-v1", "artifact_type": "publishing_package", "sha256": "d" * 64},
        ]
        with self.assertRaises(WorkflowError):
            self.orchestrator.set_release_candidate("job_test_01", artifacts)

    def test_script_review_cannot_be_disabled(self):
        with self.assertRaises(WorkflowError):
            Orchestrator(JsonJobStore(self.temp.name), require_script_review=False)

    def test_script_review_cannot_be_completed_without_dedicated_approval(self):
        job = self.orchestrator.get_job("job_test_01")
        job["current_stage"] = "SCRIPT_REVIEW"
        job["pipeline_outputs"] = {"SCRIPT": {"structured_output": {"working_title": "Draft", "scenes": [{"scene_id": "s1", "narration": "Words."}]}}}
        self.orchestrator.store.save(job)
        with self.assertRaises(WorkflowError):
            self.orchestrator.complete_stage("job_test_01", "SCRIPT_REVIEW", "ready")


if __name__ == "__main__":
    unittest.main()
