import httpx
from ..config import settings
async def firecrawl_search(query: str) -> list[dict]:
    if not settings.firecrawl_api_key:
        raise RuntimeError("FIRECRAWL_API_KEY is missing; real research is unavailable.")
    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.post(settings.firecrawl_base_url.rstrip("/") + "/v1/search",
            headers={"Authorization": f"Bearer {settings.firecrawl_api_key}"},
            json={"query": query, "limit": 8})
        response.raise_for_status()
    data = response.json().get("data") or []
    return [{"title": x.get("title",""), "url": x.get("url",""), "description": x.get("description",""), "markdown": x.get("markdown","")} for x in data if x.get("url")]
