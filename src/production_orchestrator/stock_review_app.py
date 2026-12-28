"""Story-wide local Streamlit review for Pexels stock footage."""
from __future__ import annotations
import json
from pathlib import Path
import streamlit as st
from production_orchestrator.providers.pexels_stock import PexelsStockVideoProvider, StockMediaError
from production_orchestrator.story_stock_review import StoryStockReviewError, apply_stock_selection, save_story_review, stock_shots

st.set_page_config(page_title="KICKTALE | Story Footage Review", layout="wide")
st.title("KICKTALE — Story Footage Review")
st.caption("Review stock footage shot by shot across one complete visual plan. Only clips you select are downloaded.")

with st.sidebar:
    st.subheader("Story project")
    plan_path_text = st.text_input("Visual plan JSON", value="artifacts/visual_plan.json")
    output_dir_text = st.text_input("Download and review folder", value="artifacts/story-stock-review")
    aspect = st.selectbox("Output format", ["9:16", "16:9", "1:1"])
    limit = st.slider("Candidates per shot", min_value=3, max_value=12, value=6)
    if st.button("Load visual plan", type="primary"):
        try:
            loaded = json.loads(Path(plan_path_text).expanduser().read_text(encoding="utf-8"))
            rows = stock_shots(loaded)
            st.session_state["story_stock_plan"] = loaded
            st.session_state["story_stock_plan_path"] = plan_path_text
            st.session_state["story_stock_rows"] = rows
            st.session_state["story_stock_candidates"] = {}
            st.success(f"Loaded {len(rows)} stock shots.")
        except (OSError, json.JSONDecodeError, StoryStockReviewError) as exc:
            st.error(f"Could not load visual plan: {exc}")

plan = st.session_state.get("story_stock_plan")
rows = st.session_state.get("story_stock_rows", [])
if not isinstance(plan, dict):
    st.info("Load a visual-plan JSON file to begin. It must contain storyboard and asset_manifest.")
    st.stop()
if not rows:
    st.warning("This plan has no shots assigned to licensed_stock. Other visual types are not searched here.")
    st.stop()

selected_ids = {a.get("asset_id") for a in plan.get("asset_manifest", [])
                if isinstance(a, dict) and a.get("source_type") == "licensed_stock" and a.get("local_path")}
completed = len(selected_ids)
st.progress(completed / len(rows), text=f"{completed} of {len(rows)} stock shots selected and downloaded")
st.caption("Selection is not rights approval. Every clip still needs asset intake and exact-file-hash human approval.")
labels = [f"{i + 1}. {r['scene_id']} / {r['shot_id']} — {'Downloaded' if r['asset_id'] in selected_ids else 'Pending'}"
          for i, r in enumerate(rows)]
choice = st.selectbox("Choose a storyboard shot to review", range(len(rows)), format_func=lambda index: labels[index])
shot = rows[choice]
asset_id = shot["asset_id"]
st.subheader(f"Scene {shot['scene_id']} · Shot {shot['shot_id']}")
if shot.get("narration"):
    st.markdown("**Narration context**")
    st.write(shot["narration"])
st.markdown("**What this shot should show**")
st.write(shot.get("visual_concept", "No visual concept provided."))
if shot.get("shot_composition"):
    st.caption(shot["shot_composition"])

assets = {a.get("asset_id"): a for a in plan.get("asset_manifest", []) if isinstance(a, dict)}
asset = assets[asset_id]
query = st.text_input("Search query for this shot",
    value=asset.get("search_query") or shot.get("search_query") or shot.get("visual_concept", ""),
    key=f"query_{asset_id}")
target_duration = st.number_input("Target clip duration (seconds)", min_value=0.5, value=6.0,
                                  step=0.5, key=f"duration_{asset_id}")
if st.button("Search candidates for this shot", key=f"search_{asset_id}", type="primary", disabled=not query.strip()):
    try:
        provider = PexelsStockVideoProvider.from_env()
        found = provider.search_candidates(query=query, aspect_ratio=aspect,
            target_duration_seconds=target_duration, limit=limit)
        st.session_state.pop(f"candidate_{asset_id}", None)
        st.session_state.setdefault("story_stock_candidates", {})[asset_id] = {"query": query.strip(), "items": found}
    except StockMediaError as exc:
        st.error(str(exc))

review = st.session_state.get("story_stock_candidates", {}).get(asset_id)
if review:
    candidates = review["items"]
    st.markdown(f"### {len(candidates)} candidates")
    st.caption("Watch the clips and judge the actual content. Ranking checks metadata and technical fit only.")
    selected_id = st.radio("Choose one clip", [item["candidate_id"] for item in candidates],
                           key=f"candidate_{asset_id}", format_func=lambda value: f"Pexels #{value}")
    columns = st.columns(2)
    for index, candidate in enumerate(candidates):
        with columns[index % 2]:
            st.markdown(f"**Candidate {index + 1} · Pexels #{candidate['candidate_id']}**")
            st.video(candidate["preview_url"])
            st.write(f"Duration: {candidate['duration_seconds']} sec")
            st.write(f"Resolution: {candidate['resolution']} · {candidate['quality']}")
            st.write(f"Creator: {candidate['creator'] or 'Not provided'}")
            st.caption(f"Keyword matches: {candidate['selection']['query_token_matches']} · Aspect deviation: {candidate['selection']['aspect_ratio_deviation']}")
            if candidate.get("source_url"):
                st.markdown(f"[Open source on Pexels]({candidate['source_url']})")
    selected = next(item for item in candidates if item["candidate_id"] == selected_id)
    if st.button("Download selected clip for this shot", key=f"download_{asset_id}", type="primary"):
        try:
            provider = PexelsStockVideoProvider.from_env()
            safe_id = "".join(char for char in asset_id if char.isalnum() or char in "-_")[:60]
            result = provider.download_candidate(candidate=selected, query=review["query"],
                output_path=Path(output_dir_text) / f"{safe_id}.mp4")
            apply_stock_selection(plan, asset_id=asset_id, result=result)
            saved = save_story_review(plan, plan_path=st.session_state["story_stock_plan_path"], output_dir=output_dir_text)
            st.success(f"Saved selected footage for {shot['shot_id']}.")
            st.write(f"Visual plan: {saved['visual_plan']}")
            st.write(f"Asset path manifest: {saved['asset_paths']}")
            st.info("Rights status remains unknown. Complete asset intake and human rights approval before rendering.")
            st.rerun()
        except (StockMediaError, StoryStockReviewError, OSError) as exc:
            st.error(f"Could not save selected clip: {exc}")

if asset.get("local_path"):
    st.markdown("**Current selected clip**")
    st.video(asset["local_path"])
    st.caption(f"File: {asset['local_path']} · Rights: {asset.get('rights_status', 'unknown')}")
    if st.button("Clear this shot's selected clip", key=f"clear_{asset_id}"):
        path = asset.pop("local_path", None)
        asset.pop("stock_selection", None)
        for key in ("source_url", "creator", "attribution", "rights_evidence"):
            asset[key] = ""
        if path and Path(path).is_file():
            Path(path).unlink()
        save_story_review(plan, plan_path=st.session_state["story_stock_plan_path"], output_dir=output_dir_text)
        st.rerun()

st.divider()
st.markdown("### Story review status")
st.write(f"{completed} / {len(rows)} stock shots have selected clips.")
if completed == len(rows):
    st.success("All planned stock shots have selected files. Next: asset intake and exact-file-hash rights approval.")
else:
    st.info(f"{len(rows) - completed} stock shot(s) still need a selection.")
