"""Evidence-traceable Research agent built on the shared AgentRuntime."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError

SOURCE_TYPES = {"primary", "scholarly", "institutional", "specialist_reporting", "general_reporting", "dataset", "interview", "other"}
CLAIM_TYPES = {"fact", "interpretation", "disputed", "context"}
CONFIDENCE = {"high", "medium", "low", "unresolved"}


class ResearchAgent:
    """Synthesizes supplied source material into a dossier without fabricating research."""

    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def research(
        self,
        handoff: dict[str, Any],
        research_brief: dict[str, Any],
        *,
        source_material: list[dict[str, Any]] | None = None,
        retrieval_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(research_brief, dict):
            raise AgentRuntimeError("research_brief must be an object.")
        for field in ("research_question", "topic", "angle"):
            if not isinstance(research_brief.get(field), str) or not research_brief[field].strip():
                raise AgentRuntimeError(f"research_brief requires non-empty {field}.")
        sources = source_material if source_material is not None else []
        self._validate_sources(sources)
        context = {
            "research_brief": research_brief,
            "source_material": sources,
            "research_mode": "supplied_sources_only" if sources else "no_sources_supplied",
            "retrieval_metadata": retrieval_metadata or {"mode": "manual_or_preloaded_sources"},
        }
        result = self.runtime.run("research", handoff, context)
        if result["status"] in {"blocked", "needs_input", "failed"}:
            return result
        structured = result.get("structured_output")
        if not isinstance(structured, dict):
            raise AgentRuntimeError("Research result must include structured_output.")
        self._validate_dossier(structured, sources)
        result["structured_output"] = structured
        return result

    def research_from_web(
        self,
        handoff: dict[str, Any],
        research_brief: dict[str, Any],
        *,
        source_provider: Any,
        max_results_per_query: int = 5,
    ) -> dict[str, Any]:
        """Discover source leads, then synthesize only returned source material.

        Search results are leads, not proof. Every result is marked with
        unassessed source independence and must pass the normal dossier checks.
        """
        if not isinstance(research_brief, dict):
            raise AgentRuntimeError("research_brief must be an object.")
        for field in ("research_question", "topic", "angle"):
            if not isinstance(research_brief.get(field), str) or not research_brief[field].strip():
                raise AgentRuntimeError(f"research_brief requires non-empty {field}.")
        queries = research_brief.get("search_queries")
        if queries is None:
            queries = [research_brief["research_question"]]
        if not isinstance(queries, list) or not queries or not all(isinstance(q, str) and q.strip() for q in queries):
            raise AgentRuntimeError("search_queries must be a non-empty array of strings.")
        if len(queries) > 5:
            raise AgentRuntimeError("At most five search queries may be used per research run.")
        if type(max_results_per_query) is not int or not 1 <= max_results_per_query <= 10:
            raise AgentRuntimeError("max_results_per_query must be an integer from 1 to 10.")
        discovered: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for query in queries:
            results = source_provider.search(query, max_results=max_results_per_query)
            if not isinstance(results, list):
                raise AgentRuntimeError("Research source provider must return a list of sources.")
            for source in results:
                if not isinstance(source, dict):
                    raise AgentRuntimeError("Research source provider returned a non-object source.")
                url = source.get("url")
                if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                    raise AgentRuntimeError("Research source provider returned a source without a valid URL.")
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                discovered.append(source)
        metadata = {
            "mode": "live_search",
            "provider": getattr(source_provider, "name", type(source_provider).__name__),
            "queries": queries,
            "result_count": len(discovered),
            "retrieval_is_not_independent_verification": True,
        }
        result = self.research(
            handoff, research_brief, source_material=discovered,
            retrieval_metadata=metadata,
        )
        # Preserve exact retrieved records for the independent Fact Checking handoff.
        result["source_material"] = discovered
        return result

    @staticmethod
    def _validate_sources(sources: list[dict[str, Any]]) -> None:
        if not isinstance(sources, list):
            raise AgentRuntimeError("source_material must be an array.")
        seen: set[str] = set()
        for source in sources:
            if not isinstance(source, dict):
                raise AgentRuntimeError("Every source_material entry must be an object.")
            required = ("source_id", "title", "source_type", "accessed_at", "independence_group", "limitations")
            for field in required:
                if field not in source:
                    raise AgentRuntimeError(f"Source requires {field}.")
            for field in ("source_id", "title", "independence_group"):
                if not isinstance(source[field], str) or not source[field].strip():
                    raise AgentRuntimeError(f"Source {field} must be a non-empty string.")
            if source["source_id"] in seen:
                raise AgentRuntimeError("Source IDs must be unique.")
            seen.add(source["source_id"])
            if source["source_type"] not in SOURCE_TYPES:
                raise AgentRuntimeError("Source source_type is not supported.")
            if not isinstance(source["limitations"], list) or not all(isinstance(x, str) for x in source["limitations"]):
                raise AgentRuntimeError("Source limitations must be an array of strings.")
            for field in ("accessed_at", "published_at"):
                value = source.get(field)
                if value is not None:
                    try:
                        datetime.fromisoformat(value.replace("Z", "+00:00"))
                    except (AttributeError, ValueError) as exc:
                        raise AgentRuntimeError(f"Source {field} must be an ISO timestamp.") from exc
            url = source.get("url")
            if url is not None and (not isinstance(url, str) or not url.startswith(("https://", "http://"))):
                raise AgentRuntimeError("Source url must be HTTP(S) when supplied.")

    @staticmethod
    def _validate_dossier(data: dict[str, Any], sources: list[dict[str, Any]]) -> None:
        allowed = {s["source_id"] for s in sources}
        if not isinstance(data.get("research_brief"), dict):
            raise AgentRuntimeError("structured_output requires research_brief.")
        for field in ("research_question", "scope", "summary"):
            if not isinstance(data["research_brief"].get(field), str) or not data["research_brief"][field].strip():
                raise AgentRuntimeError(f"research_brief.{field} must be a non-empty string.")
        if not isinstance(data.get("source_register"), list):
            raise AgentRuntimeError("source_register must be an array.")
        registered: set[str] = set()
        for source in data["source_register"]:
            if not isinstance(source, dict) or source.get("source_id") not in allowed or source["source_id"] in registered:
                raise AgentRuntimeError("source_register must reference unique supplied source IDs only.")
            registered.add(source["source_id"])
        if registered != allowed:
            raise AgentRuntimeError("source_register must preserve every supplied source.")
        claims = data.get("claim_candidates")
        if not isinstance(claims, list):
            raise AgentRuntimeError("claim_candidates must be an array.")
        claim_ids: set[str] = set()
        for claim in claims:
            if not isinstance(claim, dict):
                raise AgentRuntimeError("Each claim candidate must be an object.")
            for field in ("claim_id", "claim", "claim_type", "confidence", "evidence_notes"):
                if not isinstance(claim.get(field), str) or not claim[field].strip():
                    raise AgentRuntimeError(f"Claim {field} must be a non-empty string.")
            if claim["claim_id"] in claim_ids:
                raise AgentRuntimeError("Claim IDs must be unique.")
            claim_ids.add(claim["claim_id"])
            if claim["claim_type"] not in CLAIM_TYPES or claim["confidence"] not in CONFIDENCE:
                raise AgentRuntimeError("Claim type or confidence is invalid.")
            for field in ("supporting_source_ids", "contradicting_source_ids"):
                refs = claim.get(field)
                if not isinstance(refs, list) or not all(isinstance(x, str) for x in refs) or not set(refs).issubset(allowed):
                    raise AgentRuntimeError(f"Claim {field} must reference supplied sources only.")
        chronology = data.get("chronology")
        if not isinstance(chronology, list):
            raise AgentRuntimeError("chronology must be an array.")
        for event in chronology:
            if not isinstance(event, dict) or not isinstance(event.get("event"), str) or not event["event"].strip():
                raise AgentRuntimeError("Every chronology entry requires an event description.")
            refs = event.get("source_ids")
            if not isinstance(refs, list) or not refs or not set(refs).issubset(allowed):
                raise AgentRuntimeError("Chronology entries must cite at least one supplied source.")
        for field in ("disagreements", "research_gaps", "limitations", "supportable_angles"):
            if not isinstance(data.get(field), list) or not all(isinstance(x, str) for x in data[field]):
                raise AgentRuntimeError(f"{field} must be an array of strings.")
        if not sources and (claims or chronology or data["source_register"]):
            raise AgentRuntimeError("No sources were supplied; the agent cannot create sourced claims or chronology.")
