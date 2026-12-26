import json
import unittest
from unittest.mock import Mock

import httpx
from groq import BadRequestError

from agents.scriptwriter_agent import (
    ScriptwriterRequest,
    build_prompt,
    create_script_completion,
    extract_json,
    extract_verified_evidence,
    validate_output,
)


def make_request(**overrides):
    values = {
        "headline": "A remarkable discovery beneath an ancient city",
        "story_summary": "Researchers report an unusual archaeological discovery beneath an ancient city.",
        "story_angle": "What the discovery may reveal about daily life.",
        "hook_idea": "What if the ground beneath this city held a forgotten story?",
        "story_category": "HISTORY",
        "evidence_status": "REPORTED",
        "verification_report": "One publisher reports the discovery; independent confirmation is not yet available.",
        "unsupported_details": ["Exact age remains uncertain."]
    }
    values.update(overrides)
    return ScriptwriterRequest(**values)


def sample_output(evidence_status="REPORTED"):
    short = {
        "full_narration": (
            "A remarkable discovery is drawing attention beneath an ancient city. "
            "Researchers say the find may offer clues about people who lived there long ago. "
            "But the evidence available so far does not answer every question. "
            "The team will need further study before the full meaning becomes clear. "
            "For now, the discovery offers a new piece of a much larger historical puzzle."
        ),
        "scenes": [
            {
                "timestamp": f"{i * 7}-{(i + 1) * 7} seconds",
                "narration": "segment",
                "visual_description": "Original archaeological illustration",
                "on_screen_caption": "A hidden discovery",
                "visual_asset_type": "ORIGINAL_GRAPHIC"
            }
            for i in range(6)
        ]
    }
    long_paragraphs = [
        "The story begins with a question about what lies beneath an ancient city.",
        "Researchers have reported a discovery that could add another piece to the historical record.",
        "The available report describes the find, but important details remain uncertain and should not be treated as settled.",
        "To understand why the discovery matters, it helps to consider the wider context of the place and the people who lived there.",
        "Archaeological evidence is built carefully. Objects are examined, their locations are recorded, and interpretations are compared with other findings.",
        "That process can take time, and early reports do not always contain every answer.",
        "The discovery may help researchers ask better questions about the past, but it does not by itself prove every possible explanation.",
        "Further study and independent reporting will be important before stronger conclusions can be drawn.",
        "For now, the most responsible account is also the most interesting: a new clue has emerged, and its full meaning is still being investigated."
    ]
    long = {
        "full_narration": " ".join(long_paragraphs * 13),
        "chapters": [
            {
                "chapter_title": f"Chapter {i}",
                "timestamp": "approximate",
                "narration": "segment",
                "visual_description": "Map and original graphics",
                "on_screen_caption": "Historical context",
                "visual_asset_type": "ORIGINAL_GRAPHIC"
            }
            for i in range(10)
        ]
    }
    return {
        "evidence_status": evidence_status,
        "shorts": short,
        "long_form": long,
        "claims_requiring_human_review": [],
        "unsupported_or_uncertain_details": [],
        "production_notes": []
    }


