import unittest
from production_orchestrator.agent_runtime import AgentRuntimeError
from production_orchestrator.visual_planning import VisualPlanningAgent

SCRIPT={"scenes":[{"scene_id":"s1","purpose":"Opening","narration":"The event happened.","factual_content":True,"claim_ids":["c1"],"on_screen_text":["The event"]}]}
CANDIDATE={"research_dossier":{"claim_candidates":[{"claim_id":"c1","claim":"The event happened."}]},"fact_check_report":{"claim_results":[{"claim_id":"c1","claim_text":"The event happened.","verdict":"supported"}]}}
class Runtime:
 def __init__(self,out): self.out=out; self.called=False
 def run(self,*args): self.called=True; self.args=args; return {"status":"ready","summary":"Plan drafted.","structured_output":self.out}
def output():
 return {"visual_style":"Cinematic documentary illustration","aspect_ratio":"9:16","storyboard":[{"scene_id":"s1","start_seconds":0,"end_seconds":4,"narration":"The event happened.","visual_concept":"A restrained symbolic opening.","visual_type":"ai_generated","shot_composition":"Wide establishing shot","camera_motion":"Slow push in","transition":"Fade up","on_screen_text":["The event"],"claim_ids":["c1"],"asset_ids":["a1"]}],"asset_manifest":[{"asset_id":"a1","asset_type":"illustration","scene_ids":["s1"],"source_type":"ai_generated","rights_status":"unknown","creator":"","attribution":"","restrictions":["Label as AI-generated reconstruction."],"claim_ids":["c1"],"generation_prompt":"Clearly illustrative, non-photoreal scene; no real-person likeness."}],"continuity_notes":["Keep illustrative."],"unresolved_asset_needs":[],"visual_risk_notes":["Label generated reconstruction."]}
class VisualPlanningTests(unittest.TestCase):
 def test_validates_plan(self):
  runtime=Runtime(output()); r=VisualPlanningAgent(runtime).plan({"handoff_id":"h","job_id":"job_1","content_id":"c","stage":"VISUAL_PLAN","instructions":"Plan visuals."},SCRIPT,CANDIDATE)
  self.assertEqual(r["status"],"ready"); self.assertTrue(runtime.called)
  rules=runtime.args[2]["visual_planning_rules"]
  self.assertTrue(rules["narrator_first"])
  self.assertTrue(rules["one_consistent_narrator_voice_for_the_entire_story"])
  self.assertTrue(rules["visuals_illustrate_the_narration_not_replace_it"])
  self.assertTrue(rules["no_character_dialogue_or_separate_character_voice_by_default"])
  self.assertTrue(rules["show_people_only_when_the_narration_or_story_requires_them"])
 def test_rejects_narration_change(self):
  d=output(); d["storyboard"][0]["narration"]="Changed."
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(d,SCRIPT,{"c1"})
 def test_rejects_unfactchecked_claim(self):
  d=output(); d["storyboard"][0]["claim_ids"]=["unknown"]
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(d,SCRIPT,{"c1"})
 def test_rejects_missing_scene(self):
  d=output(); d["storyboard"]=[]
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(d,SCRIPT,{"c1"})
 def test_rejects_unverified_external_rights(self):
  d=output(); d["asset_manifest"][0].update({"source_type":"licensed_stock","rights_status":"verified"})
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(d,SCRIPT,{"c1"})
 def test_rejects_ai_asset_without_prompt(self):
  d=output(); d["asset_manifest"][0].pop("generation_prompt")
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(d,SCRIPT,{"c1"})
if __name__=="__main__": unittest.main()
