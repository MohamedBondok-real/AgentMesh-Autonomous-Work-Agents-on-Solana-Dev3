import hashlib
import re
from collections import defaultdict
from typing import TypedDict
from urllib.parse import urlparse

from langgraph.graph import StateGraph, END

from .tools import firecrawl_search

STAGES = ("planner", "researcher", "analyst", "verifier", "reporter")


class State(TypedDict, total=False):
    task_id: str
    request: str
    plan: list
    sources: list
    analysis: str
    topic_groups: list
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
        {"step": "Collect evidence", "objective": "Search several focused queries concurrently and retain source excerpts."},
        {"step": "Synthesize and check", "objective": "Group specific evidence by use case, distinguish source coverage from verified adoption, and expose gaps."},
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
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue
        seen.add(url)
        normalized.append({
            "title": item.get("title") or "Untitled source",
            "url": url,
            "description": (item.get("description") or "")[:1500],
            "markdown": (item.get("markdown") or "")[:6000],
        })
    return {
        "sources": normalized[:12],
        "events": event(s, "research", f"Collected {len(normalized[:12])} unique source records using bounded parallel search"),
    }


def clean_text(value, limit=500):
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    return value[:limit]


TOPICS = [
    ("Payments and stablecoins", [
        r"\bstablecoin payment(?:s| rails)?\b", r"\bcross.border payment(?:s)?\b",
        r"\bmerchant (?:payment|checkout|acceptance)\b", r"\bremittance(?:s)?\b",
        r"\bpayment settlement\b", r"\bpayout infrastructure\b",
        r"\b(?:send|transfer) (?:USDC|USDT|stablecoins?)\b",
    ]),
    ("DeFi and on-chain markets", [
        r"\bdecentralized exchanges?\b", r"\bDEXs?\b", r"\bautomated market makers?\b",
        r"\bAMMs?\b", r"\bliquidity pools?\b", r"\b(?:lend|lending|borrow|borrowing) protocols?\b",
        r"\bperpetual futures?\b", r"\bon.chain order books?\b",
        r"\bswap tokens?\b", r"\bdecentralized finance applications?\b",
    ]),
    ("Real-world asset tokenization", [
        r"\btokeni[sz](?:ed|ation|ing)\s+(?:U\.?S\.?\s+)?(?:treasur(?:y|ies)|stocks?|shares?|bonds?|securities|money.market funds?|commodit(?:y|ies)|real estate)\b",
        r"\b(?:real estate|treasury bills?|government bonds?|private credit)\s+(?:are |is )?tokeni[sz]ed\b",
        r"\breal.world asset tokeni[sz]ation\b", r"\btokenized funds?\b",
    ]),
    ("NFTs and digital ownership", [
        r"\bcompressed NFTs?\b", r"\bNFT marketplaces?\b",
        r"\bmint(?:ing)? NFTs?\b", r"\bdigital collectibles?\b",
        r"\bNFTs? (?:are|can be) (?:minted|traded|bought|sold)\b",
    ]),
    ("DePIN and physical infrastructure", [
        r"\bDePIN\b", r"\bdecentralized wireless network\b",
        r"\bdecentralized physical infrastructure\b", r"\bdecentralized mapping network\b",
        r"\bcommunity.owned (?:wireless|physical) infrastructure\b",
        r"\bHelium network\b", r"\bHivemapper\b",
    ]),
    ("Gaming and in-game assets", [
        r"\bblockchain gaming\b", r"\bon.chain games?\b",
        r"\bin.game (?:items?|assets?|currencies)\b", r"\bweb3 games?\b",
        r"\bgame assets? (?:are|can be) tradable\b",
    ]),
    ("Developer and network infrastructure", [
        r"\bSolana validators?\b", r"\bRPC infrastructure\b", r"\bSolana RPC\b",
        r"\bsmart.contract development\b", r"\bdeveloper tooling for Solana\b",
        r"\bnetwork infrastructure\b", r"\bvalidator network\b",
    ]),
    ("Consumer, social and creator apps", [
        r"\bon.chain social (?:apps?|networks?)\b", r"\bcreator (?:economy|monetization|platforms?)\b",
        r"\bconsumer (?:apps?|applications?) built on Solana\b",
        r"\bsocial (?:apps?|networks?) on Solana\b", r"\bticketing (?:platforms?|applications?)\b",
    ]),
]


def split_sentences(text):
    text = re.sub(r"(?m)^#{1,6}\s*", "", text or "")
    text = re.sub(r"(?m)^[-*]\s+", "", text)
    chunks = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n+", text)
    result = []
    for chunk in chunks:
        cleaned = clean_text(chunk, 500)
        if len(cleaned) >= 35:
            result.append(cleaned)
    return result


def topic_match(sentence, patterns):
    return any(re.search(pattern, sentence, re.I) for pattern in patterns)


def source_domain(url):
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except Exception:
        return ""


def analyst_evidence(item):
    # Do not classify a source from its title alone: require a matching phrase
    # in retrieved description/body text.
    content = "\n".join([item.get("description") or "", item.get("markdown") or ""])
    return split_sentences(content)


