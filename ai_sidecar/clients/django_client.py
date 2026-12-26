import httpx

from .. import config


async def fetch_directory(resource):
    """Only the two internal, read-only directory routes accept the service token."""
    if resource not in {"doctors", "availability-slots"}:
        raise ValueError("Unsupported directory resource")

    async with httpx.AsyncClient(timeout=config.AI_REQUEST_TIMEOUT, trust_env=False) as client:
        response = await client.get(
            f"{config.DJANGO_API_URL}internal/{resource}/",
            headers={"Authorization": f"Bearer {config.require_token()}"},
        )
        response.raise_for_status()
        return response.json()["data"]
