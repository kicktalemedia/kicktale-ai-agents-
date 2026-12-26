import json
import os
import re
import time
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from types import SimpleNamespace


class _RawResponse:
    def __init__(self, response):
        self._response = response
        self.headers = getattr(response, "headers", {})

    def parse(self):
        return self._response.parse()


class _CompletionProxy:
    def __init__(self, owner, raw=False):
        self.owner = owner
        self.raw = raw

    def create(self, **kwargs):
        return self.owner._create_completion(kwargs, raw=self.raw)


class _ProviderClient:
    """Gemini-first OpenAI-compatible client with optional Groq fallback."""

    def __init__(self, gemini_key, groq_key):
        from openai import OpenAI
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
        self.groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
        self.gemini_timeout = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "180"))
        self.gemini_reasoning_effort = os.getenv("GEMINI_REASONING_EFFORT", "low").strip().lower()
        self.gemini = OpenAI(
            api_key=gemini_key,
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            timeout=self.gemini_timeout,
            max_retries=1,
        ) if gemini_key else None
        if groq_key:
            from groq import Groq
            self.groq = Groq(api_key=groq_key, timeout=120.0, max_retries=1)
        else:
            self.groq = None
        self.chat = SimpleNamespace(completions=_CompletionProxy(self))
        self.chat.completions.with_raw_response = _CompletionProxy(self, raw=True)

    def _create_completion(self, kwargs, raw=False):
        request = dict(kwargs)
        last_error = None
        if self.gemini:
            gemini_request = dict(request)
            gemini_request["model"] = self.gemini_model
            if self.gemini_reasoning_effort in {"minimal", "low", "medium", "high"}:
                gemini_request.setdefault("reasoning_effort", self.gemini_reasoning_effort)
            started_at = time.monotonic()
            try:
                endpoint = self.gemini.chat.completions
                if raw:
                    return endpoint.with_raw_response.create(**gemini_request)
                return endpoint.create(**gemini_request)
            except Exception as error:
                last_error = error
                elapsed = round(time.monotonic() - started_at, 2)
                status_code = getattr(error, "status_code", None)
                request_id = getattr(error, "request_id", None)
                message = str(error).replace("\n", " ")[:500]
                print(
                    "Gemini request failed; trying configured Groq fallback. "
                    f"model={self.gemini_model} elapsed_seconds={elapsed} "
                    f"error_type={type(error).__name__} status_code={status_code} "
                    f"request_id={request_id} message={message}"
                )
        if self.groq:
            groq_request = dict(request)
            groq_request["model"] = request.get("model") or self.groq_model
            endpoint = self.groq.chat.completions
            if raw:
                return endpoint.with_raw_response.create(**groq_request)
            return endpoint.create(**groq_request)
        if last_error:
            raise last_error
        raise RuntimeError(
            "No AI provider is configured. Set GEMINI_API_KEY or GROQ_API_KEY."
        )


