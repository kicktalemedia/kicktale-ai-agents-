import json
import re


def get_groq_client():
    import os
    from fastapi import HTTPException
    from groq import Groq

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="GROQ_API_KEY is not configured.")
    return Groq(api_key=api_key)


def extract_json_object(value):
    text = str(value or "").strip()
    fence = chr(96) * 3
    if text.startswith(fence):
        text = text[len(fence):]
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
        if text.endswith(fence):
            text = text[:-len(fence)].strip()
    start = text.find("{")
    if start < 0:
        raise ValueError("The model did not return a JSON object.")
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:index + 1])
    raise ValueError("The model returned incomplete JSON.")


def create_json_completion(client, model, messages, temperature=0.2, max_tokens=3000):
    from groq import BadRequestError
    args = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    try:
        return client.chat.completions.create(
            **args,
            response_format={"type": "json_object"},
        )
    except BadRequestError as error:
        body = getattr(error, "body", None)
        info = body.get("error", {}) if isinstance(body, dict) else {}
        code = info.get("code") if isinstance(info, dict) else None
        if code != "json_validate_failed":
            raise
        return client.chat.completions.create(**args)


def word_count(text):
    return len(re.findall(r"\b[\w’'-]+\b", str(text or "")))
