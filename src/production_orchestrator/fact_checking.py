"""Independent, evidence-linked fact-checking agent."""
from __future__ import annotations
from typing import Any
from production_orchestrator.agent_runtime import AgentRuntime, AgentRuntimeError

VERDICTS={"supported","qualified","disputed","unsupported","false","unverifiable","nonfactual","not_checked"}
CONFIDENCE={"high","medium","low","not_assessed"}
ACTIONS={"keep","qualify","attribute","remove","replace","escalate","pending"}
SEVERITY={"critical","major","moderate","minor","informational"}

class FactCheckingAgent:
    """Audits exact claims against evidence supplied in the handoff; does not browse."""
    def __init__(self,runtime:AgentRuntime): self.runtime=runtime

    def audit(self,handoff:dict[str,Any],claims:list[dict[str,Any]],*,source_material:list[dict[str,Any]]|None=None,audit_scope:dict[str,Any]|None=None)->dict[str,Any]:
        if not isinstance(claims,list) or not claims: raise AgentRuntimeError("claims must be a non-empty array.")
        self._validate_input_claims(claims)
        sources=source_material if source_material is not None else []
        self._validate_sources(sources)
        scope=audit_scope or {"coverage":"claim_text_only","artifact_id":None,"artifact_version":None}
        if not isinstance(scope,dict) or not isinstance(scope.get("coverage"),str) or not scope["coverage"].strip():
            raise AgentRuntimeError("audit_scope.coverage must be a non-empty string.")
        context={"claims_to_audit":claims,"source_material":sources,"audit_scope":scope,"evidence_mode":"supplied_sources_only" if sources else "no_evidence_supplied"}
        result=self.runtime.run("fact-checking",handoff,context)
        if not sources and result["status"]!="needs_input":
            raise AgentRuntimeError("Without evidence, fact-checking must return needs_input.")
        if result["status"] in {"blocked","needs_input","failed"}:
            if "structured_output" in result: self._validate_report(result["structured_output"],claims,sources)
            return result
        report=result.get("structured_output")
        if not isinstance(report,dict): raise AgentRuntimeError("Fact-check result must include structured_output.")
        self._validate_report(report,claims,sources)
        result["structured_output"]=report
        return result

    @staticmethod
    def _validate_input_claims(claims:list[dict[str,Any]])->None:
        seen=set()
        for claim in claims:
            if not isinstance(claim,dict): raise AgentRuntimeError("Each input claim must be an object.")
            for field in ("claim_id","text"):
                if not isinstance(claim.get(field),str) or not claim[field].strip(): raise AgentRuntimeError(f"Input claim requires non-empty {field}.")
            if claim["claim_id"] in seen: raise AgentRuntimeError("Input claim IDs must be unique.")
            seen.add(claim["claim_id"])

    @staticmethod
    def _validate_sources(sources:list[dict[str,Any]])->None:
        if not isinstance(sources,list): raise AgentRuntimeError("source_material must be an array.")
        seen=set()
        for source in sources:
            if not isinstance(source,dict): raise AgentRuntimeError("Each source must be an object.")
            for field in ("source_id","title","source_type","independence_group","limitations"):
                if field not in source: raise AgentRuntimeError(f"Source requires {field}.")
            for field in ("source_id","title","source_type","independence_group"):
                if not isinstance(source[field],str) or not source[field].strip(): raise AgentRuntimeError(f"Source {field} must be a non-empty string.")
            if source["source_id"] in seen: raise AgentRuntimeError("Source IDs must be unique.")
            seen.add(source["source_id"])
            if not isinstance(source["limitations"],list) or not all(isinstance(x,str) for x in source["limitations"]): raise AgentRuntimeError("Source limitations must be an array of strings.")
            url=source.get("url")
            if url is not None and (not isinstance(url,str) or not url.startswith(("https://","http://"))): raise AgentRuntimeError("Source URL must be HTTP(S) when supplied.")

    @staticmethod
    def _validate_report(report:dict[str,Any],claims:list[dict[str,Any]],sources:list[dict[str,Any]])->None:
        if not isinstance(report,dict): raise AgentRuntimeError("structured_output must be an object.")
        for field in ("audit_scope","claim_results","overall_summary","blockers","coverage_limitations"):
            if field not in report: raise AgentRuntimeError(f"Fact-check report requires {field}.")
        if not isinstance(report["audit_scope"],dict) or not isinstance(report["overall_summary"],str) or not report["overall_summary"].strip(): raise AgentRuntimeError("audit_scope and overall_summary are invalid.")
        for field in ("blockers","coverage_limitations"):
            if not isinstance(report[field],list) or not all(isinstance(x,str) for x in report[field]): raise AgentRuntimeError(f"{field} must be an array of strings.")
        results=report["claim_results"]
        if not isinstance(results,list): raise AgentRuntimeError("claim_results must be an array.")
        expected={c["claim_id"]:c["text"] for c in claims}
        allowed={s["source_id"] for s in sources}
        found=set()
        for item in results:
            if not isinstance(item,dict): raise AgentRuntimeError("Each claim result must be an object.")
            cid=item.get("claim_id")
            if cid not in expected or cid in found: raise AgentRuntimeError("Each result must match one unique input claim ID.")
            found.add(cid)
            if item.get("claim_text")!=expected[cid]: raise AgentRuntimeError("Fact-checker must preserve the exact input claim wording.")
            for field in ("verdict","confidence","rationale","recommended_action","severity"):
                if not isinstance(item.get(field),str) or not item[field].strip(): raise AgentRuntimeError(f"Claim result requires non-empty {field}.")
            if item["verdict"] not in VERDICTS or item["confidence"] not in CONFIDENCE or item["recommended_action"] not in ACTIONS or item["severity"] not in SEVERITY: raise AgentRuntimeError("Claim result contains an unsupported verdict, confidence, action, or severity.")
            for field in ("supporting_source_ids","contradicting_source_ids"):
                refs=item.get(field)
                if not isinstance(refs,list) or not all(isinstance(x,str) for x in refs) or not set(refs).issubset(allowed): raise AgentRuntimeError(f"{field} must reference supplied sources only.")
            if not sources and (item["verdict"]!="not_checked" or item["confidence"]!="not_assessed" or item["supporting_source_ids"] or item["contradicting_source_ids"]): raise AgentRuntimeError("Without evidence, claims must remain not_checked and not_assessed.")
        if found!=set(expected): raise AgentRuntimeError("Every input claim must have exactly one result.")
        if not sources and not report["coverage_limitations"]: raise AgentRuntimeError("No-evidence audits must disclose coverage limitations.")
