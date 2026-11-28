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

    timeout = httpx.Timeout(5.5, connect=1.5)
    async with httpx.AsyncClient(timeout=timeout) as client:
        if not parallel:
            return await _search_one(client, query)

        lowered = query.lower()
        if "solana" in lowered:
            # Parallel, narrowly scoped queries improve category coverage without serial latency.
            queries = [
                "Solana Pay USDC merchant checkout stablecoin payments Circle Helio official case study",
                "Solana DeFi Jupiter Raydium Orca Kamino swaps lending liquidity official documentation",
                "Solana tokenized real world assets Ondo treasury funds xStocks official project",
                "Solana DePIN Helium Hivemapper Render Network real deployments official",
                "Solana NFT Metaplex compressed NFTs Magic Eden Tensor digital collectibles official",
                "Solana games Star Atlas Aurory on-chain gaming player owned assets official",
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
