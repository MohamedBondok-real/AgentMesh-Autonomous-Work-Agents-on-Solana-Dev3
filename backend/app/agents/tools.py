import asyncio
import httpx
from ..config import settings


async def _search_one(client: httpx.AsyncClient, query: str) -> list[dict]:
    response = await client.post(
        settings.firecrawl_base_url.rstrip("/") + "/v1/search",
        headers={"Authorization": f"Bearer {settings.firecrawl_api_key}"},
        json={"query": query[:1200], "limit": 3},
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

        # Keep fan-out bounded: more coverage without serial provider latency.
        lowered = query.lower()
        queries = [query[:1200]]
        if "solana" in lowered:
            queries.extend([
                "Solana ecosystem use cases official documentation payments DeFi stablecoins",
                "Solana ecosystem real world assets DePIN gaming NFTs developer infrastructure",
            ])
        else:
            queries.append(f"{query[:180]} use cases ecosystem official documentation")
        results = await asyncio.gather(
            *[_search_one(client, q) for q in queries],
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
    return merged[:7]
