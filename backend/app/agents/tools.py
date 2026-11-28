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

    timeout = httpx.Timeout(5.5, connect=2.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        if not parallel:
            return await _search_one(client, query)

        # Keep query fan-out small to avoid rate limits while broadening recall.
        queries = [query[:1200]]
        lowered = query.lower()
        if "solana" in lowered:
            queries.append("Solana ecosystem real-world use cases payments DeFi NFTs gaming DePIN tokenization")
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
    return merged[:5]
