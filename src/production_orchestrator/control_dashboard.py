"""KICKTALE local control dashboard.

This is the human control surface for persisted production jobs. It never
pretends to run a provider, upload a video, or approve rights on the user's behalf.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import streamlit as st

from production_orchestrator.engine import JsonJobStore, Orchestrator, STAGES, WorkflowError

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("KICKTALE_DATA_DIR", ROOT / "artifacts" / "jobs"))


def fingerprint(value: dict) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_jobs(store: JsonJobStore) -> list[dict]:
    jobs = []
    for path in sorted(store.directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            jobs.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return jobs


def artifact_path(raw: str | None) -> Path | None:
    if not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    try:
        resolved = path.resolve()
        resolved.relative_to(ROOT.resolve())
    except (OSError, ValueError):
        return None
    return resolved if resolved.is_file() else None


st.set_page_config(page_title="KICKTALE Studio", page_icon="🎬", layout="wide")
st.title("KICKTALE Studio")
st.caption("Your story-to-video production control room")

store = JsonJobStore(DATA_DIR)
orchestrator = Orchestrator(store)
jobs = load_jobs(store)

with st.sidebar:
    st.header("New production")
    with st.form("new_job_form"):
        niche = st.text_input("Channel / niche", value="Football storytelling")
        audience = st.text_input("Target audience", value="Global football fans")
        language = st.selectbox("Language", ["English", "Hindi", "Nepali"])
        platforms = st.multiselect(
            "Target platforms",
            ["YouTube", "Instagram", "Facebook", "TikTok"],
            default=["YouTube", "Instagram", "Facebook", "TikTok"],
        )
        submitted = st.form_submit_button("Create production", type="primary")
    if submitted:
        if not niche.strip() or not audience.strip() or not platforms:
            st.error("Enter a niche, audience, and at least one platform.")
        else:
            slug = re.sub(r"[^a-z0-9]+", "-", niche.lower()).strip("-")[:24] or "story"
            job_id = f"{slug}-{os.urandom(4).hex()}"
            try:
                orchestrator.create_job(
                    job_id,
                    content_id=job_id,
                    channel_config={
                        "niche": niche.strip(),
                        "audience": audience.strip(),
                        "language": language,
                        "platforms": platforms,
                    },
                )
                st.success(f"Created {job_id}")
                st.rerun()
            except WorkflowError as exc:
                st.error(str(exc))

st.subheader("Production overview")
if not jobs:
    st.info("No production jobs yet. Create one from the left panel to begin.")
    st.markdown(
        "**Planned workflow:** Discover 10 story opportunities → rank and choose → "
        "research and fact-check → approve script → narration → visual review → "
        "video preview → final approval → publish."
    )
    st.stop()

job_ids = [job["job_id"] for job in jobs]
selected_id = st.selectbox(
    "Select a production",
    job_ids,
    format_func=lambda x: next(
        (f"{x} · {j.get('current_stage', 'UNKNOWN').replace('_', ' ').title()}" for j in jobs if j["job_id"] == x),
        x,
    ),
)
job = orchestrator.get_job(selected_id)
outputs = job.get("pipeline_outputs") or {}
channel = job.get("channel_config") or {}

c1, c2, c3, c4 = st.columns(4)
c1.metric("Status", str(job.get("status", "unknown")).replace("_", " ").title())
c2.metric("Current stage", str(job.get("current_stage", "—")).replace("_", " ").title())
c3.metric("Artifacts", len(job.get("artifact_ids", [])))
c4.metric("Target platforms", len(channel.get("platforms", [])))

st.divider()
st.subheader("Production stages")
stage_cols = st.columns(4)
completed = {run.get("stage") for run in job.get("stage_runs", []) if run.get("status") == "ready"}
for index, stage in enumerate(STAGES):
    with stage_cols[index % 4]:
        if stage in completed:
            st.success(f"✓ {stage.replace('_', ' ').title()}")
        elif stage == job.get("current_stage"):
            st.info(f"● {stage.replace('_', ' ').title()}")
        else:
            st.caption(f"○ {stage.replace('_', ' ').title()}")

st.divider()
left, right = st.columns([1, 1])
with left:
    st.subheader("Story shortlist")
    discovery = outputs.get("DISCOVERY", {})
    shortlist = (discovery.get("structured_output") or {}).get("candidates", [])
    if shortlist:
        for item in shortlist:
            with st.container(border=True):
                st.markdown(f"**{item.get('topic', 'Untitled story')}**")
                st.write(item.get("angle", ""))
                st.caption(item.get("audience_promise", ""))
    else:
        st.info("The 10-story YouTube research and ranking stage is not connected to this dashboard yet.")

with right:
    st.subheader("Production files")
    script = outputs.get("SCRIPT", {}).get("structured_output")
    if isinstance(script, dict):
        st.markdown("**Script draft**")
        st.json(script, expanded=False)
    else:
        st.caption("Script will appear here when the scriptwriting stage is connected.")
    video_result = outputs.get("VIDEO_EDIT", {})
    video_file = artifact_path(video_result.get("video_path"))
    if video_file:
        st.markdown("**Rendered video preview**")
        st.video(str(video_file))
    else:
        st.caption("Rendered MP4 preview will appear here after video editing.")

st.divider()
st.subheader("Your approvals")
script_review = job.get("current_stage") == "SCRIPT_REVIEW" and isinstance(script, dict)
if script_review:
    st.warning("Review the exact script below. Approval unlocks visual planning.")
    st.json(script, expanded=True)
    comments = st.text_area("Review notes (optional)", key=f"script-notes-{selected_id}")
    a, b = st.columns(2)
    with a:
        if st.button("Approve script", type="primary", key=f"approve-script-{selected_id}"):
            try:
                orchestrator.approve_script(
                    selected_id, fingerprint=fingerprint(script), reviewer="dashboard_user",
                    approved=True, comments=comments,
                )
                st.success("Script approved. Visual planning is now unlocked.")
                st.rerun()
            except WorkflowError as exc:
                st.error(str(exc))
    with b:
        if st.button("Request script revision", key=f"reject-script-{selected_id}"):
            try:
                orchestrator.approve_script(
                    selected_id, fingerprint=fingerprint(script), reviewer="dashboard_user",
                    approved=False, comments=comments,
                )
                st.warning("Revision requested. The script stage is active again.")
                st.rerun()
            except WorkflowError as exc:
                st.error(str(exc))
else:
    st.caption("Script approval will become available when a generated script reaches SCRIPT_REVIEW.")

if job.get("current_stage") == "FINAL_HUMAN_APPROVAL":
    st.warning("Final release review: inspect the video, captions, thumbnail, and publishing package before approval.")
    st.write("Release fingerprint:", job.get("release_fingerprint") or "Not prepared")
    comments = st.text_area("Final review notes", key=f"release-notes-{selected_id}")
    if st.button("Approve final release", type="primary", disabled=not job.get("release_fingerprint")):
        try:
            orchestrator.approve_release(
                selected_id, fingerprint=job["release_fingerprint"],
                reviewer="dashboard_user", approved=True, comments=comments,
            )
            st.success("Release approved. Publishing is now the next stage.")
            st.rerun()
        except WorkflowError as exc:
            st.error(str(exc))
else:
    st.caption("Final release approval appears after the video and publishing package pass checks.")

if job.get("current_stage") == "PUBLISH":
    st.warning(
        "Release is approved, but no social-platform upload connector is configured. "
        "The Upload action will be enabled only after OAuth/API connections, platform-specific "
        "metadata, and verified upload handling are implemented."
    )
    st.button("Upload to selected platforms", disabled=True, help="Publishing connector is not implemented yet.")

with st.expander("Technical details"):
    st.write("Job ID:", job["job_id"])
    st.write("Created:", job.get("created_at", ""))
    st.write("Updated:", job.get("updated_at", ""))
    st.json({"channel_config": channel, "stage_runs": job.get("stage_runs", []), "events": job.get("events", [])}, expanded=False)

st.caption("Local development dashboard. Job storage is JSON-based and is not safe for concurrent production workers.")
