import json
import os
import re

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException
from groq import BadRequestError, RateLimitError
from agents.production_utils import get_gemini_only_client
from pydantic import BaseModel, Field

load_dotenv()

router = APIRouter()
APP_VERSION = "2.4.0"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


class ScriptwriterRequest(BaseModel):
    headline: str = Field(min_length=5, max_length=300)
    story_summary: str = Field(min_length=20, max_length=12000)
    story_angle: str = Field(min_length=5, max_length=2000)
    hook_idea: str = Field(default="", max_length=1000)
    # Retained for API compatibility; KICKTALE currently generates Shorts only.
    target_duration: int = Field(default=55, ge=45, le=60)
    story_category: str = Field(default="UNIVERSAL", max_length=100)
    evidence_status: str = Field(default="UNVERIFIED", max_length=40)
    verification_report: str = Field(default="No independent verification report supplied.", max_length=16000)
    unsupported_details: list[str] = Field(default_factory=list, max_length=50)
    source_material: list[dict] = Field(default_factory=list, max_length=30)


def extract_verified_evidence(report_text):
    """Extract quote-validated evidence facts from the structured verification report."""
    try:
        report = json.loads(report_text) if isinstance(report_text, str) else report_text
    except (TypeError, ValueError, json.JSONDecodeError):
        return []

    found = []

    def walk(value):
        if isinstance(value, dict):
            facts = value.get("evidence_facts")
            if isinstance(facts, list):
                for item in facts:
                    if not isinstance(item, dict):
                        continue
                    fact = str(item.get("fact") or "").strip()
                    quote = str(item.get("verbatim_quote") or "").strip()
                    urls = item.get("supporting_urls") or []
                    classification = str(item.get("classification") or "REPORTED").upper()
                    if fact and quote and isinstance(urls, list) and urls:
                        found.append({
                            "fact": fact,
                            "verbatim_quote": quote,
                            "supporting_urls": urls,
                            "classification": classification,
                        })
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(report)
    unique = []
    seen = set()
    for item in found:
        key = (item["fact"].casefold(), item["verbatim_quote"].casefold())
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique[:10]


