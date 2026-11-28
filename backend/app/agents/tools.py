import httpx
from ..config import settings


async def firecrawl_search(query: str) -> list[dict]:
    if not settings.firecrawl_api_key:
        return []

    # Short timeout and a tiny result set keep the live demo responsive.
    timeout = httpx.Timeout(6.0, connect=3.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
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
