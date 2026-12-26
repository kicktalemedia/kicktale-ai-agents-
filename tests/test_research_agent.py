import unittest

from agents.research_agent import (
    category_relevance,
    is_promotional,
    is_duplicate,
    remove_cross_category_duplicate_articles,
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

    def test_near_duplicate_articles_are_removed(self):
        first = {"title": "Rare all-white panda survives into adulthood"}
        second = {"title": "Rare all white panda survives into adulthood"}
        self.assertTrue(is_duplicate(second, [first]))
        self.assertEqual(len(remove_cross_category_duplicate_articles([first, second])), 1)


if __name__ == "__main__":
    unittest.main()
