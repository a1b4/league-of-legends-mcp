from mcp.server.mcpserver import MCPServer
from contextlib import asynccontextmanager
import httpx
import re
import time
from typing import Annotated
from pydantic import Field


champions_url = "https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/champion/{Champion}.json"
versions_url = "https://ddragon.leagueoflegends.com/api/versions.json"
client = httpx.AsyncClient()

# (expires_at, versions). None until the first fetch. Valid for one hour.
_versions: tuple[float, list[str]] | None = None

@asynccontextmanager
async def lifespan(server):
    try:
        yield
    finally:
        await client.aclose()


async def get_valid_version(patch: str) -> str | None:
    """
        return the valid version for the patch or None if the patch is not valid
    """
    if re.match(r"^\d+\.\d+(\.\d+)?$", patch) is None:
        return None

    versions = await get_versions()
    if patch in versions:
        return patch
    else:
        for version in versions:
            if version.startswith(f"{patch}."):
                return version
        return None


class GetVersionsError(Exception):
    """Raised when the Data Dragon versions list cannot be loaded."""


async def get_versions() -> list[str]:
    """Return Data Dragon versions, reusing the stored list for one hour."""
    global _versions

    now = time.monotonic()
    if _versions is not None and now < _versions[0]:
        return _versions[1]
    try:
        response = await client.get(versions_url)
        response.raise_for_status()
        _versions = (now + 60 * 60, response.json())
        return _versions[1]
    except (httpx.HTTPStatusError, httpx.RequestError) as e:
        raise GetVersionsError(f"Failed to get versions: {e}") from e


mcp = MCPServer("lol-mcp", lifespan=lifespan)

@mcp.tool()
async def get_champion(
    champion: Annotated[str, Field(description="Data Dragon champion id, e.g. 'Ahri'.")],
    patch: Annotated[str, Field(description="Patch version, e.g. '14.24' or '14.24.1'.")]) -> dict:
    """
        Get a champion information for an specific patch version
    """
    try:
        patch_version = await get_valid_version(patch)
        if patch_version is None:
            return {"error": f"Invalid patch version {patch}"}

        url = champions_url.format(version=patch_version, Champion=champion)
        response = await client.get(url)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError:
        return {"error": f"Champion {champion} not found in patch {patch_version}"}
    except httpx.RequestError as e:
        return {"error": f"Failed to get the champion: {e}"}
    except GetVersionsError as e:
        return {"error": f"Failed to get the available versions: {e}"}


@mcp.tool()
async def get_patches(limit: Annotated[int, Field(ge=1, le=500, description="The number of patches to return.")] = 10) -> dict:
    """
        Get the available patches up to a limit
    """

    try:
        versions = await get_versions()
        return {"patches": versions[:limit]}
    except (GetVersionsError, httpx.RequestError) as e:
        return {"error": f"Failed to get the available patches: {e}"}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

