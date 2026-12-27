# Optional Anthropic Provider

The repository includes an optional standard-library adapter for the Anthropic Messages API. It implements the existing `AgentProvider` interface and does not make a network request when imported or constructed.

## Configuration

Set the API key in the environment (never in a committed file):

```bash
export ANTHROPIC_API_KEY="your-key"
export ANTHROPIC_MODEL="claude-haiku-5-5"
```

On Windows PowerShell:

```powershell
$env:ANTHROPIC_API_KEY = "your-key"
$env:ANTHROPIC_MODEL = "claude-haiku-5-5"
```

Example:

```python
from production_orchestrator.agent_runtime import AgentRuntime, SkillRegistry
from production_orchestrator.providers.anthropic import AnthropicProvider

runtime = AgentRuntime(
    skills=SkillRegistry("skills"),
    provider=AnthropicProvider(),
)
```

Calling `runtime.run(...)` is what triggers a billable API request. Do not run it until the owner has configured a key and approved the test. The adapter has no automatic provider fallback and does not retry on rate limits. Budget limits, token accounting, and retry policy must be added before unattended production use.

The default model is configurable and can be changed through `ANTHROPIC_MODEL`; the adapter's default is a low-cost model for initial integration testing, not a permanent model-quality decision.

## Security

- API keys are read from environment variables and are never inserted into prompts.
- Error messages intentionally omit provider response bodies.
- Do not print request headers, environment values, or raw credentials in logs.
- Provider output is still untrusted and must pass the AgentRuntime response validation and the relevant stage quality gates.
