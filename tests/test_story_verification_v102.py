import unittest
from unittest.mock import patch

from agents.story_verification import _is_public_host, _topic_match, verify_story_candidate
from agents.research_agent import youtube_video_relevance, assess_winner


class StoryVerificationV102Tests(unittest.TestCase):
    def test_private_and_loopback_hosts_are_rejected(self):
        self.assertFalse(_is_public_host("127.0.0.1"))
        self.assertFalse(_is_public_host("localhost"))

    def test_no_inspectable_independent_sources_fails_closed(self):
        with patch("agents.story_verification._search_news", return_value=[]):
            result = verify_story_candidate(
                {"topic": "A newly discovered ancient tomb", "supported_claims": ["A tomb was discovered"]},
                object(),
                lambda url: (url, "unknown", False),
            )
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertIsNone(result["original_event_date"])
        self.assertIn("source_collection_diagnostics", result)
        self.assertEqual(result["source_collection_diagnostics"]["sources_inspected"], 0)

    def test_failed_candidate_source_reports_fetch_failure(self):
        candidate = {
            "topic": "A newly discovered ancient tomb",
            "_related_articles": [{
                "url": "https://example.org/tomb-report",
                "source": "Example Archaeology",
            }],
        }
        with patch("agents.story_verification._safe_fetch_detailed", return_value=(None, "publisher_blocked_http_403")):
            with patch("agents.story_verification._search_news", return_value=[]):
                result = verify_story_candidate(
                    candidate,
                    object(),
                    lambda url: (url, "example.org", False),
                )
        diagnostics = result["source_collection_diagnostics"]
        self.assertEqual(diagnostics["candidate_sources_attempted"], 1)
        self.assertEqual(diagnostics["rejection_counts"]["fetch_failed_or_unreadable"], 1)\n        self.assertEqual(diagnostics["source_attempts"][0]["detail"], "publisher_blocked_http_403")
        self.assertEqual(diagnostics["source_attempts"][0]["status"], "fetch_failed_or_unreadable")

    def test_selected_candidate_sources_are_inspected_before_supplemental_search(self):
        candidate = {
            "topic": "A newly discovered ancient tomb",
            "supported_claims": ["Archaeologists documented a newly discovered tomb"],
            "_related_articles": [{
                "url": "https://example.org/ancient-tomb-report",
                "source": "Example Archaeology",
            }],
        }
        page = {
            "url": "https://example.org/ancient-tomb-report",
            "domain": "example.org",
            "title": "A newly discovered ancient tomb",
            "text": (
                "Archaeologists uncovered a stone burial chamber. "
                "The chamber contained three carved objects. "
                "Researchers documented the entrance with a measured survey."
            ),
        }
        report = {
            "claim_results": [{
                "claim": "A tomb was discovered",
                "classification": "REPORTED",
                "supporting_urls": ["https://example.org/ancient-tomb-report"],
                "explanation": "The inspected article describes the discovery.",
            }],
            "evidence_facts": [
                {"fact": "Archaeologists uncovered a stone burial chamber.", "verbatim_quote": "Archaeologists uncovered a stone burial chamber.", "supporting_urls": ["https://example.org/ancient-tomb-report"], "classification": "REPORTED"},
                {"fact": "The chamber contained three carved objects.", "verbatim_quote": "The chamber contained three carved objects.", "supporting_urls": ["https://example.org/ancient-tomb-report"], "classification": "REPORTED"},
                {"fact": "Researchers documented the entrance with a measured survey.", "verbatim_quote": "Researchers documented the entrance with a measured survey.", "supporting_urls": ["https://example.org/ancient-tomb-report"], "classification": "REPORTED"},
            ],
            "overall_notes": "Three exact facts were extracted from the selected candidate source.",
        }
        with patch("agents.story_verification._safe_fetch_detailed", return_value=(page, "inspected")):
            with patch("agents.story_verification._search_news", return_value=[]):
                result = verify_story_candidate(
                    candidate, object(), lambda url: (url, "example.org", False),
                    ai_requester=lambda client, system, prompt: report,
                )
        self.assertEqual(result["evidence_facts_count"], 3)
        self.assertTrue(result["script_ready"])
        self.assertEqual(result["sources_inspected"], 1)

    def test_evidence_topic_match_uses_candidate_headline_and_claims(self):
        candidate = {
            "topic": "A rare ancient artifact",
            "suggested_title": "Mesopotamian moon god stele discovered in burial",
            "supported_claims": ["A votive stele dedicated to the moon god was found"],
        }
        article = (
            "Rare stele dedicated to moon god found in grave in Turkey. "
            "Archaeologists describe the Mesopotamian artifact and its burial context."
        )
        self.assertTrue(_topic_match(candidate, article))

    def test_generic_alcatraz_prison_video_does_not_match_ebensburg_jail(self):
        candidate = {
            "topic": "Ebensburg's Old Stone Jail draws ghost hunters and history buffs",
            "trend_keyword": "Ebensburg Old Stone Jail ghost hunters",
            "suggested_title": "Inside Ebensburg's Haunted Old Stone Jail",
        }
        self.assertEqual(
            youtube_video_relevance(
                candidate,
                "Alcatraz Penitentiary #alcatraz #history #jail #prison #travel",
            ),
            0,
        )

    def test_missing_automated_corroboration_and_event_date_are_advisories(self):
        winner = {
            "metrics": {
                "distinct_source_domains": 3,
                "news_coverage_count": 3,
                "original_event_freshness": "recent",
                "youtube_demand": {"available": True, "sampled_video_count": 3},
            },
            "evidence_quality": "Strong",
            "publisher_link_quality": "all_direct_publisher_links",
            "independent_verification": {
                "status": "reported",
                "event_date_status": "not_established",
            },
        }
        assessment = assess_winner(winner, 4)
        self.assertTrue(assessment["sufficient"])
        self.assertTrue(any("corroborated" in note for note in assessment["advisories"]))
        self.assertTrue(any("event date" in note for note in assessment["advisories"]))


if __name__ == "__main__":
    unittest.main()
