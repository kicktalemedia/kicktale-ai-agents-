"""Small, provider-neutral workflow state engine for the video production project.

This module does not call LLMs, render media, or publish content. It enforces
stage progression and exact-version human approval around those integrations.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STAGES = (
    "DISCOVERY",
    "OPPORTUNITY_ANALYSIS",
    "RESEARCH",
    "FACT_CHECK",
    "STORY_SELECTION",
    "STORY_EDIT",
    "SCRIPT",
    "SCRIPT_REVIEW",
    "VISUAL_PLAN",
    "VOICEOVER",
    "VIDEO_EDIT",
    "QC",
    "PACKAGING",
    "FINAL_HUMAN_APPROVAL",
    "PUBLISH",
    "PERFORMANCE_REVIEW",
    "COMPLETED",
)
STAGE_STATUSES = {"ready", "needs_revision", "blocked", "needs_input", "failed"}
JOB_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,79}$")
RELEASE_REQUIRED_TYPES = {"rendered_video", "captions", "thumbnail", "publishing_package"}


class WorkflowError(Exception):
    """Raised when a requested workflow transition violates a project rule."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class JsonJobStore:
    """Development-only JSON store. Not safe for concurrent production workers."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, job_id: str) -> Path:
        if not JOB_ID_PATTERN.fullmatch(job_id):
            raise WorkflowError("Invalid job_id; use 3-80 letters, digits, '_' or '-'.")
        return self.directory / f"{job_id}.json"

    def save(self, job: dict[str, Any]) -> None:
        path = self._path(job["job_id"])
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)

    def load(self, job_id: str) -> dict[str, Any]:
        path = self._path(job_id)
        if not path.exists():
            raise WorkflowError(f"Job not found: {job_id}")
        return json.loads(path.read_text(encoding="utf-8"))


class Orchestrator:
    """Coordinates job state; agent/provider adapters are deliberately separate."""

    def __init__(self, store: JsonJobStore, *, require_script_review: bool = True):
        if require_script_review is not True:
            raise WorkflowError("Human script review is mandatory and cannot be disabled.")
        self.store = store
        self.require_script_review = True

    def create_job(
        self, job_id: str, content_id: str, channel_config: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not JOB_ID_PATTERN.fullmatch(job_id):
            raise WorkflowError("Invalid job_id; use 3-80 letters, digits, '_' or '-'.")
        if not content_id or not content_id.strip():
            raise WorkflowError("content_id must be a non-empty string.")
        try:
            self.store.load(job_id)
        except WorkflowError:
            pass
        else:
            raise WorkflowError(f"Job already exists: {job_id}")

        job = {
            "job_id": job_id,
            "content_id": content_id,
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "status": "active",
            "current_stage": "DISCOVERY",
            "channel_config": channel_config or {},
            "require_script_review": self.require_script_review,
            "stage_runs": [],
            "artifact_ids": [],
            "release_artifacts": [],
            "release_fingerprint": None,
            "script_approval": None,
            "script_review_history": [],
            "approval": None,
            "published_record": None,
            "events": [{"event": "job_created", "at": utc_now()}],
        }
        self.store.save(job)
        return job

    def get_job(self, job_id: str) -> dict[str, Any]:
        return self.store.load(job_id)

    def _next_stage(self, job: dict[str, Any]) -> str:
        sequence = list(STAGES)
        index = sequence.index(job["current_stage"])
        return sequence[index + 1] if index + 1 < len(sequence) else "COMPLETED"

    def complete_stage(
        self,
        job_id: str,
        stage: str,
        status: str,
        *,
        output_artifact_ids: list[str] | None = None,
        notes: str = "",
        published_record: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if status not in STAGE_STATUSES:
            raise WorkflowError(f"Invalid stage status: {status}")
        job = self.store.load(job_id)
        if stage != job["current_stage"]:
            raise WorkflowError(
                f"Out-of-order stage. Current stage is {job['current_stage']}, not {stage}."
            )
        if stage in {"SCRIPT_REVIEW", "FINAL_HUMAN_APPROVAL", "COMPLETED"}:
            raise WorkflowError(f"{stage} cannot be completed as an ordinary agent stage; use its dedicated approval action.")
        if stage == "PUBLISH":
            if not self.can_publish(job):
                raise WorkflowError("Publishing blocked: exact release candidate has no valid human approval.")
            if status == "ready" and (not published_record or not published_record.get("platform_url")):
                raise WorkflowError("A verified platform_url is required to record successful publishing.")

        now = utc_now()
        outputs = list(output_artifact_ids or [])
        run = {
            "stage": stage,
            "status": status,
            "attempt": 1 + sum(1 for item in job["stage_runs"] if item["stage"] == stage),
            "started_at": now,
            "finished_at": now,
            "output_artifact_ids": outputs,
            "notes": notes,
        }
        job["stage_runs"].append(run)
        for artifact_id in outputs:
            if artifact_id not in job["artifact_ids"]:
                job["artifact_ids"].append(artifact_id)

        if status == "ready":
            if stage == "PUBLISH":
                job["published_record"] = published_record
                job["status"] = "published"
            next_stage = self._next_stage(job)
            job["current_stage"] = next_stage
            if next_stage == "COMPLETED":
                job["status"] = "completed"
            elif next_stage == "FINAL_HUMAN_APPROVAL":
                job["status"] = "awaiting_approval"
            elif stage == "PUBLISH":
                job["status"] = "published"
            else:
                job["status"] = "active"
        elif status == "needs_input":
            job["status"] = "needs_input"
        elif status == "blocked":
            job["status"] = "blocked"
        elif status == "failed":
            job["status"] = "failed"
        else:
            job["status"] = "active"

        job["updated_at"] = utc_now()
        job["events"].append({"event": "stage_result", "stage": stage, "status": status, "at": now})
        self.store.save(job)
        return job

    def approve_script(
        self, job_id: str, *, fingerprint: str, reviewer: str,
        approved: bool, comments: str = ""
    ) -> dict[str, Any]:
        """Approve or reject the exact script version before visual planning."""
        job = self.store.load(job_id)
        if job["current_stage"] != "SCRIPT_REVIEW":
            raise WorkflowError("Job is not waiting for human script review.")
        script_result = (job.get("pipeline_outputs") or {}).get("SCRIPT") or {}
        script = script_result.get("structured_output") if isinstance(script_result, dict) else None
        if not isinstance(script, dict):
            raise WorkflowError("A validated script is required before human review.")
        expected = _canonical_hash(script)
        if not fingerprint or fingerprint != expected:
            raise WorkflowError("Script fingerprint does not match the current script version.")
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise WorkflowError("A reviewer identifier is required.")
        if not isinstance(approved, bool):
            raise WorkflowError("approved must be an explicit boolean decision.")
        if not isinstance(comments, str):
            raise WorkflowError("Review comments must be text.")

        review = {
            "review_id": f"script-review-{job_id}-{len(job.get('script_review_history', [])) + 1}",
            "job_id": job_id,
            "script_sha256": expected,
            "approved": approved,
            "reviewer": reviewer.strip(),
            "comments": comments,
            "reviewed_at": utc_now(),
        }
        job.setdefault("script_review_history", []).append(review)
        job["script_approval"] = review
        if approved:
            job.setdefault("pipeline_outputs", {})["APPROVED_SCRIPT"] = script
            job["current_stage"] = "VISUAL_PLAN"
            job["status"] = "active"
            event = "script_approved"
        else:
            job.setdefault("pipeline_outputs", {}).pop("APPROVED_SCRIPT", None)
            job["current_stage"] = "SCRIPT"
            job["status"] = "active"
            event = "script_rejected"
        job["events"].append({
            "event": event, "at": utc_now(), "review_id": review["review_id"],
            "script_sha256": expected,
        })
        job["updated_at"] = utc_now()
        self.store.save(job)
        return job

    @staticmethod
    def can_plan_visuals(job: dict[str, Any]) -> bool:
        review = job.get("script_approval") or {}
        script = (job.get("pipeline_outputs") or {}).get("APPROVED_SCRIPT")
        return bool(
            job.get("current_stage") == "VISUAL_PLAN"
            and review.get("approved") is True
            and isinstance(script, dict)
            and review.get("script_sha256") == _canonical_hash(script)
        )

    def set_release_candidate(
        self, job_id: str, artifacts: list[dict[str, str]]
    ) -> dict[str, Any]:
        """Set exact release artifacts; each item needs artifact_id, artifact_type and sha256."""
        job = self.store.load(job_id)
        if job["current_stage"] not in {"FINAL_HUMAN_APPROVAL", "PUBLISH"}:
            raise WorkflowError("Release candidate can only be set after packaging.")
        if not artifacts:
            raise WorkflowError("Release candidate cannot be empty.")

        if any(not isinstance(item, dict) or not item.get("artifact_type") for item in artifacts):
            raise WorkflowError("Each release artifact must include an artifact_type.")
        normalized = sorted(artifacts, key=lambda item: item["artifact_type"])
        seen_types = [item["artifact_type"] for item in normalized]
        missing = RELEASE_REQUIRED_TYPES - set(seen_types)
        if missing:
            raise WorkflowError(f"Release candidate missing required artifact types: {sorted(missing)}")
        if len(seen_types) != len(set(seen_types)):
            raise WorkflowError("Release candidate must contain exactly one artifact per artifact_type.")
        for item in normalized:
            if not item.get("artifact_id") or not re.fullmatch(r"[a-fA-F0-9]{64}", item.get("sha256", "")):
                raise WorkflowError("Each release artifact requires artifact_id and a 64-character SHA-256 hash.")

        fingerprint = _canonical_hash(normalized)
        changed = fingerprint != job.get("release_fingerprint")
        job["release_artifacts"] = normalized
        job["release_fingerprint"] = fingerprint
        if changed:
            job["approval"] = None
            if job["current_stage"] == "PUBLISH":
                job["current_stage"] = "FINAL_HUMAN_APPROVAL"
            job["status"] = "awaiting_approval"
            job["events"].append({"event": "release_candidate_changed", "fingerprint": fingerprint, "at": utc_now()})
        job["updated_at"] = utc_now()
        self.store.save(job)
        return job

    def approve_release(
        self, job_id: str, *, fingerprint: str, reviewer: str, approved: bool, comments: str = ""
    ) -> dict[str, Any]:
        job = self.store.load(job_id)
        if job["current_stage"] != "FINAL_HUMAN_APPROVAL":
            raise WorkflowError("Job is not waiting for final human approval.")
        if not job.get("release_fingerprint") or fingerprint != job["release_fingerprint"]:
            raise WorkflowError("Approval fingerprint does not match the current release candidate.")
        if not reviewer or not reviewer.strip():
            raise WorkflowError("A reviewer identifier is required.")

        approval = {
            "approval_id": f"approval-{job_id}-{len(job['events']) + 1}",
            "job_id": job_id,
            "release_fingerprint": fingerprint,
            "approved": bool(approved),
            "reviewer": reviewer,
            "comments": comments,
            "reviewed_at": utc_now(),
            "reviewed_artifact_ids": [item["artifact_id"] for item in job["release_artifacts"]],
        }
        job["approval"] = approval
        if approved:
            job["current_stage"] = "PUBLISH"
            job["status"] = "active"
            event = "release_approved"
        else:
            job["current_stage"] = "PACKAGING"
            job["status"] = "active"
            job["release_fingerprint"] = None
            job["release_artifacts"] = []
            event = "release_rejected"
        job["events"].append({"event": event, "at": utc_now(), "approval_id": approval["approval_id"]})
        job["updated_at"] = utc_now()
        self.store.save(job)
        return job

    @staticmethod
    def can_publish(job: dict[str, Any]) -> bool:
        approval = job.get("approval") or {}
        return bool(
            job.get("current_stage") == "PUBLISH"
            and approval.get("approved") is True
            and approval.get("release_fingerprint")
            and approval.get("release_fingerprint") == job.get("release_fingerprint")
        )
