import tempfile, unittest, hashlib, json
from production_orchestrator.engine import JsonJobStore, Orchestrator, WorkflowError
from production_orchestrator.pipeline import EarlyPipelineRunner

def sc(): return {"value":4,"rationale":"Editorial assessment."}
def cand(cid):
 return {"candidate_id":cid,"topic":"A documented event","angle":"An overlooked decision","audience_promise":"Explain it","hook_concept":"A choice","demand_signals":[],"evidence_leads":["record"],"counterpoints":[],"visual_opportunities":[],"format_fit":[],"risk_notes":[],"scores":{k:sc() for k in ("curiosity","distinctiveness","evidence_availability","narrative_potential","visual_potential","audience_fit","feasibility")}}
def src():
 return {"source_id":"s1","title":"Record","source_type":"primary","accessed_at":"2026-12-27T00:00:00Z","independence_group":"publisher","limitations":[],"url":"https://example.org","content":"Text"}
def dossier():
 return {"research_brief":{"research_question":"What happened?","scope":"Event","summary":"Summary"},"source_register":[{"source_id":"s1"}],"claim_candidates":[{"claim_id":"c1","claim":"The event happened.","claim_type":"fact","confidence":"medium","evidence_notes":"Record","supporting_source_ids":["s1"],"contradicting_source_ids":[]}],"chronology":[{"event":"Event happened","source_ids":["s1"]}],"disagreements":[],"research_gaps":[],"limitations":[],"supportable_angles":["An overlooked decision"]}
def report():
 return {"audit_scope":{"coverage":"claim_text_only"},"claim_results":[{"claim_id":"c1","claim_text":"The event happened.","verdict":"supported","confidence":"high","rationale":"Supported by record.","recommended_action":"keep","severity":"minor","supporting_source_ids":["s1"],"contradicting_source_ids":[]}],"overall_summary":"Supported.","blockers":[],"coverage_limitations":[]}
class Topic:
 def discover(self,*a): return {"status":"ready","summary":"shortlist","structured_output":{"candidates":[cand("a"),cand("b"),cand("c")]}}
class Trend:
 def analyze(self,h,c,cs,**kw): return {"status":"ready","summary":"assessed","structured_output":{"assessments":[{"candidate_id":x["candidate_id"]} for x in cs]}}
class Research:
 def research(self,h,b,*,source_material): return {"status":"ready","summary":"dossier","structured_output":dossier()}
class Fact:
 def audit(self,h,claims,*,source_material,audit_scope): return {"status":"ready","summary":"audit","structured_output":report()}
class Select:
 def __init__(self,decision="select",eligibility="eligible"): self.decision,self.eligibility=decision,eligibility
 def select(self,h,cs,**kw): return {"status":"ready","summary":"selection","structured_output":{"decision":self.decision,"selected_candidate_id":cs[0]["candidate_id"] if self.decision=="select" else None,"assessments":[{"candidate_id":c["candidate_id"],"eligibility":self.eligibility,"required_actions":[]} for c in cs]}}
class Editor:
 def __init__(self,decision="GO"): self.decision=decision
 def edit(self,h,candidate,*,channel_config):
  return {"status":"ready","summary":"edited","structured_output":{"decision":self.decision,"editorial_assessment":"Clear evidence-led narrative.","story_thesis":"The event illustrates a documented decision.","audience_promise":"Understand the decision.","beat_sheet":[{"beat_id":"b1","purpose":"Context","summary":"Explain the event.","claim_ids":["c1"]}],"evidence_to_beat_map":[{"beat_id":"b1","claim_ids":["c1"]}],"counterarguments":[],"exclusions_and_qualifications":[],"emotional_arc":"Curiosity to understanding.","visual_opportunities":["Use sourced documents."],"pacing_risks":[],"limitations":[]}}
