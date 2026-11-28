import hashlib, json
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
            timeout=70,
            max_output_tokens=1800,
        )
    if provider == "openai":
        return ChatOpenAI(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            temperature=0,
            max_retries=0,
            timeout=70,
            max_tokens=1800,
        )
    raise RuntimeError(
        "No LLM provider configured. Set GOOGLE_API_KEY (recommended), "
        "GEMINI_API_KEY, or OPENAI_API_KEY, and check LLM_PROVIDER."
    )

async def ask(system, prompt):
    llm = build_llm()
    result = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=prompt)])
    content = result.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        ).strip()
    return str(content)

def event(s, stage, detail):
    return [*s.get("events", []), {"stage": stage, "detail": detail}]

async def planner(s):
    raw = await ask(
        "Return a compact JSON array of exactly 3 actionable research steps. "
        "Do not invent facts. Keep each step under 20 words.",
        s["request"],
    )
    try:
        plan = json.loads(raw)
        assert isinstance(plan, list)
    except Exception:
        plan = [{"step": "Research request", "objective": raw[:1200]}]
    return {"plan": plan[:3], "events": event(s, "planner", "Plan created")}

async def researcher(s):
    sources = await firecrawl_search(s["request"])
    if not sources:
        raise RuntimeError("No source URLs returned; refusing to fabricate research.")
    # Keep the persisted workflow state small enough for serverless database rows.
    sources = [
        {**x, "markdown": (x.get("markdown") or "")[:3000]}
        for x in sources[:5]
    ]
    return {"sources": sources, "events": event(s, "research", f"Collected {len(sources)} sources")}

async def analyst(s):
    docs = [
        {"title": x["title"], "url": x["url"], "content": x["markdown"][:3000]}
        for x in s["sources"]
    ]
    a = await ask(
        "Analyze only supplied sources. Cite URLs, distinguish evidence from inference, "
        "and mark gaps. Be concise (under 900 words).",
        json.dumps({"request": s["request"], "sources": docs}),
    )
    return {"analysis": a, "events": event(s, "analysis", "Evidence analysis drafted")}

async def verifier(s):
    raw = await ask(
        "Return compact JSON with supported_claims, unsupported_claims, gaps, verdict. "
        "A URL alone is not proof. Keep each list to at most 5 items.",
        json.dumps({"analysis": s["analysis"], "urls": [x["url"] for x in s["sources"]]}),
    )
    try:
        v = json.loads(raw)
    except Exception:
        v = {"verdict": "needs_review", "details": raw[:1500], "gaps": []}
    return {"verification": v, "events": event(s, "verification", "Skeptical review completed")}

async def reporter(s):
    report = await ask(
        "Write a concise Markdown report (under 1000 words) with methodology, findings, "
        "caveats, sources and verification limitations. Never invent data.",
        json.dumps({
            "request": s["request"],
            "analysis": s["analysis"],
            "verification": s["verification"],
            "sources": [{"title": x["title"], "url": x["url"]} for x in s["sources"]],
        }),
    )
    digest = hashlib.sha256(report.encode()).hexdigest()
    return {
        "report": report,
        "result_hash": digest,
        "events": event(s, "report", f"SHA-256 {digest}"),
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
