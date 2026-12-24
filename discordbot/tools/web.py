"""Web search tool — the kernel's built-in WebSearch is an Anthropic
server-side tool and silently fails behind the LiteLLM proxy on other models.

Providers:
  1. Tavily REST API if TAVILY_API_KEY is set
  2. ddgs (DuckDuckGo) — keyless fallback
"""
from __future__ import annotations

import asyncio
import logging
import os

import aiohttp

from . import text_result

log = logging.getLogger(__name__)

TAVILY_URL = "https://api.tavily.com/search"


async def search(query: str, max_results: int = 6) -> str:
    """Returns formatted results or a human-readable failure reason."""
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if key:
        try:
            return await _tavily(query, key, max_results)
        except Exception as exc:  # noqa: BLE001
            log.warning("tavily failed (%s), trying DuckDuckGo", exc)
    try:
        return await _ddg(query, max_results)
    except ImportError:
        return (
            "Web search is unavailable: no TAVILY_API_KEY in .env and the 'ddgs' "
            "package is not installed (pip install ddgs)."
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("web search failed: %s", exc)
        return (
            f"Web search is temporarily unavailable ({type(exc).__name__}). "
            "Tell the user search is down right now, don't invent an answer."
        )


async def _tavily(query: str, key: str, max_results: int) -> str:
    async with aiohttp.ClientSession() as http:
        async with http.post(
            TAVILY_URL,
            headers={"Authorization": f"Bearer {key}"},
            json={"query": query, "max_results": max_results, "include_answer": True},
            timeout=aiohttp.ClientTimeout(total=20),
        ) as resp:
            if resp.status != 200:
                raise RuntimeError(f"tavily HTTP {resp.status}")
            data = await resp.json()
    lines = []
    if data.get("answer"):
        lines.append(f"Answer: {data['answer']}")
    for r in data.get("results", [])[:max_results]:
        lines.append(f"- {r.get('title', '')} — {r.get('url', '')}\n  {r.get('content', '')[:300]}")
    return "\n".join(lines) or "No results."


async def _ddg(query: str, max_results: int) -> str:
    from ddgs import DDGS  # keyless fallback; sync lib -> thread

    def _run() -> list[dict]:
        with DDGS() as ddgs:
            return list(ddgs.text(query, max_results=max_results))

    results = await asyncio.to_thread(_run)
    return "\n".join(
        f"- {r.get('title', '')} — {r.get('href', '')}\n  {r.get('body', '')[:300]}"
        for r in results
    ) or "No results."


def build_web_tools() -> list:
    from claude_agent_sdk import tool

    @tool(
        "web_search",
        "Search the web for current info (news, weather, facts, prices). Returns "
        "titles + snippets that usually already contain the answer — read them and "
        "reply in ONE step. There is no page-fetch tool; do not try to open URLs.",
        {"query": str},
    )
    async def web_search(args: dict) -> dict:
        query = str(args.get("query", "")).strip()
        if not query:
            return text_result("Empty query.")
        log.info("web_search: %r", query[:80])
        return text_result(await search(query))

    return [web_search]
