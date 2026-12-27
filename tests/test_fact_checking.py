import json, tempfile, unittest
from pathlib import Path
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError, SkillRegistry
from production_orchestrator.fact_checking import FactCheckingAgent

def report(verdict="supported",refs=True):
    return {"audit_scope":{"coverage":"script_claims_only","artifact_id":"script-1","artifact_version":"v1","audited_layers":["script"]},
    "claim_results":[{"claim_id":"CL-001","claim_text":"The report states the event occurred in 2024.","verdict":verdict,"confidence":"medium" if refs else "not_assessed","rationale":"The supplied record supports the year; broader context remains unverified.","supporting_source_ids":["s1"] if refs else [],"contradicting_source_ids":[],"recommended_action":"keep" if refs else "pending","severity":"moderate","safe_wording":"The record dates the event to 2024."}],
    "overall_summary":"One claim reviewed against supplied material.","blockers":[],"coverage_limitations":["Only the supplied claim and evidence were reviewed."]}

class FakeProvider:
    def __init__(self,value,status="ready"): self.value=value; self.status=status; self.payload=None
    def generate(self,*,system_prompt,user_prompt):
        self.payload=json.loads(user_prompt.split("\n\n",1)[1])
        return json.dumps({"status":self.status,"summary":"Fact-check report prepared.","output_artifact_ids":[],"unresolved_items":[],"notes":"Only supplied material was considered.","structured_output":self.value})

class FactCheckingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); root=Path(self.tmp.name); (root/"fact-checking").mkdir()
        (root/"fact-checking"/"SKILL.md").write_text("# fact check",encoding="utf-8")
        self.provider=FakeProvider(report()); self.agent=FactCheckingAgent(AgentRuntime(skills=SkillRegistry(root),provider=self.provider))
        self.handoff={"handoff_id":"h4","job_id":"j4","content_id":"c4","stage":"FACT_CHECK","instructions":"Audit claims."}
        self.claims=[{"claim_id":"CL-001","text":"The report states the event occurred in 2024."}]
        self.source={"source_id":"s1","title":"Original archive record","source_type":"primary","independence_group":"archive-a","limitations":["Record does not establish causation."]}
    def tearDown(self): self.tmp.cleanup()
    def test_valid_audit_preserves_exact_claim_and_source_refs(self):
        out=self.agent.audit(self.handoff,self.claims,source_material=[self.source],audit_scope={"coverage":"script"})
        self.assertEqual(out["structured_output"]["claim_results"][0]["claim_text"],self.claims[0]["text"])
        self.assertEqual(self.provider.payload["context"]["evidence_mode"],"supplied_sources_only")
    def test_rejects_unknown_source_reference(self):
        data=report(); data["claim_results"][0]["supporting_source_ids"]=["unknown"]; self.provider.value=data
        with self.assertRaisesRegex(AgentRuntimeError,"supplied sources only"): self.agent.audit(self.handoff,self.claims,source_material=[self.source])
    def test_rejects_changed_claim_wording(self):
        data=report(); data["claim_results"][0]["claim_text"]="Changed claim"; self.provider.value=data
        with self.assertRaisesRegex(AgentRuntimeError,"exact input claim wording"): self.agent.audit(self.handoff,self.claims,source_material=[self.source])
    def test_requires_one_result_for_each_claim(self):
        data=report(); data["claim_results"]=[]; self.provider.value=data
        with self.assertRaisesRegex(AgentRuntimeError,"Every input claim"): self.agent.audit(self.handoff,self.claims,source_material=[self.source])
    def test_no_evidence_requires_needs_input_and_not_checked(self):
        self.provider.value=report("not_checked",False); self.provider.status="needs_input"
        out=self.agent.audit(self.handoff,self.claims)
        self.assertEqual(out["status"],"needs_input"); self.assertEqual(out["structured_output"]["claim_results"][0]["verdict"],"not_checked")
    def test_no_evidence_rejects_ready_status(self):
        self.provider.value=report("not_checked",False)
        with self.assertRaisesRegex(AgentRuntimeError,"must return needs_input"): self.agent.audit(self.handoff,self.claims)
    def test_no_evidence_rejects_false_verdict(self):
        self.provider.value=report("false",False); self.provider.status="needs_input"
        with self.assertRaisesRegex(AgentRuntimeError,"must remain not_checked"): self.agent.audit(self.handoff,self.claims)
    def test_rejects_duplicate_claim_ids(self):
        with self.assertRaisesRegex(AgentRuntimeError,"unique"): self.agent.audit(self.handoff,self.claims*2,source_material=[self.source])
    def test_requires_claims(self):
        with self.assertRaisesRegex(AgentRuntimeError,"non-empty"): self.agent.audit(self.handoff,[])
if __name__=="__main__": unittest.main()
