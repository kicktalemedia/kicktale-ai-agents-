import tempfile
import unittest
from pathlib import Path

from production_orchestrator.agent_runtime import AgentRuntimeError
from production_orchestrator.packaging import PackagingAgent


def package(platforms=("youtube",)):
    return {
        "title_options": ["The Hidden Decision", "A Choice That Changed Everything", "What Happened Next"],
        "recommended_title": "The Hidden Decision",
        "thumbnail_briefs": [
            {"brief_id": "t1", "concept": "A dramatic close-up from the video.", "focal_subject": "The main subject",
             "composition": "Centered, strong contrast.", "text_overlay": "ONE DECISION", "risk_notes": []},
            {"brief_id": "t2", "concept": "A symbolic visual from the video.", "focal_subject": "A key object",
             "composition": "Left-right contrast.", "text_overlay": "THE TURNING POINT", "risk_notes": []}
        ],
        "platform_packages": [{"platform": p, "title": "The Hidden Decision", "description": "An evidence-led explanation.",
            "hashtags": ["#story"], "tags": ["story"], "call_to_action": "Share your view.",
            "disclosure_notes": []} for p in platforms],
        "source_and_asset_credits": ["Credits are listed in the production record."],
        "disclosures": [], "rationale": "The title reflects the story's central decision.", "risks": []
    }


class FakeRuntime:
    def __init__(self, output):
        self.output = output
    def run(self, *args):
        return {"status": "ready", "summary": "Packaged.", "structured_output": self.output}


class PackagingTests(unittest.TestCase):
    def test_validates_and_writes_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "video.mp4"
            video.write_bytes(b"video")
            result = PackagingAgent(FakeRuntime(package())).package(
                {"handoff_id": "h", "job_id": "job_123", "content_id": "c",
                 "stage": "PACKAGING", "instructions": "Package."},
                approved_script={"scenes": []}, visual_plan={}, video_edit={"video_path": str(video)},
                qc_report={"status": "ready", "human_review_required": True},
                channel_config={}, platforms=["youtube"], output_dir=tmp)
            self.assertTrue(Path(result["publishing_package_path"]).is_file())

    def test_rejects_wrong_platform_set(self):
        with self.assertRaises(AgentRuntimeError):
            PackagingAgent._validate(package(("youtube",)), ["youtube", "tiktok"])

    def test_rejects_too_many_thumbnail_words(self):
        data = package()
        data["thumbnail_briefs"][0]["text_overlay"] = "ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT"
        with self.assertRaises(AgentRuntimeError):
            PackagingAgent._validate(data, ["youtube"])

    def test_requires_qc_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "video.mp4"
            video.write_bytes(b"video")
            with self.assertRaises(AgentRuntimeError):
                PackagingAgent(FakeRuntime(package())).package(
                    {"handoff_id": "h", "job_id": "job_123", "content_id": "c",
                     "stage": "PACKAGING", "instructions": "Package."},
                    approved_script={}, visual_plan={}, video_edit={"video_path": str(video)},
                    qc_report={"status": "blocked"}, channel_config={}, platforms=["youtube"], output_dir=tmp)


if __name__ == "__main__":
    unittest.main()
