import json
from types import SimpleNamespace

import pytest

from agents.scriptwriter_agent import (
    ScriptwriterRequest,
    build_prompt,
    extract_json,
    validate_output,
)


def request():
    return ScriptwriterRequest(
        headline="A remarkable discovery beneath an ancient city",
        story_summary="Researchers report an unusual archaeological discovery beneath an ancient city.",
        story_angle="What the discovery may reveal about daily life.",
        hook_idea="What if the ground beneath this city held a forgotten story?",
        story_category="HISTORY",
        evidence_status="REPORTED",
        verification_report="One publisher reports the discovery; independent confirmation is not yet available.",
        unsupported_details=["Exact age remains uncertain."]
    )


def sample_output():
    short = {
        "full_narration": "A remarkable discovery is drawing attention beneath an ancient city. Researchers say the find may offer clues about people who lived there long ago. But the evidence available so far does not answer every question. The team will need further study before the full meaning becomes clear. For now, the discovery offers a new piece of a much larger historical puzzle.",
        "scenes": [
            {"timestamp": f"{i*7}-{(i+1)*7} seconds", "narration": "segment", "visual_description": "Original archaeological illustration", "on_screen_caption": "A hidden discovery", "visual_asset_type": "ORIGINAL_GRAPHIC"}
            for i in range(6)
        ]
    }
    long = {
        "full_narration": " ".join([
            "The story begins with a question about what lies beneath an ancient city.",
            "Researchers have reported a discovery that could add another piece to the historical record.",
            "The available report describes the find, but important details remain uncertain and should not be treated as settled.",
            "To understand why the discovery matters, it helps to consider the wider context of the place and the people who lived there.",
            "Archaeological evidence is built carefully. Objects are examined, their locations are recorded, and interpretations are compared with other findings.",
            "That process can take time, and early reports do not always contain every answer.",
            "The discovery may help researchers ask better questions about the past, but it does not by itself prove every possible explanation.",
            "Further study and independent reporting will be important before stronger conclusions can be drawn.",
            "For now, the most responsible account is also the most interesting: a new clue has emerged, and its full meaning is still being investigated."
        ] * 13),
        "chapters": [
            {"chapter_title": f"Chapter {i}", "timestamp": "approximate", "narration": "segment", "visual_description": "Map and original graphics", "on_screen_caption": "Historical context", "visual_asset_type": "ORIGINAL_GRAPHIC"}
            for i in range(10)
        ]
    }
    return {
        "evidence_status": "REPORTED",
        "shorts": short,
        "long_form": long,
        "claims_requiring_human_review": [],
        "unsupported_or_uncertain_details": [],
        "production_notes": []
    }


def test_prompt_is_universal_and_requests_two_formats():
    prompt = build_prompt(request())
    assert "NOT a football-only channel" in prompt
    assert "SHORTS" in prompt and "LONG_FORM" in prompt
    assert "Do not invent dates" in prompt


def test_extract_json_accepts_fenced_response():
    payload = {"shorts": {}, "long_form": {}}
    assert extract_json("Here is JSON:\n" + json.dumps(payload)) == payload


def test_validation_preserves_human_review_and_unsupported_details():
    result = validate_output(sample_output(), request())
    assert result["human_approval_required"] is True
    assert "Exact age remains uncertain." in result["unsupported_or_uncertain_details"]
    assert any("entire story" in item for item in result["claims_requiring_human_review"])
    assert result["shorts"]["target_duration_seconds"] == 55
    assert result["long_form"]["target_duration_minutes"] == 10


def test_validation_rejects_missing_long_form():
    payload = sample_output()
    del payload["long_form"]
    with pytest.raises(ValueError):
        validate_output(payload, request())


def test_invalid_evidence_status_defaults_to_unverified():
    payload = sample_output()
    payload["evidence_status"] = "MADE_UP"
    result = validate_output(payload, request())
    assert result["evidence_status"] == "UNVERIFIED"
