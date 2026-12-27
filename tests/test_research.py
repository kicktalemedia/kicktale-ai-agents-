import json
import tempfile
import unittest
from pathlib import Path

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError, SkillRegistry
from production_orchestrator.research import ResearchAgent


def dossier():
    return {
        "research_brief": {"research_question":"What happened?","scope":"Defined period and geography","summary":"A provisional summary."},
        "source_register":[{"source_id":"s1"}],
        "claim_candidates":[{"claim_id":"cl1","claim":"A documented event occurred.","claim_type":"fact","confidence":"medium","evidence_notes":"One supplied source supports this; independent corroboration is still needed.","supporting_source_ids":["s1"],"contradicting_source_ids":[]}],
        "chronology":[{"date":"2026-01-01","event":"A documented event.","source_ids":["s1"]}],
        "disagreements":["The source does not resolve a disputed detail."],
        "research_gaps":["Find an independent primary record."],
        "limitations":["Only one source was supplied."],
        "supportable_angles":["A cautious account of the documented event."]
    }


def response(status="ready", include_claim=True):
    data=dossier()
    if not include_claim:
        data["claim_candidates"]=[]
        data["chronology"]=[]
    return json.dumps({"status":status,"summary":"Research dossier prepared.","output_artifact_ids":[],"unresolved_items":[],"notes":"Only supplied sources were analyzed.","structured_output":data})


class FakeProvider:
    def __init__(self, raw): self.raw=raw; self.payload=None
    def generate(self, *, system_prompt, user_prompt):
        self.payload=json.loads(user_prompt.split("\n\n",1)[1])
        return self.raw


class ResearchAgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        root=Path(self.tmp.name); (root/"research").mkdir()
        (root/"research"/"SKILL.md").write_text("# research",encoding="utf-8")
        self.provider=FakeProvider(response())
        self.agent=ResearchAgent(AgentRuntime(skills=SkillRegistry(root),provider=self.provider))
        self.handoff={"handoff_id":"h3","job_id":"j3","content_id":"c3","stage":"RESEARCH","instructions":"Build evidence dossier."}
        self.brief={"research_question":"What happened?","topic":"Example event","angle":"Evidence-led explanation"}
        self.source={"source_id":"s1","title":"Original record","source_type":"primary","accessed_at":"2026-12-27T10:00:00Z","independence_group":"archive-record-1","limitations":["Record covers only one part of the event."]}

    def tearDown(self): self.tmp.cleanup()

    def test_valid_dossier_preserves_supplied_source(self):
        out=self.agent.research(self.handoff,self.brief,source_material=[self.source])
        self.assertEqual(out["structured_output"]["source_register"],[{"source_id":"s1"}])
        self.assertEqual(self.provider.payload["context"]["research_mode"],"supplied_sources_only")

    def test_no_sources_requires_empty_evidence_outputs_and_needs_input(self):
        self.provider.raw=response(status="needs_input",include_claim=False)
        out=self.agent.research(self.handoff,self.brief)
        self.assertEqual(out["status"],"needs_input")
        self.assertEqual(out["structured_output"]["claim_candidates"],[])

    def test_rejects_claim_reference_to_unknown_source(self):
        data=dossier(); data["claim_candidates"][0]["supporting_source_ids"]=["unknown"]
        self.provider.raw=json.dumps({"status":"ready","summary":"x","output_artifact_ids":[],"unresolved_items":[],"notes":"","structured_output":data})
        with self.assertRaisesRegex(AgentRuntimeError,"supplied sources only"):
            self.agent.research(self.handoff,self.brief,source_material=[self.source])

    def test_rejects_missing_source_from_register(self):
        data=dossier(); data["source_register"]=[]
        self.provider.raw=json.dumps({"status":"ready","summary":"x","output_artifact_ids":[],"unresolved_items":[],"notes":"","structured_output":data})
        with self.assertRaisesRegex(AgentRuntimeError,"preserve every supplied source"):
            self.agent.research(self.handoff,self.brief,source_material=[self.source])

    def test_rejects_chronology_without_citations(self):
        data=dossier(); data["chronology"][0]["source_ids"]=[]
        self.provider.raw=json.dumps({"status":"ready","summary":"x","output_artifact_ids":[],"unresolved_items":[],"notes":"","structured_output":data})
        with self.assertRaisesRegex(AgentRuntimeError,"at least one supplied source"):
            self.agent.research(self.handoff,self.brief,source_material=[self.source])

    def test_rejects_invalid_source_timestamp(self):
        source=dict(self.source,accessed_at="last week")
        with self.assertRaisesRegex(AgentRuntimeError,"ISO timestamp"):
            self.agent.research(self.handoff,self.brief,source_material=[source])

    def test_requires_research_question(self):
        with self.assertRaisesRegex(AgentRuntimeError,"research_question"):
            self.agent.research(self.handoff,{"topic":"x","angle":"y"})

    def test_live_search_sources_flow_through_normal_research_validation(self):
        class FakeSearch:
            name = "fake-search"
            def __init__(self): self.queries = []
            def search(self, query, *, max_results=5):
                self.queries.append(query)
                return [{
                    "source_id": "s1", "title": "Original record", "url": "https://example.com/source",
                    "source_type": "other", "accessed_at": "2026-12-27T10:00:00Z",
                    "independence_group": "unassessed",
                    "limitations": ["Search discovery only; independence not assessed."],
                    "content": "Retrieved source text."
                }]
        search = FakeSearch()
        out = self.agent.research_from_web(
            self.handoff,
            dict(self.brief, search_queries=["first query", "second query"]),
            source_provider=search,
            max_results_per_query=3,
        )
        self.assertEqual(search.queries, ["first query", "second query"])
        self.assertEqual(out["structured_output"]["source_register"], [{"source_id": "s1"}])
        self.assertEqual(self.provider.payload["context"]["retrieval_metadata"]["provider"], "fake-search")
        self.assertTrue(self.provider.payload["context"]["retrieval_metadata"]["retrieval_is_not_independent_verification"])

if __name__=="__main__": unittest.main()
