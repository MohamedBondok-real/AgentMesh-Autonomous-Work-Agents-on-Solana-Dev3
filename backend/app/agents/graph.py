import hashlib
import re
from collections import defaultdict
from typing import TypedDict
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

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
        r"\bpayments?\b", r"\bstablecoins?\b", r"\bUSDC\b", r"\bremittances?\b",
        r"\bpayment rails?\b", r"\bmerchant (?:payments?|checkout|acceptance)\b",
        r"\bpayment settlement\b", r"\bpayouts?\b", r"\bmoney transfers?\b",
    ]),
    ("DeFi and on-chain markets", [
        r"\bdecentralized exchanges?\b", r"\bDEXs?\b", r"\bautomated market makers?\b",
        r"\bAMMs?\b", r"\bliquidity pools?\b", r"\blending\b", r"\bborrowing\b",
        r"\bperpetual futures?\b", r"\bon.chain order books?\b",
        r"\bswaps?\b", r"\bDeFi\b", r"\bdecentralized finance\b",
    ]),
    ("Real-world asset tokenization", [
        r"\breal.world assets?\b", r"\bRWAs?\b",
        r"\btokeni[sz](?:ed|ation|ing)\b.{0,90}\b(treasur(?:y|ies)|stocks?|shares?|bonds?|securities|funds?|commodit(?:y|ies)|real estate)\b",
        r"\b(?:real estate|treasury bills?|government bonds?|private credit)\s+(?:are |is )?tokeni[sz]ed\b",
        r"\btokenized funds?\b", r"\bOndo(?: Finance)?\b", r"\bxStocks\b", r"\btokenized stocks?\b",
    ]),
    ("NFTs and digital ownership", [
        r"\bNFTs?\b", r"\bnon.fungible tokens?\b",
        r"\bcompressed NFTs?\b", r"\bNFT marketplaces?\b",
        r"\bmint(?:ing)?\b", r"\bdigital collectibles?\b",
    ]),
    ("DePIN and physical infrastructure", [
        r"\bDePIN\b", r"\bdecentralized wireless network\b",
        r"\bdecentralized physical infrastructure\b", r"\bdecentralized mapping network\b",
        r"\bcommunity.owned (?:wireless|physical) infrastructure\b",
        r"\bHelium\b", r"\bHivemapper\b", r"\bRender Network\b",
    ]),
    ("Gaming and in-game assets", [
        r"\bblockchain gaming\b", r"\bon.chain games?\b",
        r"\bin.game (?:items?|assets?|currencies)\b", r"\bweb3 games?\b",
        r"\bgaming\b", r"\bgame assets?\b", r"\bStar Atlas\b", r"\bAurory\b", r"\bplay.to.earn\b", r"\bGameFi\b",
    ]),
    ("Developer and network infrastructure", [
        r"\bSolana validators?\b", r"\bRPC infrastructure\b", r"\bSolana RPC\b",
        r"\bsmart.contract development\b", r"\bdeveloper tooling\b",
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


def canonical_url(url):
    """Drop fragments and known tracking parameters so duplicate URLs collapse."""
    parsed = urlparse(url)
    tracking = ("utm_", "fbclid", "gclid", "ref", "source")
    query = [
        (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith(tracking)
    ]
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), "", urlencode(query), ""))


TOPIC_DESCRIPTIONS = {
    "Payments and stablecoins": "Stablecoin transfers, merchant checkout, payouts and payment settlement.",
    "DeFi and on-chain markets": "Token swaps, decentralized exchanges, liquidity provision, lending and trading.",
    "Real-world asset tokenization": "On-chain representations of assets such as treasury products, funds, credit and other financial instruments.",
    "NFTs and digital ownership": "Creation, ownership, trading and transfer of digital collectibles and other tokenized items.",
    "DePIN and physical infrastructure": "Blockchain-coordinated physical networks such as wireless connectivity, mapping and distributed compute.",
    "Gaming and in-game assets": "On-chain game experiences and player-owned in-game items or digital assets.",
    "Developer and network infrastructure": "The validator, RPC and developer tooling services used to build and operate Solana applications.",
    "Consumer, social and creator apps": "Consumer-facing social, creator, ticketing and community applications.",
}

PROJECTS = {
    "Payments and stablecoins": ["Solana Pay", "Circle", "Helio", "TipLink"],
    "DeFi and on-chain markets": ["Jupiter", "Raydium", "Orca", "Kamino", "Drift", "Marinade"],
    "Real-world asset tokenization": ["Ondo", "xStocks", "Securitize", "Maple Finance"],
    "NFTs and digital ownership": ["Magic Eden", "Tensor", "Metaplex", "Solanart"],
    "DePIN and physical infrastructure": ["Helium", "Hivemapper", "Render Network"],
    "Gaming and in-game assets": ["Star Atlas", "Aurory", "Honeyland"],
    "Developer and network infrastructure": ["Helius", "QuickNode", "Triton"],
    "Consumer, social and creator apps": ["Dialect", "DRiP", "Access Protocol"],
}


def usable_excerpt(sentence, patterns):
    if len(sentence) < 55 or len(sentence) > 360:
        return False
    if re.match(r"^(also )?(explore|discover|browse|view|learn more|read more|visit|check out|see our|find out)\b", sentence, re.I):
        return False
    if re.search(r"\b(top|leading|best)\s+\d+\b", sentence, re.I):
        return False
    # Require a substantive topic match in the excerpt itself, not just its title or URL.
    return topic_match(sentence, patterns)


def analyst_evidence(item):
    # Titles and URLs are deliberately excluded from evidence excerpts.
    content = "\n".join([item.get("description") or "", item.get("markdown") or ""])
    return split_sentences(content)


