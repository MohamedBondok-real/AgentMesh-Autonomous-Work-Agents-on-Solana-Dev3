import asyncio
import hashlib
import json
from typing import TypedDict
from urllib.parse import urlparse

from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

from ..config import settings, active_llm_provider
from .tools import firecrawl_search

STAGES = ("planner", "researcher", "analyst", "verifier", "reporter")


class State(TypedDict, total=False):
    task_id: str
    request: str
    plan: list
    sources: list
    analysis: str
    verification: dict
    report: str
    result_hash: str
    events: list


def build_llm():
    provider = active_llm_provider()
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            api_key=settings.google_api_key or settings.gemini_api_key,
            temperature=0,
            max_retries=0,
            timeout=12,
            max_output_tokens=900,
        )
    if provider == "openai":
        return ChatOpenAI(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            temperature=0,
            max_retries=0,
            timeout=12,
            max_tokens=900,
        )
    raise RuntimeError("No LLM provider configured.")


async def ask_fast(system: str, prompt: str) -> str:
    """One short LLM call only. Never retry in the live demo path."""
    llm = build_llm()
    result = await asyncio.wait_for(
        llm.ainvoke([SystemMessage(content=system), HumanMessage(content=prompt[:7000])]),
        timeout=13,
    )
    content = result.content
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "\n".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        ).strip()
    return str(content)


def event(s, stage, detail):
    return [*s.get("events", []), {"stage": stage, "detail": detail}]


async def planner(s):
    # Local planning: instant, deterministic, and no external model dependency.
    request = s["request"].strip()
    plan = [
        {"step": "Define scope", "objective": f"Extract the goal, constraints, and deliverable from: {request[:180]}"},
        {"step": "Collect evidence", "objective": "Search a small set of relevant sources and retain their original URLs."},
        {"step": "Assess and report", "objective": "Summarize evidence, flag uncertainty, and produce a concise auditable result."},
    ]
    return {"plan": plan, "events": event(s, "planner", "Instant local plan generated")}


async def researcher(s):
    try:
        sources = await asyncio.wait_for(firecrawl_search(s["request"]), timeout=8)
        sources = [
            {**x, "markdown": (x.get("markdown") or "")[:1800]}
            for x in sources[:3]
            if x.get("url")
        ]
        detail = f"Collected {len(sources)} sources using fast search"
    except Exception as exc:
        sources = []
        detail = f"Fast research timed out or failed; no sources were fabricated ({str(exc)[:140]})"
    return {"sources": sources, "events": event(s, "research", detail)}


async def analyst(s):
    docs = [
        {"title": x.get("title", ""), "url": x.get("url", ""),
         "description": x.get("description", ""), "content": x.get("markdown", "")[:1800]}
        for x in s.get("sources", [])
    ]
    try:
        analysis = await ask_fast(
            "You are a fast research analyst. Use ONLY supplied source material. "
            "Write at most 250 words. Cite URLs inline. Separate facts from inference. "
            "If there is insufficient evidence, say so. Do not invent details.",
            json.dumps({"request": s["request"][:1500], "sources": docs}, ensure_ascii=False),
        )
        detail = "Single fast LLM synthesis completed"
    except Exception as exc:
        if docs:
            lines = [
                f"- **{d['title'] or 'Source'}**: {d['description'] or 'Source content retrieved.'} ({d['url']})"
                for d in docs
            ]
            analysis = "## Preliminary findings\n\nLLM synthesis was unavailable. Retrieved source metadata:\n\n" + "\n".join(lines)
        else:
            analysis = (
                "## Research unavailable\n\n"
                "The fast search request returned no usable sources and the AI synthesis timed out. "
                "No factual conclusion can be made from the available evidence."
            )
        detail = f"Used honest fast fallback ({str(exc)[:150]})"
    return {"analysis": analysis, "events": event(s, "analysis", detail)}


async def verifier(s):
    sources = s.get("sources", [])
    valid_urls = []
    for item in sources:
        url = item.get("url", "")
        parsed = urlparse(url)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            valid_urls.append(url)
    has_research = bool(valid_urls)
    verification = {
        "supported_claims": [],
        "unsupported_claims": [],
        "gaps": [] if has_research else ["No usable source URLs were retrieved."],
        "verdict": "needs_review",
        "checks": {
            "source_urls_present": has_research,
            "source_count": len(valid_urls),
            "semantic_claim_verification": "not_run_in_fast_mode",
        },
        "note": "Fast mode checks URL structure only. It does not prove that claims are true or supported.",
    }
    return {"verification": verification, "events": event(s, "verification", "Instant local structural checks completed; semantic review flagged")}


async def reporter(s):
    source_lines = "\n".join(
        f"- [{x.get('title') or 'Source'}]({x.get('url')})"
        for x in s.get("sources", [])
    ) or "- No sources were retrieved."
    verification = s.get("verification", {})
    report = (
        "# AgentMesh Fast Research Report\n\n"
        f"## Request\n{s['request']}\n\n"
        f"## Research summary\n{s.get('analysis', 'No analysis available.')}\n\n"
        f"## Verification status\n**{verification.get('verdict', 'needs_review')}**\n\n"
        f"{verification.get('note', '')}\n\n"
        f"## Sources\n{source_lines}\n\n"
        "## Methodology and limitations\n"
        "Fast demo mode uses a local planner, a bounded web search, at most one short AI synthesis call, "
        "and local structural checks. Semantic fact verification is not performed. Review source material "
        "before relying on conclusions or making payments."
    )
    digest = hashlib.sha256(report.encode()).hexdigest()
    return {
        "report": report,
        "result_hash": digest,
        "events": event(s, "report", f"Fast report assembled locally; SHA-256 {digest}"),
    }


STAGE_FUNCTIONS = {
    "planner": planner,
    "researcher": researcher,
    "analyst": analyst,
    "verifier": verifier,
    "reporter": reporter,
}


async def run_agent_stage(stage: str, state: State):
    if stage not in STAGE_FUNCTIONS:
        raise ValueError(f"Unknown workflow stage: {stage}")
    return await STAGE_FUNCTIONS[stage](state)


def build_graph():
    g = StateGraph(State)
    for name in STAGES:
        g.add_node(name, STAGE_FUNCTIONS[name])
    g.set_entry_point("planner")
    for first, second in zip(STAGES, STAGES[1:]):
        g.add_edge(first, second)
    g.add_edge("reporter", END)
    return g.compile()
