import json
import tempfile
import unittest
from pathlib import Path

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError, SkillRegistry
from production_orchestrator.story_selection import StorySelectionAgent


def candidate(cid="story-1", verdict="supported", severity="moderate"):
    claim = {"claim_id": "cl-1", "claim": "The event occurred in 2024."}
    source = {"source_id": "s1"}
    return {
        "candidate_id": cid, "topic": "An example event", "angle": "A sourced account",
        "research_dossier": {"source_register": [source], "claim_candidates": [claim]},
        "fact_check_report": {
            "audit_scope": {"coverage": "claims"},
            "blockers": [],
            "claim_results": [{
                "claim_id": "cl-1", "claim_text": claim["claim"], "verdict": verdict,
                "confidence": "high", "severity": severity,
                "recommended_action": "keep", "supporting_source_ids": ["s1"],
                "contradicting_source_ids": []
            }]
        }
    }


def score(value=4):
    return {"value": value, "rationale": "Grounded in the supplied dossier and editorial brief."}


def assessment(c, eligibility="eligible"):
    return {
        "candidate_id": c["candidate_id"], "eligibility": eligibility,
        "scores": {
            "evidence_strength": score(), "originality": score(),
            "narrative_potential": score(), "freshness": score(2),
            "production_feasibility": score(), "visual_potential": score()
        },
        "strengths": ["A clear, bounded angle."], "weaknesses": [],
        "risks": [], "required_actions": [], "evidence_source_ids": ["s1"]
    }


def envelope(data, status="ready"):
    return json.dumps({
        "status": status, "summary": "Story comparison completed.",
        "output_artifact_ids": [], "unresolved_items": [], "notes": "Scores are editorial judgements.",
        "structured_output": data
    })


class FakeProvider:
    def __init__(self, data): self.data = data; self.payload = None
    def generate(self, *, system_prompt, user_prompt):
        self.payload = json.loads(user_prompt.split("\n\n", 1)[1])
        return self.data


class StorySelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name); (root / "story-selection").mkdir()
        (root / "story-selection" / "SKILL.md").write_text("# test skill", encoding="utf-8")
        self.candidates = [candidate("story-1"), candidate("story-2")]
        report = {
            "decision": "select", "selected_candidate_id": "story-1",
            "assessments": [assessment(c) for c in self.candidates],
            "selection_rationale": "Story 1 has the clearest evidence-backed narrative.",
            "decision_reasons": ["It combines a supported premise with a coherent story arc."],
            "limitations": ["No configured audience profile was supplied."]
        }
        self.provider = FakeProvider(envelope(report))
        self.agent = StorySelectionAgent(AgentRuntime(skills=SkillRegistry(root), provider=self.provider))
        self.handoff = {"handoff_id": "hs1", "job_id": "job1", "content_id": "content1", "stage": "STORY_SELECTION", "instructions": "Compare the candidates."}

    def tearDown(self): self.tmp.cleanup()

    def test_selects_candidate_and_preserves_candidate_ids(self):
        out = self.agent.select(self.handoff, self.candidates)
        self.assertEqual(out["structured_output"]["selected_candidate_id"], "story-1")
        self.assertEqual(self.provider.payload["context"]["selection_policy"]["evidence_and_fact_check_are_hard_gates"], True)

    def test_false_claim_cannot_be_selected(self):
        bad = candidate("story-1", verdict="false", severity="critical")
        self.provider.data = envelope({
            "decision": "select", "selected_candidate_id": "story-1",
            "assessments": [assessment(bad, "eligible")],
            "selection_rationale": "It is dramatic.", "decision_reasons": [], "limitations": []
        })
        with self.assertRaisesRegex(AgentRuntimeError, "cannot pass the fact-check gate"):
            self.agent.select(self.handoff, [bad])

    def test_reject_all_when_every_candidate_fails_gate(self):
        bad = candidate("story-1", verdict="false", severity="critical")
        data = {"decision": "reject_all", "selected_candidate_id": None,
                "assessments": [assessment(bad, "rejected")],
                "selection_rationale": "No candidate passes the evidence gate.",
                "decision_reasons": ["A central claim is false."], "limitations": []}
        self.provider.data = envelope(data)
        out = self.agent.select(self.handoff, [bad])
        self.assertEqual(out["structured_output"]["decision"], "reject_all")

    def test_requires_more_research_for_missing_sources(self):
        bad = candidate()
        bad["research_dossier"]["source_register"] = []
        with self.assertRaisesRegex(AgentRuntimeError, "no source register"):
            self.agent.select(self.handoff, [bad])

    def test_requires_exact_fact_check_claim_coverage(self):
        bad = candidate()
        bad["fact_check_report"]["claim_results"][0]["claim_text"] = "Altered wording"
        with self.assertRaisesRegex(AgentRuntimeError, "exactly cover"):
            self.agent.select(self.handoff, [bad])

    def test_rejects_unknown_source_references(self):
        bad = candidate()
        bad["fact_check_report"]["claim_results"][0]["supporting_source_ids"] = ["unseen"]
        with self.assertRaisesRegex(AgentRuntimeError, "not in its dossier"):
            self.agent.select(self.handoff, [bad])

    def test_audience_fit_only_when_configured(self):
        data = json.loads(self.provider.data)["structured_output"]
        data["assessments"][0]["scores"]["audience_fit"] = score()
        self.provider.data = envelope(data)
        with self.assertRaisesRegex(AgentRuntimeError, "scoring dimensions"):
            self.agent.select(self.handoff, self.candidates)

    def test_audience_fit_allowed_when_configured(self):
        data = json.loads(self.provider.data)["structured_output"]
        for item in data["assessments"]: item["scores"]["audience_fit"] = score()
        self.provider.data = envelope(data)
        out = self.agent.select(self.handoff, self.candidates, channel_config={"audience": "configured"})
        self.assertEqual(len(out["structured_output"]["assessments"]), 2)

    def test_requires_assessment_for_every_candidate(self):
        data = json.loads(self.provider.data)["structured_output"]
        data["assessments"] = data["assessments"][:1]
        self.provider.data = envelope(data)
        with self.assertRaisesRegex(AgentRuntimeError, "exactly one assessment"):
            self.agent.select(self.handoff, self.candidates)

    def test_conditional_selection_requires_actions(self):
        data = json.loads(self.provider.data)["structured_output"]
        data["assessments"][0]["eligibility"] = "conditional"
        data["assessments"][0]["required_actions"] = []
        self.provider.data = envelope(data)
        with self.assertRaisesRegex(AgentRuntimeError, "must include required actions"):
            self.agent.select(self.handoff, self.candidates)

    def test_rejects_duplicate_candidate_ids(self):
        with self.assertRaisesRegex(AgentRuntimeError, "unique"):
            self.agent.select(self.handoff, [self.candidates[0], self.candidates[0]])

if __name__ == "__main__":
    unittest.main()
