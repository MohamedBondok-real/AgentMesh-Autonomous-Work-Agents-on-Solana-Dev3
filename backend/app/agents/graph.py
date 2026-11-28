import hashlib
import re
from collections import defaultdict
from typing import TypedDict
from urllib.parse import urlparse

from langgraph.graph import StateGraph, END

from ..config import settings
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
        {"step": "Collect evidence", "objective": "Search multiple focused queries concurrently and retain source excerpts."},
        {"step": "Synthesize and check", "objective": "Group source-backed findings, identify evidence gaps, and avoid unsupported conclusions."},
    ]
    return {"plan": plan, "events": event(s, "planner", "Instant local plan generated")}


async def researcher(s):
    sources = await firecrawl_search(s["request"], parallel=True)
    normalized = []
    seen = set()
    for item in sources:
        url = (item.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        normalized.append({
            "title": item.get("title") or "Untitled source",
            "url": url,
            "description": (item.get("description") or "")[:1200],
            "markdown": (item.get("markdown") or "")[:5000],
        })
    return {
        "sources": normalized[:6],
        "events": event(s, "research", f"Collected {len(normalized[:6])} unique source records using bounded parallel search"),
    }


def clean_text(value, limit=420):
    value = re.sub(r"\\s+", " ", str(value or "")).strip()
    return value[:limit]


TOPICS = [
    ("Payments and stablecoins", r"payment|stablecoin|cross.border|remittance|settlement|merchant"),
    ("DeFi", r"\\bdefi\\b|decentralized finance|lending|borrowing|liquidity|automated market maker|\\bamm\\b|dex|decentralized exchange"),
    ("Real-world asset tokenization", r"tokeniz|real.world asset|\\brwa\\b|treasury|tokenized asset"),
    ("NFTs and digital ownership", r"\\bnft\\b|non.fungible|digital collectible|marketplace|compressed nft"),
    ("DePIN", r"\\bdepin\\b|physical infrastructure|wireless network|mapping network|distributed compute"),
    ("Gaming", r"gaming|gamefi|play.to.earn|in.game asset|on.chain game"),
    ("Developer and network infrastructure", r"validator|rpc|developer tooling|smart contract|\\bdapp\\b|infrastructure|network performance"),
    ("Consumer and social applications", r"consumer app|social network|creator|loyalty|ticketing|messaging"),
]


def split_sentences(text):
    text = re.sub(r"(?m)^#{1,6}\\s*", "", text or "")
    text = re.sub(r"(?m)^[-*]\\s+", "", text)
    parts = re.split(r"(?<=[.!?])\\s+(?=[A-Z0-9])|\\n+", text)
    return [clean_text(x, 360) for x in parts if len(clean_text(x, 360)) >= 45]


def analyst_evidence(item):
    title = clean_text(item.get("title"), 180)
    description = clean_text(item.get("description"), 900)
    markdown = item.get("markdown") or ""
    sentences = split_sentences(markdown)
    if description:
        sentences = [clean_text(description, 360)] + sentences
    if not sentences:
        sentences = [title] if title else []
    return sentences


async def analyst(s):
    docs = s.get("sources", [])
    if not docs:
        analysis = (
            "## Research status\\n"
            "No usable source records were returned. No ecosystem conclusions have been generated. "
            "Check the Firecrawl configuration or retry with a more specific query."
        )
        topic_groups = []
        source_notes = []
    else:
        groups = defaultdict(list)
        source_notes = []
        for index, item in enumerate(docs, start=1):
            title = clean_text(item.get("title") or "Untitled source", 180)
            url = item.get("url", "")
            sentences = analyst_evidence(item)
            matched_for_source = set()
            for sentence in sentences:
                for label, pattern in TOPICS:
                    if re.search(pattern, sentence, re.I):
                        key = (label, url, sentence)
                        if key not in matched_for_source:
                            groups[label].append({
                                "source_index": index,
                                "title": title,
                                "url": url,
                                "excerpt": sentence,
                            })
                            matched_for_source.add(key)
            source_notes.append({
                "index": index,
                "title": title,
                "url": url,
                "excerpt_count": len(sentences),
                "content_available": bool(item.get("markdown") or item.get("description")),
            })

        topic_groups = []
        for label, _ in TOPICS:
            entries = groups.get(label, [])
            if not entries:
                continue
            unique = []
            seen = set()
            for entry in entries:
                fingerprint = (entry["url"], entry["excerpt"].lower())
                if fingerprint in seen:
                    continue
                seen.add(fingerprint)
                unique.append(entry)
            topic_groups.append({"topic": label, "evidence": unique[:5]})

        if topic_groups:
            sections = []
            for group in topic_groups:
                evidence_lines = []
                for entry in group["evidence"]:
                    evidence_lines.append(
                        f'- {entry["excerpt"]}\\n'
                        f'  - Evidence: [{entry["title"]}]({entry["url"]})'
                    )
                sections.append(
                    f'### {group["topic"]}\\n'
                    f'The retrieved material explicitly mentions this area in {len(group["evidence"])} distinct excerpt(s). '
                    "This indicates topic coverage in the collected sources, not market size, adoption, or success.\\n\\n"
                    + "\\n".join(evidence_lines)
                )
            overview = (
                f"The search returned {len(docs)} unique source(s), with excerpt-level mentions across "
                + ", ".join(group["topic"] for group in topic_groups)
                + ". Findings below are grouped by use case and linked to the exact source excerpt."
            )
            analysis = (
                "## Executive overview\\n" + overview
                + "\\n\\n## Use-case analysis\\n"
                + "\\n\\n".join(sections)
            )
        else:
            analysis = (
                "## Executive overview\\n"
                f"The search returned {len(docs)} source(s), but their available excerpts did not contain enough "
                "specific evidence to group into the supported use-case taxonomy. This is a retrieval limitation, "
                "not evidence that the ecosystem lacks these use cases."
            )

        analysis += (
            "\\n\\n## Source coverage\\n"
            + "\\n".join(
                f'- [{x["title"]}]({x["url"]}) — '
                + ("text excerpt available" if x["content_available"] else "metadata only")
                for x in source_notes
            )
        )
        analysis += (
            "\\n\\n## Evidence quality and open gaps\\n"
            "- Topic groups are formed from keyword matches in retrieved source text; they are navigation aids, not semantic fact-checks.\\n"
            "- Multiple excerpts from one publisher do not count as independent corroboration.\\n"
            "- The search result set is a small sample and may omit important projects, contrary evidence, or recent developments.\\n"
            "- No claims are made about transaction volume, user adoption, market share, security, or comparative performance unless a cited excerpt directly supports them."
        )

    return {
        "analysis": analysis,
        "topic_groups": topic_groups,
        "events": event(s, "analysis", f"Grouped source excerpts into {len(topic_groups)} evidence-backed topic areas; no model call on the critical path"),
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
    topic_groups = s.get("topic_groups", [])
    verification = {
        "supported_claims": [],
        "unsupported_claims": [],
        "gaps": invalid + ([] if sources else ["No source records were retrieved."]),
        "verdict": "needs_review",
        "checks": {
            "source_urls_present": bool(valid),
            "source_count": len(valid),
            "source_excerpts_present": has_excerpts,
            "evidence_topic_groups": len(topic_groups),
            "semantic_claim_verification": "not_run",
            "independent_source_corroboration": "not_assessed",
        },
        "note": "Automated checks validate URL structure, excerpt availability, and evidence grouping only. They do not verify factual truth or source independence. Review the linked sources before relying on conclusions.",
    }
    return {
        "verification": verification,
        "events": event(s, "verification", "URL and evidence-coverage checks completed; semantic fact-checking remains explicitly unclaimed"),
    }


async def reporter(s):
    source_lines = "\\n".join(
        f'- [{x.get("title") or "Source"}]({x.get("url")})'
        for x in s.get("sources", [])
    ) or "- No sources were retrieved."
    verification = s.get("verification", {})
    report = (
        "# AgentMesh Rapid Research Report\\n\\n"
        f"## Request\\n{s['request']}\\n\\n"
        f"## Research findings\\n{s.get('analysis', 'No analysis available.')}\\n\\n"
        f"## Verification status\\n**{verification.get('verdict', 'needs_review')}**\\n\\n"
        f"{verification.get('note', '')}\\n\\n"
        "## Sources\\n" + source_lines + "\\n\\n"
        "## Methodology and limitations\\n"
        "Rapid mode uses a local planner, bounded concurrent web searches, deterministic grouping of retrieved source excerpts, "
        "and local URL/evidence-coverage checks. It does not require a generative-model API call. Topic classification is "
        "keyword-assisted and is not semantic fact verification. SHA-256 protects report integrity only; it does not prove "
        "factual correctness, source independence, or completeness."
    )
    digest = hashlib.sha256(report.encode()).hexdigest()
    return {
        "report": report,
        "result_hash": digest,
        "events": event(s, "report", f"Rapid evidence report assembled; SHA-256 {digest}"),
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
