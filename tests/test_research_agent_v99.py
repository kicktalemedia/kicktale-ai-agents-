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

    def test_trends_report_empty_data_separately_from_request_failure(self):
        from unittest.mock import patch

        class EmptyFrame:
            empty = True

        class EmptyTrendClient:
            def __init__(self, **kwargs):
                pass
            def build_payload(self, **kwargs):
                pass
            def interest_over_time(self):
                return EmptyFrame()

        candidate = {"category": "HISTORY", "topic": "Ancient tomb discovery"}
        with patch("pytrends.request.TrendReq", EmptyTrendClient):
            result = research.get_google_trends_data([candidate], "NP")
        self.assertFalse(result["available"])
        self.assertEqual(result["status"], "no_search_interest_data")
        self.assertEqual(result["diagnostics"]["attempted_keywords"], 1)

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
