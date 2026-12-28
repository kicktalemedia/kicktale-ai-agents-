import json
import re
import unittest
from pathlib import Path

from production_orchestrator.asset_intake import AssetIntakeManager
from production_orchestrator.timeline_compiler import compile_timeline
from production_orchestrator.visual_asset_generation import VisualAssetGenerator
from production_orchestrator.visual_planning import VisualPlanningAgent


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "apollo13_short"


def load_approved_script():
    markdown = (EXAMPLE / "approved_script.md").read_text(encoding="utf-8")
    matches = re.findall(
        r"## Scene (\d+) — [^\n]+\n\n(.*?)(?=\n## Scene |\n---|\Z)",
        markdown,
        flags=re.DOTALL,
    )
    claim_map = {
        "scene_1": ["A13-C01", "A13-C02"],
        "scene_2": ["A13-C03"],
        "scene_3": ["A13-C04"],
        "scene_4": ["A13-C05"],
        "scene_5": ["A13-C06"],
    }
    scenes = []
    for number, body in matches:
        scene_id = f"scene_{number}"
        paragraphs = [part.strip() for part in body.strip().split("\n\n") if part.strip()]
        scenes.append({
            "scene_id": scene_id,
            "narration": "\n\n".join(paragraphs),
            "claim_ids": claim_map[scene_id],
            "factual_content": True,
        })
    return {"scenes": scenes}


class FakeImageProvider:
    def generate(self, *, prompt, output_path, aspect_ratio):
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic-test-image")
        return {"path": str(path), "mime_type": "image/png", "model": "offline-test-provider"}


class FixtureRuntime:
    def __init__(self, structured_output):
        self.structured_output = structured_output
        self.context = None

    def run(self, _agent_name, _handoff, context):
        self.context = context
        return {
            "status": "ready",
            "summary": "Offline Apollo 13 multi-shot fixture validated.",
            "output_artifact_ids": [],
            "unresolved_items": [],
            "notes": "Fixture test only; no model provider or media generation was called.",
            "structured_output": self.structured_output,
        }


class Apollo13MultiShotFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = load_approved_script()
        cls.plan = json.loads((EXAMPLE / "multishot_visual_plan.json").read_text(encoding="utf-8"))

    def test_fixture_preserves_all_approved_narration_and_claims(self):
        self.assertEqual(len(self.script["scenes"]), 5)
        VisualPlanningAgent._validate(
            self.plan,
            self.script,
            {"A13-C01", "A13-C02", "A13-C03", "A13-C04", "A13-C05", "A13-C06"},
        )
        for source, planned in zip(self.script["scenes"], self.plan["storyboard"]):
            self.assertEqual(planned["narration"], source["narration"])
            self.assertEqual(planned["claim_ids"], source["claim_ids"])

    def test_offline_visual_planner_accepts_apollo13_fixture(self):
        candidate = {
            "research_dossier": {"claim_candidates": [
                {"claim_id": claim_id, "claim": claim_id}
                for claim_id in ("A13-C01", "A13-C02", "A13-C03", "A13-C04", "A13-C05", "A13-C06")
            ]},
            "fact_check_report": {"claim_results": [
                {"claim_id": claim_id, "verdict": "supported"}
                for claim_id in ("A13-C01", "A13-C02", "A13-C03", "A13-C04", "A13-C05", "A13-C06")
            ]},
        }
        runtime = FixtureRuntime(self.plan)
        result = VisualPlanningAgent(runtime).plan(
            {"handoff_id": "apollo13-fixture", "job_id": "apollo13", "content_id": "apollo13",
             "stage": "VISUAL_PLAN", "instructions": "Validate the saved offline sample plan."},
            self.script,
            candidate,
        )
        self.assertEqual(result["status"], "ready")
        self.assertTrue(runtime.context["visual_planning_rules"]["normally_create_two_to_four_ordered_shots_per_scene"])

    def test_duration_shares_compile_to_the_actual_approved_voiceover(self):
        durations = [11.447, 9.021, 9.242, 12.156, 15.139]
        voiceover = {"scene_audio": [
            {"scene_id": f"scene_{index}", "duration_seconds": duration}
            for index, duration in enumerate(durations, start=1)
        ]}
        approved_for_fixture = {asset["asset_id"] for asset in self.plan["asset_manifest"]}
        timeline = compile_timeline(
            visual_plan=self.plan,
            voiceover_manifest=voiceover,
            approved_asset_ids=approved_for_fixture,
        )
        self.assertEqual(timeline["scene_count"], 5)
        self.assertEqual(timeline["shot_count"], 10)
        self.assertAlmostEqual(timeline["duration_seconds"], 57.005, places=3)
        for index, expected in enumerate(durations, start=1):
            scene_shots = [shot for shot in timeline["shots"] if shot["scene_id"] == f"scene_{index}"]
            self.assertEqual(len(scene_shots), 2)
            self.assertAlmostEqual(scene_shots[-1]["end_seconds"] - scene_shots[0]["start_seconds"], expected, places=3)

    def test_offline_generation_flows_into_hash_bound_asset_intake(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            generated = VisualAssetGenerator(FakeImageProvider()).generate(
                visual_plan=self.plan, output_dir=Path(tmp) / "generated"
            )
            self.assertEqual(generated["generated_count"], 10)
            intake = AssetIntakeManager().inspect(
                visual_plan=self.plan, asset_paths=generated["asset_paths"],
                output_dir=Path(tmp) / "intake"
            )
            self.assertEqual(intake["status"], "awaiting_approval")
            self.assertEqual(intake["asset_count"], 10)
            self.assertEqual(intake["approved_asset_ids"], [])
            self.assertTrue(all(asset["sha256"] for asset in intake["assets"]))

    def test_all_sample_assets_remain_unapproved_and_rights_unknown(self):
        self.assertEqual(self.plan["plan_status"], "human_review_required_before_asset_generation")
        self.assertEqual(len(self.plan["asset_manifest"]), 10)
        for asset in self.plan["asset_manifest"]:
            self.assertEqual(asset["source_type"], "ai_generated")
            self.assertEqual(asset["rights_status"], "unknown")
            self.assertTrue(asset["generation_prompt"])
            self.assertEqual(asset["creator"], "")
            self.assertEqual(asset["attribution"], "")


if __name__ == "__main__":
    unittest.main()
