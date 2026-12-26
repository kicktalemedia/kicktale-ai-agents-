import unittest
from unittest.mock import patch

from agents import research_agent as research


class ResearchAgentV98Tests(unittest.TestCase):
    def test_google_news_redirect_is_detected_before_domain_filtering(self):
        url = "https://news.google.com/rss/articles/example?oc=5"
        self.assertTrue(research.is_google_news_url(url))
        self.assertEqual(research.get_domain(url), "unknown")

    def test_direct_publisher_url_is_not_google_news(self):
        url = "https://www.theguardian.com/science/example"
        self.assertFalse(research.is_google_news_url(url))
        self.assertEqual(research.get_domain(url), "theguardian.com")

    def test_fictional_film_campaign_is_filtered(self):
        article = {
            "title": "Focus Features launches ghost-hunting hotline for Curry Barker's film",
            "summary": "A promotional hotline for an upcoming horror comedy."
        }
        self.assertTrue(research.is_promotional(article))

    def test_real_paranormal_reporting_is_not_rejected_by_film_filter(self):
        article = {
            "title": "Ebensburg's Old Stone Jail attracts ghost hunters and history buffs",
            "summary": "Visitors report unexplained sounds at the historic jail."
        }
        self.assertFalse(research.is_promotional(article))

    def test_anniversary_retrospective_is_filtered(self):
        article = {
            "title": "Five years of James Webb Space Telescope discoveries",
            "summary": "A look back at major discoveries."
        }
        self.assertTrue(research.is_promotional(article))

    def test_cross_category_duplicate_retains_both_category_fits(self):
        articles = [
            {
                "category": "NATURE_AND_ANIMALS",
                "related_categories": ["NATURE_AND_ANIMALS"],
                "title": "Rare all-white panda in China survives into adulthood",
                "url": "https://example.com/panda"
            },
            {
                "category": "UNBELIEVABLE_REAL_STORIES",
                "related_categories": ["UNBELIEVABLE_REAL_STORIES"],
                "title": "Rare all-white panda in China survives into adulthood",
                "url": "https://example.com/panda"
            }
        ]
        result = research.remove_cross_category_duplicate_articles(articles)
        self.assertEqual(len(result), 1)
        self.assertEqual(
            result[0]["related_categories"],
            ["NATURE_AND_ANIMALS", "UNBELIEVABLE_REAL_STORIES"]
        )

    def test_google_news_url_resolution_status_is_not_mislabeled_direct(self):
        article = {
            "url": "https://news.google.com/rss/articles/example?oc=5",
            "direct_url": None,
            "url_resolution_status": "not_attempted",
            "source": "Example Publisher",
            "source_domain": "example.com"
        }
        candidate = {"_related_articles": [article]}
        with patch.object(
            research, "resolve_article_url",
            return_value=(article["url"], "unknown", False)
        ):
            research.resolve_candidate_sources([candidate])
        self.assertEqual(
            article["url_resolution_status"],
            "unresolved_google_news_redirect"
        )
        result = research.calculate_candidate_metrics(
            {
                "category": "NATURE_AND_ANIMALS",
                "topic": "Example animal discovery",
                "editorial_potential_score": 60,
                "_related_articles": [article]
            },
            {"available": False, "results": {}}
        )
        self.assertEqual(
            result["publisher_link_quality"],
            "one_or_more_google_news_redirects_unresolved"
        )

    def test_google_news_redirect_resolves_to_publisher_domain(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def geturl(self):
                return "https://www.theguardian.com/science/example"

        with patch.object(research, "urlopen", return_value=FakeResponse()):
            direct_url, domain, resolved = research.resolve_article_url(
                "https://news.google.com/rss/articles/example?oc=5"
            )
        self.assertTrue(resolved)
        self.assertEqual(domain, "theguardian.com")
        self.assertEqual(direct_url, "https://www.theguardian.com/science/example")


if __name__ == "__main__":
    unittest.main()
