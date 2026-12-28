"""Local Streamlit screen for previewing and selecting Pexels stock footage.

Run with: streamlit run src/production_orchestrator/stock_review_app.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

from production_orchestrator.providers.pexels_stock import PexelsStockVideoProvider, StockMediaError


st.set_page_config(page_title="KICKTALE | Stock Footage Review", layout="wide")
st.title("KICKTALE — Stock Footage Review")
st.caption("Preview alternatives, choose one clip, and download only your selection. Rights approval is a separate required step.")

with st.sidebar:
    st.subheader("Search settings")
    query = st.text_input("Shot search query", placeholder="e.g. aerial view of medieval city at dusk")
    aspect = st.selectbox("Output format", ["9:16", "16:9", "1:1"])
    target_duration = st.number_input("Target duration (seconds)", min_value=0.0, value=6.0, step=0.5)
    limit = st.slider("Candidates to review", min_value=3, max_value=12, value=8)
    output_dir = st.text_input("Download folder", value="artifacts/stock-review")

if "stock_candidates" not in st.session_state:
    st.session_state.stock_candidates = []
if "stock_query" not in st.session_state:
    st.session_state.stock_query = ""

if st.button("Search Pexels", type="primary", disabled=not query.strip()):
    try:
        provider = PexelsStockVideoProvider.from_env()
        st.session_state.stock_candidates = provider.search_candidates(
            query=query, aspect_ratio=aspect,
            target_duration_seconds=target_duration if target_duration > 0 else None,
            limit=limit)
        st.session_state.stock_query = query.strip()
    except StockMediaError as exc:
        st.error(str(exc))

candidates = st.session_state.stock_candidates
if candidates:
    st.subheader(f"{len(candidates)} candidate clips")
    st.caption("Candidates are ranked for technical fit. Watch the clips and choose based on the actual visual content.")
    selected_id = st.radio(
        "Choose the clip for this shot",
        options=[item["candidate_id"] for item in candidates],
        format_func=lambda value: next(
            f'Pexels #{value} · {next(c["duration_seconds"] for c in candidates if c["candidate_id"] == value)}s · '
            f'{next(c["resolution"] for c in candidates if c["candidate_id"] == value)} · '
            f'{next(c["creator"] or "Unknown creator" for c in candidates if c["candidate_id"] == value)}'
            for item in candidates if item["candidate_id"] == value),
    )
    columns = st.columns(2)
    for index, candidate in enumerate(candidates):
        with columns[index % 2]:
            st.markdown(f"**Candidate {index + 1} — Pexels #{candidate['candidate_id']}**")
            st.video(candidate["preview_url"])
            st.write(f"Duration: {candidate['duration_seconds']} sec")
            st.write(f"Resolution: {candidate['resolution']} · {candidate['quality']}")
            st.write(f"Creator: {candidate['creator'] or 'Not provided'}")
            st.write(f"Query matches: {candidate['selection']['query_token_matches']} · "
                     f"Aspect deviation: {candidate['selection']['aspect_ratio_deviation']}")
            if candidate.get("source_url"):
                st.markdown(f"[Open source on Pexels]({candidate['source_url']})")
    selected = next(item for item in candidates if item["candidate_id"] == selected_id)
    if st.button("Download selected clip", type="primary"):
        try:
            provider = PexelsStockVideoProvider.from_env()
            safe_id = "".join(ch for ch in selected_id if ch.isalnum() or ch in "-_")[:40] or "selected"
            result = provider.download_candidate(
                candidate=selected, query=st.session_state.stock_query,
                output_path=Path(output_dir) / f"stock_{safe_id}.mp4")
            manifest = {
                "status": "downloaded_awaiting_asset_intake_and_human_rights_approval",
                "selected_candidate_id": selected_id,
                "selected_by_user": True,
                "asset": result,
                "candidate_options": [
                    {key: value for key, value in item.items() if key != "download_url"}
                    for item in candidates
                ],
            }
            manifest_path = Path(result["path"]).with_suffix(".selection.json")
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
            st.success(f"Selected clip downloaded: {result['path']}")
            st.info(f"Selection record saved: {manifest_path}. Rights status is still unknown; review and approve before rendering.")
            st.json({"video_id": result["provider_video_id"], "creator": result["creator"],
                     "source_url": result["source_url"], "rights_status": result["rights_status"],
                     "license_url": result["license_url"], "selection": result["selection"]})
        except StockMediaError as exc:
            st.error(str(exc))
else:
    st.info("Enter a shot-specific query and click Search Pexels. Search results are previewed before any video is downloaded.")

st.divider()
st.caption("KICKTALE does not auto-approve stock rights. Check the current Pexels license and intended use, then complete the existing exact-file-hash asset approval step.")