def test_gemini_connection():
    """Make a small direct Gemini request without invoking the Groq fallback."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {
            "status": "not_configured",
            "message": "GEMINI_API_KEY is not configured on the backend.",
        }

    from openai import OpenAI
    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    timeout = float(os.getenv("GEMINI_TEST_TIMEOUT_SECONDS", "90"))
    client = OpenAI(
        api_key=api_key,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        timeout=timeout,
        max_retries=0,
    )
    started_at = time.monotonic()
    try:
        # Keep this minimal and use Gemini's default sampling settings.
        # Gemini 3 models can behave poorly when temperature is overridden.
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "Reply with exactly: OK"}],
            max_tokens=16,
        )
        return {
            "status": "ok",
            "provider": "Gemini",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "response": (response.choices[0].message.content or "").strip()[:80],
        }
    except Exception as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "error_type": type(error).__name__,
            "status_code": getattr(error, "status_code", None),
            "request_id": getattr(error, "request_id", None),
            "message": str(error).replace("\n", " ")[:500],
            "cause_type": type(error.__cause__).__name__ if error.__cause__ else None,
        }


def test_gemini_native_connection():
    """Test Gemini through Google's native generateContent REST API, without Groq."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {
            "status": "not_configured",
            "provider": "Gemini",
            "api": "native_generateContent",
            "message": "GEMINI_API_KEY is not configured on the backend.",
        }

    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
    timeout = float(os.getenv("GEMINI_NATIVE_TEST_TIMEOUT_SECONDS", "45"))
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(model, safe='')}:generateContent"
    )
    payload = {
        "contents": [
            {"parts": [{"text": "Reply with exactly: OK"}]}
        ],
        "generationConfig": {"maxOutputTokens": 16},
    }
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    started_at = time.monotonic()

    try:
        with urlopen(request, timeout=timeout) as response:
            raw_body = response.read().decode("utf-8", errors="replace")
            data = json.loads(raw_body) if raw_body else {}
            candidates = data.get("candidates") or []
            parts = (
                candidates[0].get("content", {}).get("parts", [])
                if candidates else []
            )
            answer = " ".join(
                part.get("text", "") for part in parts if isinstance(part, dict)
            ).strip()
            return {
                "status": "ok",
                "provider": "Gemini",
                "api": "native_generateContent",
                "model": model,
                "latency_seconds": round(time.monotonic() - started_at, 2),
                "http_status": getattr(response, "status", 200),
                "response": answer[:160],
            }
    except HTTPError as error:
        raw_body = error.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw_body)
            details = parsed.get("error", {})
            error_message = details.get("message") or raw_body
            error_status = details.get("status")
        except (json.JSONDecodeError, AttributeError):
            error_message = raw_body or str(error)
            error_status = None
        return {
            "status": "error",
            "provider": "Gemini",
            "api": "native_generateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": error.code,
            "google_error_status": error_status,
            "message": str(error_message).replace("\n", " ")[:1000],
        }
    except (TimeoutError, socket.timeout) as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "api": "native_generateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(error).__name__,
            "message": "Timed out waiting for Google's native Gemini API response.",
        }
    except URLError as error:
        reason = getattr(error, "reason", error)
        return {
            "status": "error",
            "provider": "Gemini",
            "api": "native_generateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(reason).__name__,
            "message": str(reason).replace("\n", " ")[:500],
        }
    except Exception as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "api": "native_generateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(error).__name__,
            "message": str(error).replace("\n", " ")[:500],
        }




def test_gemini_model_access():
    """Read-only check that the Gemini key can access the configured model."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {
            "status": "not_configured",
            "provider": "Gemini",
            "message": "GEMINI_API_KEY is not configured on the backend.",
        }

    model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
    timeout = float(os.getenv("GEMINI_MODEL_TEST_TIMEOUT_SECONDS", "15"))
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(model, safe='')}"
    )
    request = Request(
        endpoint,
        headers={
            "x-goog-api-key": api_key,
            "User-Agent": "KICKTALE-model-access-diagnostic",
        },
        method="GET",
    )
    started_at = time.monotonic()
    try:
        with urlopen(request, timeout=timeout) as response:
            raw_body = response.read().decode("utf-8", errors="replace")
            data = json.loads(raw_body) if raw_body else {}
            methods = data.get("supportedGenerationMethods", [])
            return {
                "status": "ok",
                "provider": "Gemini",
                "check": "read_only_model_access",
                "model": model,
                "latency_seconds": round(time.monotonic() - started_at, 2),
                "http_status": getattr(response, "status", 200),
                "model_name": data.get("name"),
                "display_name": data.get("displayName"),
                "supported_generation_methods": methods,
                "generate_content_available": "generateContent" in methods,
            }
    except HTTPError as error:
        raw_body = error.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw_body)
            details = parsed.get("error", {})
            error_message = details.get("message") or raw_body
            error_status = details.get("status")
        except (json.JSONDecodeError, AttributeError):
            error_message = raw_body or str(error)
            error_status = None
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "read_only_model_access",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": error.code,
            "google_error_status": error_status,
            "message": str(error_message).replace("\\n", " ")[:1000],
        }
    except (TimeoutError, socket.timeout) as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "read_only_model_access",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(error).__name__,
            "message": "Timed out while checking model access with Google's API.",
        }
    except URLError as error:
        reason = getattr(error, "reason", error)
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "read_only_model_access",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(reason).__name__,
            "message": str(reason).replace("\\n", " ")[:500],
        }
    except Exception as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "read_only_model_access",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(error).__name__,
            "message": str(error).replace("\\n", " ")[:500],
        }


def test_google_network_connection():
    """Diagnose DNS, TCP, TLS, and HTTPS reachability to Google's API host."""
    host = "generativelanguage.googleapis.com"
    port = 443
    timeout = float(os.getenv("GOOGLE_NETWORK_TEST_TIMEOUT_SECONDS", "8"))
    results = {}
    addresses = []

    started = time.monotonic()
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        results["dns"] = {
            "status": "ok",
            "latency_seconds": round(time.monotonic() - started, 3),
            "resolved_addresses": sorted({item[4][0] for item in addresses})[:5],
        }
    except Exception as error:
        results["dns"] = {
            "status": "error",
            "latency_seconds": round(time.monotonic() - started, 3),
            "error_type": type(error).__name__,
            "message": str(error)[:300],
        }
        return {
            "status": "error",
            "host": host,
            "checks": results,
            "message": "DNS resolution failed before a connection to Google could be attempted.",
        }

    started = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout) as tcp_socket:
            results["tcp"] = {
                "status": "ok",
                "latency_seconds": round(time.monotonic() - started, 3),
                "destination_port": port,
            }
            tls_started = time.monotonic()
            context = ssl.create_default_context()
            with context.wrap_socket(tcp_socket, server_hostname=host) as tls_socket:
                results["tls"] = {
                    "status": "ok",
                    "latency_seconds": round(time.monotonic() - tls_started, 3),
                    "tls_version": tls_socket.version(),
                    "certificate_verified": True,
                }
    except Exception as error:
        stage = "tls" if results.get("tcp", {}).get("status") == "ok" else "tcp"
        results[stage] = {
            "status": "error",
            "latency_seconds": round(time.monotonic() - started, 3),
            "error_type": type(error).__name__,
            "message": str(error)[:300],
        }
        return {
            "status": "error",
            "host": host,
            "checks": results,
            "message": f"Google {stage.upper()} connectivity check failed.",
        }

    started = time.monotonic()
    request = Request(f"https://{host}/", headers={"User-Agent": "KICKTALE-network-diagnostic"})
    try:
        with urlopen(request, timeout=timeout) as response:
            results["https"] = {
                "status": "ok",
                "latency_seconds": round(time.monotonic() - started, 3),
                "http_status": response.status,
            }
    except HTTPError as error:
        # Any HTTP response proves DNS, TCP, TLS, and HTTP connectivity worked.
        results["https"] = {
            "status": "ok",
            "latency_seconds": round(time.monotonic() - started, 3),
            "http_status": error.code,
            "note": "Google returned an HTTP response; this connectivity check does not call an API method.",
        }
    except Exception as error:
        results["https"] = {
            "status": "error",
            "latency_seconds": round(time.monotonic() - started, 3),
            "error_type": type(error).__name__,
            "message": str(error)[:300],
        }

    overall_ok = all(item.get("status") == "ok" for item in results.values())
    return {
        "status": "ok" if overall_ok else "error",
        "host": host,
        "checks": results,
        "message": (
            "Render can reach Google's API host over HTTPS."
            if overall_ok
            else "The network check identified a failing connection stage."
        ),
    }


