import unittest
from unittest.mock import patch

from agents.story_verification import _is_public_host, verify_story_candidate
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

    def test_winner_requires_independent_corroboration_and_quoted_event_date(self):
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
        self.assertFalse(assessment["sufficient"])
        self.assertTrue(any("corroborated" in reason for reason in assessment["reasons"]))
        self.assertTrue(any("event date" in reason for reason in assessment["reasons"]))


if __name__ == "__main__":
    unittest.main()
