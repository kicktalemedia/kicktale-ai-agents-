import unittest

from agents.research_agent import (
    calculate_candidate_metrics,
    candidate_matches_article,
    is_category_excluded,
    robust_youtube_demand_score,
    youtube_video_relevance,
)


class ResearchQualityTests(unittest.TestCase):
    def setUp(self):
        self.panda_candidate = {
            "category": "NATURE_AND_ANIMALS",
            "topic": "White panda survives in the wild",
            "trend_keyword": "white panda survival",
            "suggested_title": "The rare white panda that survived in the wild",
        }

    def test_unrelated_minecraft_panda_video_is_rejected(self):
        title = (
            "JJ and Mikey survival in DOUBLE PITS POLAR BEAR 2026 "
            "& PANDA 2030 in Minecraft"
        )
        self.assertEqual(youtube_video_relevance(self.panda_candidate, title), 0)

    def test_relevant_white_panda_video_is_accepted(self):
        title = "A White Giant Panda Survived Seven Years in the Wild"
        self.assertGreater(youtube_video_relevance(self.panda_candidate, title), 0)

    def test_youtube_demand_uses_median_to_limit_outlier_effect(self):
        score, median_value = robust_youtube_demand_score([100, 110, 100000])
        self.assertEqual(median_value, 110.0)
        self.assertGreater(score, 0)
        self.assertLess(score, 50)

    def test_youtube_demand_requires_two_relevant_videos(self):
        score, median_value = robust_youtube_demand_score([5000])
        self.assertEqual(score, 0.0)
        self.assertIsNone(median_value)

    def test_candidate_does_not_attach_an_unrelated_story_article(self):
        article = {
            "title": "A White Panda Turns Nine in the Wild",
            "summary": "A rare panda has survived in the wild.",
        }
        candidate = {
            "topic": "Ramesses II son tomb discovered at Saqqara",
            "suggested_title": "The lost tomb of Ramesses II's son",
            "trend_keyword": "Ramesses II son tomb",
        }
        self.assertFalse(candidate_matches_article(candidate, article))

    def test_candidate_accepts_article_about_the_same_event(self):
        article = {
            "title": "Sarcophagi of Ramesses II's son and queen discovered at Saqqara",
            "summary": "Egyptian officials announced the tomb discovery.",
        }
        candidate = {
            "topic": "Ramesses II son tomb discovered at Saqqara",
            "suggested_title": "The lost tomb of Ramesses II's son",
            "trend_keyword": "Ramesses II son tomb",
        }
        self.assertTrue(candidate_matches_article(candidate, article))

    def test_celebrity_gossip_is_excluded_from_mysteries(self):
        article = {
            "title": "New Britney Spears mystery as special man faces troubling incidents",
            "summary": "",
        }
        self.assertTrue(is_category_excluded(article, "MYSTERIES"))

    def test_conservation_funding_announcement_is_excluded_from_nature(self):
        article = {
            "title": "Applications Open for Conservation Fund for Threatened Wildlife",
            "summary": "",
        }
        self.assertTrue(is_category_excluded(article, "NATURE_AND_ANIMALS"))

    def test_evergreen_haunted_hotel_listicle_is_excluded(self):
        article = {
            "title": "8 haunted hotels in America",
            "summary": "A guide to the best haunted hotels.",
        }
        self.assertTrue(is_category_excluded(article, "GHOST_AND_PARANORMAL"))

    def test_domain_count_does_not_upgrade_weak_evidence_quality(self):
        articles = [
            {"source_domain": "one.example", "source": "One", "published": "2026-12-25T00:00:00+00:00", "url": "https://one.example/a", "url_resolution_status": "already_direct"},
            {"source_domain": "two.example", "source": "Two", "published": "2026-12-25T00:00:00+00:00", "url": "https://two.example/a", "url_resolution_status": "already_direct"},
            {"source_domain": "three.example", "source": "Three", "published": "2026-12-25T00:00:00+00:00", "url": "https://three.example/a", "url_resolution_status": "already_direct"},
        ]
        candidate = {
            "category": "HISTORY",
            "topic": "A historical discovery",
            "evidence_quality": "Weak",
            "original_event_date": None,
            "_related_articles": articles,
        }
        result = calculate_candidate_metrics(candidate, {"results": {}})
        self.assertEqual(result["evidence_quality"], "Weak")
        self.assertEqual(result["metrics"]["distinct_source_domains"], 3)


if __name__ == "__main__":
    unittest.main()
