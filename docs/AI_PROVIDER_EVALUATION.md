# AI Provider Evaluation

Last reviewed: 2026-12-27

## Decision

Do not hard-code one model across the system. Keep the provider adapter replaceable and choose models per task after running the same benchmark prompts against each candidate.

A sensible first evaluation set is:

- **Claude Haiku 5.5** for topic clustering, structured extraction, summarization, and routine agent tasks where low cost and speed matter.
- **Claude Sonnet 5.5** as a candidate for story development and scriptwriting, where narrative quality and instruction-following matter more than the lowest token price.
- **OpenAI GPT-5.4 mini** as an independent comparison candidate for structured reasoning and script drafts.
- **Gemini API** as a possible low-cost/free-tier experiment only after checking the actual project eligibility and current quotas in AI Studio. Do not assume a free quota is available to every account.

This is a shortlist for testing, not a claim that one model is universally best. No provider is selected as the permanent default yet.

## Public API price snapshot

USD per 1 million text tokens. Prices are published list prices and can change; check the linked official pages before enabling billing.

| Candidate | Input | Output | Intended test |
|---|---:|---:|---|
| Claude Haiku 5.5 (prompts up to 100K) | $0.10 | $0.50 | Discovery, extraction, summaries |
| Claude Sonnet 5.5 | $2.00 | $10.00 | Story angle, scriptwriting |
| OpenAI GPT-5.4 mini | $0.75 | $4.50 | Structured tasks and script comparison |

Sources:
- Anthropic Claude platform pricing: https://claude.com/platform/api
- OpenAI API pricing: https://developers.openai.com/api/docs/pricing
- Gemini API getting started and billing setup: https://ai.google.dev/gemini-api/docs/get-started
- Gemini API rate limits: https://ai.google.dev/gemini-api/docs/rate-limits

Claude's consumer Claude.ai free plan does **not** mean Claude API calls are free. API usage is billed separately. Google AI Studio's free API tier is subject to model, project, account eligibility, and quota conditions; paid access requires billing setup. Check the current project dashboard rather than relying on an assumed quota.

## How to choose the scriptwriting model

Use a fixed evaluation set of at least 10 subjects from the configured channel niche. For each model, provide identical research dossiers and ask for the same script format. Score each draft from 1–5 on:

1. Opening hook: compelling but truthful; no fabricated stakes.
2. Narrative structure: clear setup, progression, tension, payoff.
3. Spoken naturalness: sounds like a human narrator, not an essay.
4. Retention: purposeful transitions and curiosity without empty clickbait.
5. Factual fidelity: every factual statement traceable to the supplied evidence.
6. Nuance: uncertainty, disagreement, and context are preserved.
7. Editability: scenes, pacing, and visual opportunities are practical.
8. Revision responsiveness: follows editorial feedback without degrading accuracy.

Have a human reviewer score drafts without seeing the model name where practical. Record latency, input/output tokens, estimated cost per accepted script, revision count, and factual errors. A cheap first draft that needs many revisions may cost more overall.

## Initial routing hypothesis

| Agent work | First model to test |
|---|---|
| Topic Discovery and trend summaries | Haiku 5.5 |
| Research synthesis | Haiku 5.5, with source retrieval performed by dedicated research tools |
| Claim extraction / fact-check report formatting | Haiku 5.5, with evidence review and verdict decisions independently gated |
| Story selection and editorial critique | Sonnet 5.5 vs GPT-5.4 mini |
| Final scriptwriting | Sonnet 5.5 vs GPT-5.4 mini |
| Quality-control review | Independent second model, not the same model that wrote the script |

The model must never be treated as the source of truth. Research tools collect evidence; human/editorial rules assess it; structured validators enforce contracts. A model saying that a claim is verified is not proof that verification happened.

## Cost controls before activation

- No API call should happen until an API key is configured by the project owner.
- Never commit keys to Git or put them in prompts, config files, job records, or logs.
- Set provider spending limits where available and implement per-job token/cost budgets.
- Cache reusable research summaries where appropriate; avoid resending large dossiers unnecessarily.
- Use smaller models for bounded routine tasks and escalate only when quality evaluation justifies it.
- Log model ID, prompt/version, token usage, latency, and estimated cost for each run.
- Stop on budget exhaustion; do not silently switch to a paid provider.
- No live provider has been activated by this document.

## Next implementation step

Implement an optional Anthropic adapter behind the existing AgentProvider protocol, but keep it disabled until the owner adds an API key and explicitly authorizes a small test. Add a second adapter only after the benchmark shows a meaningful benefit.