def build_prompt(request):
    evidence_facts = extract_verified_evidence(request.verification_report)
    evidence = {
        "status": request.evidence_status,
        "verified_evidence_facts": evidence_facts,
        "verification_report": request.verification_report,
        "unsupported_details": request.unsupported_details,
        "source_material": request.source_material,
    }
    return f"""
You are KICKTALE's senior documentary Shorts writer and story editor.
Brand: KICKTALE — Every Story Has a Secret.
KICKTALE tells factual, curiosity-driven stories across technology, history,
paranormal reports, science, nature, mysteries and unbelievable real events.

APPROVED STORY
Headline: {request.headline}
Category: {request.story_category}
Summary: {request.story_summary}
Story angle: {request.story_angle}
Suggested hook: {request.hook_idea or "Find the most surprising supported question."}

RESEARCH AND EVIDENCE PACKAGE
{json.dumps(evidence, ensure_ascii=False)}

YOUR TASK
Write ONE complete YouTube SHORT only. Target 50–55 seconds and 105–130 spoken words.
Do not generate long-form content.

RESEARCH-FIRST WRITING
- Read the complete evidence package before drafting.
- FIRST use the top-level verified_evidence_facts list. These facts were extracted
  from the verification report and passed separately so they are easy to identify.
- When at least three verified_evidence_facts are supplied, the narration MUST use
  at least three distinct facts from that list. Do not replace them with generic
  descriptions of teamwork, breakthroughs, importance or mystery.
- Preserve concrete names, quantities, methods, technical terms and outcomes exactly
  in meaning. Include the most memorable number or result when one is supplied.
- Use the verbatim quotes as evidence anchors, but paraphrase naturally; do not
  read source quotations aloud unless the wording itself matters.
- Select 3–5 of the strongest supported facts and make them the backbone of the story.
- If zero verified_evidence_facts are supplied, do not pretend specific findings are
  known. State the evidence gap in editorial_warnings and avoid vague claims of
  breakthroughs or significance.
- Explain what happened, how the researchers did it, what they found, and what the
  result does and does not establish.
- Build a narrative progression: specific curiosity hook, context/problem,
  investigation, step-by-step revelation, strongest supported result, memorable close.
- Each sentence must add a new fact or advance the story.
- Avoid generic filler such as "details are still emerging" when the evidence
  already contains specific details.
- Never claim "researchers are still examining" or "the scientific community is
  examining" unless a source explicitly says so.
- Do not invent missing mechanisms, statistics, quotations, dates, names, locations,
  motives, scientific implications or causal links.
- A quote-validated fact may be paraphrased faithfully. Do not expand its meaning.
- Treat CORROBORATED, REPORTED and UNVERIFIED as distinct evidence levels.
- Do not upgrade the supplied evidence status.
- If the evidence is thin, write a shorter, honest script and add a clear editorial
  warning identifying the missing information. Do not pad with generic claims.
- Do not refer to the viewer as if they already know the subject.
- Use natural spoken English, short sentences and easy-to-pronounce wording.
- End with: "Every story has a secret. Stay tuned to KICKTALE."

STORYTELLING QUALITY
- The opening line must name or clearly identify the unusual discovery/problem,
  not merely ask a broad question about AI, science or teamwork.
- Make the viewer understand the specific unusual part of this story within 10 seconds.
- Reveal facts in a deliberate sequence: setup, method, unexpected result, meaning.
- Use at least one memorable number/name/method in the middle when evidence supplies it.
- The payoff must answer the opening hook with the actual finding, not a vague lesson.
- Do not use empty claims such as "breakthroughs single models missed" unless the
  evidence identifies those breakthroughs.
- Distinguish a computational prediction/candidate from an experimentally confirmed
  discovery. Explain limitations when the evidence makes them relevant.
- Keep the tone cinematic but credible; no clickbait that overstates the research.

SCENES
Create 6–8 scenes. Each scene narration must be an exact consecutive segment
of full_narration. Include timestamp, visual description, concise on-screen caption
and visual asset type.
Allowed visual_asset_type values:
AI_GENERATED, LICENSED_STOCK, PUBLIC_DOMAIN, ORIGINAL_GRAPHIC,
FOOTAGE_REQUIRING_LICENSE.
Never imply generated recreations are authentic archival footage or real evidence.
Never recommend unauthorized use of copyrighted broadcast footage, photos or clips.

OUTPUT
Return ONLY valid JSON with this structure:
{{
  "headline": "string",
  "story_category": "string",
  "evidence_status": "CONFIRMED/REPORTED/RUMOUR/OPINION/UNVERIFIED",
  "shorts": {{
    "target_duration_seconds": 55,
    "estimated_duration_seconds": 0,
    "word_count": 0,
    "hook": "string",
    "full_narration": "string",
    "scenes": [
      {{
        "scene_number": 1,
        "timestamp": "0-6 seconds",
        "narration": "exact consecutive segment from full_narration",
        "visual_description": "specific visual description",
        "on_screen_caption": "short caption",
        "visual_asset_type": "AI_GENERATED"
      }}
    ],
    "editorial_warnings": []
  }},
  "claims_requiring_human_review": [],
  "unsupported_or_uncertain_details": [],
  "production_notes": [],
  "human_approval_required": true
}}
Return no markdown fences and no prose outside JSON.
"""
def extract_json(text):
    text = str(text or "").strip()
    text = re.sub(r"^\u0060\u0060\u0060(?:json)?\s*", "", text)
    text = re.sub(r"\s*\u0060\u0060\u0060$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The model did not return a JSON object.")
    return json.loads(text[start:end + 1])


def word_count(text):
    return len(re.findall(r"\b[\w’'-]+\b", str(text or "")))


def validate_format(data, key, min_scenes, max_scenes, duration_key, target):
    item = data.get(key)
    if not isinstance(item, dict):
        raise ValueError(f"Missing or invalid {key} script.")
    narration = str(item.get("full_narration", "")).strip()
    count = word_count(narration)
    if count < 40:
        raise ValueError(f"{key} narration is missing or too short.")
    item["full_narration"] = narration
    item["word_count"] = count
    if key == "shorts":
        item["target_duration_seconds"] = target
        item["estimated_duration_seconds"] = round(count / 2.3)
        scene_key = "scenes"
    else:
        item["target_duration_minutes"] = target
        item["estimated_duration_minutes"] = round(count / 130, 1)
        scene_key = "chapters"
    scenes = item.get(scene_key, [])
    if not isinstance(scenes, list):
        scenes = []
    valid = []
    allowed_assets = {
        "AI_GENERATED", "LICENSED_STOCK", "PUBLIC_DOMAIN",
        "ORIGINAL_GRAPHIC", "FOOTAGE_REQUIRING_LICENSE"
    }
    for index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            continue
        scene["visual_asset_type"] = str(
            scene.get("visual_asset_type", "ORIGINAL_GRAPHIC")
        ).upper()
        if scene["visual_asset_type"] not in allowed_assets:
            scene["visual_asset_type"] = "ORIGINAL_GRAPHIC"
        scene.setdefault("scene_number" if key == "shorts" else "chapter_number", index)
        scene.setdefault("narration", "")
        scene.setdefault("visual_description", "")
        scene.setdefault("on_screen_caption", "")
        valid.append(scene)
    item[scene_key] = valid
    warnings = item.get("editorial_warnings", [])
    if not isinstance(warnings, list):
        warnings = []
    if not min_scenes <= len(valid) <= max_scenes:
        warnings.append(f"Expected {min_scenes}–{max_scenes} {scene_key}; review scene structure.")
    if key == "shorts" and not 90 <= count <= 150:
        warnings.append("Short narration is outside the recommended 90–150 word range.")
    if key == "long_form" and not 900 <= count <= 1700:
        warnings.append("Long-form narration is outside the recommended 900–1,700 word range.")
    item["editorial_warnings"] = list(dict.fromkeys(warnings))
    return item


