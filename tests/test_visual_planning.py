import unittest
from production_orchestrator.agent_runtime import AgentRuntimeError
from production_orchestrator.visual_planning import VisualPlanningAgent

SCRIPT={"scenes":[{"scene_id":"s1","purpose":"Opening","narration":"The event happened.","factual_content":True,"claim_ids":["c1"],"on_screen_text":["The event"]}]}
CANDIDATE={"research_dossier":{"claim_candidates":[{"claim_id":"c1","claim":"The event happened."}]},"fact_check_report":{"claim_results":[{"claim_id":"c1","claim_text":"The event happened.","verdict":"supported"}]}}
class Runtime:
 def __init__(self,out): self.out=out; self.called=False
 def run(self,*args): self.called=True; self.args=args; return {"status":"ready","summary":"Plan drafted.","structured_output":self.out}
def asset(aid,prompt):
 return {"asset_id":aid,"asset_type":"illustration","scene_ids":["s1"],"source_type":"ai_generated","rights_status":"unknown","creator":"","attribution":"","restrictions":["Label as AI-generated reconstruction."],"claim_ids":["c1"],"generation_prompt":prompt}
def output():
 return {"visual_style":"Cinematic documentary illustration","aspect_ratio":"9:16",
 "storyboard":[{"scene_id":"s1","narration":"The event happened.","claim_ids":["c1"],"shots":[
  {"shot_id":"s1-a","asset_id":"a1","duration_share":0.6,"visual_concept":"Establishing image.","visual_type":"ai_generated","shot_composition":"Wide shot","camera_motion":"slow_zoom","transition_in":"hard_cut","claim_ids":["c1"]},
  {"shot_id":"s1-b","asset_id":"a2","duration_share":0.4,"visual_concept":"Detail image.","visual_type":"ai_generated","shot_composition":"Close-up","camera_motion":"none","transition_in":"hard_cut","claim_ids":["c1"]}]}],
 "asset_manifest":[asset("a1","Wide illustrative view."),asset("a2","Close-up detail.")],
 "continuity_notes":["Keep illustrative."],"unresolved_asset_needs":[],"visual_risk_notes":["Label generated reconstruction."]}
class VisualPlanningTests(unittest.TestCase):
 def test_validates_multishot_plan_and_sends_rules(self):
  runtime=Runtime(output()); result=VisualPlanningAgent(runtime).plan({"handoff_id":"h","job_id":"job_1","content_id":"c","stage":"VISUAL_PLAN","instructions":"Plan visuals."},SCRIPT,CANDIDATE)
  self.assertEqual(result["status"],"ready"); self.assertTrue(runtime.called)
  rules=runtime.args[2]["visual_planning_rules"]
  self.assertTrue(rules["narrator_first"]); self.assertTrue(rules["normally_create_two_to_four_ordered_shots_per_scene"])
  self.assertTrue(rules["one_consistent_narrator_voice_for_the_entire_story"])
  self.assertTrue(rules["no_character_dialogue_or_separate_character_voice_by_default"])
 def test_rejects_narration_change(self):
  data=output(); data["storyboard"][0]["narration"]="Changed."
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_unfactchecked_claim(self):
  data=output(); data["storyboard"][0]["shots"][0]["claim_ids"]=["unknown"]
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_claim_from_another_script_scene(self):
  data=output(); data["storyboard"][0]["shots"][0]["claim_ids"]=["c2"]
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1","c2"})
 def test_rejects_asset_assigned_to_wrong_scene(self):
  data=output(); data["asset_manifest"][0]["scene_ids"]=["other-scene"]
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_unsupported_shot_transition(self):
  data=output(); data["storyboard"][0]["shots"][0]["transition_in"]="fade_up"
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_unsupported_camera_motion(self):
  data=output(); data["storyboard"][0]["shots"][0]["camera_motion"]="pan_left"
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_invalid_duration_share_total(self):
  data=output(); data["storyboard"][0]["shots"][0]["duration_share"]=0.3
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_missing_asset(self):
  data=output(); data["storyboard"][0]["shots"][0]["asset_id"]="missing"
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_missing_scene(self):
  data=output(); data["storyboard"]=[]
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_unverified_external_rights(self):
  data=output(); data["asset_manifest"][0].update({"source_type":"licensed_stock","rights_status":"verified"})
  data["storyboard"][0]["shots"][0]["visual_type"]="licensed_stock"
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
 def test_rejects_ai_asset_without_prompt(self):
  data=output(); data["asset_manifest"][0].pop("generation_prompt")
  with self.assertRaises(AgentRuntimeError): VisualPlanningAgent._validate(data,SCRIPT,{"c1"})
if __name__=="__main__": unittest.main()
