import json
import tempfile
import unittest
from pathlib import Path
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError, SkillRegistry
from production_orchestrator.trend_opportunity import TrendOpportunityAgent, SCORE_DIMENSIONS

def assessment(cid):
    return {
        "candidate_id": cid, "trend_status": "not_assessed",
        "opportunity_status": "insufficient_evidence", "evidence_ids": [],
        "demand_analysis": "No observed demand data was supplied.",
        "freshness_analysis": "No dated trend observations were supplied.",
        "competition_analysis": "No competitor observations were supplied.",
        "channel_fit_analysis": "Potential fit; validate with channel analytics.",
        "narrative_opportunity": "Assess a distinctive angle after research.",
        "counter_signals": ["Demand is unverified."], "risks": [],
        "scores": {d: {"value": 2 if d in ("demand","freshness") else 3,
                       "rationale": "Editorial estimate only; no trend evidence supplied.",
                       "evidence_ids": []} for d in SCORE_DIMENSIONS},
        "next_actions": ["Collect comparable platform and search-interest data."]
    }

def response():
    return json.dumps({
        "status":"ready","summary":"Assessment completed; trend evidence is insufficient.",
        "output_artifact_ids":[],"unresolved_items":["Collect current signals."],
        "notes":"No live trend search was performed.",
        "structured_output":{
            "checked_at":"2026-12-27",
            "evidence_coverage":{"status":"none","gaps":["No observations provided."],"signals_reviewed":[]},
            "assessments":[assessment("c1")],
            "recommendation":{"candidate_id":"c1","decision":"insufficient_evidence","rationale":"No demand observations are available."},
            "limitations":["This is not a live trend measurement."]
        }
    })

class FakeProvider:
    def __init__(self, raw): self.raw, self.context = raw, None
    def generate(self, *, system_prompt, user_prompt):
        self.context = json.loads(user_prompt.split("\n\n",1)[1])
        return self.raw

class TrendOpportunityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        root=Path(self.tmp.name); (root/"trend-opportunity").mkdir()
        (root/"trend-opportunity"/"SKILL.md").write_text("# skill",encoding="utf-8")
        self.provider=FakeProvider(response())
        self.agent=TrendOpportunityAgent(AgentRuntime(skills=SkillRegistry(root),provider=self.provider))
        self.handoff={"handoff_id":"h2","job_id":"j2","content_id":"c2","stage":"OPPORTUNITY_ANALYSIS","instructions":"Assess topics."}
        self.config={"niche":"technology","audience":"general viewers","language":"English"}
        self.candidates=[{"candidate_id":"c1","topic":"Example"}]
    def tearDown(self): self.tmp.cleanup()
    def test_no_signals_means_no_claim_of_trend(self):
        out=self.agent.analyze(self.handoff,self.config,self.candidates)
        self.assertEqual(out["structured_output"]["recommendation"]["decision"],"insufficient_evidence")
        self.assertEqual(self.provider.context["context"]["evidence"]["trend_evidence"],[])
    def test_requires_channel_config(self):
        with self.assertRaisesRegex(AgentRuntimeError,"configuration fields: audience, language"):
            self.agent.analyze(self.handoff,{"niche":"tech"},self.candidates)
        self.assertIsNone(self.provider.context)
    def test_rejects_bad_timestamp(self):
        signal={"signal_id":"s1","source_name":"Search","observed_at":"yesterday","signal_type":"search_interest"}
        with self.assertRaisesRegex(AgentRuntimeError,"ISO timestamp"):
            self.agent.analyze(self.handoff,self.config,self.candidates,trend_evidence=[signal])
    def test_rejects_duplicate_signal_ids(self):
        signal={"signal_id":"s1","source_name":"Search","observed_at":"2026-12-27T10:00:00Z","signal_type":"search_interest"}
        with self.assertRaisesRegex(AgentRuntimeError,"unique"):
            self.agent.analyze(self.handoff,self.config,self.candidates,trend_evidence=[signal,signal])
    def test_rejects_unprovided_evidence_reference(self):
        data=json.loads(response()); data["structured_output"]["assessments"][0]["evidence_ids"]=["unknown"]
        self.provider.raw=json.dumps(data)
        with self.assertRaisesRegex(AgentRuntimeError,"not supplied"):
            self.agent.analyze(self.handoff,self.config,self.candidates)
    def test_rejects_high_demand_without_evidence(self):
        data=json.loads(response()); data["structured_output"]["assessments"][0]["scores"]["demand"]["value"]=4
        self.provider.raw=json.dumps(data)
        with self.assertRaisesRegex(AgentRuntimeError,"cannot exceed 2"):
            self.agent.analyze(self.handoff,self.config,self.candidates)
    def test_rejects_unknown_recommendation(self):
        data=json.loads(response()); data["structured_output"]["recommendation"]["candidate_id"]="unknown"
        self.provider.raw=json.dumps(data)
        with self.assertRaisesRegex(AgentRuntimeError,"match an input"):
            self.agent.analyze(self.handoff,self.config,self.candidates)

if __name__=="__main__": unittest.main()
