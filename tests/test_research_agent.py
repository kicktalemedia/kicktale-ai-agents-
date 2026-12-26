import unittest

from agents.research_agent import (
    category_relevance,
    is_promotional,
    is_duplicate,
    remove_cross_category_duplicate_articles,
    rank_candidates,
)


class ResearchAgentFilterTests(unittest.TestCase):
    def test_generic_science_words_do_not_pass_category_filter(self):
        article = {
            "title": "Scientists study a surprising new discovery",
            "summary": "Researchers report a study with important findings."
        }
        self.assertFalse(category_relevance(article, "SCIENCE_AND_SPACE"))

    def test_specific_science_signal_passes_title_filter(self):
        article = {
            "title": "NASA telescope identifies a distant planet",
            "summary": "A new observation is reported."
        }
        self.assertTrue(category_relevance(article, "SCIENCE_AND_SPACE"))

    def test_nature_species_signal_passes_title_filter(self):
        article = {
            "title": "New bandicoot species identified in museum specimens",
            "summary": "Researchers examined historical samples."
        }
        self.assertTrue(category_relevance(article, "NATURE_AND_ANIMALS"))

    def test_ghost_movie_promotion_is_rejected(self):
        article = {
            "title": "Anything But Ghosts documentary trailer released",
            "summary": "A new ghost hunting film is coming soon."
        }
        self.assertTrue(is_promotional(article))

    
    def test_ranking_uses_storytelling_audience_and_research_weights(self):
        candidates = [
            {
                "topic": "Interesting historical discovery",
                "suggested_title": "The hidden ancient chamber",
                "trend_keyword": "hidden ancient chamber",
                "category": "HISTORY",
                "editorial_potential_score": 90,
                "evidence_quality": "Moderate",
                "_related_articles": [
                    {"title": "A", "source": "Publisher A", "source_domain": "a.example", "published": "2026-12-25T00:00:00+00:00"},
                    {"title": "B", "source": "Publisher B", "source_domain": "b.example", "published": "2026-12-25T00:00:00+00:00"},
                ],
                "independent_verification": {"status": "reported"},
            },
            {
                "topic": "Less interesting technology report",
                "suggested_title": "A routine technology update",
                "trend_keyword": "routine technology update",
                "category": "AI_AND_TECHNOLOGY",
                "editorial_potential_score": 45,
                "evidence_quality": "Weak",
                "_related_articles": [
                    {"title": "C", "source": "Publisher C", "source_domain": "c.example", "published": "2026-12-25T00:00:00+00:00"},
                ],
                "independent_verification": {"status": "insufficient_evidence"},
            },
        ]
        youtube = {"results": {}}
        ranked = rank_candidates(candidates, youtube)
        self.assertEqual(ranked[0]["topic"], "Interesting historical discovery")
        self.assertTrue(all(item["metrics"]["story_selection_score"] >= 0 for item in ranked))
        self.assertEqual(
            ranked[0]["metrics"]["selection_weights"],
            {
                "storytelling_interest": 0.40,
                "youtube_audience_potential": 0.35,
                "research_availability": 0.25,
            },
        )
        # Weak or incomplete verification is advisory, not an eligibility gate.
        self.assertTrue(all(item["metrics"]["research_eligible"] for item in ranked))

    def test_near_duplicate_articles_are_removed(self):
        first = {"title": "Rare all-white panda survives into adulthood"}
        second = {"title": "Rare all white panda survives into adulthood"}
        self.assertTrue(is_duplicate(second, [first]))
        self.assertEqual(len(remove_cross_category_duplicate_articles([first, second])), 1)


if __name__ == "__main__":
    unittest.main()
