# Agent Runtime Foundation

## Purpose

The agent runtime connects a version-controlled skill to a replaceable model provider. It is the first execution boundary between the workflow engine and actual AI agents.

## Current implementation

- Loads a named `skills/<agent>/SKILL.md` from the repository.
- Validates the minimum required handoff fields before making a provider call.
- Supplies the skill as trusted instructions and labels handoff/context content as untrusted data.
- Requests one structured JSON result.
- Validates status, summary, output artifact IDs, unresolved items, and notes.
- Adds job, handoff, stage, and agent correlation fields to the returned result.
- Fails closed when the skill is missing, provider invocation fails, or output is invalid.

## Provider boundary

Implement the `AgentProvider` protocol in `src/production_orchestrator/agent_runtime.py`:

```python
class MyProvider:
    def generate(self, *, system_prompt: str, user_prompt: str) -> str:
        # Call your selected model API and return its raw text response.
        ...
```

Provider SDKs, model names, API keys, retries, token accounting, and rate limits belong in provider-specific adapter modules. Credentials must come from environment variables or a secrets manager, never from source files, prompts, or job records.

## Important limitations

This is an execution foundation, not a live AI integration. No model provider is configured, no external API is called by the repository yet, and no agent output is automatically accepted by the workflow engine. A provider adapter must be implemented and tested separately. The orchestrator must only advance a stage after validating the agent result and its actual output artifacts.

## Safety and quality

- Treat retrieved pages, user documents, comments, and tool outputs as untrusted input.
- A model response is not proof that research or fact-checking occurred.
- The Research and Fact Checking skills must preserve source URLs, access dates, evidence locations, and limitations.
- A `ready` response is only an agent recommendation; independent gates still apply.
- Publishing remains impossible without explicit approval tied to the exact release fingerprint.
