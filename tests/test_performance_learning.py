import tempfile
import unittest
from production_orchestrator.performance_learning import PerformanceLearningAgent
from production_orchestrator.agent_runtime import AgentRuntimeError


def valid_output():
    return {
        "video_id": "video-1", "release_id": "release-1",
        "reporting_window": "first 7 days", "data_sources": ["YouTube Studio export"],
        "metric_table": [
            {"metric": "views", "value": 1200, "baseline_value": 900, "unit": "views", "interpretation": "Above baseline."},
            {"metric": "click_through_rate", "value": 4.2, "baseline_value": 3.8, "unit": "%", "interpretation": "Slightly higher."}
        ],
        "retention_observations": ["Retention falls after the opening."],
        "audience_feedback_themes": ["Viewers requested more context."],
        "what_worked": ["The opening question attracted attention."],
        "underperformed": ["The middle section may be too slow."],
        "confidence": "medium", "limitations": ["Only one week of data."],
        "hypotheses": [{
            "statement": "The opening question may help hold attention.",
            "evidence": "Early retention is comparatively stable.",
            "alternative_explanations": "Traffic mix may differ.",
            "confidence": "low"
        }],
        "prioritized_experiments": [{
            "experiment_id": "exp-1", "hypothesis": "A shorter setup may improve early retention.",
            "primary_variable": "opening_length", "change": "Reduce setup by 10 seconds.",
            "comparison_basis": "Similar videos on the same channel.",
            "measurement_window": "First 7 days", "success_metric": "Average percentage viewed"
        }],
        "lessons_for_future_briefs": ["Make the central question clear early."],
        "summary": "A cautious review of the supplied analytics."
    }


class FakeRuntime:
    def __init__(self, output):
        self.output = output
    def run(self, *args):
        return {"status": "ready", "structured_output": self.output}


class PerformanceLearningTests(unittest.TestCase):
    def setUp(self):
        self.metrics = {"views": 1200, "click_through_rate": 4.2}
        self.baseline = {"views": 900, "click_through_rate": 3.8}
        self.kwargs = {
            "published_record": {"platform_video_id": "video-1", "platform_url": "https://example.org/v"},
            "metrics": self.metrics, "reporting_window": "first 7 days",
            "data_sources": ["YouTube Studio export"], "baseline_metrics": self.baseline,
        }

    def test_validates_and_writes_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = PerformanceLearningAgent(FakeRuntime(valid_output()))
            result = agent.review({"handoff_id": "h1"}, **self.kwargs, output_dir=tmp)
            self.assertEqual(result["status"], "ready")
            self.assertTrue((__import__("pathlib").Path(tmp) / "performance_review.json").is_file())

    def test_rejects_invented_metric_value(self):
        output = valid_output()
        output["metric_table"][0]["value"] = 999999
        agent = PerformanceLearningAgent(FakeRuntime(output))
        with self.assertRaises(AgentRuntimeError):
            agent.review({"handoff_id": "h1"}, **self.kwargs)

    def test_rejects_missing_metric(self):
        output = valid_output()
        output["metric_table"].pop()
        agent = PerformanceLearningAgent(FakeRuntime(output))
        with self.assertRaises(AgentRuntimeError):
            agent.review({"handoff_id": "h1"}, **self.kwargs)

    def test_rejects_invalid_percentage(self):
        agent = PerformanceLearningAgent(FakeRuntime(valid_output()))
        with self.assertRaises(AgentRuntimeError):
            agent.review({"handoff_id": "h1"}, **{**self.kwargs, "metrics": {"click_through_rate": 140}})

    def test_rejects_non_monotonic_retention(self):
        agent = PerformanceLearningAgent(FakeRuntime(valid_output()))
        with self.assertRaises(AgentRuntimeError):
            agent.review({"handoff_id": "h1"}, **{**self.kwargs, "metrics": {"retention_curve": [
                {"seconds": 10, "audience_percentage": 80},
                {"seconds": 5, "audience_percentage": 70}
            ]}})


if __name__ == "__main__":
    unittest.main()
