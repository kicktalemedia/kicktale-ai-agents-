"""Serial orchestration for the first five evidence-first agents."""
from __future__ import annotations
import hashlib
from pathlib import Path
from typing import Any
from uuid import uuid4

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError
from production_orchestrator.engine import Orchestrator, WorkflowError
from production_orchestrator.topic_discovery import TopicDiscoveryAgent
from production_orchestrator.trend_opportunity import TrendOpportunityAgent
from production_orchestrator.research import ResearchAgent
from production_orchestrator.fact_checking import FactCheckingAgent
from production_orchestrator.story_selection import StorySelectionAgent
from production_orchestrator.story_editor import StoryEditorAgent
from production_orchestrator.scriptwriting import ScriptwritingAgent
from production_orchestrator.visual_planning import VisualPlanningAgent
from production_orchestrator.voiceover import VoiceoverAgent
from production_orchestrator.video_editing import FFmpegVideoEditor
from production_orchestrator.quality_control import QualityControlAgent
from production_orchestrator.packaging import PackagingAgent
from production_orchestrator.thumbnail import FFmpegThumbnailGenerator
from production_orchestrator.performance_learning import PerformanceLearningAgent
from production_orchestrator.asset_intake import AssetIntakeManager, AssetIntakeError
from production_orchestrator.visual_asset_generation import VisualAssetGenerator, VisualAssetGenerationError