class Writer:
 def write(self,h,brief,candidate,*,channel_config):
  return {"status":"ready","summary":"scripted","structured_output":{"working_title":"The Decision","title_alternatives":["A Different Choice"],"format":"configured","audience_promise":"Understand the decision.","hook":"One documented decision changed the story.","scenes":[{"scene_id":"scene-1","purpose":"Context","narration":"The event happened.","factual_content":True,"claim_ids":["c1"],"on_screen_text":["The event"]}],"pronunciation_notes":[],"ending_payoff":"Return to the opening question.","source_and_caveat_appendix":["Claim c1: The event happened."],"estimated_duration_seconds":30,"evaluation":{k:{"score":4,"rationale":"Meets the editorial standard."} for k in ("truthfulness","hook_clarity","narrative_coherence","emotional_relevance","natural_speech","pacing","originality","payoff","comprehension")},"limitations":[]}}
class PipelineTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.o=Orchestrator(JsonJobStore(self.tmp.name))
  self.o.create_job("job_pipeline_01","content",{"niche":"configured","audience":"configured","language":"English"})
 def tearDown(self): self.tmp.cleanup()
 def runner(self,selection=None,editor=None):
  return EarlyPipelineRunner(self.o,object(),topic_agent=Topic(),trend_agent=Trend(),research_agent=Research(),fact_check_agent=Fact(),selection_agent=selection or Select(),story_editor=editor or Editor(),scriptwriter=Writer())
 def materials(self): return {x:[src()] for x in ("a","b","c")}
 def test_runs_seven_stages_and_stops_for_human_script_review(self):
  r=self.runner().run("job_pipeline_01",source_material_by_candidate=self.materials())
  self.assertEqual(r["status"],"ready"); self.assertEqual(r["selected_candidate_id"],"a")
  self.assertEqual(r["current_stage"],"SCRIPT_REVIEW"); self.assertTrue(r["awaiting_human_script_review"])
  self.assertEqual([x["stage"] for x in self.o.get_job("job_pipeline_01")["stage_runs"]],["DISCOVERY","OPPORTUNITY_ANALYSIS","RESEARCH","FACT_CHECK","STORY_SELECTION","STORY_EDIT","SCRIPT"])

 def test_visual_planning_requires_exact_human_script_approval(self):
  job=self.o.get_job("job_pipeline_01")
  script={"working_title":"Approved title","scenes":[{"scene_id":"scene-1","narration":"Approved narration."}]}
  job["current_stage"]="VISUAL_PLAN"
  job["pipeline_outputs"]={"SCRIPT":{"structured_output":script},"SELECTED_CANDIDATE":{"candidate_id":"a"}}
  self.o.store.save(job)
  with self.assertRaises(WorkflowError):
   self.runner().run_visual_planning("job_pipeline_01")

 def test_visual_planning_rejects_a_different_script_version(self):
  job=self.o.get_job("job_pipeline_01")
  script={"working_title":"Approved title","scenes":[{"scene_id":"scene-1","narration":"Approved narration."}]}
  job["current_stage"]="SCRIPT_REVIEW"
  job["pipeline_outputs"]={"SCRIPT":{"structured_output":script},"SELECTED_CANDIDATE":{"candidate_id":"a"}}
  self.o.store.save(job)
  fingerprint=hashlib.sha256(json.dumps(script,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()
  self.o.approve_script("job_pipeline_01",fingerprint=fingerprint,reviewer="owner",approved=True)
  altered={**script,"working_title":"Unreviewed title"}
  with self.assertRaises(WorkflowError):
   self.runner().run_visual_planning("job_pipeline_01",approved_script=altered)
 def test_video_pipeline_dispatches_shot_plans_to_multishot_renderer(self):
  class ApprovedIntake:
   def validate_approved(self, manifest): return manifest
  class MultiShotEditor:
   def __init__(self): self.called = False
   def render_multishot(self, **kwargs):
    self.called = True
    return {"status":"ready","video_path":"rendered.mp4","shot_count":2}

  job=self.o.get_job("job_pipeline_01")
  job["current_stage"]="VIDEO_EDIT"
  script={"scenes":[{"scene_id":"scene-1","narration":"Approved narration."}]}
  visual={"storyboard":[{"scene_id":"scene-1","narration":"Approved narration.",
      "shots":[{"shot_id":"shot-1","asset_id":"asset-1","duration_seconds":1.0},
               {"shot_id":"shot-2","asset_id":"asset-2","duration_seconds":1.0}]}],
      "asset_manifest":[]}
  intake={"status":"approved","asset_paths":{"asset-1":"one.png","asset-2":"two.mp4"},
      "approved_asset_ids":["asset-1","asset-2"]}
  job["pipeline_outputs"]={"APPROVED_SCRIPT":script,
      "VISUAL_PLAN":{"structured_output":visual},
      "VOICEOVER":{"scene_audio":[{"scene_id":"scene-1"}]},
      "ASSET_INTAKE":intake}
  self.o.store.save(job)
  runner=self.runner()
  editor=MultiShotEditor()
  runner.video_editor=editor
  runner.asset_intake=ApprovedIntake()
  runner._finish=lambda *args: None
  result=runner.run_video_editing("job_pipeline_01")
  self.assertEqual(result["status"],"ready")
  self.assertTrue(editor.called)
  self.assertEqual(result["outputs"]["VIDEO_EDIT"]["shot_count"],2)

 def test_unified_dispatcher_stops_at_script_human_approval(self):
  job=self.o.get_job("job_pipeline_01")
  script={"working_title":"Review me","scenes":[{"scene_id":"scene-1","narration":"Approved narration."}]}
  job["current_stage"]="SCRIPT_REVIEW"
  job["pipeline_outputs"]={"SCRIPT":{"structured_output":script}}
  self.o.store.save(job)
  result=self.runner().advance_to_next_gate("job_pipeline_01")
  self.assertEqual(result["status"],"awaiting_approval")
  self.assertTrue(result["awaiting_human_script_review"])
  self.assertEqual(self.o.get_job("job_pipeline_01")["current_stage"],"SCRIPT_REVIEW")

 def test_unified_dispatcher_does_not_generate_media_without_provider(self):
  job=self.o.get_job("job_pipeline_01")
  job["current_stage"]="VIDEO_EDIT"
  job["pipeline_outputs"]={
   "APPROVED_SCRIPT":{"scenes":[{"scene_id":"scene-1","narration":"Approved narration."}]},
   "VISUAL_PLAN":{"structured_output":{"storyboard":[],"asset_manifest":[]}},
   "VOICEOVER":{"scene_audio":[]},
  }
  self.o.store.save(job)
  result=self.runner().advance_to_next_gate("job_pipeline_01")
  self.assertEqual(result["status"],"needs_input")
  self.assertTrue(result["awaiting_asset_files"])
  self.assertEqual(self.o.get_job("job_pipeline_01")["current_stage"],"VIDEO_EDIT")

 def test_requires_sources_before_research(self):
  r=self.runner().run("job_pipeline_01"); self.assertEqual(r["status"],"needs_input"); self.assertEqual(r["current_stage"],"RESEARCH")
 def test_reject_all_does_not_advance(self):
  r=self.runner(Select("reject_all")).run("job_pipeline_01",source_material_by_candidate=self.materials())
  self.assertEqual(r["current_stage"],"STORY_SELECTION"); self.assertEqual(self.o.get_job("job_pipeline_01")["stage_runs"][-1]["status"],"needs_revision")
 def test_conditional_story_does_not_advance(self):
  r=self.runner(Select(eligibility="conditional")).run("job_pipeline_01",source_material_by_candidate=self.materials())
  self.assertEqual(r["current_stage"],"STORY_SELECTION"); self.assertEqual(self.o.get_job("job_pipeline_01")["stage_runs"][-1]["status"],"needs_revision")
 def test_story_editor_revise_stops_before_script(self):
  r=self.runner(editor=Editor("REVISE")).run("job_pipeline_01",source_material_by_candidate=self.materials())
  self.assertEqual(r["current_stage"],"STORY_EDIT"); self.assertEqual(self.o.get_job("job_pipeline_01")["stage_runs"][-1]["status"],"needs_revision")
 def test_requires_channel_config(self):
  self.o.create_job("job_empty_config","content2",{})
  r=self.runner().run("job_empty_config"); self.assertEqual(r["status"],"needs_input"); self.assertEqual(self.o.get_job("job_empty_config")["current_stage"],"DISCOVERY")
if __name__=="__main__": unittest.main()