def validate_output(data, request):
    if not isinstance(data, dict):
        raise ValueError("AI response must be a JSON object.")
    data["headline"] = request.headline
    data["story_category"] = request.story_category
    allowed_statuses = {"CONFIRMED", "REPORTED", "RUMOUR", "OPINION", "UNVERIFIED"}
    status = str(request.evidence_status or "UNVERIFIED").upper()
    if status not in allowed_statuses:
        status = "UNVERIFIED"
    data["evidence_status"] = status
    data["shorts"] = validate_format(data, "shorts", 6, 8, "seconds", 55)
    verified_facts = extract_verified_evidence(request.verification_report)
    if not verified_facts:
        data["shorts"]["editorial_warnings"].append(
            "No quote-validated evidence facts reached the Scriptwriter. Strengthen research verification before production."
        )
    internal_phrases = (
        "evidence package", "verification report", "source material",
        "independent verification details", "research package"
    )
    narration_lower = data["shorts"]["full_narration"].casefold()
    if any(phrase in narration_lower for phrase in internal_phrases):
        data["shorts"]["editorial_warnings"].append(
            "Narration contains internal research/workflow language; rewrite before production."
        )
    # KICKTALE currently produces Shorts only. Discard any legacy long-form field.
    data.pop("long_form", None)
    for field in ("claims_requiring_human_review", "unsupported_or_uncertain_details", "production_notes"):
        if not isinstance(data.get(field), list):
            data[field] = []
    data["unsupported_or_uncertain_details"] = list(dict.fromkeys(
        data["unsupported_or_uncertain_details"] + request.unsupported_details
    ))
    if status != "CONFIRMED":
        data["claims_requiring_human_review"].append(
            "Review the entire story and its key claims against reliable sources before production."
        )
    data["claims_requiring_human_review"] = list(dict.fromkeys(data["claims_requiring_human_review"]))
    data["human_approval_required"] = True
    return data


def create_script_completion(client, messages):
    """Try Groq JSON mode first; fall back only when its JSON validator rejects it."""
    request_args = {
        "model": GROQ_MODEL,
        "messages": messages,
        "temperature": 0.35,
        "max_tokens": 7000,
    }
    try:
        return client.chat.completions.create(
            **request_args,
            response_format={"type": "json_object"},
        )
    except BadRequestError as error:
        body = getattr(error, "body", None)
        error_info = body.get("error", {}) if isinstance(body, dict) else {}
        error_code = error_info.get("code") if isinstance(error_info, dict) else None
        if error_code != "json_validate_failed":
            raise
        # Some model responses fail Groq's constrained JSON validator. The prompt
        # still requires JSON, and extract_json + validate_output enforce it locally.
        return client.chat.completions.create(**request_args)


@router.post("/write-script")
def write_script(request: ScriptwriterRequest):
    verified_facts = extract_verified_evidence(request.verification_report)
    if len(verified_facts) < 3:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INSUFFICIENT_VERIFIED_EVIDENCE",
                "message": (
                    "This story is not ready for scriptwriting. KICKTALE needs at least "
                    "3 quote-validated evidence facts. Run or strengthen story research first."
                ),
                "evidence_facts_available": len(verified_facts),
                "minimum_required": 3,
                "next_step": "Return to Research and improve the source evidence before generating a script."
            },
        )
    client = get_gemini_only_client()
    try:
        messages = [
            {
                "role": "system",
                "content": (
                    "You are KICKTALE's universal cinematic storyteller. "
                    "Accuracy comes before drama. Return valid JSON only."
                )
            },
            {"role": "user", "content": build_prompt(request)}
        ]
        response = create_script_completion(client, messages)
        result = validate_output(
            extract_json(response.choices[0].message.content),
            request
        )
        return {
            "brand": "KICKTALE",
            "agent": "Universal Scriptwriting Agent",
            "version": APP_VERSION,
            "status": "completed",
            "scripts": result,
            "evidence_facts_available": len(verified_facts),
            "evidence_quality_gate": "passed",
            "human_approval_required": True
        }
    except RateLimitError:
        raise HTTPException(
            status_code=429,
            detail="Gemini rate limit reached while generating scripts. Check quota and retry later."
        )
    except HTTPException:
        raise
    except (ValueError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=502, detail=f"Script output validation failed: {error}")
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Script generation failed: {type(error).__name__}: {error}")
