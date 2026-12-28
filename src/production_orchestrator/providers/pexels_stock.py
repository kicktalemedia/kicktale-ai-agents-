"""Pexels stock-video search, ranking, preview, and selected download."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


class StockMediaError(RuntimeError):
    """Raised when stock media cannot be searched or downloaded safely."""


class PexelsStockVideoProvider:
    search_endpoint = "https://api.pexels.com/videos/search"
    license_url = "https://www.pexels.com/license/"

    def __init__(self, *, api_key: str | None = None, timeout_seconds: float = 45,
                 max_download_bytes: int = 250 * 1024 * 1024):
        self.api_key = api_key or os.getenv("PEXELS_API_KEY")
        self.timeout_seconds = timeout_seconds
        self.max_download_bytes = max_download_bytes
        if timeout_seconds <= 0 or max_download_bytes <= 0:
            raise ValueError("Timeout and maximum download size must be positive.")

    @classmethod
    def from_env(cls):
        return cls(timeout_seconds=float(os.getenv("PEXELS_TIMEOUT_SECONDS", "45")))

    def search_candidates(self, *, query: str, aspect_ratio: str = "9:16",
                          target_duration_seconds: float | None = None,
                          limit: int = 12) -> list[dict]:
        """Return ranked preview candidates without downloading any video files."""
        self._validate_search(query, aspect_ratio, target_duration_seconds)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise StockMediaError("Candidate limit must be between 1 and 20.")
        params = urlencode({"query": query.strip(), "per_page": 20,
                            "orientation": {"9:16": "portrait", "16:9": "landscape",
                                            "1:1": "square"}[aspect_ratio]})
        request = Request(f"{self.search_endpoint}?{params}",
                          headers={"Authorization": self.api_key, "Accept": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read(5 * 1024 * 1024 + 1)
            if len(body) > 5 * 1024 * 1024:
                raise StockMediaError("Pexels search response exceeded the 5 MB safety limit.")
            payload = json.loads(body.decode("utf-8"))
        except HTTPError as exc:
            raise StockMediaError(f"Pexels search returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise StockMediaError(f"Pexels search failed: {type(exc).__name__}.") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StockMediaError("Pexels returned invalid search data.") from exc

        videos = payload.get("videos", []) if isinstance(payload, dict) else []
        ranked = []
        for position, video in enumerate(videos):
            if not isinstance(video, dict):
                continue
            try:
                chosen_video, video_file, selection = self._choose_video(
                    [video], aspect_ratio, query=query.strip(),
                    target_duration_seconds=target_duration_seconds)
            except StockMediaError:
                continue
            link = video_file.get("link")
            if not self._trusted_video_url(link):
                continue
            user = video.get("user") if isinstance(video.get("user"), dict) else {}
            ranked.append({
                "candidate_id": str(video.get("id", position)),
                "provider_video_id": video.get("id"),
                "source_url": video.get("url", ""),
                "creator": user.get("name", ""),
                "creator_url": user.get("url", ""),
                "thumbnail_url": video.get("image", ""),
                "preview_url": link,
                "download_url": link,
                "duration_seconds": video.get("duration"),
                "width": video_file.get("width"), "height": video_file.get("height"),
                "resolution": selection["resolution"],
                "quality": selection["quality"],
                "selection": {**selection, "pexels_search_position": position + 1},
                "_rank": (selection["aspect_ratio_deviation"],
                          -selection["query_token_matches"],
                          selection["duration_difference_seconds"],
                          {"hd": 0, "sd": 1}.get(selection["quality"], 2),
                          -(video_file.get("width", 0) * video_file.get("height", 0)),
                          position),
            })
        ranked.sort(key=lambda item: item["_rank"])
        for candidate in ranked:
            candidate.pop("_rank", None)
            candidate["selection"]["candidates_considered"] = len(ranked)
        if not ranked:
            raise StockMediaError(f"No usable Pexels MP4 candidates found for: {query.strip()}.")
        return ranked[:limit]

    def download_candidate(self, *, candidate: dict, query: str,
                           output_path: str | Path) -> dict:
        """Download only the candidate explicitly selected in the review screen."""
        if not self.api_key:
            raise StockMediaError("Pexels API key is not configured. Set PEXELS_API_KEY.")
        if not isinstance(candidate, dict) or not self._trusted_video_url(candidate.get("download_url")):
            raise StockMediaError("Selected candidate has an invalid or untrusted download URL.")
        link = candidate["download_url"]
        request = Request(link, headers={"User-Agent": "KICKTALE media fetcher"})
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                data = response.read(self.max_download_bytes + 1)
        except HTTPError as exc:
            raise StockMediaError(f"Pexels video download returned HTTP {exc.code}.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise StockMediaError(f"Pexels video download failed: {type(exc).__name__}.") from exc
        if len(data) > self.max_download_bytes:
            raise StockMediaError("Selected stock video exceeds the configured download-size limit.")
        if len(data) < 8 or data[4:8] != b"ftyp":
            raise StockMediaError("Pexels download did not return a valid MP4 video file.")
        destination = Path(output_path).expanduser().resolve()
        if destination.suffix.lower() != ".mp4":
            destination = destination.with_suffix(".mp4")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        creator = str(candidate.get("creator", ""))
        return {
            "path": str(destination), "source_type": "licensed_stock", "provider": "pexels",
            "provider_video_id": candidate.get("provider_video_id"),
            "source_url": candidate.get("source_url", ""), "creator": creator,
            "creator_url": candidate.get("creator_url", ""),
            "attribution": f"Video by {creator} via Pexels" if creator else "Pexels video",
            "license_url": self.license_url, "rights_status": "unknown",
            "rights_evidence": "Pexels license reference supplied; human must review the current license and intended use before approval.",
            "query": query.strip(), "width": candidate.get("width"),
            "height": candidate.get("height"), "duration_seconds": candidate.get("duration_seconds"),
            "size_bytes": len(data), "selection": candidate.get("selection", {}),
        }

    def search_and_download(self, *, query: str, output_path: str | Path,
                            aspect_ratio: str = "9:16",
                            target_duration_seconds: float | None = None) -> dict:
        """Compatibility helper: search, then download the highest-ranked candidate."""
        candidates = self.search_candidates(query=query, aspect_ratio=aspect_ratio,
                                            target_duration_seconds=target_duration_seconds, limit=1)
        return self.download_candidate(candidate=candidates[0], query=query, output_path=output_path)

    def _validate_search(self, query, aspect_ratio, target_duration_seconds):
        if not self.api_key:
            raise StockMediaError("Pexels API key is not configured. Set PEXELS_API_KEY.")
        if not isinstance(query, str) or not query.strip():
            raise StockMediaError("A non-empty stock search query is required.")
        if aspect_ratio not in {"9:16", "16:9", "1:1"}:
            raise StockMediaError("Stock video aspect_ratio must be 9:16, 16:9, or 1:1.")
        if target_duration_seconds is not None and (
                isinstance(target_duration_seconds, bool)
                or not isinstance(target_duration_seconds, (int, float))
                or target_duration_seconds <= 0):
            raise StockMediaError("target_duration_seconds must be a positive number.")

    @staticmethod
    def _trusted_video_url(value):
        return isinstance(value, str) and urlparse(value).scheme == "https" and urlparse(value).hostname == "videos.pexels.com"

    @staticmethod
    def _tokens(value):
        return {word for word in re.findall(r"[a-z0-9]+", str(value).lower()) if len(word) > 2}

    @classmethod
    def _choose_video(cls, videos, aspect_ratio, *, query="", target_duration_seconds=None):
        target = {"9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0}[aspect_ratio]
        query_tokens = cls._tokens(query)
        candidates = []
        for video_index, video in enumerate(videos):
            if not isinstance(video, dict):
                continue
            tags = video.get("tags", [])
            tag_text = " ".join(tag.get("title", "") if isinstance(tag, dict) else str(tag)
                                for tag in tags) if isinstance(tags, list) else ""
            searchable = " ".join((video.get("url", ""), video.get("alt", ""), tag_text))
            overlap = len(query_tokens & cls._tokens(searchable))
            duration = video.get("duration")
            duration_delta = (abs(float(duration) - target_duration_seconds)
                              if target_duration_seconds is not None
                              and isinstance(duration, (int, float)) else 0.0)
            files = video.get("video_files", [])
            if not isinstance(files, list):
                continue
            for file_index, item in enumerate(files):
                if not isinstance(item, dict) or item.get("file_type") not in {"video/mp4", None}:
                    continue
                width, height = item.get("width"), item.get("height")
                if not isinstance(width, int) or not isinstance(height, int) or height <= 0:
                    continue
                mismatch = abs((width / height) - target)
                quality = {"hd": 0, "sd": 1}.get(item.get("quality"), 2)
                pixels = width * height
                rank = (mismatch, -overlap, duration_delta, quality,
                        -min(pixels, 3840 * 2160), video_index, file_index)
                candidates.append((rank, video, item, {
                    "query_token_matches": overlap,
                    "aspect_ratio_deviation": round(mismatch, 4),
                    "duration_difference_seconds": round(duration_delta, 2),
                    "quality": item.get("quality", "unknown"),
                    "resolution": f"{width}x{height}",
                    "pexels_search_position": video_index + 1,
                    "candidates_considered": 0,
                }))
        if not candidates:
            raise StockMediaError("Pexels results contained no usable MP4 video files.")
        candidates.sort(key=lambda row: row[0])
        chosen = candidates[0]
        selection = chosen[3]
        selection["candidates_considered"] = len(candidates)
        return chosen[1], chosen[2], selection