def get_groq_client():
    """Backward-compatible name; returns Gemini-primary/Groq-fallback client."""
    gemini_key = os.getenv("GEMINI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    if not gemini_key and not groq_key:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=503,
            detail="No AI provider is configured. Set GEMINI_API_KEY or GROQ_API_KEY.",
        )
    return _ProviderClient(gemini_key, groq_key)


def get_gemini_only_client():
    """Return a Gemini-only client; never fall back to Groq."""
    gemini_key = os.getenv("GEMINI_API_KEY")
    if not gemini_key:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=503,
            detail="Gemini is required for scriptwriting. Set GEMINI_API_KEY on the backend.",
        )
    return _ProviderClient(gemini_key, None)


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


def test_gemini_stream_generation(model_override=None):
    """Probe Gemini streaming generation and capture Google's HTTP error details."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {
            "status": "not_configured",
            "provider": "Gemini",
            "check": "stream_generation_probe",
            "message": "GEMINI_API_KEY is not configured on the backend.",
        }

    model = (model_override or os.getenv("GEMINI_MODEL", "gemini-3.8-flash")).strip()
    timeout = float(os.getenv("GEMINI_STREAM_TEST_TIMEOUT_SECONDS", "30"))
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(model, safe='')}:streamGenerateContent?alt=sse"
    )
    payload = {
        "contents": [{"parts": [{"text": "Reply with only the word OK."}]}],
        "generationConfig": {"maxOutputTokens": 8},
    }
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "Accept": "text/event-stream",
            "User-Agent": "KICKTALE-stream-generation-diagnostic",
        },
        method="POST",
    )
    started_at = time.monotonic()
    try:
        with urlopen(request, timeout=timeout) as response:
            headers_at = time.monotonic()
            first_text = ""
            event_count = 0
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data_text = line[5:].strip()
                if not data_text or data_text == "[DONE]":
                    continue
                event_count += 1
                try:
                    chunk = json.loads(data_text)
                except json.JSONDecodeError:
                    continue
                candidates = chunk.get("candidates") or []
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    first_text += "".join(
                        part.get("text", "") for part in parts if isinstance(part, dict)
                    )
                if first_text.strip():
                    break
            return {
                "status": "ok" if first_text.strip() else "incomplete",
                "provider": "Gemini",
                "check": "stream_generation_probe",
                "api": "native_streamGenerateContent",
                "model": model,
                "http_status": getattr(response, "status", 200),
                "time_to_response_headers_seconds": round(headers_at - started_at, 2),
                "time_to_first_text_seconds": round(time.monotonic() - started_at, 2),
                "stream_events_read": event_count,
                "response": first_text.strip()[:100],
            }
    except HTTPError as error:
        raw_body = error.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw_body)
            details = parsed.get("error", {})
            error_message = details.get("message") or raw_body
            error_status = details.get("status")
            error_code = details.get("code")
        except (json.JSONDecodeError, AttributeError):
            error_message, error_status, error_code = raw_body or str(error), None, None
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "stream_generation_probe",
            "api": "native_streamGenerateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": error.code,
            "google_error_status": error_status,
            "google_error_code": error_code,
            "message": str(error_message).replace("\\n", " ")[:1000],
        }
    except (TimeoutError, socket.timeout) as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "stream_generation_probe",
            "api": "native_streamGenerateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(error).__name__,
            "timeout_seconds": timeout,
            "message": "Google did not return a streaming generation response before the diagnostic timeout.",
        }
    except URLError as error:
        reason = getattr(error, "reason", error)
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "stream_generation_probe",
            "api": "native_streamGenerateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(reason).__name__,
            "message": str(reason).replace("\\n", " ")[:500],
        }
    except Exception as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "stream_generation_probe",
            "api": "native_streamGenerateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(error).__name__,
            "message": str(error).replace("\\n", " ")[:500],
        }


def test_gemini_generation_smoke(model_override=None):
    """Send one tiny native generateContent request with a short diagnostic timeout."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {
            "status": "not_configured",
            "provider": "Gemini",
            "check": "generation_smoke_test",
            "message": "GEMINI_API_KEY is not configured on the backend.",
        }

    model = (model_override or os.getenv("GEMINI_MODEL", "gemini-3.8-flash")).strip()
    timeout = float(os.getenv("GEMINI_SMOKE_TEST_TIMEOUT_SECONDS", "15"))
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(model, safe='')}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": "Reply with only the word OK."}]}],
        "generationConfig": {"maxOutputTokens": 8},
    }
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "User-Agent": "KICKTALE-generation-smoke-test",
        },
        method="POST",
    )
    started_at = time.monotonic()
    try:
        with urlopen(request, timeout=timeout) as response:
            raw_body = response.read().decode("utf-8", errors="replace")
            data = json.loads(raw_body) if raw_body else {}
            candidates = data.get("candidates") or []
            parts = (
                candidates[0].get("content", {}).get("parts", [])
                if candidates else []
            )
            answer = " ".join(
                part.get("text", "") for part in parts if isinstance(part, dict)
            ).strip()
            return {
                "status": "ok",
                "provider": "Gemini",
                "check": "generation_smoke_test",
                "api": "native_generateContent",
                "model": model,
                "latency_seconds": round(time.monotonic() - started_at, 2),
                "http_status": getattr(response, "status", 200),
                "response": answer[:100],
                "finish_reason": candidates[0].get("finishReason") if candidates else None,
            }
    except HTTPError as error:
        raw_body = error.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw_body)
            details = parsed.get("error", {})
            error_message = details.get("message") or raw_body
            error_status = details.get("status")
            error_code = details.get("code")
        except (json.JSONDecodeError, AttributeError):
            error_message, error_status, error_code = raw_body or str(error), None, None
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "generation_smoke_test",
            "api": "native_generateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": error.code,
            "google_error_status": error_status,
            "google_error_code": error_code,
            "message": str(error_message).replace("\\n", " ")[:1000],
        }
    except (TimeoutError, socket.timeout) as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "generation_smoke_test",
            "api": "native_generateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(error).__name__,
            "timeout_seconds": timeout,
            "message": "Gemini did not complete the tiny generation request before the diagnostic timeout.",
        }
    except URLError as error:
        reason = getattr(error, "reason", error)
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "generation_smoke_test",
            "api": "native_generateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(reason).__name__,
            "message": str(reason).replace("\\n", " ")[:500],
        }
    except Exception as error:
        return {
            "status": "error",
            "provider": "Gemini",
            "check": "generation_smoke_test",
            "api": "native_generateContent",
            "model": model,
            "latency_seconds": round(time.monotonic() - started_at, 2),
            "http_status": None,
            "error_type": type(error).__name__,
            "message": str(error).replace("\\n", " ")[:500],
        }
