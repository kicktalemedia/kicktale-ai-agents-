import unittest

from agents.research_agent import assess_winner, rank_candidates


def candidate(topic, editorial_score, articles, evidence="Moderate", verification=None):
    return {
        "topic": topic,
        "category": "SCIENCE_AND_SPACE",
        "editorial_potential_score": editorial_score,
        "evidence_quality": evidence,
        "original_event_date": None,
        "independent_verification": verification or {
            "status": "insufficient_evidence",
            "event_date_status": "not_established",
        },
        "publisher_link_quality": "one_or_more_google_news_redirects_unresolved",
        "_related_articles": [
            {
                "source_domain": domain,
                "source": domain,
                "published": "2026-12-25T00:00:00+00:00",
                "url": f"https://{domain}/story",
                "direct_url": None,
                "url_resolution_status": "unresolved",
            }
            for domain in articles
        ],
    }


class AudienceAwareStorySelectionTests(unittest.TestCase):
    def test_youtube_audience_performance_can_change_story_ranking(self):
        strongest_story = candidate(
            "Rare fossil discovery", 92, ["museum.edu", "science.org"]
        )
        popular_story = candidate(
            "Popular space topic", 65, ["nasa.gov", "news.example"]
        )
        youtube_data = {
            "available": True,
            "results": {
                "SCIENCE_AND_SPACE:Rare fossil discovery": {
                    "available": True, "sampled_video_count": 5, "demand_score": 2
                },
                "SCIENCE_AND_SPACE:Popular space topic": {
                    "available": True, "sampled_video_count": 5, "demand_score": 100
                },
            },
        }

        ranked = rank_candidates([popular_story, strongest_story], youtube_data)

        self.assertEqual(ranked[0]["topic"], "Popular space topic")
        self.assertGreater(
            ranked[0]["metrics"]["audience_potential_score"],
            ranked[1]["metrics"]["audience_potential_score"],
        )

    def test_research_availability_influences_score_without_hard_gate(self):
        weak_research = candidate(
            "Very interesting but poorly sourced", 99, ["single-source.example"]
        )
        researched_story = candidate(
            "Well-researched compelling story", 78, ["source-one.example", "source-two.example"]
        )

        ranked = rank_candidates([weak_research, researched_story], {"results": {}})

        self.assertTrue(all(item["metrics"]["research_eligible"] for item in ranked))
        self.assertTrue(all(item["metrics"]["research_availability_score"] >= 0 for item in ranked))
        # The more interesting story can still win despite thinner research.
        self.assertEqual(ranked[0]["topic"], "Very interesting but poorly sourced")

    def test_unknown_date_and_unresolved_links_are_advisories_not_selection_blocks(self):
        story = candidate(
            "Compelling researched story", 88, ["source-one.example", "source-two.example"]
        )
        ranked = rank_candidates([story], {"results": {}})
        assessment = assess_winner(ranked[0], candidate_count=3)

        self.assertTrue(assessment["sufficient"])
        self.assertTrue(assessment["advisories"])
        self.assertIn("YouTube audience potential", assessment["selection_basis"])

    def test_weak_evidence_is_a_warning_not_an_automatic_disqualification(self):
        story = candidate(
            "Interesting but weakly supported", 95,
            ["source-one.example", "source-two.example", "source-three.example"],
            evidence="Weak",
        )
        ranked = rank_candidates([story], {"results": {}})

        self.assertTrue(ranked[0]["metrics"]["research_eligible"])
        assessment = assess_winner(ranked[0], candidate_count=3)
        self.assertTrue(assessment["sufficient"])
        self.assertTrue(any("weak" in item.lower() for item in assessment["advisories"]))


if __name__ == "__main__":
    unittest.main()
