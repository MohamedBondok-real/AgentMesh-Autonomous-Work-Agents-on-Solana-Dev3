import asyncio
import hashlib
import json
import re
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


def event(s, stage, detail):
    return [*s.get("events", []), {"stage": stage, "detail": detail}]


async def planner(s):
    request = s["request"].strip()
    plan = [
        {"step": "Define scope", "objective": f"Identify the goal and deliverable: {request[:180]}"},
        {"step": "Collect evidence", "objective": "Search several relevant queries concurrently and retain source excerpts."},
        {"step": "Synthesize and check", "objective": "Build an evidence-led summary and flag anything not independently verified."},
    ]
    return {"plan": plan, "events": event(s, "planner", "Instant local plan generated")}


async def researcher(s):
    # Two focused searches run concurrently; one slow provider request cannot serialize the workflow.
    sources = await asyncio.wait_for(firecrawl_search(s["request"], parallel=True), timeout=7)
    sources = [
        {**x, "markdown": (x.get("markdown") or "")[:2200]}
        for x in sources[:5]
        if x.get("url")
    ]
    return {
        "sources": sources,
        "events": event(s, "research", f"Collected {len(sources)} source records in parallel"),
    }


def clean_text(value):
    value = re.sub(r"\\s+", " ", str(value or "")).strip()
    return value[:650]


def evidence_topics(text):
    patterns = [
        ("Payments", r"payment|stablecoin|transfer|remittance"),
        ("DeFi", r"defi|decentralized finance|lending|borrow|exchange|liquidity"),
        ("NFTs and digital assets", r"\bnft\b|non.fungible|digital collectible|token"),
        ("Gaming", r"gaming|gamefi|ゲーム|play.to.earn"),
        ("DePIN", r"depin|physical infrastructure|wireless|mapping|compute network"),
        ("Tokenization", r"tokeniz|real.world asset|\brwa\b"),
        ("Consumer apps", r"consumer app|social|creator|loyalty"),
        ("Infrastructure", r"validator|rpc|developer|smart contract|dapp|infrastructure"),
    ]
    found = []
    for label, pattern in patterns:
        if re.search(pattern, text, re.I):
            found.append(label)
    return found


async def analyst(s):
    docs = s.get("sources", [])
    if not docs:
        analysis = (
            "## Research status\nNo usable source records were returned. "
            "The system did not invent a summary; retry the search or inspect the query."
        )
    else:
        blocks = []
        all_topics = []
        for item in docs:
            title = clean_text(item.get("title") or "Untitled source")
            description = clean_text(item.get("description"))
            body = clean_text(item.get("markdown"))
            evidence = description or body or "The search provider returned URL and title metadata only."
            topics = evidence_topics(" ".join([title, description, body]))
            all_topics.extend(topics)
            topic_line = ", ".join(topics) if topics else "No use-case category confidently identified from the excerpt"
            blocks.append(
                f"### {title}\n"
                f"- Evidence topics: {topic_line}\n"
                f"- Retrieved excerpt: {evidence}\n"
                f"- Source: {item.get('url')}"
            )
        unique_topics = list(dict.fromkeys(all_topics))
        overview = (
            "The retrieved material points to these ecosystem areas: "
            + ", ".join(unique_topics) + "."
            if unique_topics else
            "The retrieved excerpts do not contain enough detail to classify the ecosystem's use cases."
        )
        analysis = (
            "## Fast evidence-led synthesis\n"
            + overview
            + "\n\nThe notes below are grounded in the returned source titles and excerpts. "
              "Categories are keyword-based discovery hints, not independent proof of adoption or performance.\n\n"
            + "\n\n".join(blocks)
        )
    return {
        "analysis": analysis,
        "events": event(s, "analysis", "Local evidence synthesis completed; no model call on the critical path"),
    }


async def verifier(s):
    sources = s.get("sources", [])
    valid = []
    invalid = []
    for item in sources:
        url = item.get("url", "")
        parsed = urlparse(url)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            valid.append(url)
        else:
            invalid.append(url or "(missing URL)")
    has_excerpts = any((x.get("markdown") or x.get("description")) for x in sources)
    verification = {
        "supported_claims": [],
        "unsupported_claims": [],
        "gaps": invalid + ([] if sources else ["No source records were retrieved."]),
        "verdict": "needs_review",
        "checks": {
            "source_urls_present": bool(valid),
            "source_count": len(valid),
            "source_excerpts_present": has_excerpts,
            "semantic_claim_verification": "not_run",
        },
        "note": "Fast checks validate URL structure and excerpt presence only. They do not establish that claims are true; review the linked sources before relying on the report.",
    }
    return {
        "verification": verification,
        "events": event(s, "verification", "Local URL and evidence-presence checks completed; factual verification remains explicitly unclaimed"),
    }


async def reporter(s):
    source_lines = "\n".join(
        f"- [{x.get('title') or 'Source'}]({x.get('url')})"
        for x in s.get("sources", [])
    ) or "- No sources were retrieved."
    verification = s.get("verification", {})
    report = (
        "# AgentMesh Rapid Research Report\n\n"
        f"## Request\n{s['request']}\n\n"
        f"## Research summary\n{s.get('analysis', 'No analysis available.')}\n\n"
        f"## Verification status\n**{verification.get('verdict', 'needs_review')}**\n\n"
        f"{verification.get('note', '')}\n\n"
        f"## Sources\n{source_lines}\n\n"
        "## Methodology and limitations\n"
        "Rapid mode uses a local planner, concurrent bounded web searches, deterministic synthesis of retrieved excerpts, "
        "and local URL/evidence-presence checks. It deliberately skips a generative-model call in the critical path to "
        "reduce latency. Keyword categories are discovery hints, not semantic fact verification. SHA-256 protects report "
        "integrity only; it does not prove factual correctness."
    )
    digest = hashlib.sha256(report.encode()).hexdigest()
    return {
        "report": report,
        "result_hash": digest,
        "events": event(s, "report", f"Rapid report assembled locally; SHA-256 {digest}"),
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
