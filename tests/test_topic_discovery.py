import json
import tempfile
import unittest
from pathlib import Path

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError, SkillRegistry
from production_orchestrator.topic_discovery import TopicDiscoveryAgent, SCORE_DIMENSIONS


def candidate(candidate_id):
    return {
        "candidate_id": candidate_id,
        "topic": f"Topic {candidate_id}",
        "angle": "A precise, testable angle.",
        "audience_promise": "Explain why this matters.",
        "hook_concept": "A truthful curiosity gap.",
        "demand_signals": [],
        "evidence_leads": ["Find official records and independent reporting."],
        "counterpoints": ["Test the strongest alternative explanation."],
        "visual_opportunities": ["Archival images with rights review."],
        "format_fit": ["short"],
        "risk_notes": [],
        "scores": {
            name: {"value": 4, "rationale": "Plausible editorial assessment."}
            for name in SCORE_DIMENSIONS
        },
    }


def response():
    return json.dumps({
        "status": "ready",
        "summary": "Three candidate topics shortlisted.",
        "output_artifact_ids": [],
        "unresolved_items": ["Trend validation pending."],
        "notes": "No external source checks were performed.",
        "structured_output": {
            "checked_at": "2026-12-27",
            "candidates": [candidate("A"), candidate("B"), candidate("C")],
            "recommended_candidate_id": "A",
            "trend_validation": "pending",
        },
    })


class FakeProvider:
    def __init__(self, raw):
        self.raw = raw
        self.context = None

    def generate(self, *, system_prompt, user_prompt):
        self.context = json.loads(user_prompt.split("\n\n", 1)[1])
        return self.raw


class TopicDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        skill_dir = root / "topic-discovery"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("# Topic discovery skill", encoding="utf-8")
        self.provider = FakeProvider(response())
        self.agent = TopicDiscoveryAgent(AgentRuntime(
            skills=SkillRegistry(root), provider=self.provider
        ))
        self.handoff = {
            "handoff_id": "h-001", "job_id": "j-001", "content_id": "c-001",
            "stage": "DISCOVERY", "instructions": "Find candidate topics."
        }
        self.config = {"niche": "science", "audience": "general viewers", "language": "English"}

    def tearDown(self):
        self.temp.cleanup()

    def test_validates_and_returns_shortlist(self):
        result = self.agent.discover(self.handoff, self.config, recent_topics=["old idea"])
        self.assertEqual(result["status"], "ready")
        self.assertEqual(len(result["structured_output"]["candidates"]), 3)
        self.assertEqual(result["structured_output"]["recommended_candidate_id"], "A")
        self.assertEqual(self.provider.context["context"]["recent_topics"], ["old idea"])

    def test_requires_channel_identity_inputs_before_provider_call(self):
        with self.assertRaisesRegex(AgentRuntimeError, "configuration fields: audience, language"):
            self.agent.discover(self.handoff, {"niche": "science"})
        self.assertIsNone(self.provider.context)

    def test_rejects_too_few_candidates(self):
        data = json.loads(response())
        data["structured_output"]["candidates"] = [candidate("A"), candidate("B")]
        self.provider.raw = json.dumps(data)
        with self.assertRaisesRegex(AgentRuntimeError, "between 3 and 5"):
            self.agent.discover(self.handoff, self.config)

    def test_rejects_duplicate_ids(self):
        data = json.loads(response())
        data["structured_output"]["candidates"][1]["candidate_id"] = "A"
        self.provider.raw = json.dumps(data)
        with self.assertRaisesRegex(AgentRuntimeError, "unique"):
            self.agent.discover(self.handoff, self.config)

    def test_rejects_unreferenced_recommendation(self):
        data = json.loads(response())
        data["structured_output"]["recommended_candidate_id"] = "not-returned"
        self.provider.raw = json.dumps(data)
        with self.assertRaisesRegex(AgentRuntimeError, "must reference"):
            self.agent.discover(self.handoff, self.config)

    def test_rejects_invalid_score(self):
        data = json.loads(response())
        data["structured_output"]["candidates"][0]["scores"]["curiosity"]["value"] = 8
        self.provider.raw = json.dumps(data)
        with self.assertRaisesRegex(AgentRuntimeError, "integer value"):
            self.agent.discover(self.handoff, self.config)

    def test_needs_input_status_can_return_without_candidate_payload(self):
        self.provider.raw = json.dumps({
            "status": "needs_input", "summary": "Missing configuration.",
            "output_artifact_ids": [], "unresolved_items": ["audience"],
            "notes": "Awaiting user configuration."
        })
        result = self.agent.discover(self.handoff, self.config)
        self.assertEqual(result["status"], "needs_input")


if __name__ == "__main__":
    unittest.main()