async def analyst(s):
    docs = s.get("sources", [])
    if not docs:
        analysis = (
            "## Research status\n"
            "No usable source records were returned. No ecosystem conclusions have been generated. "
            "Check the research provider configuration or retry with a more specific query."
        )
        topic_groups = []
    else:
        groups = defaultdict(list)
        for index, item in enumerate(docs, start=1):
            title = clean_text(item.get("title") or "Untitled source", 180)
            url = item.get("url", "")
            sentences = analyst_evidence(item)
            source_context = " ".join([title, url, item.get("description") or "", item.get("markdown") or ""]).lower()
            if "solana" not in source_context:
                continue
            for label, patterns in TOPICS:
                matches = [
                    sentence for sentence in sentences
                    if topic_match(sentence, patterns)
                    and not re.search(r"\b(explore|discover|overview of|leading|top)\b.{0,100}\b(ecosystem|projects?|use cases?)\b", sentence, re.I)
                ]
                if not matches:
                    continue
                # Prefer a concise excerpt with enough context to explain the use case.
                excerpt = min(
                    matches,
                    key=lambda value: abs(len(value) - 150) + (80 if len(value) < 55 else 0)
                )
                groups[label].append({
                    "source_index": index,
                    "title": title,
                    "url": url,
                    "domain": source_domain(url),
                    "excerpt": excerpt,
                })

        topic_groups = []
        for label, _ in TOPICS:
            entries = groups.get(label, [])
            if not entries:
                continue
            unique = []
            seen_domains = set()
            for entry in entries:
                domain = entry["domain"] or entry["url"]
                if domain in seen_domains:
                    continue
                seen_domains.add(domain)
                unique.append(entry)
            topic_groups.append({
                "topic": label,
                "source_count": len(unique),
                "evidence": unique[:5],
            })

        if topic_groups:
            overview = (
                f"The search returned {len(docs)} unique sources. Specific text matches were found for "
                + ", ".join(
                    f'{group["topic"]} ({group["source_count"]} distinct source domain(s))'
                    for group in topic_groups
                )
                + ". These counts describe retrieved-source coverage, not ecosystem adoption or market share."
            )
            sections = []
            for group in topic_groups:
                evidence_lines = []
                for entry in group["evidence"]:
                    evidence_lines.append(
                        f'- {entry["excerpt"]}\n'
                        f'  Source: {entry["url"]}'
                    )
                sections.append(
                    f'### {group["topic"]}\n'
                    f'Found specific matching text in {group["source_count"]} distinct source domain(s). '
                    "Treat this as evidence that the use case is documented, not proof of scale or success.\n\n"
                    + "\n".join(evidence_lines)
                )
            analysis = (
                "## Executive overview\n" + overview
                + "\n\n## Use-case analysis\n"
                + "\n\n".join(sections)
            )
        else:
            analysis = (
                "## Executive overview\n"
                f"The search returned {len(docs)} source(s), but none contained sufficiently specific text "
                "for the current use-case categories. This is a search/content limitation, not proof that "
                "these use cases do not exist."
            )

        analysis += (
            "\n\n## Coverage gaps\n"
            "- Categories absent from the retrieved excerpts are not assumed to be absent from the ecosystem.\n"
            "- Search results are a limited sample; important projects, competing evidence, and recent changes may be missing.\n"
            "- Source-domain counts are not a substitute for independent fact-checking; related publishers may rely on the same underlying data.\n"
            "- No adoption, volume, security, market-share, or performance conclusion is inferred from a keyword match."
        )

    return {
        "analysis": analysis,
        "topic_groups": topic_groups,
        "events": event(s, "analysis", f"Matched specific source excerpts across {len(topic_groups)} use-case categories; no LLM call on the critical path"),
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
        "note": "Automated checks validate URL structure, excerpt availability, and topic grouping only. They do not verify factual truth, source independence, or adoption. Review the linked sources before relying on the report.",
    }
    return {
        "verification": verification,
        "events": event(s, "verification", "URL and evidence-coverage checks completed; semantic fact-checking remains explicitly unclaimed"),
    }


async def reporter(s):
    source_lines = "\n".join(
        f'- {x.get("title") or "Source"} — {x.get("url")}'
        for x in s.get("sources", [])
    ) or "- No sources were retrieved."
    verification = s.get("verification", {})
    report = (
        "# AgentMesh Rapid Research Report\n\n"
        f"## Request\n{s['request']}\n\n"
        f"## Research findings\n{s.get('analysis', 'No analysis available.')}\n\n"
        f"## Verification status\n**{verification.get('verdict', 'needs_review')}**\n\n"
        f"{verification.get('note', '')}\n\n"
        "## Sources\n" + source_lines + "\n\n"
        "## Methodology and limitations\n"
        "Rapid mode uses a local planner, four bounded topic-focused searches, Solana relevance gating, specific phrase matching in retrieved excerpts, "
        "and local URL/evidence-coverage checks. It does not require a generative-model API call. Phrase matching helps "
        "organize evidence but is not semantic fact verification. SHA-256 protects report integrity only; it does not prove "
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
