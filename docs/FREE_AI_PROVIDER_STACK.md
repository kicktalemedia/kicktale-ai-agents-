# Free-tier AI provider setup

## Recommended default

The runtime defaults to Gemini when `AI_PROVIDER` is unset. Gemini API has a free tier for selected models and eligible projects, but quotas, model availability, regional access and data-use terms can change. Free tier is limited, not unlimited, and is not a promise of zero cost for every model or account.

Groq is an optional alternative. Its developer free tier also has model-specific rate and usage limits. It is not an unlimited fallback. The system never switches providers automatically.

## Configure on Windows PowerShell

Get an API key from Google AI Studio: https://aistudio.google.com/apikey

```powershell
$env:AI_PROVIDER = "gemini"
$env:GEMINI_API_KEY = "your-key"
$env:GEMINI_MODEL = "gemini-2.5-flash"
```

Optional Groq configuration:

```powershell
$env:AI_PROVIDER = "groq"
$env:GROQ_API_KEY = "your-key"
$env:GROQ_MODEL = "llama-3.3-70b-versatile"
```

Optional Anthropic remains supported only when deliberately selected:

```powershell
$env:AI_PROVIDER = "anthropic"
$env:ANTHROPIC_API_KEY = "your-key"
```

Install and run offline tests:

```powershell
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
```

## Cost and safety controls

- No key is committed to Git; use environment variables or a local secret manager.
- Importing, constructing the provider, or building the runtime makes no network request.
- A request occurs only when an agent is explicitly run.
- There is no automatic provider fallback or retry loop that could create surprise usage.
- Configure provider-side quotas/billing controls and monitor usage before testing.
- Do not treat a free tier as guaranteed availability. Check current limits and terms:
  - Gemini: https://ai.google.dev/gemini-api/docs/pricing
  - Groq: https://console.groq.com/docs/rate-limits
- Research search is separate from the writing model. Tavily's free allowance is subject to its current plan and credits; it is not unlimited.
- Local FFmpeg can assemble media without per-render API charges, but generated images, high-quality TTS and video generation may have separate limits or costs. This change does not claim the complete production pipeline is free.

## Provider interface

All providers implement the same `AgentProvider.generate(system_prompt, user_prompt)` contract. Select one explicitly with `AI_PROVIDER=gemini` (default), `groq`, or `anthropic`. There is deliberately no silent fallback.
