import asyncio
import hashlib
import json
from typing import TypedDict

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
        api_key = settings.google_api_key or settings.gemini_api_key
        return ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            api_key=api_key,
            temperature=0,
            max_retries=0,
            timeout=55,
            max_output_tokens=1400,
        )
    if provider == "openai":
        return ChatOpenAI(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            temperature=0,
            max_retries=0,
            timeout=55,
            max_tokens=1400,
        )
    raise RuntimeError(
        "No LLM provider configured. Set GOOGLE_API_KEY (recommended), "
        "GEMINI_API_KEY, or OPENAI_API_KEY, and check LLM_PROVIDER."
    )


async def ask(system, prompt):
    """Call the configured LLM with one bounded retry for transient provider errors."""
    llm = build_llm()
    messages = [SystemMessage(content=system), HumanMessage(content=prompt)]
    last_error = None

    for attempt in range(2):
        try:
            result = await llm.ainvoke(messages)
            content = result.content
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return "\n".join(
                    block.get("text", "") if isinstance(block, dict) else str(block)
                    for block in content
                ).strip()
            return str(content)
        except Exception as exc:
            last_error = exc
            message = str(exc).lower()
            transient = any(
                marker in message
                for marker in (
                    "429", "500", "502", "503", "504",
                    "deadline", "timeout", "temporarily unavailable",
                    "resource exhausted",
                )
            )
            if attempt == 0 and transient:
                await asyncio.sleep(1.5)
                continue
            raise

    raise last_error


def event(s, stage, detail):
    return [*s.get("events", []), {"stage": stage, "detail": detail}]


async def planner(s):
    fallback_plan = [
        {"step": "Clarify the objective", "objective": "Identify the exact question, scope, and success criteria from the user request."},
        {"step": "Gather evidence", "objective": "Find relevant sources and record their URLs and supporting details."},
        {"step": "Evaluate and report", "objective": "Compare evidence, identify gaps, and produce a source-backed conclusion."},
    ]
    try:
        raw = await ask(
            "Return only a compact JSON array of exactly 3 actionable research steps. "
            "Do not invent facts. Keep each step under 20 words.",
            s["request"][:5000],
        )
        plan = json.loads(raw)
        if not isinstance(plan, list) or not plan:
            raise ValueError("Planner returned an invalid plan")
        detail = "Plan created"
    except Exception as exc:
        plan = fallback_plan
        detail = f"Used safe fallback plan because the LLM was unavailable: {str(exc)[:180]}"
    return {"plan": plan[:3], "events": event(s, "planner", detail)}


async def researcher(s):
    sources = await firecrawl_search(s["request"])
    if not sources:
        raise RuntimeError("No source URLs returned; refusing to fabricate research.")
    sources = [
        {**x, "markdown": (x.get("markdown") or "")[:3000]}
        for x in sources[:5]
    ]
    return {"sources": sources, "events": event(s, "research", f"Collected {len(sources)} sources")}


async def analyst(s):
    docs = [
        {
            "title": x.get("title", ""),
            "url": x.get("url", ""),
            "description": x.get("description", ""),
            "content": (x.get("markdown") or "")[:2500],
        }
        for x in s["sources"]
    ]
    try:
        analysis = await ask(
            "Analyze only supplied sources. Cite URLs, distinguish evidence from inference, "
            "and mark gaps. Be concise (under 700 words).",
            json.dumps({"request": s["request"], "sources": docs}),
        )
        detail = "Evidence analysis drafted"
    except Exception as exc:
        evidence_lines = [
            f"- **{d['title'] or 'Untitled source'}** — {d['description'] or 'No description supplied'}\n  Source: {d['url']}"
            for d in docs
        ]
        analysis = (
            "## Preliminary source review\n\n"
            "The language model was unavailable, so this is a metadata-only review, not a verified synthesis.\n\n"
            + "\n".join(evidence_lines)
            + f"\n\n**Limitation:** Full source analysis was not completed ({str(exc)[:220]})."
        )
        detail = "Used metadata-only fallback because the LLM was unavailable"
    return {"analysis": analysis, "events": event(s, "analysis", detail)}


async def verifier(s):
    try:
        raw = await ask(
            "Return compact JSON with supported_claims, unsupported_claims, gaps, verdict. "
            "A URL alone is not proof. Keep each list to at most 5 items.",
            json.dumps({"analysis": s["analysis"], "urls": [x["url"] for x in s["sources"]]}),
        )
        verification = json.loads(raw)
        if not isinstance(verification, dict):
            raise ValueError("Verifier returned invalid JSON")
        detail = "Skeptical review completed"
    except Exception as exc:
        verification = {
            "supported_claims": [],
            "unsupported_claims": [],
            "gaps": ["Automated claim verification could not run; manual review is required."],
            "verdict": "needs_review",
            "reason": str(exc)[:220],
        }
        detail = "Marked needs_review because the LLM verifier was unavailable"
    return {"verification": verification, "events": event(s, "verification", detail)}


async def reporter(s):
    try:
        report = await ask(
            "Write a concise Markdown report (under 800 words) with methodology, findings, "
            "caveats, sources and verification limitations. Never invent data.",
            json.dumps({
                "request": s["request"],
                "analysis": s["analysis"],
                "verification": s["verification"],
                "sources": [{"title": x.get("title", ""), "url": x.get("url", "")} for x in s["sources"]],
            }),
        )
        detail = "Report generated"
    except Exception as exc:
        source_list = "\n".join(
            f"- [{x.get('title') or 'Source'}]({x.get('url')})"
            for x in s["sources"]
        )
        report = (
            "# Research report\n\n"
            f"## Request\n{s['request']}\n\n"
            "## Findings\n"
            f"{s['analysis']}\n\n"
            "## Verification\n"
            f"Verdict: **{s['verification'].get('verdict', 'needs_review')}**\n\n"
            "## Sources\n"
            f"{source_list}\n\n"
            "## Limitation\n"
            f"The final LLM writing step was unavailable ({str(exc)[:220]}). "
            "This report preserves the available evidence and should be reviewed."
        )
        detail = "Created evidence-preserving fallback report because the LLM was unavailable"

    digest = hashlib.sha256(report.encode()).hexdigest()
    return {
        "report": report,
        "result_hash": digest,
        "events": event(s, "report", f"{detail}; SHA-256 {digest}"),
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
    nodes = [(name, STAGE_FUNCTIONS[name]) for name in STAGES]
    for name, fn in nodes:
        g.add_node(name, fn)
    g.set_entry_point("planner")
    for (a, _), (b, _) in zip(nodes, nodes[1:]):
        g.add_edge(a, b)
    g.add_edge("reporter", END)
    return g.compile()
