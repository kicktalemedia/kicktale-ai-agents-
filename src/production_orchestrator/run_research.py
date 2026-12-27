"""Explicit one-shot Research CLI.

Example:
python -m production_orchestrator.run_research --handoff handoff.json --brief brief.json --web-search --confirm-api-calls

The confirmation flag is mandatory because this command may incur model and
search-provider charges.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from production_orchestrator.agent_runtime import AgentRuntimeError
from production_orchestrator.providers.factory import create_runtime_from_env
from production_orchestrator.research import ResearchAgent
from production_orchestrator.research_sources.tavily import TavilySearchProvider


def _read_json(path: str):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AgentRuntimeError(f"Could not read valid JSON from {path}.") from exc
    if not isinstance(value, dict):
        raise AgentRuntimeError(f"{path} must contain a JSON object.")
    return value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run one evidence-traceable Research agent job.")
    parser.add_argument("--handoff", required=True, help="Path to handoff JSON.")
    parser.add_argument("--brief", required=True, help="Path to research brief JSON.")
    parser.add_argument("--sources", help="Optional path to pre-collected source_material JSON array.")
    parser.add_argument("--web-search", action="store_true", help="Discover source leads with Tavily.")
    parser.add_argument("--max-results", type=int, default=5, help="Maximum search results per query (1-10).")
    parser.add_argument("--confirm-api-calls", action="store_true", help="Required to authorize model/search API calls.")
    args = parser.parse_args(argv)
    if not args.confirm_api_calls:
        parser.error("No API calls were made. Add --confirm-api-calls only when you approve possible provider charges.")
    try:
        handoff = _read_json(args.handoff)
        brief = _read_json(args.brief)
        runtime = create_runtime_from_env()
        agent = ResearchAgent(runtime)
        if args.web_search:
            result = agent.research_from_web(
                handoff, brief, source_provider=TavilySearchProvider(),
                max_results_per_query=args.max_results,
            )
        else:
            source_material = []
            if args.sources:
                raw = json.loads(Path(args.sources).read_text(encoding="utf-8"))
                if not isinstance(raw, list):
                    raise AgentRuntimeError("--sources must contain a JSON array.")
                source_material = raw
            result = agent.research(handoff, brief, source_material=source_material)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("status") in {"ready", "needs_input"} else 1
    except (AgentRuntimeError, OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Research run failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
