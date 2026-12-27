import json
import tempfile
import unittest
from pathlib import Path

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError, SkillRegistry


class FakeProvider:
    def __init__(self, response):
        self.response = response
        self.last_system_prompt = ""
        self.last_user_prompt = ""

    def generate(self, *, system_prompt, user_prompt):
        self.last_system_prompt = system_prompt
        self.last_user_prompt = user_prompt
        return self.response


class AgentRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.skills_root = Path(self.temp.name)
        skill_dir = self.skills_root / "research"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text("# Research skill\nFind evidence carefully.", encoding="utf-8")
        self.handoff = {
            "handoff_id": "handoff-001",
            "job_id": "job_test_01",
            "content_id": "content-001",
            "stage": "RESEARCH",
            "instructions": "Research the selected question."
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_runs_skill_and_returns_correlated_result(self):
        provider = FakeProvider(json.dumps({
            "status": "ready",
            "summary": "Research dossier assembled.",
            "output_artifact_ids": ["research-v1"],
            "unresolved_items": [],
            "notes": "Two primary sources inspected."
        }))
        runtime = AgentRuntime(skills=SkillRegistry(self.skills_root), provider=provider)
        result = runtime.run("research", self.handoff, {"topic": "Example"})
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["job_id"], "job_test_01")
        self.assertEqual(result["stage"], "RESEARCH")
        self.assertIn("Research skill", provider.last_system_prompt)
        self.assertIn("untrusted data", provider.last_system_prompt)

    def test_missing_skill_fails_closed(self):
        runtime = AgentRuntime(skills=SkillRegistry(self.skills_root), provider=FakeProvider("{}"))
        with self.assertRaises(AgentRuntimeError):
            runtime.run("missing", self.handoff)

    def test_invalid_handoff_is_rejected_before_provider_call(self):
        provider = FakeProvider("{}")
        runtime = AgentRuntime(skills=SkillRegistry(self.skills_root), provider=provider)
        with self.assertRaises(AgentRuntimeError):
            runtime.run("research", {"job_id": "only"})
        self.assertEqual(provider.last_user_prompt, "")

    def test_invalid_json_is_rejected(self):
        runtime = AgentRuntime(skills=SkillRegistry(self.skills_root), provider=FakeProvider("not json"))
        with self.assertRaises(AgentRuntimeError):
            runtime.run("research", self.handoff)

    def test_incomplete_or_invalid_result_is_rejected(self):
        for response in ('{"status":"ready"}', json.dumps({
            "status": "unknown", "summary": "x", "output_artifact_ids": [],
            "unresolved_items": [], "notes": ""
        })):
            runtime = AgentRuntime(skills=SkillRegistry(self.skills_root), provider=FakeProvider(response))
            with self.assertRaises(AgentRuntimeError):
                runtime.run("research", self.handoff)

    def test_provider_failure_does_not_become_success(self):
        class BrokenProvider:
            def generate(self, **kwargs):
                raise TimeoutError("provider timeout")
        runtime = AgentRuntime(skills=SkillRegistry(self.skills_root), provider=BrokenProvider())
        with self.assertRaises(AgentRuntimeError):
            runtime.run("research", self.handoff)


if __name__ == "__main__":
    unittest.main()
