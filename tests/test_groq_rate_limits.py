import unittest
from types import SimpleNamespace

from agents.research_agent import (
    extract_groq_rate_limit_headers,
    groq_rate_limit_wait_seconds,
    parse_groq_duration,
    groq_token_budget_wait_seconds,
)


class GroqRateLimitHeaderTests(unittest.TestCase):
    def test_parse_seconds_and_compound_reset_durations(self):
        self.assertEqual(parse_groq_duration("7.66s"), 7.66)
        self.assertAlmostEqual(parse_groq_duration("2m59.56s"), 179.56)
        self.assertEqual(parse_groq_duration("1h2m3s"), 3723)
        self.assertIsNone(parse_groq_duration("unknown"))

    def test_extracts_documented_headers_from_sdk_error_response(self):
        headers = {
            "retry-after": "2",
            "x-ratelimit-limit-requests": "14400",
            "x-ratelimit-limit-tokens": "18000",
            "x-ratelimit-remaining-requests": "14370",
            "x-ratelimit-remaining-tokens": "0",
            "x-ratelimit-reset-requests": "2m59.56s",
            "x-ratelimit-reset-tokens": "7.66s",
        }
        error = SimpleNamespace(response=SimpleNamespace(headers=headers))
        result = extract_groq_rate_limit_headers(error)
        self.assertEqual(result["retry-after"], "2")
        self.assertEqual(result["x-ratelimit-remaining-tokens"], "0")
        self.assertEqual(result["x-ratelimit-reset-tokens"], "7.66s")

    def test_prefers_retry_after_header(self):
        metadata = {
            "retry-after": "2",
            "x-ratelimit-remaining-tokens": "0",
            "x-ratelimit-reset-tokens": "7.66s",
        }
        self.assertEqual(groq_rate_limit_wait_seconds(metadata, 20), 2)

    def test_uses_token_reset_when_retry_after_is_absent(self):
        metadata = {
            "x-ratelimit-remaining-tokens": "0",
            "x-ratelimit-reset-tokens": "7.66s",
        }
        self.assertEqual(groq_rate_limit_wait_seconds(metadata, 20), 7.66)

    def test_uses_exponential_fallback_when_headers_are_missing(self):
        self.assertEqual(groq_rate_limit_wait_seconds({}, 40), 40)

    def test_token_budget_gate_waits_only_when_estimate_exceeds_remaining(self):
        headers = {
            "x-ratelimit-remaining-tokens": "100",
            "x-ratelimit-reset-tokens": "7.66s",
        }
        self.assertEqual(groq_token_budget_wait_seconds(headers, 100, 100), 7.66)
        self.assertEqual(groq_token_budget_wait_seconds(headers, 100, 20), 0.0)

    def test_token_budget_gate_ignores_missing_headers(self):
        self.assertIsNone(groq_token_budget_wait_seconds({}, 100, 100))


if __name__ == "__main__":
    unittest.main()
