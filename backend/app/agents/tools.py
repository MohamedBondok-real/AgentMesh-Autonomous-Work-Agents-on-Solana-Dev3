import asyncio
import httpx
from ..config import settings


async def _search_one(client: httpx.AsyncClient, query: str, limit: int = 3) -> list[dict]:
    response = await client.post(
        settings.firecrawl_base_url.rstrip("/") + "/v1/search",
        headers={"Authorization": f"Bearer {settings.firecrawl_api_key}"},
        json={"query": query[:1200], "limit": limit},
    )
    response.raise_for_status()
    data = response.json().get("data") or []
    return [
        {
            "title": x.get("title", ""),
            "url": x.get("url", ""),
            "description": x.get("description", ""),
            "markdown": x.get("markdown", ""),
        }
        for x in data
        if x.get("url")
    ]


async def firecrawl_search(query: str, parallel: bool = False) -> list[dict]:
    if not settings.firecrawl_api_key:
        return []

    timeout = httpx.Timeout(6.5, connect=2.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        if not parallel:
            return await _search_one(client, query)

        lowered = query.lower()
        if "solana" in lowered:
            # Parallel, narrowly scoped queries improve category coverage without serial latency.
            queries = [
                "Solana stablecoin payments USDC payment use cases official documentation",
                "Solana DeFi lending borrowing swaps liquidity pools DEX protocols official docs",
                "Solana real world assets tokenized treasury funds securities projects",
                "Solana DePIN Helium Hivemapper decentralized wireless mapping projects",
                "Solana NFT compressed NFTs digital collectibles marketplaces official",
                "Solana blockchain gaming on-chain games developer infrastructure ecosystem apps",
            ]
            per_query_limit = 2
        else:
            queries = [
                query[:1200],
                f"{query[:180]} official documentation real-world examples",
                f"{query[:180]} projects applications case studies",
            ]
            per_query_limit = 3

        results = await asyncio.gather(
            *[_search_one(client, q, per_query_limit) for q in queries],
            return_exceptions=True,
        )

    merged = []
    seen = set()
    for result in results:
        if isinstance(result, Exception):
            continue
        for item in result:
            url = item.get("url")
            if url and url not in seen:
                seen.add(url)
                merged.append(item)
    return merged[:12]
