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


class ResearchFirstStorySelectionTests(unittest.TestCase):
    def test_youtube_views_do_not_change_editorial_ranking(self):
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

        self.assertEqual(ranked[0]["topic"], "Rare fossil discovery")
        self.assertEqual(
            ranked[0]["metrics"]["story_selection_score"], 92
        )

    def test_research_eligibility_precedes_editorial_score(self):
        weak_research = candidate(
            "Very interesting but poorly sourced", 99, ["single-source.example"]
        )
        researched_story = candidate(
            "Well-researched compelling story", 78, ["source-one.example", "source-two.example"]
        )

        ranked = rank_candidates([weak_research, researched_story], {"results": {}})

        self.assertEqual(ranked[0]["topic"], "Well-researched compelling story")
        self.assertTrue(ranked[0]["metrics"]["research_eligible"])
        self.assertFalse(ranked[1]["metrics"]["research_eligible"])

    def test_unknown_date_and_unresolved_links_are_advisories_not_selection_blocks(self):
        story = candidate(
            "Compelling researched story", 88, ["source-one.example", "source-two.example"]
        )
        ranked = rank_candidates([story], {"results": {}})
        assessment = assess_winner(ranked[0], candidate_count=3)

        self.assertTrue(assessment["sufficient"])
        self.assertTrue(assessment["advisories"])
        self.assertIn("YouTube views", assessment["selection_basis"])

    def test_weak_evidence_is_not_eligible_even_with_many_articles(self):
        story = candidate(
            "Interesting but weakly supported", 95,
            ["source-one.example", "source-two.example", "source-three.example"],
            evidence="Weak",
        )
        ranked = rank_candidates([story], {"results": {}})

        self.assertFalse(ranked[0]["metrics"]["research_eligible"])
        self.assertFalse(assess_winner(ranked[0], candidate_count=3)["sufficient"])


if __name__ == "__main__":
    unittest.main()