class ScriptwriterAgentTests(unittest.TestCase):

    def test_json_validation_error_retries_without_response_format(self):
        error = BadRequestError(
            "Groq JSON validation failed",
            response=httpx.Response(
                400,
                request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            ),
            body={"error": {"code": "json_validate_failed"}}
        )
        client = Mock()
        client.chat.completions.create.side_effect = [error, "fallback-response"]

        result = create_script_completion(client, [{"role": "user", "content": "Return JSON"}])

        self.assertEqual(result, "fallback-response")
        self.assertEqual(client.chat.completions.create.call_count, 2)
        first_call = client.chat.completions.create.call_args_list[0]
        second_call = client.chat.completions.create.call_args_list[1]
        self.assertEqual(first_call.kwargs["response_format"], {"type": "json_object"})
        self.assertNotIn("response_format", second_call.kwargs)

    def test_non_json_bad_request_is_not_retried(self):
        error = BadRequestError(
            "Other Groq request error",
            response=httpx.Response(
                400,
                request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            ),
            body={"error": {"code": "invalid_request"}}
        )
        client = Mock()
        client.chat.completions.create.side_effect = error

        with self.assertRaises(BadRequestError):
            create_script_completion(client, [{"role": "user", "content": "Return JSON"}])

        self.assertEqual(client.chat.completions.create.call_count, 1)

    def test_prompt_is_universal_and_requests_evidence_led_shorts_only(self):
        prompt = build_prompt(make_request())
        self.assertIn("KICKTALE", prompt)
        self.assertIn("SHORT", prompt)
        self.assertNotIn("LONG_FORM", prompt)
        self.assertIn("verified_evidence_facts", prompt)
        self.assertIn("MUST use", prompt)
        self.assertIn("3–5", prompt)
        self.assertIn("Do not invent", prompt)

    def test_extracts_quote_validated_facts_from_nested_verification_report(self):
        report = {
            "independent_verification": {
                "status": "reported",
                "evidence_facts": [
                    {
                        "fact": "The model generated 51,200 crystal structures.",
                        "verbatim_quote": "generated 51,200 possible crystal structures",
                        "supporting_urls": ["https://example.edu/research"],
                        "classification": "REPORTED"
                    }
                ]
            }
        }
        facts = extract_verified_evidence(json.dumps(report))
        self.assertEqual(len(facts), 1)
        self.assertIn("51,200", facts[0]["fact"])
        prompt = build_prompt(make_request(verification_report=json.dumps(report)))
        self.assertIn("verified_evidence_facts", prompt)
        self.assertIn("51,200", prompt)
        self.assertIn("generated 51,200 possible crystal structures", prompt)

    def test_empty_verification_report_produces_no_verified_facts(self):
        self.assertEqual(extract_verified_evidence("No report supplied"), [])

    def test_write_script_quality_gate_rejects_fewer_than_three_verified_facts(self):
        from fastapi import HTTPException
        from agents.scriptwriter_agent import write_script

        with self.assertRaises(HTTPException) as context:
            write_script(make_request())
        self.assertEqual(context.exception.status_code, 422)
        self.assertEqual(context.exception.detail["code"], "INSUFFICIENT_VERIFIED_EVIDENCE")
        self.assertEqual(context.exception.detail["minimum_required"], 3)

    def test_quality_gate_accepts_three_quote_validated_facts(self):
        report = {
            "evidence_facts": [
                {
                    "fact": f"Verified fact number {i}.",
                    "verbatim_quote": f"exact supporting quotation number {i}",
                    "supporting_urls": [f"https://example{i}.edu/article"],
                    "classification": "REPORTED"
                }
                for i in range(1, 4)
            ]
        }
        facts = extract_verified_evidence(json.dumps(report))
        self.assertEqual(len(facts), 3)

    def test_extract_json_accepts_fenced_response(self):
        payload = {"shorts": {}, "long_form": {}}
        self.assertEqual(
            extract_json("Here is JSON:\\n" + json.dumps(payload)),
            payload
        )

    def test_validation_preserves_human_review_and_unsupported_details(self):
        result = validate_output(sample_output(), make_request())
        self.assertTrue(result["human_approval_required"])
        self.assertIn(
            "Exact age remains uncertain.",
            result["unsupported_or_uncertain_details"]
        )
        self.assertTrue(any(
            "entire story" in item
            for item in result["claims_requiring_human_review"]
        ))
        self.assertEqual(result["shorts"]["target_duration_seconds"], 55)
        self.assertNotIn("long_form", result)

    def test_validation_requires_shorts_but_discards_legacy_long_form(self):
        payload = sample_output()
        result = validate_output(payload, make_request())
        self.assertIn("shorts", result)
        self.assertNotIn("long_form", result)
        del payload["shorts"]
        with self.assertRaises(ValueError):
            validate_output(payload, make_request())

    def test_model_cannot_upgrade_unverified_story_to_confirmed(self):
        payload = sample_output(evidence_status="CONFIRMED")
        result = validate_output(
            payload,
            make_request(evidence_status="UNVERIFIED")
        )
        self.assertEqual(result["evidence_status"], "UNVERIFIED")
        self.assertTrue(result["claims_requiring_human_review"])

    def test_legacy_target_duration_is_accepted(self):
        request = make_request(target_duration=50)
        self.assertEqual(request.target_duration, 50)


if __name__ == "__main__":
    unittest.main()