class EarlyPipelineRunner:
    """Run Discovery -> Trend -> Research -> Fact Check -> Story Selection."""

    def __init__(self, orchestrator: Orchestrator, runtime: AgentRuntime, *,
                 topic_agent=None, trend_agent=None, research_agent=None,
                 fact_check_agent=None, selection_agent=None, story_editor=None, scriptwriter=None, visual_planner=None, voiceover_provider=None, video_editor=None, quality_control=None, packaging_agent=None, thumbnail_generator=None, visual_asset_provider=None, stock_asset_provider=None):
        self.orchestrator = orchestrator
        self.topic = topic_agent or TopicDiscoveryAgent(runtime)
        self.trend = trend_agent or TrendOpportunityAgent(runtime)
        self.research = research_agent or ResearchAgent(runtime)
        self.fact_check = fact_check_agent or FactCheckingAgent(runtime)
        self.selection = selection_agent or StorySelectionAgent(runtime)
        self.story_editor = story_editor or StoryEditorAgent(runtime)
        self.scriptwriter = scriptwriter or ScriptwritingAgent(runtime)
        self.visual_planner = visual_planner or VisualPlanningAgent(runtime)
        self.voiceover = VoiceoverAgent(voiceover_provider) if voiceover_provider is not None else None
        self.video_editor = video_editor or FFmpegVideoEditor()
        self.quality_control = quality_control or QualityControlAgent()
        self.packaging_agent = packaging_agent or PackagingAgent(runtime)
        self.thumbnail_generator = thumbnail_generator or FFmpegThumbnailGenerator()
        self.performance_learning = PerformanceLearningAgent(runtime)
        self.asset_intake = AssetIntakeManager()
        self.visual_asset_generator = (
            VisualAssetGenerator(visual_asset_provider, stock_provider=stock_asset_provider)
            if visual_asset_provider is not None or stock_asset_provider is not None else None
        )

    def run(self, job_id: str, *, trend_evidence=None, competitor_evidence=None,
            audience_feedback=None, source_provider=None,
            source_material_by_candidate=None, research_brief_overrides=None,
            editorial_constraints=None, max_results_per_query=5):
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "DISCOVERY":
            raise WorkflowError(f"Pipeline must start at DISCOVERY, not {job['current_stage']}.")
        channel = job.get("channel_config") or {}
        missing = [k for k in ("niche", "audience", "language")
                   if not isinstance(channel.get(k), str) or not channel[k].strip()]
        if missing:
            return {"job_id": job_id, "status": "needs_input",
                    "stopped_at": "DISCOVERY", "summary": "Missing channel configuration: " + ", ".join(missing)}
        outputs = job.get("pipeline_outputs", {})

        try:
            discovery = self.topic.discover(self._handoff(job, "DISCOVERY", "Create 3-5 distinct story candidates."), channel)
            if not self._advance(job_id, "DISCOVERY", discovery, outputs):
                return self._report(job_id, "DISCOVERY", discovery)
            candidates = discovery["structured_output"]["candidates"]

            trend = self.trend.analyze(
                self._handoff(job, "OPPORTUNITY_ANALYSIS", "Assess all candidates against supplied signals."),
                channel, candidates, trend_evidence=trend_evidence or [],
                competitor_evidence=competitor_evidence or [],
                audience_feedback=audience_feedback or [],
            )
            if not self._advance(job_id, "OPPORTUNITY_ANALYSIS", trend, outputs):
                return self._report(job_id, "OPPORTUNITY_ANALYSIS", trend)
            trend_map = {x["candidate_id"]: x for x in trend["structured_output"]["assessments"]}

            if source_provider is None and source_material_by_candidate is None:
                return self._stop(job_id, "RESEARCH", outputs,
                    "Provide a live source provider or source material for each candidate.")
            research_records = []
            for candidate in candidates:
                cid = candidate["candidate_id"]
                override = (research_brief_overrides or {}).get(cid, {})
                brief = {
                    "research_question": override.get("research_question") or
                        f"What reliable evidence establishes the events and context of {candidate['topic']} — {candidate['angle']}?",
                    "topic": candidate["topic"], "angle": candidate["angle"],
                    "search_queries": override.get("search_queries") or [
                        f"{candidate['topic']} primary sources",
                        f"{candidate['topic']} independent reporting",
                    ],
                }
                handoff = self._handoff(job, "RESEARCH", f"Research candidate {cid}; cite only supplied source records.")
                if source_provider is not None:
                    result = self.research.research_from_web(
                        handoff, brief, source_provider=source_provider,
                        max_results_per_query=max_results_per_query)
                else:
                    result = self.research.research(
                        handoff, brief, source_material=(source_material_by_candidate or {}).get(cid, []))
                if result.get("status") != "ready":
                    outputs["RESEARCH"] = research_records + [{"candidate_id": cid, "result": result}]
                    self._finish(job_id, "RESEARCH", result, outputs)
                    return self._report(job_id, "RESEARCH", result)
                dossier = result.get("structured_output", {})
                sources = result.get("source_material") if source_provider is not None else (source_material_by_candidate or {}).get(cid, [])
                if not sources:
                    return self._stop(job_id, "RESEARCH", outputs,
                        f"No full source records retained for candidate {cid}; fact checking cannot proceed.")
                research_records.append({"candidate_id": cid, "research_dossier": dossier, "source_material": sources})

            outputs["RESEARCH"] = research_records
            self._finish(job_id, "RESEARCH", {"status": "ready", "summary": "Research completed for all candidates."}, outputs)

            checked = []
            for record in research_records:
                cid, dossier = record["candidate_id"], record["research_dossier"]
                claims = dossier.get("claim_candidates", [])
                if not claims:
                    return self._stop(job_id, "FACT_CHECK", outputs,
                        f"Research produced no claims for {cid}; more evidence is needed.")
                result = self.fact_check.audit(
                    self._handoff(job, "FACT_CHECK", f"Audit every exact claim for {cid}."),
                    [{"claim_id": c["claim_id"], "text": c["claim"]} for c in claims],
                    source_material=record["source_material"],
                    audit_scope={"coverage": "research_claim_text_only",
                                 "artifact_id": f"{job_id}-{cid}-research", "artifact_version": "1"})
                if result.get("status") != "ready":
                    outputs["FACT_CHECK"] = checked + [{"candidate_id": cid, "result": result}]
                    self._finish(job_id, "FACT_CHECK", result, outputs)
                    return self._report(job_id, "FACT_CHECK", result)
                topic = next(c["topic"] for c in candidates if c["candidate_id"] == cid)
                angle = next(c["angle"] for c in candidates if c["candidate_id"] == cid)
                checked.append({"candidate_id": cid, "topic": topic, "angle": angle,
                    "research_dossier": dossier, "fact_check_report": result["structured_output"],
                    "trend_assessment": trend_map.get(cid)})

            outputs["FACT_CHECK"] = [{"candidate_id": x["candidate_id"], "fact_check_report": x["fact_check_report"]} for x in checked]
            self._finish(job_id, "FACT_CHECK", {"status": "ready", "summary": "All researched claims independently audited."}, outputs)

            selection = self.selection.select(
                self._handoff(job, "STORY_SELECTION", "Select the strongest eligible candidate or reject all."),
                checked, channel_config=channel, editorial_constraints=editorial_constraints or {})
            if selection.get("status") != "ready":
                self._finish(job_id, "STORY_SELECTION", selection, outputs)
                return self._report(job_id, "STORY_SELECTION", selection)
            report = selection["structured_output"]
            selected = report.get("selected_candidate_id")
            assessment = next((a for a in report["assessments"] if a["candidate_id"] == selected), None)
            if report["decision"] != "select" or (assessment and assessment["eligibility"] != "eligible"):
                reason = "No candidate selected." if report["decision"] != "select" else "Selected candidate is conditional; required actions must be resolved."
                self._finish(job_id, "STORY_SELECTION", {"status": "needs_revision", "summary": reason}, outputs)
                outputs["STORY_SELECTION"] = selection
                job = self.orchestrator.get_job(job_id)
                job["pipeline_outputs"] = outputs
                self.orchestrator.store.save(job)
                return self._report(job_id, "STORY_SELECTION", selection)
            outputs["STORY_SELECTION"] = selection
            self._finish(job_id, "STORY_SELECTION", {"status": "ready", "summary": "One evidence-eligible story selected."}, outputs)

            selected_candidate = next(x for x in checked if x["candidate_id"] == selected)
            outputs["SELECTED_CANDIDATE"] = selected_candidate
            editorial = self.story_editor.edit(
                self._handoff(job, "STORY_EDIT", "Create an evidence-mapped story brief for the selected candidate."),
                selected_candidate, channel_config=channel)
            if editorial.get("status") != "ready":
                outputs["STORY_EDIT"] = editorial
                self._finish(job_id, "STORY_EDIT", editorial, outputs)
                return self._report(job_id, "STORY_EDIT", editorial)
            editorial_brief = editorial["structured_output"]
            if editorial_brief.get("decision") != "GO":
                stage_status = "blocked" if editorial_brief.get("decision") == "REJECT" else "needs_revision"
                outputs["STORY_EDIT"] = editorial
                self._finish(job_id, "STORY_EDIT", {"status": stage_status, "summary": f"Story Editor decision: {editorial_brief.get('decision')}."}, outputs)
                return self._report(job_id, "STORY_EDIT", {"status": stage_status, "summary": "Story editing gate did not approve this angle."})
            outputs["STORY_EDIT"] = editorial
            self._finish(job_id, "STORY_EDIT", {"status": "ready", "summary": "Evidence-mapped story brief approved."}, outputs)

            script_result = self.scriptwriter.write(
                self._handoff(job, "SCRIPT", "Write natural narration using only the approved story brief and fact-checked claims."),
                editorial_brief, selected_candidate, channel_config=channel)
            if script_result.get("status") != "ready":
                outputs["SCRIPT"] = script_result
                self._finish(job_id, "SCRIPT", script_result, outputs)
                return self._report(job_id, "SCRIPT", script_result)
            outputs["SCRIPT"] = script_result
            self._finish(job_id, "SCRIPT", {"status": "ready", "summary": "Script drafted and structurally validated; awaiting human script review."}, outputs)
            current = self.orchestrator.get_job(job_id)["current_stage"]
            return {"job_id": job_id, "status": "ready", "current_stage": current,
                    "selected_candidate_id": selected,
                    "awaiting_human_script_review": current == "SCRIPT_REVIEW",
                    "outputs": outputs}
        except (AgentRuntimeError, WorkflowError) as exc:
            current = self.orchestrator.get_job(job_id)["current_stage"]
            if current in {"DISCOVERY", "OPPORTUNITY_ANALYSIS", "RESEARCH", "FACT_CHECK", "STORY_SELECTION", "STORY_EDIT", "SCRIPT"}:
                self._finish(job_id, current, {"status": "failed", "summary": f"{type(exc).__name__}: {exc}"}, outputs)
            return {"job_id": job_id, "status": "failed", "stopped_at": current,
                    "error": f"{type(exc).__name__}: {exc}", "outputs": outputs}


    def advance_to_next_gate(
        self, job_id: str, *,
        source_provider=None, source_material_by_candidate=None,
        trend_evidence=None, competitor_evidence=None, audience_feedback=None,
        research_brief_overrides=None, editorial_constraints=None,
        supplied_asset_paths=None, asset_approvals=None,
        voice_profile=None, platforms=None, reviewer_comments="",
        voiceover_output_dir="artifacts/voiceover",
        generated_asset_dir="artifacts/generated_assets",
        asset_intake_dir="artifacts/assets", video_output_dir="artifacts/video",
        qc_output_dir="artifacts/qc", packaging_output_dir="artifacts/packaging",
    ):
        """Advance the job through automated stages and stop at each human gate.

        This is the single resume entry point for the production workflow. It
        never approves scripts/assets/releases on the user's behalf and never
        publishes to a platform.
        """
        job = self.orchestrator.get_job(job_id)
        stage = job["current_stage"]

        if stage == "DISCOVERY":
            return self.run(
                job_id, source_provider=source_provider,
                source_material_by_candidate=source_material_by_candidate,
                trend_evidence=trend_evidence,
                competitor_evidence=competitor_evidence,
                audience_feedback=audience_feedback,
                research_brief_overrides=research_brief_overrides,
                editorial_constraints=editorial_constraints,
            )

        if stage == "SCRIPT_REVIEW":
            return {
                "job_id": job_id, "status": "awaiting_approval",
                "current_stage": stage, "awaiting_human_script_review": True,
                "summary": "Review and approve or reject the exact script version before production continues.",
                "outputs": job.get("pipeline_outputs", {}),
            }

        if stage == "SCRIPT":
            result = self.revise_script(job_id, reviewer_comments=reviewer_comments)
            result["awaiting_human_script_review"] = result.get("status") == "ready"
            return result

        if stage == "VISUAL_PLAN":
            result = self.run_visual_planning(job_id)
            if result.get("status") != "ready":
                return result

        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] == "VOICEOVER":
            result = self.run_voiceover(
                job_id, output_dir=voiceover_output_dir, voice_profile=voice_profile
            )
            if result.get("status") != "ready":
                return result

        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] == "VIDEO_EDIT":
            outputs = job.get("pipeline_outputs", {})
            intake = outputs.get("ASSET_INTAKE")
            if not isinstance(intake, dict):
                paths = supplied_asset_paths
                if paths is None and self.visual_asset_generator is not None:
                    generated = self.generate_visual_assets(
                        job_id, output_dir=generated_asset_dir
                    )
                    if generated.get("status") != "generated_awaiting_asset_intake_and_human_approval":
                        return generated
                    paths = generated.get("asset_paths")
                if paths is None:
                    return {
                        "job_id": job_id, "status": "needs_input",
                        "current_stage": "VIDEO_EDIT",
                        "summary": "Supply the planned media files or explicitly configure an image-generation and/or stock-video provider. No media provider is called unless configured.",
                        "awaiting_asset_files": True,
                    }
                inspected = self.inspect_visual_assets(
                    job_id, asset_paths=paths, output_dir=asset_intake_dir
                )
                return {
                    "job_id": job_id, "status": inspected.get("status", "needs_input"),
                    "current_stage": "VIDEO_EDIT",
                    "awaiting_human_asset_approval": inspected.get("awaiting_human_asset_approval", False),
                    "summary": "Assets inspected. Review the files and approve each exact SHA-256 before rendering.",
                    "asset_intake": inspected,
                }

            if intake.get("status") == "awaiting_approval" and asset_approvals is None:
                return {
                    "job_id": job_id, "status": "awaiting_approval",
                    "current_stage": "VIDEO_EDIT",
                    "awaiting_human_asset_approval": True,
                    "assets": intake.get("assets", []),
                    "summary": "Human approval of every exact asset hash is required before rendering.",
                }

            result = self.run_video_editing(
                job_id, asset_approvals=asset_approvals,
                output_dir=video_output_dir,
            )
            if result.get("status") != "ready":
                return result

        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] == "QC":
            result = self.run_quality_control(job_id, output_dir=qc_output_dir)
            if result.get("status") != "ready":
                return result

        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] == "PACKAGING":
            result = self.run_packaging(
                job_id, platforms=platforms, output_dir=packaging_output_dir
            )
            if result.get("status") != "ready":
                return result

        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] == "FINAL_HUMAN_APPROVAL":
            if not job.get("release_fingerprint"):
                result = self.prepare_release_candidate(job_id)
                return {
                    **result,
                    "status": "awaiting_approval",
                    "awaiting_human_final_video_approval": True,
                    "summary": "Release files are fingerprinted. Watch the complete video and approve this exact release before publishing.",
                }
            return {
                "job_id": job_id, "status": "awaiting_approval",
                "current_stage": "FINAL_HUMAN_APPROVAL",
                "release_fingerprint": job.get("release_fingerprint"),
                "release_artifacts": job.get("release_artifacts", []),
                "awaiting_human_final_video_approval": True,
            }

        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] == "PUBLISH":
            return {
                "job_id": job_id, "status": "needs_input",
                "current_stage": "PUBLISH",
                "summary": "The exact release is approved. A platform-specific publishing connector and explicit publishing action are still required.",
                "publishing_blocked_until_connector": True,
            }

        return {
            "job_id": job_id, "status": job.get("status", "active"),
            "current_stage": job.get("current_stage"),
            "summary": "No automated action is available for the current workflow state.",
            "outputs": job.get("pipeline_outputs", {}),
        }

    def revise_script(self, job_id: str, *, reviewer_comments: str = ""):
        """Generate a new script version after a human rejects the previous draft."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "SCRIPT":
            raise WorkflowError("Script revision is available only after a rejected script review.")
        review = job.get("script_approval") or {}
        if review.get("approved") is not False:
            raise WorkflowError("A rejected human script review is required before revision.")
        outputs = job.get("pipeline_outputs", {})
        editorial = (outputs.get("STORY_EDIT") or {}).get("structured_output")
        candidate = outputs.get("SELECTED_CANDIDATE")
        if not isinstance(editorial, dict) or not isinstance(candidate, dict):
            return self._stop(job_id, "SCRIPT", outputs, "The approved story brief and selected candidate are required.")
        try:
            instructions = "Revise the previous script using this human feedback. Preserve factual claim traceability and do not introduce unsupported facts. Reviewer feedback: " + reviewer_comments
            result = self.scriptwriter.write(
                self._handoff(job, "SCRIPT", instructions),
                editorial, candidate, channel_config=job.get("channel_config") or {})
            if result.get("status") == "ready":
                outputs["SCRIPT"] = result
                outputs.pop("APPROVED_SCRIPT", None)
                job["script_approval"] = None
                job["pipeline_outputs"] = outputs
                self.orchestrator.store.save(job)
            self._finish(job_id, "SCRIPT", result, outputs)
            return {"job_id": job_id, "status": result.get("status", "failed"),
                    "current_stage": self.orchestrator.get_job(job_id)["current_stage"],
                    "awaiting_human_script_review": result.get("status") == "ready",
                    "outputs": outputs}
        except (AgentRuntimeError, WorkflowError) as exc:
            current = self.orchestrator.get_job(job_id)["current_stage"]
            if current == "SCRIPT":
                self._finish(job_id, current, {"status": "failed",
                    "summary": f"{type(exc).__name__}: {exc}"}, outputs)
            return {"job_id": job_id, "status": "failed", "stopped_at": current,
                    "error": f"{type(exc).__name__}: {exc}", "outputs": outputs}

    def run_visual_planning(self, job_id: str, *, approved_script=None):
        """Run only after a human has completed SCRIPT_REVIEW."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "VISUAL_PLAN":
            raise WorkflowError(f"Visual Planning requires VISUAL_PLAN after human script review; current stage is {job['current_stage']}.")
        outputs = job.get("pipeline_outputs", {})
        script = outputs.get("APPROVED_SCRIPT")
        if not self.orchestrator.can_plan_visuals(job):
            raise WorkflowError("Visual Planning is blocked until the exact script version is approved by a human.")
        if approved_script is not None and (
            not isinstance(approved_script, dict) or
            self._script_fingerprint(approved_script) != self._script_fingerprint(script)
        ):
            raise WorkflowError("The supplied script differs from the human-approved script version.")
        candidate = outputs.get("SELECTED_CANDIDATE")
        if not isinstance(script, dict) or not isinstance(candidate, dict):
            return self._stop(job_id, "VISUAL_PLAN", outputs, "Human-approved script and selected evidence dossier are required.")
        try:
            result = self.visual_planner.plan(
                self._handoff(job, "VISUAL_PLAN", "Create a claim-traceable storyboard and rights-aware asset manifest."),
                script, candidate, channel_config=job.get("channel_config") or {})
            if result.get("status") != "ready":
                outputs["VISUAL_PLAN"] = result
                self._finish(job_id, "VISUAL_PLAN", result, outputs)
                return self._report(job_id, "VISUAL_PLAN", result)
            outputs["APPROVED_SCRIPT"] = script
            outputs["VISUAL_PLAN"] = result
            self._finish(job_id, "VISUAL_PLAN", {"status":"ready","summary":"Storyboard and rights-aware asset manifest validated; no media has been generated or downloaded."}, outputs)
            return {"job_id":job_id,"status":"ready","current_stage":self.orchestrator.get_job(job_id)["current_stage"],"outputs":outputs}
        except (AgentRuntimeError, WorkflowError) as exc:
            current = self.orchestrator.get_job(job_id)["current_stage"]
            if current == "VISUAL_PLAN":
                self._finish(job_id,current,{"status":"failed","summary":f"{type(exc).__name__}: {exc}"},outputs)
            return {"job_id":job_id,"status":"failed","stopped_at":current,"error":f"{type(exc).__name__}: {exc}","outputs":outputs}


    def run_voiceover(self, job_id: str, *, output_dir="artifacts/voiceover", voice_profile=None):
        """Generate scene-level narration audio only from the script approved by a human."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "VOICEOVER":
            raise WorkflowError(f"Voiceover requires VOICEOVER after visual planning; current stage is {job['current_stage']}.")
        outputs = job.get("pipeline_outputs", {})
        script = outputs.get("APPROVED_SCRIPT")
        visual_plan = outputs.get("VISUAL_PLAN")
        if self.voiceover is None:
            return self._stop(job_id, "VOICEOVER", outputs,
                "Configure a local TTS provider (Piper) and pass it to the pipeline runner.")
        if not isinstance(script, dict) or not isinstance(visual_plan, dict):
            return self._stop(job_id, "VOICEOVER", outputs,
                "Human-approved script and completed visual plan are required.")
        try:
            result = self.voiceover.generate(
                script, output_dir=output_dir, voice_profile=voice_profile or {})
            outputs["VOICEOVER"] = result
            self._finish(job_id, "VOICEOVER", {"status": "ready",
                "summary": "Scene-level narration audio generated and checked against the approved script."}, outputs)
            return {"job_id": job_id, "status": "ready",
                "current_stage": self.orchestrator.get_job(job_id)["current_stage"],
                "outputs": outputs}
        except (AgentRuntimeError, WorkflowError, OSError, ValueError, RuntimeError) as exc:
            current = self.orchestrator.get_job(job_id)["current_stage"]
            if current == "VOICEOVER":
                self._finish(job_id, current, {"status": "failed",
                    "summary": f"{type(exc).__name__}: {exc}"}, outputs)
            return {"job_id": job_id, "status": "failed", "stopped_at": current,
                "error": f"{type(exc).__name__}: {exc}", "outputs": outputs}


    def generate_visual_assets(self, job_id: str, *, output_dir="artifacts/generated_assets", supplied_asset_paths=None):
        """Generate planned AI visuals after voiceover; human asset approval remains mandatory."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "VIDEO_EDIT":
            raise WorkflowError(f"Visual asset generation requires VIDEO_EDIT after voiceover; current stage is {job['current_stage']}.")
        if self.visual_asset_generator is None:
            raise WorkflowError("No image-generation provider is configured. Inject GeminiImageProvider explicitly.")
        outputs = job.get("pipeline_outputs", {})
        visual_result = outputs.get("VISUAL_PLAN", {})
        visual_plan = visual_result.get("structured_output") if isinstance(visual_result, dict) else None
        if not isinstance(visual_plan, dict):
            raise WorkflowError("A completed visual plan is required before image generation.")
        try:
            result = self.visual_asset_generator.generate(
                visual_plan=visual_plan, output_dir=output_dir,
                supplied_asset_paths=supplied_asset_paths or {})
            outputs["VISUAL_ASSET_GENERATION"] = result
            job["pipeline_outputs"] = outputs
            self.orchestrator.store.save(job)
            return {"job_id": job_id, **result,
                    "next_step": "Inspect assets and obtain exact-hash human approval before video rendering."}
        except VisualAssetGenerationError as exc:
            return {"job_id": job_id, "status": "needs_input", "error": str(exc)}

    def inspect_visual_assets(self, job_id: str, *, asset_paths, output_dir="artifacts/assets"):
        """Inspect local scene assets and produce exact hashes for human approval."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "VIDEO_EDIT":
            raise WorkflowError(f"Asset intake requires VIDEO_EDIT; current stage is {job['current_stage']}.")
        outputs = job.get("pipeline_outputs", {})
        visual_result = outputs.get("VISUAL_PLAN", {})
        visual_plan = visual_result.get("structured_output") if isinstance(visual_result, dict) else None
        if not isinstance(visual_plan, dict):
            raise WorkflowError("A completed visual plan is required before asset intake.")
        try:
            manifest = self.asset_intake.inspect(
                visual_plan=visual_plan, asset_paths=asset_paths, output_dir=output_dir)
            outputs["ASSET_INTAKE"] = manifest
            job["pipeline_outputs"] = outputs
            self.orchestrator.store.save(job)
            return {"job_id": job_id, "status": manifest["status"],
                    "awaiting_human_asset_approval": True,
                    "assets": manifest["assets"], "manifest_path": manifest["manifest_path"]}
        except AssetIntakeError as exc:
            return {"job_id": job_id, "status": "needs_input", "error": str(exc)}

    def run_video_editing(self, job_id: str, *, asset_paths=None, asset_approvals=None, output_dir="artifacts/video",
                          approved_asset_ids=None, width=None, height=None, transition="fade",
                          transition_seconds=0.25, background_music_path=None, music_volume=0.16,
                          sound_effects=None, camera_motion="slow_zoom", burn_captions=False,
                          caption_font_size=22, caption_margin_vertical=150):
        """Render the video only from the approved script, validated voiceover, and resolved assets."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "VIDEO_EDIT":
            raise WorkflowError(f"Video Editing requires VIDEO_EDIT after voiceover; current stage is {job['current_stage']}.")
        outputs = job.get("pipeline_outputs", {})
        script = outputs.get("APPROVED_SCRIPT")
        visual_result = outputs.get("VISUAL_PLAN", {})
        visual_plan = visual_result.get("structured_output") if isinstance(visual_result, dict) else None
        voiceover = outputs.get("VOICEOVER")
        if not isinstance(script, dict) or not isinstance(visual_plan, dict) or not isinstance(voiceover, dict):
            return self._stop(job_id, "VIDEO_EDIT", outputs,
                "Approved script, completed visual plan, and voiceover manifest are required.")
        try:
            intake = outputs.get("ASSET_INTAKE")
            if not isinstance(intake, dict) or intake.get("status") not in {"awaiting_approval", "approved"}:
                if asset_paths is None:
                    return {"job_id": job_id, "status": "needs_input", "stopped_at": "VIDEO_EDIT",
                            "summary": "Inspect visual assets first, then approve each exact file hash.",
                            "current_stage": "VIDEO_EDIT"}
                inspected = self.inspect_visual_assets(job_id, asset_paths=asset_paths)
                return {"job_id": job_id, "status": inspected.get("status", "needs_input"),
                        "stopped_at": "VIDEO_EDIT",
                        "summary": "Asset inspection complete; human approval is required before rendering.",
                        "current_stage": "VIDEO_EDIT", "asset_intake": inspected}
            if approved_asset_ids is not None:
                raise AssetIntakeError("Bare approved_asset_ids are no longer accepted; provide hash-bound asset_approvals.")
            if intake["status"] == "awaiting_approval":
                if not isinstance(asset_approvals, dict):
                    return {"job_id": job_id, "status": "needs_input", "stopped_at": "VIDEO_EDIT",
                            "summary": "Provide a human approval record for every inspected asset, including its exact SHA-256.",
                            "current_stage": "VIDEO_EDIT", "assets": intake.get("assets", [])}
                approved_intake = self.asset_intake.approve(intake, approvals=asset_approvals)
                outputs["ASSET_INTAKE"] = approved_intake
                job["pipeline_outputs"] = outputs
                self.orchestrator.store.save(job)
            else:
                if asset_approvals is not None:
                    raise AssetIntakeError("Assets are already approved; inspect again before changing any approval.")
                approved_intake = self.asset_intake.validate_approved(intake)
            asset_paths = approved_intake["asset_paths"]
            approved_ids = set(approved_intake["approved_asset_ids"])
            job["pipeline_outputs"] = outputs
            self.orchestrator.store.save(job)
            uses_shot_plan = any(
                isinstance(scene, dict) and "shots" in scene
                for scene in visual_plan.get("storyboard", [])
            )
            if uses_shot_plan:
                if background_music_path is not None or sound_effects or burn_captions:
                    raise WorkflowError(
                        "The multi-shot renderer currently exports narration and SRT captions only; "
                        "music, sound effects, and burned-in captions are not yet supported."
                    )
                if transition == "cross_dissolve":
                    raise WorkflowError(
                        "The multi-shot renderer currently supports hard cuts only."
                    )
                render_multishot = getattr(self.video_editor, "render_multishot", None)
                if not callable(render_multishot):
                    raise WorkflowError("The configured video editor does not support multi-shot rendering.")
                result = render_multishot(
                    approved_script=script, visual_plan=visual_plan,
                    voiceover_manifest=voiceover, asset_paths=asset_paths,
                    output_dir=output_dir, approved_asset_ids=approved_ids,
                    width=width, height=height, camera_motion=camera_motion)
            else:
                result = self.video_editor.render(
                    approved_script=script, visual_plan=visual_plan,
                    voiceover_manifest=voiceover, asset_paths=asset_paths,
                    output_dir=output_dir, approved_asset_ids=approved_ids,
                    width=width, height=height, transition=transition,
                    transition_seconds=transition_seconds, background_music_path=background_music_path,
                    music_volume=music_volume, sound_effects=sound_effects,
                    camera_motion=camera_motion, burn_captions=burn_captions,
                    caption_font_size=caption_font_size, caption_margin_vertical=caption_margin_vertical)
            outputs["VIDEO_EDIT"] = result
            self._finish(job_id, "VIDEO_EDIT", {"status": "ready",
                "summary": "MP4 assembled and inspected; human QC is still required."}, outputs)
            return {"job_id": job_id, "status": "ready",
                "current_stage": self.orchestrator.get_job(job_id)["current_stage"],
                "outputs": outputs}
        except (AgentRuntimeError, WorkflowError, OSError, ValueError, RuntimeError) as exc:
            current = self.orchestrator.get_job(job_id)["current_stage"]
            if current == "VIDEO_EDIT":
                self._finish(job_id, current, {"status": "failed",
                    "summary": f"{type(exc).__name__}: {exc}"}, outputs)
            return {"job_id": job_id, "status": "failed", "stopped_at": current,
                "error": f"{type(exc).__name__}: {exc}", "outputs": outputs}


    def run_quality_control(self, job_id: str, *, output_dir="artifacts/qc"):
        """Run deterministic media checks; a human still approves editorial quality."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "QC":
            raise WorkflowError(f"Quality Control requires QC after video editing; current stage is {job['current_stage']}.")
        outputs = job.get("pipeline_outputs", {})
        script = outputs.get("APPROVED_SCRIPT")
        visual_result = outputs.get("VISUAL_PLAN", {})
        visual_plan = visual_result.get("structured_output") if isinstance(visual_result, dict) else None
        video_edit = outputs.get("VIDEO_EDIT")
        if not isinstance(script, dict) or not isinstance(visual_plan, dict) or not isinstance(video_edit, dict):
            return self._stop(job_id, "QC", outputs,
                "Approved script, visual plan, and rendered video are required for QC.")
        try:
            report = self.quality_control.inspect(
                approved_script=script, visual_plan=visual_plan,
                video_edit=video_edit, output_dir=output_dir)
            outputs["QC"] = report
            status = "ready" if report["status"] == "ready" else "blocked"
            self._finish(job_id, "QC", {"status": status,
                "summary": "Technical checks passed; human review remains mandatory." if status == "ready"
                else "Technical quality checks failed: " + ", ".join(report["failed_checks"])}, outputs)
            return {"job_id": job_id, "status": status,
                "current_stage": self.orchestrator.get_job(job_id)["current_stage"],
                "outputs": outputs}
        except (AgentRuntimeError, WorkflowError, OSError, ValueError, RuntimeError) as exc:
            current = self.orchestrator.get_job(job_id)["current_stage"]
            if current == "QC":
                self._finish(job_id, current, {"status": "failed",
                    "summary": f"{type(exc).__name__}: {exc}"}, outputs)
            return {"job_id": job_id, "status": "failed", "stopped_at": current,
                "error": f"{type(exc).__name__}: {exc}", "outputs": outputs}


    def run_packaging(self, job_id: str, *, platforms=None, output_dir="artifacts/packaging",
                      thumbnail_font_path=None):
        """Create publishing metadata and a frame-based thumbnail after technical QC."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "PACKAGING":
            raise WorkflowError(f"Packaging requires PACKAGING after QC; current stage is {job['current_stage']}.")
        outputs = job.get("pipeline_outputs", {})
        channel = job.get("channel_config") or {}
        targets = platforms or channel.get("platforms")
        if not isinstance(targets, list) or not targets:
            return self._stop(job_id, "PACKAGING", outputs,
                "Set channel_config.platforms or pass a target platforms list before packaging.")
        script = outputs.get("APPROVED_SCRIPT")
        visual_result = outputs.get("VISUAL_PLAN", {})
        visual_plan = visual_result.get("structured_output") if isinstance(visual_result, dict) else None
        video_edit = outputs.get("VIDEO_EDIT")
        qc_report = outputs.get("QC")
        if not all(isinstance(x, dict) for x in (script, visual_plan, video_edit, qc_report)):
            return self._stop(job_id, "PACKAGING", outputs,
                "Approved script, visual plan, rendered video, and QC report are required.")
        try:
            result = self.packaging_agent.package(
                self._handoff(job, "PACKAGING", "Create accurate titles, platform metadata, and thumbnail briefs."),
                approved_script=script, visual_plan=visual_plan, video_edit=video_edit,
                qc_report=qc_report, channel_config=channel, platforms=targets,
                output_dir=output_dir)
            if result.get("status") != "ready":
                outputs["PACKAGING"] = result
                self._finish(job_id, "PACKAGING", result, outputs)
                return self._report(job_id, "PACKAGING", result)
            data = result["structured_output"]
            brief = data["thumbnail_briefs"][0]
            width = int(video_edit.get("width", 1080))
            height = int(video_edit.get("height", 1920))
            timestamp = min(max(float(video_edit.get("duration_seconds", 1)) / 2, 0), max(float(video_edit.get("duration_seconds", 1)) - 0.1, 0))
            thumbnail_path = self.thumbnail_generator.generate(
                video_path=video_edit["video_path"],
                output_path=Path(output_dir) / "thumbnail.jpg",
                timestamp_seconds=timestamp, width=width, height=height,
                text_overlay=brief.get("text_overlay", ""),
                font_path=thumbnail_font_path)
            result["thumbnail_path"] = thumbnail_path
            outputs["PACKAGING"] = result
            self._finish(job_id, "PACKAGING", {"status": "ready",
                "summary": "Publishing package and thumbnail created; awaiting final human release approval."}, outputs)
            return {"job_id": job_id, "status": "ready",
                "current_stage": self.orchestrator.get_job(job_id)["current_stage"],
                "outputs": outputs}
        except (AgentRuntimeError, WorkflowError, OSError, ValueError, RuntimeError) as exc:
            current = self.orchestrator.get_job(job_id)["current_stage"]
            if current == "PACKAGING":
                self._finish(job_id, current, {"status": "failed",
                    "summary": f"{type(exc).__name__}: {exc}"}, outputs)
            return {"job_id": job_id, "status": "failed", "stopped_at": current,
                "error": f"{type(exc).__name__}: {exc}", "outputs": outputs}



    def run_performance_review(self, job_id: str, *, metrics, reporting_window,
                               data_sources, baseline_metrics=None,
                               audience_feedback_themes=None, video_context=None,
                               output_dir="artifacts/performance"):
        """Analyze real post-publication metrics without inventing missing analytics."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "PERFORMANCE_REVIEW":
            raise WorkflowError("Performance Learning requires PERFORMANCE_REVIEW after publication.")
        published_record = job.get("published_record")
        if not isinstance(published_record, dict):
            return self._stop(job_id, "PERFORMANCE_REVIEW", job.get("pipeline_outputs", {}),
                              "A verified published record is required before performance analysis.")
        outputs = job.get("pipeline_outputs", {})
        try:
            result = self.performance_learning.review(
                self._handoff(job, "PERFORMANCE_REVIEW",
                    "Analyze only the supplied platform metrics; distinguish observations from hypotheses."),
                published_record=published_record, metrics=metrics,
                reporting_window=reporting_window, data_sources=data_sources,
                baseline_metrics=baseline_metrics or {},
                audience_feedback_themes=audience_feedback_themes or [],
                video_context=video_context or {})
            if result.get("status") != "ready":
                outputs["PERFORMANCE_REVIEW"] = result
                self._finish(job_id, "PERFORMANCE_REVIEW", result, outputs)
                return self._report(job_id, "PERFORMANCE_REVIEW", result)
            outputs["PERFORMANCE_REVIEW"] = result
            self._finish(job_id, "PERFORMANCE_REVIEW", {
                "status": "ready",
                "summary": "Performance review recorded using supplied analytics; recommendations are hypotheses, not guarantees."
            }, outputs)
            return {"job_id": job_id, "status": "ready",
                    "current_stage": self.orchestrator.get_job(job_id)["current_stage"],
                    "outputs": outputs}
        except (AgentRuntimeError, WorkflowError, OSError, ValueError) as exc:
            current = self.orchestrator.get_job(job_id)["current_stage"]
            if current == "PERFORMANCE_REVIEW":
                self._finish(job_id, current, {"status": "failed",
                    "summary": f"{type(exc).__name__}: {exc}"}, outputs)
            return {"job_id": job_id, "status": "failed", "stopped_at": current,
                    "error": f"{type(exc).__name__}: {exc}", "outputs": outputs}

    def prepare_release_candidate(self, job_id: str):
        """Hash the exact final video/package assets for the human approval gate."""
        job = self.orchestrator.get_job(job_id)
        if job["current_stage"] != "FINAL_HUMAN_APPROVAL":
            raise WorkflowError("Release candidate can only be prepared at FINAL_HUMAN_APPROVAL.")
        outputs = job.get("pipeline_outputs", {})
        video = outputs.get("VIDEO_EDIT", {})
        packaging = outputs.get("PACKAGING", {})
        required = [
            ("rendered_video", video.get("video_path")),
            ("captions", video.get("captions_path")),
            ("thumbnail", packaging.get("thumbnail_path")),
            ("publishing_package", packaging.get("publishing_package_path")),
        ]
        artifacts = []
        for artifact_type, raw_path in required:
            if not isinstance(raw_path, str) or not raw_path.strip():
                raise WorkflowError(f"Release candidate is missing the {artifact_type} file path.")
            path = Path(raw_path).expanduser().resolve()
            if not path.is_file() or path.stat().st_size == 0:
                raise WorkflowError(f"Release candidate file is missing or empty: {artifact_type}.")
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            sha = digest.hexdigest()
            artifacts.append({
                "artifact_id": f"{job_id}-{artifact_type}-{sha[:12]}",
                "artifact_type": artifact_type,
                "sha256": sha,
            })
        updated = self.orchestrator.set_release_candidate(job_id, artifacts)
        return {
            "job_id": job_id,
            "status": updated["status"],
            "current_stage": updated["current_stage"],
            "release_fingerprint": updated["release_fingerprint"],
            "release_artifacts": updated["release_artifacts"],
            "awaiting_human_approval": updated["current_stage"] == "FINAL_HUMAN_APPROVAL",
        }

    @staticmethod
    def _script_fingerprint(script):
        import hashlib, json
        payload = json.dumps(script, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @staticmethod
    def _handoff(job, stage, instructions):
        return {"handoff_id": f"{job['job_id']}-{stage.lower()}-{uuid4().hex[:10]}",
                "job_id": job["job_id"], "content_id": job["content_id"],
                "stage": stage, "instructions": instructions}

    def _advance(self, job_id, stage, result, outputs):
        if result.get("status") != "ready":
            self._finish(job_id, stage, result, outputs)
            return False
        outputs[stage] = result
        self._finish(job_id, stage, {"status": "ready", "summary": result.get("summary", "Stage ready.")}, outputs)
        return True

    def _finish(self, job_id, stage, result, outputs):
        status = result.get("status", "failed")
        if status not in {"ready", "needs_revision", "blocked", "needs_input", "failed"}:
            status = "failed"
        job = self.orchestrator.complete_stage(
            job_id, stage, status,
            output_artifact_ids=[f"{job_id}-{stage.lower()}-attempt-{len(self.orchestrator.get_job(job_id)['stage_runs']) + 1}"],
            notes=result.get("summary", ""))
        job["pipeline_outputs"] = outputs
        self.orchestrator.store.save(job)

    def _stop(self, job_id, stage, outputs, summary):
        self._finish(job_id, stage, {"status": "needs_input", "summary": summary}, outputs)
        return self._report(job_id, stage, {"status": "needs_input", "summary": summary})

    def _report(self, job_id, stage, result):
        job = self.orchestrator.get_job(job_id)
        return {"job_id": job_id, "status": result.get("status", "failed"),
                "stopped_at": stage, "current_stage": job["current_stage"],
                "summary": result.get("summary", ""), "outputs": job.get("pipeline_outputs", {})}
