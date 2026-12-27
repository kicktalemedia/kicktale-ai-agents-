"""Evidence-based post-publication performance analysis."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError


_PERCENT_METRICS = {"click_through_rate", "average_percentage_viewed"}
_ALLOWED_METRICS = {
    "impressions", "views", "click_through_rate", "average_view_duration_seconds",
    "average_percentage_viewed", "watch_time_hours", "likes", "comments", "shares",
    "subscribers_gained", "returning_viewers", "revenue",
}


class PerformanceLearningAgent:
    """Turns supplied analytics into cautious, testable editorial experiments."""

    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def review(
        self, handoff: dict[str, Any], *, published_record: dict[str, Any],
        metrics: dict[str, Any], reporting_window: str, data_sources: list[str],
        baseline_metrics: dict[str, Any] | None = None,
        audience_feedback_themes: list[str] | None = None,
        video_context: dict[str, Any] | None = None,
        output_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        if not isinstance(published_record, dict) or not (
            published_record.get("platform_video_id") or published_record.get("platform_url")
        ):
            raise AgentRuntimeError("A verified published video record is required.")
        if not isinstance(reporting_window, str) or not reporting_window.strip():
            raise AgentRuntimeError("A reporting window is required.")
        clean_metrics = self._metrics(metrics, "metrics")
        clean_baseline = self._metrics(baseline_metrics or {}, "baseline_metrics", allow_empty=True)
        if not isinstance(data_sources, list) or not data_sources or not all(
            isinstance(x, str) and x.strip() for x in data_sources
        ):
            raise AgentRuntimeError("List the platform/export sources used for the metrics.")
        themes = audience_feedback_themes or []
        if not isinstance(themes, list) or not all(isinstance(x, str) and x.strip() for x in themes):
            raise AgentRuntimeError("Audience feedback must be supplied as aggregated text themes, not raw commenter identities.")
        context = {
            "published_video": {
                "platform_video_id": published_record.get("platform_video_id"),
                "platform_url": published_record.get("platform_url"),
                "release_fingerprint": published_record.get("release_fingerprint"),
            },
            "reporting_window": reporting_window,
            "data_sources": data_sources,
            "metrics": clean_metrics,
            "baseline_metrics": clean_baseline,
            "audience_feedback_themes": themes,
            "video_context": video_context or {},
            "rules": [
                "Use only supplied metric names and values. Do not estimate missing analytics.",
                "The metric_table must reproduce every supplied metric value and baseline value exactly.",
                "Separate observed facts from hypotheses and possible explanations.",
                "Do not claim causation from correlation or promise performance gains.",
                "Treat comments as a non-representative sample; only aggregated themes are supplied.",
                "Recommend a small number of testable experiments, changing one primary variable at a time.",
                "Never optimize for engagement at the expense of truth, context, or rights."
            ],
        }
        result = self.runtime.run("performance-learning", handoff, context)
        if result.get("status") != "ready":
            return result
        output = result.get("structured_output")
        self._validate(output, clean_metrics, clean_baseline, reporting_window, data_sources)
        result["structured_output"] = output
        if output_dir is not None:
            destination = Path(output_dir).expanduser().resolve()
            destination.mkdir(parents=True, exist_ok=True)
            report_path = destination / "performance_review.json"
            report_path.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
            result["report_path"] = str(report_path)
        return result

    @classmethod
    def _metrics(cls, value: dict[str, Any], name: str, *, allow_empty: bool = False) -> dict[str, Any]:
        if not isinstance(value, dict) or (not value and not allow_empty):
            raise AgentRuntimeError(f"{name} must be a non-empty metric object.")
        clean = {}
        for key, raw in value.items():
            if key == "retention_curve":
                if not isinstance(raw, list) or not raw:
                    raise AgentRuntimeError("retention_curve must be a non-empty list.")
                points = []
                previous = -1.0
                for point in raw:
                    if not isinstance(point, dict):
                        raise AgentRuntimeError("Each retention point must be an object.")
                    seconds, percentage = point.get("seconds"), point.get("audience_percentage")
                    if (isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or
                        isinstance(percentage, bool) or not isinstance(percentage, (int, float)) or
                        not math.isfinite(seconds) or not math.isfinite(percentage) or
                        seconds < 0 or seconds <= previous or not 0 <= percentage <= 100):
                        raise AgentRuntimeError("Retention points require increasing seconds and percentages from 0 to 100.")
                    points.append({"seconds": seconds, "audience_percentage": percentage})
                    previous = seconds
                clean[key] = points
                continue
            if key not in _ALLOWED_METRICS:
                raise AgentRuntimeError(f"Unsupported analytics metric: {key}.")
            if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw) or raw < 0:
                raise AgentRuntimeError(f"Metric {key} must be a finite, non-negative number.")
            if key in _PERCENT_METRICS and raw > 100:
                raise AgentRuntimeError(f"Metric {key} must be between 0 and 100.")
            clean[key] = raw
        return clean

    @staticmethod
    def _validate(output, metrics, baseline, reporting_window, data_sources):
        required = (
            "video_id", "release_id", "reporting_window", "data_sources", "metric_table",
            "retention_observations", "audience_feedback_themes", "what_worked",
            "underperformed", "confidence", "limitations", "hypotheses",
            "prioritized_experiments", "lessons_for_future_briefs", "summary",
        )
        if not isinstance(output, dict) or any(key not in output for key in required):
            raise AgentRuntimeError("Performance review output is missing required fields.")
        if output["reporting_window"] != reporting_window or output["data_sources"] != data_sources:
            raise AgentRuntimeError("The model changed the supplied reporting window or data sources.")
        table = output["metric_table"]
        if not isinstance(table, list):
            raise AgentRuntimeError("metric_table must be an array.")
        seen = set()
        for row in table:
            if not isinstance(row, dict) or not isinstance(row.get("metric"), str):
                raise AgentRuntimeError("Each metric table row requires a metric name.")
            name = row["metric"]
            if name in seen or name not in metrics or row.get("value") != metrics[name]:
                raise AgentRuntimeError("Metric table values must exactly match supplied analytics.")
            if "baseline_value" in row and (
                name not in baseline or row["baseline_value"] != baseline[name]
            ):
                raise AgentRuntimeError("Baseline values must exactly match supplied comparison data.")
            if name in baseline and row.get("baseline_value") != baseline[name]:
                raise AgentRuntimeError("A supplied baseline metric must be preserved in the report.")
            seen.add(name)
        if seen != set(metrics):
            raise AgentRuntimeError("The metric table must include every supplied metric exactly once.")
        for key in ("retention_observations", "audience_feedback_themes", "what_worked",
                    "underperformed", "limitations", "lessons_for_future_briefs"):
            if not isinstance(output[key], list) or not all(isinstance(x, str) for x in output[key]):
                raise AgentRuntimeError(f"{key} must be an array of strings.")
        if output["confidence"] not in {"high", "medium", "low", "insufficient_data"}:
            raise AgentRuntimeError("confidence must be high, medium, low, or insufficient_data.")
        if not isinstance(output["summary"], str) or not output["summary"].strip():
            raise AgentRuntimeError("summary must be non-empty.")
        hypotheses = output["hypotheses"]
        if not isinstance(hypotheses, list):
            raise AgentRuntimeError("hypotheses must be an array.")
        for item in hypotheses:
            if not isinstance(item, dict) or not all(
                isinstance(item.get(k), str) and item[k].strip()
                for k in ("statement", "evidence", "alternative_explanations", "confidence")
            ):
                raise AgentRuntimeError("Each hypothesis must include statement, evidence, alternatives, and confidence.")
            if item["confidence"] not in {"high", "medium", "low"}:
                raise AgentRuntimeError("Hypothesis confidence must be high, medium, or low.")
        experiments = output["prioritized_experiments"]
        if not isinstance(experiments, list) or not 1 <= len(experiments) <= 5:
            raise AgentRuntimeError("Provide 1-5 prioritized experiments.")
        ids = set()
        for item in experiments:
            fields = ("experiment_id", "hypothesis", "primary_variable", "change",
                      "comparison_basis", "measurement_window", "success_metric")
            if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip() for k in fields):
                raise AgentRuntimeError("Each experiment must specify a hypothesis, one variable, comparison, window, and success metric.")
            if item["experiment_id"] in ids:
                raise AgentRuntimeError("Experiment IDs must be unique.")
            ids.add(item["experiment_id"])
