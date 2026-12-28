from urllib.parse import quote

from altr_mcp.utils import api
from altr_mcp.settings import get_settings


def _base():
    return get_settings().kma_base_url


def _seg(value: str) -> str:
    """One path segment, so a `/`, `?`, `#` or `%` in a name can't change the route."""
    return quote(value, safe="")


# ── Tweaks ───────────────────────────────────────────────────────────────────

async def list_tweaks(auth, params: dict) -> dict:
    url = f"{_base()}/tweaks"
    return await api.request("GET", url, auth, params)


async def get_tweak(auth, name: str, params: dict) -> dict:
    url = f"{_base()}/tweaks/{_seg(name)}"
    return await api.request("GET", url, auth, params)


async def create_tweak(auth, data: dict) -> dict:
    url = f"{_base()}/tweaks"
    return await api.request("POST", url, auth, {}, data)


async def deactivate_tweak(auth, name: str, sequence: str) -> dict:
    url = f"{_base()}/tweaks/{_seg(name)}/sequence/{_seg(sequence)}/deactivate"
    return await api.request("PATCH", url, auth, {})


# ── Keys ─────────────────────────────────────────────────────────────────────

async def list_keys(auth, namespace: str, params: dict) -> dict:
    url = f"{_base()}/keys/{_seg(namespace)}"
    return await api.request("GET", url, auth, params)


async def get_key(auth, namespace: str, name: str, params: dict) -> dict:
    url = f"{_base()}/keys/{_seg(namespace)}/{_seg(name)}"
    return await api.request("GET", url, auth, params)


async def create_key(auth, data: dict) -> dict:
    url = f"{_base()}/keys"
    return await api.request("POST", url, auth, {}, data)


async def deactivate_key(
        auth, namespace: str, name: str, sequence: str) -> dict:
    url = f"{_base()}/keys/{_seg(namespace)}/{_seg(name)}/sequence/{_seg(sequence)}/deactivate"
    return await api.request("PATCH", url, auth, {})


async def rotate_key(
        auth, namespace: str, name: str, sequence: str) -> dict:
    url = f"{_base()}/keys/{_seg(namespace)}/{_seg(name)}/sequence/{_seg(sequence)}/rotate"
    # Not repeatable: a 429 is a cooldown (30 minutes by default), and a repeat
    # after a lost response would run into it.
    return await api.request("PATCH", url, auth, {}, retry_429=False, retry=False)