async def analyst(s):
    docs = s.get("sources", [])
    if not docs:
        analysis = (
            "## Executive overview\n"
            "No usable source records were returned. No ecosystem conclusions have been generated. "
            "Check the Firecrawl configuration or retry the research."
        )
        topic_groups = []
    else:
        groups = defaultdict(list)
        unclassified_sources = []
        for index, item in enumerate(docs, start=1):
            title = clean_text(item.get("title") or "Untitled source", 180)
            url = item.get("url", "")
            sentences = analyst_evidence(item)
            description_sentences = split_sentences(item.get("description") or "")
            body = " ".join([item.get("description") or "", item.get("markdown") or ""])
            source_context = " ".join([title, body]).lower()
            if "solana" not in source_context:
                unclassified_sources.append({"title": title, "url": url, "reason": "Solana relevance was not clear in extracted text"})
                continue

            assigned = False
            for label, patterns in TOPICS:
                if not topic_match(source_context, patterns):
                    continue
                matches = [sentence for sentence in sentences if usable_excerpt(sentence, patterns)]
                evidence_type = "body excerpt"
                if matches:
                    excerpt = min(matches, key=lambda value: abs(len(value) - 165))
                else:
                    fallback = [x for x in description_sentences if 55 <= len(x) <= 360 and topic_match(x, patterns)]
                    if not fallback:
                        continue
                    excerpt = fallback[0]
                    evidence_type = "source description"
                project_context = " ".join([title, body])
                projects = [
                    name for name in PROJECTS.get(label, [])
                    if re.search(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", project_context, re.I)
                ]
                groups[label].append({
                    "source_index": index,
                    "title": title,
                    "url": url,
                    "canonical_url": canonical_url(url),
                    "domain": source_domain(url),
                    "excerpt": excerpt,
                    "evidence_type": evidence_type,
                    "projects": projects,
                })
                assigned = True
            if not assigned:
                unclassified_sources.append({
                    "title": title,
                    "url": url,
                    "reason": "No sufficiently specific use-case text was extracted",
                })

        topic_groups = []
        for label, _ in TOPICS:
            entries = groups.get(label, [])
            unique = []
            seen_domains = set()
            seen_urls = set()
            for entry in entries:
                domain = entry["domain"] or entry["url"]
                normalized_url = entry["canonical_url"]
                if normalized_url in seen_urls or domain in seen_domains:
                    continue
                seen_urls.add(normalized_url)
                seen_domains.add(domain)
                unique.append(entry)
            if not unique:
                continue
            project_names = []
            for entry in unique:
                for name in entry["projects"]:
                    if name not in project_names:
                        project_names.append(name)
            topic_groups.append({
                "topic": label,
                "description": TOPIC_DESCRIPTIONS.get(label, ""),
                "source_count": len(unique),
                "projects": project_names[:5],
                "evidence": unique[:5],
            })

        if topic_groups:
            overview = (
                f"The search returned {len(docs)} unique source records and found specific, readable evidence "
                f"for {len(topic_groups)} use-case categories. This is a snapshot of documented use cases, "
                "not a ranking of adoption, transaction volume or market share."
            )
            sections = []
            for group in topic_groups:
                evidence_lines = []
                for entry in group["evidence"]:
                    evidence_lines.append(
                        f'- {entry["excerpt"]} | Evidence type: {entry.get("evidence_type", "body excerpt")} | Source: {entry["url"]}'
                    )
                project_line = (
                    "**Projects explicitly mentioned in retrieved source text:** "
                    + ", ".join(group["projects"])
                    if group["projects"] else
                    "**Project examples:** No named project was clearly present in the matching excerpts."
                )
                sections.append(
                    f'### {group["topic"]}\n'
                    f'{group["description"]}\n\n'
                    f'Found relevant text on {group["source_count"]} distinct publisher domain(s). '
                    "This confirms documentation was retrieved, not product quality or adoption.\n\n"
                    + project_line + "\n\n"
                    + "\n".join(evidence_lines)
                )
            analysis = (
                "## Executive overview\n" + overview
                + "\n\n## Main use cases\n"
                + "\n\n".join(sections)
            )
        else:
            analysis = (
                "## Executive overview\n"
                f"The search returned {len(docs)} source record(s), but none contained sufficiently specific, "
                "readable evidence for the current use-case categories. This is a search/content limitation, "
                "not proof that these use cases do not exist."
            )

        if unclassified_sources:
            unclassified_lines = [
                f'- {entry["title"]} — {entry["url"]} ({entry["reason"]})'
                for entry in unclassified_sources[:6]
            ]
            analysis += (
                "\n\n## Unclassified sources\n"
                "These records were retrieved but did not provide enough extracted text for a confident use-case assignment.\n"
                + "\n".join(unclassified_lines)
            )

        analysis += (
            "\n\n## Coverage gaps\n"
            "- Categories absent from retrieved excerpts are not assumed to be absent from the ecosystem.\n"
            "- Search results are a limited sample; important projects, competing evidence and recent changes may be missing.\n"
            "- Distinct publisher domains are counted once per category, but domain diversity does not prove source independence.\n"
            "- No adoption, volume, security, market-share or performance conclusion is inferred from keyword matches."
        )

    return {
        "analysis": analysis,
        "topic_groups": topic_groups,
        "events": event(s, "analysis", f"Selected readable evidence across {len(topic_groups)} use-case categories; no LLM call on the critical path"),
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
            "independent_source_corroboration": "distinct domains counted; editorial independence not established",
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
        "Rapid mode uses a local planner, six bounded parallel topic-focused searches, Solana relevance gating, readable phrase-matched excerpts, "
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
