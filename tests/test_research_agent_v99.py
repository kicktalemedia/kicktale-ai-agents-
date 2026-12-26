import unittest

from agents import research_agent as research


class ResearchAgentV99Tests(unittest.TestCase):
    def test_same_story_candidates_merge_sources_and_categories(self):
        guardian = {
            "url": "https://news.google.com/rss/articles/guardian",
            "source": "The Guardian",
            "source_domain": "theguardian.com",
            "published": "2026-12-26T02:30:00+00:00",
        }
        asia = {
            "url": "https://news.google.com/rss/articles/asia",
            "source": "Asia Economy",
            "source_domain": "asiae.co.kr",
            "published": "2026-12-26T01:28:00+00:00",
        }
        candidates = [
            {
                "topic": "All-white panda reaches adulthood in China",
                "suggested_title": "The rare all-white panda survives to age nine",
                "category": "UNBELIEVABLE_REAL_STORIES",
                "also_relevant_categories": [],
                "_related_articles": [guardian],
                "supported_claims": ["An all-white panda reached adulthood."],
                "claims_to_verify": [],
            },
            {
                "topic": "Rare all-white panda turns nine in the wild",
                "suggested_title": "The world's first all-white panda turns nine",
                "category": "NATURE_AND_ANIMALS",
                "also_relevant_categories": [],
                "_related_articles": [asia],
                "supported_claims": ["The panda is nine years old."],
                "claims_to_verify": ["Whether it is the first."],
            },
        ]
        merged = research.remove_duplicate_candidates(candidates)
        self.assertEqual(len(merged), 1)
        self.assertEqual(len(merged[0]["_related_articles"]), 2)
        self.assertEqual(merged[0]["also_relevant_categories"], ["NATURE_AND_ANIMALS"])
        self.assertEqual(len(merged[0]["supported_claims"]), 2)

    def test_unrelated_candidates_are_not_merged(self):
        candidates = [
            {"topic": "All-white panda reaches adulthood", "_related_articles": []},
            {"topic": "Hubble observes planet losing atmosphere", "_related_articles": []},
        ]
        self.assertEqual(len(research.remove_duplicate_candidates(candidates)), 2)

    def test_shared_generic_news_phrases_do_not_merge_unrelated_stories(self):
        candidates = [
            {
                "topic": "Scientists reveal new discovery about ancient Roman tomb",
                "suggested_title": "New study reveals Roman burial chamber",
                "_related_articles": [],
            },
            {
                "topic": "Scientists reveal new discovery about a distant exoplanet",
                "suggested_title": "New study reveals planet losing atmosphere",
                "_related_articles": [],
            },
        ]
        self.assertEqual(len(research.remove_duplicate_candidates(candidates)), 2)

    def test_single_government_source_is_not_labeled_strong_evidence(self):
        candidate = {
            "category": "UNBELIEVABLE_REAL_STORIES",
            "topic": "A local survival account",
            "editorial_potential_score": 80,
            "_related_articles": [{
                "url": "https://news.google.com/rss/articles/example",
                "source": "Alexander County",
                "source_domain": "alexandercountync.gov",
                "published": "2026-12-22T15:00:00+00:00",
                "url_resolution_status": "unresolved_google_news_redirect",
            }],
        }
        result = research.calculate_candidate_metrics(
            candidate, {"available": False, "results": {}}
        )
        self.assertEqual(result["evidence_quality"], "Weak")
        self.assertEqual(result["source_corroboration_status"], "single_source_only")
        self.assertEqual(result["primary_or_institutional_domains"], ["alexandercountync.gov"])

    def test_youtube_research_reports_missing_api_key_without_fabricating_metrics(self):
        from unittest.mock import patch

        candidate = {
            "category": "HISTORY",
            "topic": "Ancient tomb discovery",
            "editorial_potential_score": 80,
        }
        with patch.dict("os.environ", {}, clear=True):
            result = research.get_youtube_demand_data([candidate])

        self.assertFalse(result["available"])
        self.assertEqual(result["status"], "api_key_not_configured")
        self.assertEqual(result["results"], {})

    def test_youtube_research_collects_recent_public_video_statistics(self):
        from unittest.mock import patch
        from datetime import timedelta

        candidate = {
            "category": "HISTORY",
            "topic": "Ancient tomb discovery",
            "trend_keyword": "ancient tomb discovery",
            "editorial_potential_score": 90,
        }
        published = (research.datetime.now(research.timezone.utc) - timedelta(days=2))
        published_text = published.isoformat().replace("+00:00", "Z")

        def fake_api(endpoint, params, api_key):
            if endpoint == "search":
                return {"items": [
                    {"id": {"videoId": "video123"}},
                    {"id": {"videoId": "video456"}},
                ]}
            return {"items": [
                {
                    "id": "video123",
                    "snippet": {
                        "title": "Ancient tomb discovery explained",
                        "channelTitle": "History Channel",
                        "publishedAt": published_text,
                    },
                    "statistics": {"viewCount": "12000"},
                },
                {
                    "id": "video456",
                    "snippet": {
                        "title": "Ancient tomb excavation in Egypt",
                        "channelTitle": "World History",
                        "publishedAt": published_text,
                    },
                    "statistics": {"viewCount": "9000"},
                },
            ]}

        with patch.dict("os.environ", {"YOUTUBE_API_KEY": "test-key"}):
            with patch("agents.research_agent._youtube_api_get", side_effect=fake_api):
                result = research.get_youtube_demand_data([candidate])

        key = "HISTORY:Ancient tomb discovery"
        self.assertTrue(result["available"])
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["results"][key]["sampled_video_count"], 2)
        self.assertEqual(result["results"][key]["videos"][0]["view_count"], 12000)
        self.assertGreater(result["results"][key]["demand_score"], 0)

    def test_category_discovery_queries_cover_underrepresented_story_types(self):
        history = research.CATEGORY_RULES["HISTORY"]["queries"]
        nature = research.CATEGORY_RULES["NATURE_AND_ANIMALS"]["queries"]
        unbelievable = research.CATEGORY_RULES["UNBELIEVABLE_REAL_STORIES"]["queries"]
        self.assertTrue(any("tomb" in query or "excavation" in query for query in history))
        self.assertTrue(any("endangered" in query or "conservation" in query for query in nature))
        self.assertTrue(any("rescue" in query or "survival" in query for query in unbelievable))

    def test_distinct_publishers_are_retained_as_separate_articles(self):
        articles = [
            {
                "category": "NATURE_AND_ANIMALS",
                "related_categories": ["NATURE_AND_ANIMALS"],
                "title": "Rare all-white panda turns nine in the wild",
                "url": "https://news.google.com/rss/articles/a",
                "source_domain": "asiae.co.kr",
            },
            {
                "category": "UNBELIEVABLE_REAL_STORIES",
                "related_categories": ["UNBELIEVABLE_REAL_STORIES"],
                "title": "Rare all-white panda reaches adulthood in China",
                "url": "https://news.google.com/rss/articles/b",
                "source_domain": "theguardian.com",
            },
        ]
        result = research.remove_cross_category_duplicate_articles(articles)
        self.assertEqual(len(result), 2)


    def test_truncated_groq_response_retries_with_larger_token_budget(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        truncated = SimpleNamespace(
            choices=[SimpleNamespace(finish_reason="length", message=SimpleNamespace(content=""))]
        )
        complete = SimpleNamespace(
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content='{"candidates": []}'))]
        )
        client = Mock()
        client.chat.completions.create.side_effect = [truncated, complete]

        with patch("agents.research_agent.time.sleep"):
            result = research.request_ai_analysis(client, "system", "user")

        self.assertEqual(result, {"candidates": []})
        self.assertEqual(client.chat.completions.create.call_count, 2)
        self.assertEqual(client.chat.completions.create.call_args_list[0].kwargs["max_tokens"], 2400)
        self.assertEqual(client.chat.completions.create.call_args_list[1].kwargs["max_tokens"], 3600)

    def test_groq_json_validation_error_retries_without_json_mode(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        complete = SimpleNamespace(
            choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content='{"candidates": []}'))]
        )
        client = Mock()
        client.chat.completions.create.side_effect = [
            RuntimeError("400 json_validate_failed"),
            complete,
        ]

        with patch("agents.research_agent.time.sleep"):
            result = research.request_ai_analysis(client, "system", "user")

        self.assertEqual(result, {"candidates": []})
        self.assertEqual(client.chat.completions.create.call_count, 2)
        self.assertIn("response_format", client.chat.completions.create.call_args_list[0].kwargs)
        self.assertNotIn("response_format", client.chat.completions.create.call_args_list[1].kwargs)


if __name__ == "__main__":
    unittest.main()
